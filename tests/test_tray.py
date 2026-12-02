import sys
import unittest
from pathlib import Path
from unittest import mock

from goggle_cast.app import tray


class FakeKey:
    values = {}

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False


class FakeWinreg:
    """A pretend registry, so the tests never touch the real one."""
    HKEY_CURRENT_USER, REG_SZ = 1, 1

    def __init__(self):
        self.values = {}

    def OpenKey(self, root, path):
        if path != tray.RUN_KEY:
            raise OSError
        return FakeKey()

    CreateKey = OpenKey

    def QueryValueEx(self, key, name):
        if name not in self.values:
            raise FileNotFoundError
        return self.values[name], self.REG_SZ

    def SetValueEx(self, key, name, _, kind, value):
        self.values[name] = value

    def DeleteValue(self, key, name):
        if name not in self.values:
            raise FileNotFoundError
        del self.values[name]


class TrayTests(unittest.TestCase):
    def test_start_with_windows_adds_and_removes_the_sign_in_entry(self):
        registry = FakeWinreg()
        with mock.patch.dict(sys.modules, winreg=registry):
            self.assertFalse(tray.starts_with_windows())
            tray.set_start_with_windows(True)
            self.assertTrue(tray.starts_with_windows())
            self.assertTrue(registry.values[tray.APP_NAME].endswith('--tray'))
            tray.set_start_with_windows(False)
            tray.set_start_with_windows(False)  # removing twice is fine
            self.assertFalse(tray.starts_with_windows())

    def test_launch_command_opens_the_app_hidden_in_the_tray(self):
        with mock.patch.object(sys, 'frozen', True, create=True), \
                mock.patch.object(sys, 'executable', r'C:\Apps\GoggleCast\GoggleCast.exe'):
            self.assertEqual(tray.launch_command(), r'"C:\Apps\GoggleCast\GoggleCast.exe" --tray')
        command = tray.launch_command()
        self.assertIn('goggle_cast_app.py', command)
        self.assertTrue(command.endswith('--tray'))


if __name__ == '__main__':
    unittest.main()
