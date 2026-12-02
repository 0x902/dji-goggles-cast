"""Windows extras: the tray icon, starting with Windows, and the global start/stop hotkey."""
import ctypes as C
from pathlib import Path
import sys
import threading

from .brand import APP_NAME

RUN_KEY = r'Software\Microsoft\Windows\CurrentVersion\Run'
HOTKEY = 'Ctrl+Alt+G'
MOD_ALT, MOD_CONTROL, MOD_NOREPEAT, WM_HOTKEY = 0x0001, 0x0002, 0x4000, 0x0312


def launch_command():
    """The command Windows runs at sign-in: the app, hidden in the tray."""
    if getattr(sys, 'frozen', False):
        return f'"{sys.executable}" --tray'
    python = Path(sys.executable)
    quiet = python.with_name('pythonw.exe')  # no console window
    script = Path(__file__).resolve().parents[2]/'scripts'/'goggle_cast_app.py'
    return f'"{quiet if quiet.is_file() else python}" "{script}" --tray'


def starts_with_windows():
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            return bool(winreg.QueryValueEx(key, APP_NAME)[0])
    except OSError:
        return False


def set_start_with_windows(on):
    """Add or remove the current user's sign-in entry. Needs no administrator rights."""
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
        if on:
            winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, launch_command())
        else:
            try:
                winreg.DeleteValue(key, APP_NAME)
            except FileNotFoundError:
                pass


def listen_hotkey(on_press):
    """Call on_press when Ctrl+Alt+G is pressed in any app. Returns False when another app already uses it."""
    from ctypes import wintypes as W
    ready, taken = threading.Event(), []

    def loop():
        user32 = C.WinDLL('user32')
        # a hotkey belongs to the thread that registers it, so this thread also runs its message loop
        ok = bool(user32.RegisterHotKey(None, 1, MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, ord('G')))
        taken.append(ok)
        ready.set()
        message = W.MSG()
        while ok and user32.GetMessageW(C.byref(message), None, 0, 0) > 0:
            if message.message == WM_HOTKEY:
                try:
                    on_press()
                except Exception:
                    pass

    threading.Thread(target=loop, daemon=True).start()
    ready.wait(2)
    return bool(taken and taken[0])


def show_tray(icon_path, *, open_window, toggle, streaming, quit):
    """Show the tray icon with its menu, and return it. Double-clicking it opens the window."""
    import pystray
    from PIL import Image
    item = pystray.MenuItem
    menu = pystray.Menu(
        item(f'Open {APP_NAME}', open_window, default=True),
        item(lambda _: f'{"Stop" if streaming() else "Start"} streaming    {HOTKEY}', toggle),
        pystray.Menu.SEPARATOR,
        item('Start with Windows', lambda: set_start_with_windows(not starts_with_windows()),
             checked=lambda _: starts_with_windows()),
        pystray.Menu.SEPARATOR,
        item('Quit', quit))
    icon = pystray.Icon(APP_NAME, Image.open(icon_path), APP_NAME, menu)
    threading.Thread(target=icon.run, daemon=True).start()
    return icon
