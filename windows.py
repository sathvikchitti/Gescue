import ctypes
from ctypes import wintypes as w
from pathlib import Path


user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
user32.GetForegroundWindow.restype = w.HWND
user32.GetWindowThreadProcessId.argtypes = (w.HWND, ctypes.POINTER(w.DWORD))
user32.GetWindowThreadProcessId.restype = w.DWORD
kernel32.OpenProcess.argtypes = (w.DWORD, w.BOOL, w.DWORD)
kernel32.OpenProcess.restype = w.HANDLE
kernel32.QueryFullProcessImageNameW.argtypes = (w.HANDLE, w.DWORD, w.LPWSTR,
                                               ctypes.POINTER(w.DWORD))
kernel32.QueryFullProcessImageNameW.restype = w.BOOL
kernel32.CloseHandle.argtypes = (w.HANDLE,)
kernel32.CloseHandle.restype = w.BOOL
user32.GetAncestor.argtypes = (w.HWND, w.UINT)
user32.GetAncestor.restype = w.HWND
user32.GetAsyncKeyState.argtypes = (ctypes.c_int,)
user32.GetAsyncKeyState.restype = ctypes.c_short
user32.SetCursorPos.argtypes = (ctypes.c_int, ctypes.c_int)
user32.SetCursorPos.restype = w.BOOL
get_style = user32.GetWindowLongPtrW if ctypes.sizeof(ctypes.c_void_p) == 8 else user32.GetWindowLongW
set_style = user32.SetWindowLongPtrW if ctypes.sizeof(ctypes.c_void_p) == 8 else user32.SetWindowLongW
get_style.argtypes = (w.HWND, ctypes.c_int)
get_style.restype = ctypes.c_ssize_t
set_style.argtypes = (w.HWND, ctypes.c_int, ctypes.c_ssize_t)
set_style.restype = ctypes.c_ssize_t
ULONG_PTR = ctypes.c_size_t
BROWSERS = frozenset({
    "chrome.exe", "msedge.exe", "firefox.exe", "brave.exe", "opera.exe",
    "vivaldi.exe", "chromium.exe", "waterfox.exe", "librewolf.exe", "zen.exe",
    "floorp.exe", "browser.exe", "arc.exe", "tor.exe", "duckduckgo.exe",
})
SEARCH_PROCESSES = frozenset({"searchhost.exe", "searchapp.exe", "searchui.exe"})


def keep_focus_on_desktop(window_id):
    window = user32.GetAncestor(window_id, 2) or window_id
    set_style(window, -20, get_style(window, -20) | 0x08000000)
    return window


class Mouse(ctypes.Structure):
    _fields_ = (("x", w.LONG), ("y", w.LONG), ("data", w.DWORD),
                ("flags", w.DWORD), ("time", w.DWORD), ("extra", ULONG_PTR))


class Key(ctypes.Structure):
    _fields_ = (("vk", w.WORD), ("scan", w.WORD), ("flags", w.DWORD),
                ("time", w.DWORD), ("extra", ULONG_PTR))


class InputData(ctypes.Union):
    _fields_ = (("mouse", Mouse), ("key", Key))


class Input(ctypes.Structure):
    _fields_ = (("kind", w.DWORD), ("data", InputData))


user32.SendInput.argtypes = (w.UINT, ctypes.POINTER(Input), ctypes.c_int)
user32.SendInput.restype = w.UINT
user32.GetCursorPos.argtypes = (ctypes.POINTER(w.POINT),)
user32.GetCursorPos.restype = w.BOOL
user32.MonitorFromPoint.argtypes = (w.POINT, w.DWORD)
user32.MonitorFromPoint.restype = w.HANDLE


class MonitorInfo(ctypes.Structure):
    _fields_ = (("size", w.DWORD), ("rect", w.RECT), ("work", w.RECT), ("flags", w.DWORD))


user32.GetMonitorInfoW.argtypes = (w.HANDLE, ctypes.POINTER(MonitorInfo))
user32.GetMonitorInfoW.restype = w.BOOL


def send_inputs(*events):
    buffer = (Input * len(events))(*events)
    return user32.SendInput(len(events), buffer, ctypes.sizeof(Input)) == len(events)


class Desktop:
    def __init__(self):
        self.held = False
        self.monitor = self.current_monitor()

    @staticmethod
    def current_monitor():
        cursor = w.POINT()
        user32.GetCursorPos(ctypes.byref(cursor))
        monitor = user32.MonitorFromPoint(cursor, 2)
        info = MonitorInfo()
        info.size = ctypes.sizeof(info)
        if user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
            rect = info.rect
            return rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top
        return 0, 0, user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)

    def move(self, point, bounds=None):
        left, top, width, height = bounds or self.monitor
        x, y = point
        user32.SetCursorPos(left + round(x * (width - 1)), top + round(y * (height - 1)))

    def button(self, down):
        if self.held != down:
            if send_inputs(Input(0, InputData(mouse=Mouse(flags=0x02 if down else 0x04)))):
                self.held = down

    @staticmethod
    def scroll(notches):
        return send_inputs(Input(0, InputData(mouse=Mouse(data=notches * 120, flags=0x0800))))

    @staticmethod
    def foreground():
        return user32.GetForegroundWindow()

    @staticmethod
    def executable(window):
        if not window:
            return ""
        pid = w.DWORD()
        if not user32.GetWindowThreadProcessId(window, ctypes.byref(pid)):
            return ""
        process = kernel32.OpenProcess(0x1000, False, pid.value)
        if not process:
            return ""
        try:
            path = ctypes.create_unicode_buffer(32768)
            length = w.DWORD(len(path))
            if kernel32.QueryFullProcessImageNameW(process, 0, path, ctypes.byref(length)):
                return Path(path.value).name.casefold()
            return ""
        finally:
            kernel32.CloseHandle(process)

    @staticmethod
    def shortcut(*keys):
        down = [Input(1, InputData(key=Key(vk=key))) for key in keys]
        up = [Input(1, InputData(key=Key(vk=key, flags=2))) for key in reversed(keys)]
        return send_inputs(*down, *up)

    def focus_address_bar(self):
        return self.shortcut(0x11, 0x4C)  # Ctrl+L

    def open_windows_search(self):
        return self.shortcut(0x5B, 0x53)  # Win+S

    @staticmethod
    def pause_held():
        return all(user32.GetAsyncKeyState(key) & 0x8000 for key in (0x11, 0x12, 0x77))

    @staticmethod
    def type_key(value):
        virtual = {"Backspace": 0x08, "Enter": 0x0D}
        if value in virtual:
            key = virtual[value]
            return send_inputs(Input(1, InputData(key=Key(vk=key))),
                               Input(1, InputData(key=Key(vk=key, flags=2))))
        data = value.encode("utf-16-le")
        events = []
        for index in range(0, len(data), 2):
            scan = int.from_bytes(data[index:index + 2], "little")
            events.extend((Input(1, InputData(key=Key(scan=scan, flags=4))),
                           Input(1, InputData(key=Key(scan=scan, flags=6)))))
        return send_inputs(*events)


