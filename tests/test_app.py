import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest import mock

from goggle_cast.app import backend
from goggle_cast.app.backend import Desktop, describe, problem_code
from goggle_cast.session import SIMULATOR_SILENT

READY = dict(driver=dict(needed=True, ok=True), screen=dict(needed=False, ok=True), ffmpeg=dict(needed=True, ok=True),
             attached=True)


class FakeEngine:
    """Replay engine events, then hold the stream open until the app stops it."""
    events = ()

    def __init__(self, settings, log, *, on_event, stop_event):
        self.settings, self.on_event, self.stop_event = settings, on_event, stop_event

    def run(self):
        for event in self.events:
            self.on_event(dict(event))
        self.stop_event.wait(5)


class AppTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.settings_path = Path(self.folder.name)/'settings.json'
        self.windows = []  # the open app windows the tests pretend to have
        # two displays on every test host, so a saved second display stays valid
        two = [dict(index=i, name=f'Display {i+1}', x=1920*i, y=0, width=1920, height=1080, hz=60, primary=not i) for i in range(2)]
        for name, value in (('data_dir', lambda: Path(self.folder.name)), ('goggles_attached', lambda: True),
                            ('list_displays', lambda: two), ('screen_access', lambda request=False: True)):
            patcher = mock.patch.object(backend, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def app(self, events=(), check=lambda settings: None, checks=READY):
        engine = type('Engine', (FakeEngine,), dict(events=events))
        app = Desktop(settings_path=self.settings_path, engine_factory=engine, check=check, identify=lambda: None,
                      windows=lambda: self.windows)
        app._preflight = lambda: checks
        app._app['auto_start'] = False  # tests that want it switch it on
        self.addCleanup(lambda: (app.stop(), app._thread and app._thread.join(5)))
        return app

    def wait_for(self, app, phase):
        for _ in range(200):
            if app.snapshot()['phase'] == phase:
                return app.snapshot()
            threading.Event().wait(.01)
        self.fail(f"phase stayed {app.snapshot()['phase']}, expected {phase}")

    def test_ffmpeg_override_with_bundled_windows_encoder(self):
        install = Path(self.folder.name)
        bundled = install/'ffmpeg'/'ffmpeg.exe'
        bundled.parent.mkdir()
        bundled.touch()
        with mock.patch.object(backend, 'WINDOWS', True), mock.patch.object(sys, 'executable', str(install/'app.exe')):
            with mock.patch.dict(backend.os.environ, GOGGLECAST_FFMPEG=''):
                self.assertEqual(backend.find_ffmpeg(), bundled)
            legacy = install/'8.1'/'ffmpeg.exe'
            with mock.patch.dict(backend.os.environ, GOGGLECAST_FFMPEG=str(legacy)):
                self.assertEqual(backend.find_ffmpeg(), legacy)

    def test_stream_events_become_window_state(self):
        events = (dict(event='connected', attempt=1),
                  dict(event='ready', model='DJI Goggles 2', identity='E3T ZV900 AC Dec 24 2024|12:34:04'),
                  dict(event='streaming', encoder_pid=1, gpu_realtime=True),
                  dict(event='stats', seconds=1.0, frames=100, bytes=1, queued_frames=0, fps=99.5, queue_ms_p95=.05,
                       send_ms_p95=.7, frame_bytes_max=43000, oversize_frames=0),
                  dict(event='oversize_frame', bytes=60000, limit=56000))
        app = self.app(events)
        self.assertEqual(app.snapshot()['phase'], 'idle')
        app.start()
        state = self.wait_for(app, 'streaming')
        self.assertEqual(state['device'], describe('DJI Goggles 2', 'E3T ZV900 AC Dec 24 2024|12:34:04'))
        self.assertEqual(state['stats'], dict(fps=99.5, send_ms_p95=.7, frame_bytes_max=43000))
        self.assertEqual(state['oversize'], 1)
        json.dumps(state)
        app.stop()
        self.assertIsNone(self.wait_for(app, 'idle')['stats'])

    def test_goggles_are_identified_and_untested_firmware_is_flagged(self):
        tested = describe('DJI Goggles 2', 'E3T ZV900 AC Aug 11 2026|07:21:27')
        self.assertEqual((tested['build'], tested['version'], tested['tested']), ('Aug 11 2026', '01.14.00.00', True))
        self.assertEqual(describe('DJI Goggles 2', 'E3T ZV900 AC Feb 26 2025|12:39:57')['version'], '01.12.00.00')
        other = describe('DJI Goggles 2', 'E3T ZV900 AC Jun 2 2026|09:00:00')
        self.assertEqual((other['version'], other['tested'], other['tested_versions']),
                         (None, False, ['01.11.00.00', '01.12.00.00', '01.14.00.00']))
        # no Integra build date is recorded, so its firmware is not judged
        self.assertIsNone(describe('DJI Goggles Integra', 'E3T ZV901 AC Jan 5 2025|10:00:00')['tested'])
        app = self.app()
        self.assertIsNone(app.snapshot()['device'])
        app._identify = lambda: ('DJI Goggles 2', 'E3T ZV900 AC Dec 24 2024|12:34:04')
        app._look()
        self.assertEqual(app.snapshot()['device']['version'], '01.11.00.00')
        app._identify = lambda: None
        app._look()
        self.assertIsNone(app.snapshot()['device'])

    def test_reconnected_goggles_replace_the_streamed_identity(self):
        present = Path(self.folder.name)/'present'
        present.touch()
        plugged, found = [True], [('DJI Goggles 2', 'E3T ZV900 AC Jun 2 2026|09:00:00')]
        for name, value in (('find_dll', lambda path=None: present), ('goggles_attached', lambda: plugged[0])):
            patcher = mock.patch.object(backend, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        ready = dict(event='ready', model='DJI Goggles 2', identity='E3T ZV900 AC Dec 24 2024|12:34:04')
        engine = type('Engine', (FakeEngine,), dict(events=(ready, dict(event='streaming', encoder_pid=1, gpu_realtime=True))))
        app = Desktop(settings_path=self.settings_path, engine_factory=engine, check=lambda settings: None,
                      identify=lambda: found[0])
        app._ffmpeg = present
        self.addCleanup(lambda: (app.stop(), app._thread and app._thread.join(5)))
        app.start()
        self.assertEqual(self.wait_for(app, 'streaming')['device']['version'], '01.11.00.00')
        app.stop()
        self.wait_for(app, 'idle')
        app._thread.join(5)
        plugged[0], app._checks = False, (0, None)
        self.assertIsNone(app.snapshot()['device'])
        plugged[0], app._checks = True, (0, None)
        app.snapshot()
        app._probe.join(5)
        device = app.snapshot()['device']
        self.assertEqual((device['build'], device['tested']), ('Jun 2 2026', False))

    @unittest.skipUnless(sys.platform == 'win32', 'the WebView2 Runtime is a Windows component')
    def test_missing_webview2_is_detected(self):
        import winreg
        with mock.patch.object(winreg, 'OpenKey', side_effect=OSError):
            self.assertFalse(backend.has_webview2())
        self.assertTrue(backend.has_webview2())

    def test_problems_name_their_recovery(self):
        app = self.app((dict(event='waiting', message=SIMULATOR_SILENT),))
        app.start()
        self.assertEqual(self.wait_for(app, 'waiting')['problem']['code'], 'virtual_flight')
        for message, code in (('Waiting for powered goggles in Virtual Flight mode', 'unplugged'),
                              ('Goggles rejected 0b/1a: d6', 'rejected'), ('USB link is full-speed (12 Mbps)', 'slow_link'),
                              ('Encoded frames repeatedly exceed the size limit. Lower the bitrate', 'oversize'),
                              ('something new', 'other')):
            self.assertEqual(problem_code(message), code)

    def test_failed_capture_check_and_missing_tools_stop_before_usb(self):
        app = self.app(check=lambda settings: 'FFmpeg test encode failed.\n  detail')
        app.start()
        state = self.wait_for(app, 'error')
        self.assertEqual(state['problem'], dict(code='encoder', message='FFmpeg test encode failed.\n  detail'))
        for name in ('driver', 'screen'):
            app = self.app(checks=dict(READY, **{name: dict(needed=True, ok=False)}))
            self.assertEqual(app.start(), dict(ok=False))
            self.assertEqual(app.snapshot()['problem']['code'], name)
            self.assertIsNone(app._thread)

    def test_options_follow_the_engine_rules_and_persist(self):
        app = self.app()
        # Windows capture, so the bitrate rules are the same on every test host
        self.assertEqual(app.set_options(dict(capture='gfxcapture')), dict(ok=True))
        self.assertIn('at most 24 Mbps', app.set_options(dict(fps=60, bitrate_mbps=40))['error'])
        self.assertEqual(app.snapshot()['options']['fps'], 100)
        self.assertEqual(app.set_options(dict(fps=60, bitrate_mbps=None, display_index=1, unknown=5)), dict(ok=True))
        rates = app.snapshot()['choices']['bitrates']
        self.assertEqual(rates['60'], dict(allowed=[8, 10, 12, 16, 20, 24], auto=24))
        self.assertEqual(rates['100']['auto'], 32)
        self.assertFalse(app.snapshot()['onboarded'])
        app.finish_setup()
        again = self.app()
        self.assertEqual((again._options['fps'], again._options['display_index']), (60, 1))
        self.assertTrue(again.snapshot()['onboarded'])
        self.assertNotIn('unknown', again._options)
        one = [dict(index=0, name='Display 1', x=0, y=0, width=1920, height=1080, hz=60, primary=True)]
        with mock.patch.object(backend, 'list_displays', lambda: one):
            self.assertEqual(again.snapshot()['options']['display_index'], 0)
        self.settings_path.write_text('{"fps": 61}', encoding='utf-8')
        self.assertEqual(self.app()._options['fps'], 100)

    def test_auto_start_waits_for_setup_and_respects_stop_until_replugged(self):
        app = self.app(events=[dict(event='streaming')])
        app._app['auto_start'] = True
        self.assertEqual(app.snapshot()['phase'], 'idle')  # not before the guided setup is done
        app.finish_setup()
        app.snapshot()
        self.wait_for(app, 'streaming')
        app.stop()
        app._thread.join(5)
        self.assertEqual(app.snapshot()['phase'], 'idle')  # a Stop holds it off
        unplugged = dict(READY, attached=False)
        app._preflight = lambda: (setattr(app, '_held', False), setattr(app, '_detached', True), unplugged)[2]
        self.assertEqual(app.snapshot()['phase'], 'idle')
        app._preflight = lambda: READY
        app.snapshot()
        self.wait_for(app, 'streaming')  # plugging back in starts again

    def test_unplugging_clears_an_error_so_auto_start_retries(self):
        app = self.app(events=[dict(event='error', message='Goggles rejected 0b/1a: d6')])
        app.finish_setup()
        app.start()
        app._thread.join(5)
        self.assertEqual(app.snapshot()['phase'], 'error')
        app._detached = True
        self.assertEqual(app.snapshot()['phase'], 'idle')

    def test_auto_start_option_persists(self):
        app = self.app()
        self.assertIn('must be a bool', app.set_options(dict(auto_start='yes'))['error'])
        self.assertEqual(app.set_options(dict(auto_start=False, fill=True)), dict(ok=True))
        again = Desktop(settings_path=self.settings_path, identify=lambda: None)
        self.assertEqual((again._app['auto_start'], again._options['fill']), (False, True))
        self.assertNotIn('auto_start', again._options)

    def test_falls_back_to_a_working_ffmpeg_build(self):
        first, second = Path(self.folder.name)/'main.exe', Path(self.folder.name)/'compat.exe'
        tried = []

        def check(settings):
            tried.append(settings.ffmpeg)
            return None if settings.ffmpeg == second else 'The NVIDIA encoder would not start'
        app = self.app(events=[dict(event='streaming')], check=check)
        app._ffmpegs, app._ffmpeg = [first, second], first
        app.start()
        self.wait_for(app, 'streaming')
        self.assertEqual(tried, [first, second])
        self.assertEqual((app._ffmpeg, app._ffmpegs), (second, [second, first]))  # remembered for next time
        app.stop()
        app._thread.join(5)
        # when every build fails, the first problem is reported
        app._ffmpegs = [first]
        app._ffmpeg = first
        app.start()
        app._thread.join(5)
        self.assertEqual(app.snapshot()['problem']['code'], 'encoder')

    def test_fill_uses_the_chosen_display_size(self):
        app = self.app()
        app.snapshot()
        app.set_options(dict(capture='gfxcapture', display_index=1, fill=True))
        self.assertEqual(app._settings({}).source_size, (1920, 1080))

    def test_toggle_starts_and_stops_and_clears_a_hold(self):
        app = self.app(events=[dict(event='streaming')])
        app._held = True
        app.toggle()
        self.wait_for(app, 'streaming')
        self.assertTrue(app.streaming())
        app.toggle()
        app._thread.join(5)
        self.assertFalse(app.streaming())
        self.assertTrue(app._held)  # stopping by hotkey holds off auto-start like the Stop button

    def test_auto_start_runs_from_the_background_check(self):
        app = self.app(events=[dict(event='streaming')])
        app._app['auto_start'] = True
        app.finish_setup()
        app.tick()  # what the timer calls while the window is hidden
        self.wait_for(app, 'streaming')

    def test_start_with_windows_option(self):
        app = self.app()
        with mock.patch.object(backend, 'WINDOWS', True), \
                mock.patch.object(backend.tray, 'set_start_with_windows') as change:
            self.assertEqual(app.set_options(dict(start_with_windows=True)), dict(ok=True))
            change.assert_called_once_with(True)
            self.assertIn('error', app.set_options(dict(start_with_windows='on')))
        with mock.patch.object(backend, 'WINDOWS', False):
            self.assertIn('error', app.set_options(dict(start_with_windows=True)))

    def test_window_capture_waits_for_the_program_then_streams_its_window(self):
        started = []

        class Engine(FakeEngine):
            events = [dict(event='streaming')]

            def __init__(self, settings, log, **kwargs):
                started.append(settings)
                super().__init__(settings, log, **kwargs)
        app = Desktop(settings_path=self.settings_path, engine_factory=Engine, check=lambda s: None,
                      identify=lambda: None, windows=lambda: self.windows)
        app._preflight = lambda: READY
        self.addCleanup(lambda: (app.stop(), app._thread and app._thread.join(5)))
        app.finish_setup()
        self.assertEqual(app.set_options(dict(capture='gfxcapture', source='window', window_exe='Liftoff.exe',
                                              window_title='Liftoff', fill=True)), dict(ok=True))
        # the game isn't running yet: waiting, not a failure
        snap = app.snapshot()
        self.assertEqual((snap['phase'], snap['problem']['code']), ('error', 'no_window'))
        self.assertIn('Open Liftoff.exe', snap['problem']['message'])
        # the game opens: auto-start picks it up, by its current window
        self.windows = [dict(hwnd=77, exe='liftoff.exe', title='Liftoff', width=1920, height=1200),
                        dict(hwnd=88, exe='chrome.exe', title='Chrome', width=800, height=600)]
        app.snapshot()
        self.wait_for(app, 'streaming')
        self.assertEqual((started[0].window_hwnd, started[0].source_size), (77, (1920, 1200)))
        self.assertEqual([w['exe'] for w in app.snapshot()['windows']], ['liftoff.exe', 'chrome.exe'])
        self.assertNotIn('window_hwnd', app._options)  # a handle is never saved

    def test_closing_the_window_mid_stream_waits_for_it_again(self):
        test = self

        class Engine(FakeEngine):
            def run(self):
                test.windows = []  # the game closes, and capture ends
                self.on_event(dict(event='error', message='Capture ended. See encoder.log'))
        app = Desktop(settings_path=self.settings_path, engine_factory=Engine, check=lambda s: None,
                      identify=lambda: None, windows=lambda: self.windows)
        app._preflight = lambda: READY
        app._app['auto_start'] = False
        app.set_options(dict(capture='gfxcapture', source='window', window_exe='Liftoff.exe'))
        self.windows = [dict(hwnd=5, exe='Liftoff.exe', title='Liftoff', width=1920, height=1080)]
        app.start()
        app._thread.join(5)
        problem = app.snapshot()['problem']
        self.assertEqual((problem['code'], problem['message']), ('no_window', 'Open Liftoff.exe, then select Try again.'))

    def test_window_capture_needs_a_chosen_window(self):
        app = self.app()
        app.set_options(dict(capture='gfxcapture', source='window'))
        self.assertEqual(app.start(), dict(ok=False))
        self.assertIn('Choose a window', app.snapshot()['problem']['message'])

    @unittest.skipIf(sys.platform == 'darwin', 'Windows encoders')
    def test_amd_machines_default_to_amf(self):
        for detected, capture in (('amf', 'ddagrab'), ('nvenc', 'gfxcapture')):
            with mock.patch('goggle_cast.engine.default_windows_encoder', return_value=detected):
                options = backend.default_options()
                # the saved option stays automatic, and the engine resolves it on every start
                self.assertEqual((options['encoder'], options['capture']), (None, capture))
                self.settings_path.unlink(missing_ok=True)
                app = self.app()
                self.assertEqual(backend.CastSettings(None, None, **app._options).encoder, detected)


if __name__ == '__main__':
    unittest.main()
