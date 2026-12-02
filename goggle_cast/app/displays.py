"""List attached displays in the order the screen capture numbers them."""
import ctypes as C
import sys


def list_displays():
    """Return dicts of index, name, x, y, width, height, hz, and primary, in physical pixels."""
    if sys.platform == 'darwin':
        return _mac_displays()
    if sys.platform != 'win32':
        return [dict(index=0, name='Display 1', x=0, y=0, width=1920, height=1080, hz=0, primary=True)]
    from ctypes import wintypes as W

    class MonitorInfo(C.Structure):
        _fields_ = [('cbSize', W.DWORD), ('rcMonitor', W.RECT), ('rcWork', W.RECT),
                    ('dwFlags', W.DWORD), ('szDevice', W.WCHAR*32)]

    class DevMode(C.Structure):
        # DEVMODEW with the display branch of its union
        _fields_ = [('dmDeviceName', W.WCHAR*32), ('dmSpecVersion', W.WORD), ('dmDriverVersion', W.WORD),
                    ('dmSize', W.WORD), ('dmDriverExtra', W.WORD), ('dmFields', W.DWORD),
                    ('dmPositionX', W.LONG), ('dmPositionY', W.LONG), ('dmDisplayOrientation', W.DWORD),
                    ('dmDisplayFixedOutput', W.DWORD), ('dmColor', W.SHORT), ('dmDuplex', W.SHORT),
                    ('dmYResolution', W.SHORT), ('dmTTOption', W.SHORT), ('dmCollate', W.SHORT),
                    ('dmFormName', W.WCHAR*32), ('dmLogPixels', W.WORD), ('dmBitsPerPel', W.DWORD),
                    ('dmPelsWidth', W.DWORD), ('dmPelsHeight', W.DWORD), ('dmDisplayFlags', W.DWORD),
                    ('dmDisplayFrequency', W.DWORD), ('dmICMMethod', W.DWORD), ('dmICMIntent', W.DWORD),
                    ('dmMediaType', W.DWORD), ('dmDitherType', W.DWORD), ('dmReserved1', W.DWORD),
                    ('dmReserved2', W.DWORD), ('dmPanningWidth', W.DWORD), ('dmPanningHeight', W.DWORD)]

    user32 = C.WinDLL('user32')
    callback = C.WINFUNCTYPE(W.BOOL, W.HMONITOR, W.HDC, C.POINTER(W.RECT), W.LPARAM)
    user32.EnumDisplayMonitors.argtypes = [W.HDC, C.POINTER(W.RECT), callback, W.LPARAM]
    user32.GetMonitorInfoW.argtypes = [W.HMONITOR, C.POINTER(MonitorInfo)]
    user32.EnumDisplaySettingsW.argtypes = [W.LPCWSTR, W.DWORD, C.POINTER(DevMode)]
    displays = []

    def visit(monitor, _dc, _rect, _param):
        info = MonitorInfo(cbSize=C.sizeof(MonitorInfo))
        mode = DevMode(dmSize=C.sizeof(DevMode))
        if user32.GetMonitorInfoW(monitor, C.byref(info)) and user32.EnumDisplaySettingsW(
                info.szDevice, 0xFFFFFFFF, C.byref(mode)):  # ENUM_CURRENT_SETTINGS
            displays.append(dict(index=len(displays), name=f'Display {len(displays)+1}',
                                 x=mode.dmPositionX, y=mode.dmPositionY,
                                 width=mode.dmPelsWidth, height=mode.dmPelsHeight,
                                 hz=mode.dmDisplayFrequency, primary=bool(info.dwFlags & 1)))
        else:
            # keep the capture numbering even when a display cannot be measured
            displays.append(dict(index=len(displays), name=f'Display {len(displays)+1}',
                                 x=0, y=0, width=1920, height=1080, hz=0, primary=False))
        return True

    user32.EnumDisplayMonitors(None, None, callback(visit), 0)
    return displays


def list_windows():
    """Return the app windows a person could stream: dicts of hwnd, exe, title, width, and height.

    Sizes are the client area in physical pixels. Skips hidden, tool, owned, cloaked, and tiny windows,
    and this app's own window. Windows only; elsewhere the list is empty.
    """
    if sys.platform != 'win32':
        return []
    import os
    from ctypes import wintypes as W
    user32, kernel32 = C.WinDLL('user32'), C.WinDLL('kernel32')
    dwm = C.WinDLL('dwmapi')
    callback = C.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)
    user32.EnumWindows.argtypes = [callback, W.LPARAM]
    user32.GetWindowTextLengthW.argtypes = [W.HWND]
    user32.GetWindowTextW.argtypes = [W.HWND, W.LPWSTR, C.c_int]
    user32.IsWindowVisible.argtypes = [W.HWND]
    user32.GetWindow.argtypes, user32.GetWindow.restype = [W.HWND, W.UINT], W.HWND
    user32.GetWindowLongW.argtypes = [W.HWND, C.c_int]
    user32.GetClientRect.argtypes = [W.HWND, C.POINTER(W.RECT)]
    user32.GetWindowThreadProcessId.argtypes = [W.HWND, C.POINTER(W.DWORD)]
    dwm.DwmGetWindowAttribute.argtypes = [W.HWND, W.DWORD, C.c_void_p, W.DWORD]
    kernel32.OpenProcess.restype = W.HANDLE
    kernel32.QueryFullProcessImageNameW.argtypes = [W.HANDLE, W.DWORD, W.LPWSTR, C.POINTER(W.DWORD)]
    own, found = os.getpid(), []

    def exe_of(pid):
        handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return None
        try:
            size, path = W.DWORD(1024), C.create_unicode_buffer(1024)
            ok = kernel32.QueryFullProcessImageNameW(handle, 0, path, C.byref(size))
            return path.value.replace('/', '\\').rsplit('\\', 1)[-1] if ok else None
        finally:
            kernel32.CloseHandle(handle)

    def visit(hwnd, _param):
        if not user32.IsWindowVisible(hwnd) or user32.GetWindow(hwnd, 4):  # GW_OWNER: dialogs and pop-ups
            return True
        if user32.GetWindowLongW(hwnd, -20) & 0x80:  # GWL_EXSTYLE has WS_EX_TOOLWINDOW
            return True
        cloaked = W.DWORD()
        if not dwm.DwmGetWindowAttribute(hwnd, 14, C.byref(cloaked), 4) and cloaked.value:  # DWMWA_CLOAKED
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if not length:
            return True
        title = C.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, title, length + 1)
        rect = W.RECT()
        user32.GetClientRect(hwnd, C.byref(rect))
        width, height = rect.right - rect.left, rect.bottom - rect.top
        pid = W.DWORD()
        user32.GetWindowThreadProcessId(hwnd, C.byref(pid))
        if width < 160 or height < 120 or pid.value == own:
            return True
        exe = exe_of(pid.value)
        if exe:
            found.append(dict(hwnd=int(hwnd), exe=exe, title=title.value, width=width, height=height))
        return True

    # measure in physical pixels, whatever DPI awareness the rest of the app runs with
    previous = None
    try:
        user32.SetThreadDpiAwarenessContext.restype = C.c_void_p
        user32.SetThreadDpiAwarenessContext.argtypes = [C.c_void_p]
        previous = user32.SetThreadDpiAwarenessContext(C.c_void_p(-4))  # PER_MONITOR_AWARE_V2
    except AttributeError:
        pass
    try:
        user32.EnumWindows(callback(visit), 0)
    finally:
        if previous:
            user32.SetThreadDpiAwarenessContext(C.c_void_p(previous))
    return found


def match_window(windows, exe, title=None):
    """The window to stream for a saved choice: same program and title, else the program's largest window."""
    if not exe:
        return None
    same = [w for w in windows if w['exe'].lower() == exe.lower()]
    exact = [w for w in same if title and w['title'] == title]
    pool = exact or same
    return max(pool, key=lambda w: w['width'] * w['height']) if pool else None


def _mac_displays():
    """CGGetActiveDisplayList order, main display first, which the capture helper's --display follows."""
    class Rect(C.Structure):
        _fields_ = [('x', C.c_double), ('y', C.c_double), ('width', C.c_double), ('height', C.c_double)]

    cg = C.CDLL('/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics')
    cg.CGDisplayBounds.restype = Rect
    cg.CGDisplayCopyDisplayMode.restype = C.c_void_p
    cg.CGDisplayModeGetPixelWidth.argtypes = cg.CGDisplayModeGetPixelHeight.argtypes = [C.c_void_p]
    cg.CGDisplayModeGetPixelWidth.restype = cg.CGDisplayModeGetPixelHeight.restype = C.c_size_t
    cg.CGDisplayModeGetRefreshRate.argtypes, cg.CGDisplayModeGetRefreshRate.restype = [C.c_void_p], C.c_double
    cg.CGDisplayModeRelease.argtypes = [C.c_void_p]
    ids, count = (C.c_uint32*16)(), C.c_uint32()
    if cg.CGGetActiveDisplayList(16, ids, C.byref(count)):
        return []
    displays = []
    for index, display in enumerate(ids[:count.value]):
        bounds, mode = cg.CGDisplayBounds(display), cg.CGDisplayCopyDisplayMode(display)
        width, height, hz = 1920, 1080, 0
        if mode:
            width, height = cg.CGDisplayModeGetPixelWidth(mode), cg.CGDisplayModeGetPixelHeight(mode)
            hz = round(cg.CGDisplayModeGetRefreshRate(mode))
            cg.CGDisplayModeRelease(mode)
        displays.append(dict(index=index, name=f'Display {index+1}', x=int(bounds.x), y=int(bounds.y),
                             width=width, height=height, hz=hz, primary=bool(cg.CGDisplayIsMain(display))))
    return displays
