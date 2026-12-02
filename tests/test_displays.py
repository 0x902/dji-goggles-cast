import unittest

from goggle_cast.app.displays import match_window

WINDOWS = [dict(hwnd=1, exe='chrome.exe', title='Docs', width=800, height=600),
           dict(hwnd=2, exe='chrome.exe', title='Mail', width=1600, height=900),
           dict(hwnd=3, exe='Liftoff.exe', title='Liftoff', width=1920, height=1080)]


class MatchWindowTests(unittest.TestCase):
    def test_matches_the_program_ignoring_case_and_prefers_the_saved_title(self):
        self.assertEqual(match_window(WINDOWS, 'LIFTOFF.EXE')['hwnd'], 3)
        self.assertEqual(match_window(WINDOWS, 'chrome.exe', 'Docs')['hwnd'], 1)
        # a title that changed falls back to the program's largest window
        self.assertEqual(match_window(WINDOWS, 'chrome.exe', 'Old tab')['hwnd'], 2)
        self.assertIsNone(match_window(WINDOWS, 'Uncrashed.exe'))
        self.assertIsNone(match_window(WINDOWS, None))


if __name__ == '__main__':
    unittest.main()
