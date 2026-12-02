"""Desktop app backend: setup checks, saved options, and the stream engine behind the window."""
import ctypes as C
from dataclasses import fields, replace
from datetime import datetime
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
import webbrowser

from .. import __version__
from .displays import list_displays, list_windows, match_window
from ..control import V1Stream
from ..engine import CHOICES, MAX_FRAME_BYTES, NO_WINDOW, CastEngine, CastSettings, check_encoder, find_program
from ..session import SIMULATOR_SILENT, ControlSession
from ..usb_transport import PRODUCT_ID, VENDOR_ID, ControlUsb, find_dll

from .brand import APP_NAME, AUTHOR, FILE_STEM, FULL_NAME, SUPPORT_EMAIL
from . import tray

UI = Path(__file__).with_name('ui')
WINDOWS, MAC = sys.platform == 'win32', sys.platform == 'darwin'
LINKS = {
    'support': f'mailto:{SUPPORT_EMAIL}?subject={APP_NAME}%20support',
    'driver': 'https://www.dji.com/downloads/softwares/dji-assistant-2-consumer-drones-series',
    'screen': 'x-apple.systempreferences:com.apple.preference.security?Privacy_ScreenCapture',
    'webview2': 'https://developer.microsoft.com/microsoft-edge/webview2/',
}
CAPTURES = (('screencapturekit',) if MAC else ('gfxcapture', 'ddagrab'))
# identity build dates of the firmware that displayed video, by model. Integra 01.09.00.00 also
# displayed video, but its build date was not recorded, so Integra builds are not judged
TESTED_BUILDS = {'DJI Goggles 2': {'Dec 24 2024': '01.11.00.00', 'Feb 26 2025': '01.12.00.00',
                                   'Aug 11 2026': '01.14.00.00'}}
# every stream option the window can change
OPTIONS = tuple(f.name for f in fields(CastSettings) if f.name not in ('dll', 'ffmpeg', 'capture_fps', 'source_size', 'window_hwnd'))
# window options the app handles itself, with their defaults
APP_OPTIONS = dict(auto_start=True)


def data_dir():
    if WINDOWS:
        return Path(os.environ.get('LOCALAPPDATA', Path.home()), APP_NAME)
    if MAC:
        return Path.home()/'Library'/'Application Support'/APP_NAME
    return Path(os.environ.get('XDG_DATA_HOME', Path.home()/'.local'/'share'), FILE_STEM.lower())


def find_ffmpegs():
    """FFmpeg builds to try, in order: GOGGLECAST_FFMPEG alone when set; otherwise the bundled build, the bundled
    compatibility build for older NVIDIA drivers, then the one on PATH."""
    override = os.environ.get('GOGGLECAST_FFMPEG')
    if override:
        return [Path(override)]
    name = 'ffmpeg.exe' if WINDOWS else 'ffmpeg'
    folder = Path(sys.executable).parent/'ffmpeg'
    found = [path for path in (folder/name, folder/'compat'/name) if path.is_file()]
    on_path = find_program('ffmpeg')
    if on_path and Path(on_path) not in found:
        found.append(Path(on_path))
    return found


def find_ffmpeg():
    """The FFmpeg build tried first."""
    builds = find_ffmpegs()
    return builds[0] if builds else None


def goggles_attached():
    """Return whether the goggles are on USB, without opening them; None when that cannot be told."""
    if WINDOWS:
        cfg = C.WinDLL('cfgmgr32')
        cfg.CM_Get_Device_ID_List_SizeW.argtypes = [C.POINTER(C.c_ulong), C.c_wchar_p, C.c_ulong]
        cfg.CM_Get_Device_ID_ListW.argtypes = [C.c_wchar_p, C.c_wchar_p, C.c_ulong, C.c_ulong]
        present = 0x101  # CM_GETIDLIST_FILTER_ENUMERATOR | CM_GETIDLIST_FILTER_PRESENT
        size = C.c_ulong()
        if cfg.CM_Get_Device_ID_List_SizeW(C.byref(size), 'USB', present) or not size.value:
            return None
        ids = C.create_unicode_buffer(size.value)
        if cfg.CM_Get_Device_ID_ListW('USB', ids, size, present):
            return None
        wanted = f'USB\\VID_{VENDOR_ID:04X}&PID_{PRODUCT_ID:04X}'
        return any(i.upper().startswith(wanted) for i in ids[:size.value].split('\0'))
    try:
        import usb.core
        return usb.core.find(idVendor=VENDOR_ID, idProduct=PRODUCT_ID) is not None
    except Exception:
        return None


def identify():
    """Read the model and identity from attached goggles without entering simulator mode."""
    session, decoder = ControlSession(enter_simulator=False), V1Stream()
    with ControlUsb(find_dll()) as usb:
        deadline = time.monotonic()+2
        while session.state != 'identified' and time.monotonic() < deadline:
            for packet in session.poll(time.monotonic()):
                usb.write(packet.serialize())
            for reply in decoder.feed(usb.read(timeout_ms=50) or b''):
                for packet in session.receive(reply, time.monotonic()):
                    usb.write(packet.serialize())
    return (session.model, session.identity) if session.state == 'identified' else None


def describe(model, identity):
    """Return the goggles' model, firmware build, its version when recorded, and whether that build is tested."""
    found = re.search(r'[A-Z][a-z]{2} +\d+ \d{4}', identity)
    build = found.group() if found else identity
    known = TESTED_BUILDS.get(model)
    return dict(model=model, identity=identity, build=build, version=(known or {}).get(build),
                tested=None if known is None else build in known,
                tested_versions=sorted(known.values()) if known else [])


def screen_access(request=False):
    """Return whether macOS lets this app record the screen; a request also lists the app in System Settings."""
    cg = C.CDLL('/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics')
    check = cg.CGRequestScreenCaptureAccess if request else cg.CGPreflightScreenCaptureAccess
    check.restype = C.c_bool
    return check()


def default_options():
    # encoder stays None, so the engine detects NVENC or AMF; Windows capture follows that encoder
    capture = 'screencapturekit' if MAC else CastSettings(None, None).capture
    return {name: (capture if name == 'capture' else getattr(CastSettings, name)) for name in OPTIONS}


def problem_code(message):
    """Name the kind of problem in an engine message so the window can explain the recovery."""
    for code, text in (('virtual_flight', SIMULATOR_SILENT), ('unplugged', 'Waiting for powered goggles'),
                       ('slow_link', 'full-speed'), ('rejected', 'Goggles rejected'),
                       ('unsupported', 'Unsupported goggles'), ('oversize', 'exceed the size limit'),
                       ('no_video', 'No video from display'), ('no_reply', 'Control handshake timed out'),
                       ('driver', 'libusb0')):
        if text in message:
            return code
    return 'other'


class Desktop:
    """The object the window's JavaScript calls. Public methods return JSON-ready values."""
    def __init__(self, *, settings_path=None, engine_factory=CastEngine, check=check_encoder, identify=identify,
                 windows=list_windows):
        self._settings_path = Path(settings_path or data_dir()/'settings.json')
        self._engine_factory, self._check, self._identify = engine_factory, check, identify
        self._list_windows, self._windows = windows, []
        # the connected goggles: None before a look, False after a failed one, else what describe returns.
        # A stream's ready event also sets it, and a disconnect clears it
        self._device = None
        self._probe = None
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread = None
        self._state = dict(phase='idle', problem=None, stats=None, oversize=0, log=None)
        self._checks = (0, None)
        self._displays = []
        self._ffmpegs = find_ffmpegs()
        self._ffmpeg = self._ffmpegs[0] if self._ffmpegs else None
        self._options = default_options()
        self._app = dict(APP_OPTIONS)
        # a Stop holds off auto-start until the goggles are unplugged
        self._held = False
        self._detached = False
        self._onboarded = False
        try:
            saved = json.loads(self._settings_path.read_text(encoding='utf-8'))
            self._onboarded = bool(saved.get('onboarded'))
            self._app.update({k: saved[k] for k in APP_OPTIONS if type(saved.get(k)) is type(APP_OPTIONS[k])})
            self._settings({**self._options, **{k: v for k, v in saved.items() if k in OPTIONS}})
        except (OSError, ValueError, TypeError, AttributeError):
            pass  # keep the defaults when nothing valid is saved

    def _settings(self, options):
        """Validate options and adopt them; the engine's own rules decide what is allowed."""
        merged = {**self._options, **{k: v for k, v in options.items() if k in OPTIONS}}
        settings = CastSettings(find_dll(), self._ffmpeg, source_size=self._source_size(merged), **merged)
        self._options = merged
        return settings

    def _source_size(self, options):
        """The chosen display's or window's size in pixels, which fill needs to crop."""
        if options.get('source') == 'window':
            found = match_window(self._windows, options.get('window_exe'), options.get('window_title'))
        else:
            found = next((d for d in self._displays if d['index'] == options.get('display_index')), None)
        return (int(found['width']), int(found['height'])) if found else None

    def _window(self):
        """The open window of the chosen program, looked up now, or None."""
        self._windows = self._list_windows()
        return match_window(self._windows, self._options.get('window_exe'), self._options.get('window_title'))

    def _missing_window(self):
        """A waiting message when window capture is chosen and that program has no window open, else None."""
        if self._options.get('source') != 'window':
            return None
        exe = self._options.get('window_exe')
        if not exe:
            return 'Choose a window to stream under Source.'
        if self._window():
            return None
        if self._app['auto_start']:
            return f'Open {exe}. Streaming starts as soon as its window appears.'
        return f'Open {exe}, then select Try again.'

    def _code(self, message, default=None):
        """Name a problem, treating any failure while the chosen window is gone as waiting for that window."""
        missing = self._missing_window()
        if missing:
            return 'no_window', missing
        return default or problem_code(message), message

    def _bitrates(self):
        """For each frame rate, the bitrates the engine accepts and the one it picks by default."""
        table = {}
        for fps in CHOICES['fps']:
            allowed = []
            for bitrate in CHOICES['bitrate_mbps']:
                try:
                    CastSettings(None, None, fps=fps, bitrate_mbps=bitrate, capture=self._options['capture'])
                    allowed.append(bitrate)
                except ValueError:
                    pass
            auto = CastSettings(None, None, fps=fps, capture=self._options['capture']).bitrate_mbps
            table[str(fps)] = dict(allowed=allowed, auto=auto)
        return table

    def _preflight(self):
        """Check the driver, FFmpeg, and the cable at most once a second, and never during a stream."""
        checked, result = self._checks
        if result is None or (not self._running() and time.monotonic()-checked >= 1):
            needs_ffmpeg = self._options['capture'] != 'screencapturekit'
            result = dict(driver=dict(needed=WINDOWS, ok=not WINDOWS or find_dll().is_file()),
                          screen=dict(needed=MAC, ok=not MAC or screen_access()),
                          ffmpeg=dict(needed=needs_ffmpeg, ok=not needs_ffmpeg or bool(self._ffmpeg and self._ffmpeg.is_file())),
                          attached=goggles_attached())
            self._checks = (time.monotonic(), result)
            if result['attached'] is False:
                self._device = None
                self._held = False
                self._detached = True
            elif (result['attached'] and result['driver']['ok'] and self._device is None and not self._running()
                  and not (self._probe and self._probe.is_alive())):
                # ask newly attached goggles who they are, once per connection
                self._probe = threading.Thread(target=self._look, daemon=True)
                self._probe.start()
        return result

    def _look(self):
        try:
            found = self._identify()
            self._device = describe(*found) if found else False
        except Exception:
            self._device = False  # goggles that do not answer are identified when a stream starts

    def _running(self):
        return self._thread is not None and self._thread.is_alive()

    def tick(self):
        """Check the goggles and auto-start. The window's polling calls it, and so does a timer while it is hidden."""
        checks = self._preflight()  # first, because a disconnect clears the identity
        with self._lock:
            if self._detached and not self._running() and self._state['phase'] == 'error':
                # unplugging, or power-cycling the goggles, clears the error so reconnecting tries again
                self._state.update(phase='idle', problem=None)
            self._detached = False
            waiting = (self._state['phase'] == 'error' and (self._state['problem'] or {}).get('code') == 'no_window'
                       and not self._running())
        if waiting and self._app['auto_start'] and self._window():
            # the program has opened its window, so let auto-start try again
            with self._lock:
                self._state.update(phase='idle', problem=None)
        self._auto_start(checks)
        return checks

    def toggle(self):
        """Start or stop streaming, for the hotkey and the tray menu."""
        if self._running():
            return self.stop()
        self._held = False
        with self._lock:
            if self._state['phase'] == 'error':
                self._state.update(phase='idle', problem=None)
        return self.start()

    def streaming(self):
        return self._running()

    def snapshot(self):
        """Return everything the window draws."""
        checks = self.tick()
        with self._lock:
            state = dict(self._state)
        state['device'] = self._device or None
        if not self._running() or not self._displays:
            self._displays = list_displays()
            if self._options.get('source') == 'window' or not self._windows:
                self._windows = self._list_windows()
            if self._displays and self._options['display_index'] not in {d['index'] for d in self._displays}:
                # the saved display is gone, so fall back to the main one
                self._options['display_index'] = next((d['index'] for d in self._displays if d['primary']), 0)
        return dict(app=dict(name=APP_NAME, full_name=FULL_NAME, version=__version__, platform=sys.platform,
                             author=AUTHOR, email=SUPPORT_EMAIL),
                    checks=checks, displays=self._displays,
                    windows=[{k: w[k] for k in ('exe', 'title', 'width', 'height')} for w in self._windows],
                    options=dict(self._options, **self._app, start_with_windows=WINDOWS and tray.starts_with_windows()),
                    hotkey=tray.HOTKEY if WINDOWS else None,
                    choices=dict(source=CHOICES['source'], fps=CHOICES['fps'], capture=CAPTURES, preset=CHOICES['preset'],
                                 keyframe_seconds=CHOICES['keyframe_seconds'], h264_profile=CHOICES['h264_profile'],
                                 usb_write_size=CHOICES['usb_write_size'], bitrates=self._bitrates()),
                    frame_limit=MAX_FRAME_BYTES, onboarded=self._onboarded, **state)

    def _auto_start(self, checks):
        """Start streaming when set-up goggles are attached, unless the user stopped since they were plugged in."""
        ready = all(checks[name]['ok'] for name in ('driver', 'screen', 'ffmpeg'))
        if (self._app['auto_start'] and self._onboarded and checks['attached'] and ready and not self._held
                and not self._running() and self._state['phase'] == 'idle'):
            self.start()

    def set_options(self, options):
        """Adopt and save changed options. Returns the problem when the engine refuses them."""
        if 'start_with_windows' in options:
            if not WINDOWS or type(options['start_with_windows']) is not bool:
                return dict(error='Start with Windows is a Windows setting')
            try:
                tray.set_start_with_windows(options['start_with_windows'])
            except OSError:
                return dict(error="Couldn't change the Windows startup setting")
        for key, default in APP_OPTIONS.items():
            if key in options:
                if type(options[key]) is not type(default):
                    return dict(error=f'{key} must be a {type(default).__name__}')
                self._app[key] = options[key]
        try:
            self._settings(options)
        except (ValueError, TypeError) as exc:
            return dict(error=str(exc))
        self._save()
        return dict(ok=True)

    def finish_setup(self):
        """Remember that the setup guide was finished or skipped."""
        self._onboarded = True
        self._save()
        return dict(ok=True)

    def _save(self):
        self._settings_path.parent.mkdir(parents=True, exist_ok=True)
        self._settings_path.write_text(json.dumps(dict(self._options, **self._app, onboarded=self._onboarded), indent=1),
                                       encoding='utf-8')

    def start(self):
        with self._lock:
            if self._thread and self._thread.is_alive():
                return dict(ok=True)
            checks = self._preflight()
            for name in ('driver', 'screen', 'ffmpeg'):
                if not checks[name]['ok']:
                    self._state.update(phase='error', problem=dict(code=name, message=f'{name} not found'))
                    return dict(ok=False)
            if not self._displays:
                self._displays = list_displays()
            window = None
            if self._options.get('source') == 'window':
                missing = self._missing_window()
                if missing:
                    self._state.update(phase='error', problem=dict(code='no_window', message=missing))
                    return dict(ok=False)
                window = self._window()
            settings = self._settings({})
            if window:
                settings = replace(settings, window_hwnd=window['hwnd'])
            log = data_dir()/'logs'/f'{datetime.now():%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:6]}.jsonl'
            self._stop.clear()
            self._state.update(phase='checking', problem=None, stats=None, oversize=0, log=str(log))
            self._thread = threading.Thread(target=self._run, args=(settings, log), daemon=True)
            self._thread.start()
        return dict(ok=True)

    def stop(self):
        self._held = True
        self._stop.set()
        return dict(ok=True)

    def _fail(self, message):
        code, message = self._code(message)
        with self._lock:
            self._state.update(phase='error', problem=dict(code=code, message=message))

    def _run(self, settings, log):
        try:
            if self._probe:
                self._probe.join(5)  # the stream needs the USB interface to itself
            problem = self._check(settings)
            # another FFmpeg build may work where this one can't, such as FFmpeg 8.1 with older NVIDIA drivers
            for other in [f for f in self._ffmpegs if f != settings.ffmpeg]:
                if not problem or self._stop.is_set():
                    break
                candidate = replace(settings, ffmpeg=other)
                if self._check(candidate) is None:
                    settings, problem = candidate, None
                    # try the working build first from now on
                    self._ffmpeg = other
                    self._ffmpegs = [other, *[f for f in self._ffmpegs if f != other]]
            if problem:
                code, problem = self._code(problem, 'encoder')
                with self._lock:
                    self._state.update(phase='error', problem=dict(code=code, message=problem))
                return
            if not self._stop.is_set():
                self._engine_factory(settings, log, on_event=self._event, stop_event=self._stop).run()
        except Exception as exc:
            self._fail(str(exc))
        finally:
            with self._lock:
                if self._state['phase'] != 'error':
                    self._state.update(phase='idle', stats=None, problem=None)

    def _event(self, row):
        event = row['event']
        # name an error before taking the lock, since checking for the chosen window lists the open windows
        named = self._code(row['message']) if event == 'error' else None
        with self._lock:
            state = self._state
            if event == 'waiting':
                state.update(phase='waiting', problem=dict(code=problem_code(row['message']), message=row['message']))
            elif event == 'connected':
                state.update(phase='connecting', problem=None)
            elif event == 'ready':
                state['phase'] = 'ready'
                self._device = describe(row['model'], row['identity'])
            elif event == 'streaming':
                state['phase'] = 'streaming'
            elif event == 'stats':
                state['stats'] = {k: row[k] for k in ('fps', 'send_ms_p95', 'frame_bytes_max')}
            elif event == 'oversize_frame':
                state['oversize'] += 1
            elif event == 'error':
                state.update(phase='error', problem=dict(code=named[0], message=named[1]))

    def diagnostics(self):
        """Copy a plain-text report to the clipboard and return it."""
        with self._lock:
            state = dict(self._state)
        lines = [f'{APP_NAME} {__version__}', f'{platform.platform()} | Python {platform.python_version()}',
                 f'FFmpeg: {self._ffmpeg}', f'Checks: {json.dumps(self._preflight())}',
                 f'Options: {json.dumps(self._options)}',
                 f"State: {state['phase']} {json.dumps(state['problem'])} {json.dumps(self._device or None)}"]
        if self._ffmpeg and self._ffmpeg.is_file():
            version = subprocess.run([str(self._ffmpeg), '-hide_banner', '-version'], capture_output=True, text=True,
                                     errors='replace', timeout=10, creationflags=NO_WINDOW).stdout.splitlines()
            lines.append(f'FFmpeg version: {version[0] if version else "unknown"}')
        log = Path(state['log']) if state['log'] else None
        if log and log.is_file():
            rows = [row for row in log.read_text(encoding='utf-8').splitlines() if '"control_' not in row]
            lines += ['', f'Last events ({log.name}):', *rows[-60:]]
            for encoder_log in sorted(log.parent.glob(f'{log.stem}.encoder-*.log'))[-1:]:
                tail = encoder_log.read_text(encoding='utf-8', errors='replace').replace('\r', '\n').splitlines()
                lines += ['', f'Encoder ({encoder_log.name}):', *[row for row in tail if row.strip()][-25:]]
        report = '\n'.join(lines)
        if WINDOWS or MAC:
            subprocess.run(['clip'] if WINDOWS else ['pbcopy'], input=report.encode('utf-16le' if WINDOWS else 'utf-8'),
                           timeout=10, creationflags=NO_WINDOW)
        return report

    def open_link(self, name):
        """Open a known page, or the folder that holds the logs."""
        if name == 'logs':
            folder = data_dir()/'logs'
            folder.mkdir(parents=True, exist_ok=True)
            if WINDOWS:
                os.startfile(folder)
            else:
                subprocess.run(['open' if MAC else 'xdg-open', str(folder)])
        elif name == 'screen':
            screen_access(request=True)
            subprocess.run(['open', LINKS['screen']])
        elif LINKS.get(name):
            webbrowser.open(LINKS[name])
        return dict(ok=True)


def has_webview2():
    """Return whether the WebView2 Runtime, which draws the window on Windows, is installed."""
    import winreg
    client = r'Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}'
    for root, path in ((winreg.HKEY_LOCAL_MACHINE, rf'SOFTWARE\WOW6432Node\{client}'),
                       (winreg.HKEY_LOCAL_MACHINE, rf'SOFTWARE\{client}'), (winreg.HKEY_CURRENT_USER, rf'Software\{client}')):
        try:
            with winreg.OpenKey(root, path) as key:
                if winreg.QueryValueEx(key, 'pv')[0] not in ('', '0.0.0.0'):
                    return True
        except OSError:
            pass
    return False


def tint_title_bar(window):
    """Match the Windows title bar to the window's dark ground."""
    try:
        handle = C.c_void_p(window.native.Handle.ToInt64())
        for attribute, value in ((20, 1), (35, 0x00120D0A)):  # dark mode, then caption color as 0x00BBGGRR
            C.WinDLL('dwmapi').DwmSetWindowAttribute(handle, attribute, C.byref(C.c_int(value)), 4)
    except Exception:
        pass  # cosmetic only


def brand_window(window):
    """Show the app's icon, not Python's, in the title bar and on the taskbar."""
    try:
        from System.Drawing import Icon
        window.native.Icon = Icon(str(UI/'icon.ico'))
    except Exception:
        pass  # cosmetic only


def main():
    import webview
    api = Desktop()
    self_test = '--self-test' in sys.argv
    hidden = '--tray' in sys.argv  # Windows sign-in starts the app in the tray
    if self_test:
        api._app['auto_start'] = False  # a check of the window must never start a stream
    if WINDOWS:
        # group the taskbar button under GoggleCast instead of Python
        C.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_NAME)
    if WINDOWS and not self_test and not has_webview2():
        # the fallback renderer cannot run the interface, so say what is missing before the window opens
        text = (f'{APP_NAME} needs the Microsoft Edge WebView2 Runtime to show its window.\n\n'
                'To open the download page, select OK.')
        if C.windll.user32.MessageBoxW(None, text, APP_NAME, 0x31) == 1:  # OK and Cancel, with a warning icon
            webbrowser.open(LINKS['webview2'])
    window = webview.create_window(FULL_NAME, str(UI/'index.html'), js_api=api, width=900, height=580,
                                   min_size=(820, 540), background_color='#0A0D12', hidden=self_test or hidden)
    window.events.closed += api._stop.set
    quitting = threading.Event()
    if WINDOWS:
        window.events.shown += lambda: (tint_title_bar(window), brand_window(window))
        if not self_test:
            _run_in_tray(window, api, quitting)
    drawn = []

    def check():
        # the packaged app passes when its window draws a status from the backend
        for _ in range(40):
            time.sleep(.25)
            if window.evaluate_js("document.getElementById('email').textContent"):
                drawn.append(True)
                break
        window.destroy()

    webview.start(check if self_test else None)
    quitting.set()
    api.stop()
    if api._thread:
        api._thread.join(timeout=5)
    if self_test and not drawn:
        raise SystemExit(1)


def _run_in_tray(window, api, quitting):
    """Keep GoggleCast running in the tray when its window closes, and add the hotkey and the background check."""
    try:
        import pystray  # noqa: F401
    except ImportError:
        return  # without the tray, closing the window quits as before
    told = []

    def open_window():
        window.show()
        window.restore()

    def quit_app():
        quitting.set()
        icon.stop()
        window.destroy()

    icon = tray.show_tray(UI/'icon.ico', open_window=open_window, toggle=api.toggle, streaming=api.streaming,
                          quit=quit_app)

    def closing():
        if quitting.is_set():
            return True
        window.hide()
        if not told:
            told.append(True)
            icon.notify(f'{APP_NAME} is still running. Streaming starts when you plug in the goggles. '
                        f'Press {tray.HOTKEY} to start or stop.', APP_NAME)
        return False  # cancel the close; Quit is in the tray menu

    window.events.closing += closing
    tray.listen_hotkey(api.toggle)

    def watch():
        # the window stops polling while hidden, so keep auto-start going from here
        while not quitting.wait(1):
            try:
                api.tick()
            except Exception:
                pass
    threading.Thread(target=watch, daemon=True).start()
