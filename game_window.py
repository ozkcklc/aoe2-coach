"""Is the game in front, in the background or closed? Only reads the Windows window list and never touches the game."""
import ctypes
from ctypes import wintypes

GAME = "aoe2de"
SYNCHRONIZE, QUERY_LIMITED = 0x00100000, 0x1000
user32 = ctypes.WinDLL("user32")
kernel32 = ctypes.WinDLL("kernel32")
user32.GetForegroundWindow.restype = wintypes.HWND
user32.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
kernel32.QueryFullProcessImageNameW.argtypes = (wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                                ctypes.POINTER(wintypes.DWORD))
kernel32.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)


class GameWindow:
    def __init__(self, game=GAME):
        self.game = game
        self.handle = None  # the game's process, once it has been seen
        self.pid = None

    def state(self):
        """"front", "back" or "closed" (only if the game has been seen before)."""
        if self.handle and kernel32.WaitForSingleObject(self.handle, 0) == 0:
            return "closed"
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(user32.GetForegroundWindow(), ctypes.byref(pid))
        if self.handle and pid.value == self.pid:
            return "front"
        handle = kernel32.OpenProcess(SYNCHRONIZE | QUERY_LIMITED, False, pid.value)
        if not handle:
            return "back"
        name, size = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
        kernel32.QueryFullProcessImageNameW(handle, 0, name, ctypes.byref(size))
        if not name.value.rsplit("\\", 1)[-1].lower().startswith(self.game):
            kernel32.CloseHandle(handle)
            return "back"
        self.handle, self.pid = handle, pid.value
        return "front"


class MatchEnd:
    """The match is over when the game is closed, or when it has been in front without a top bar for long enough.

    Time in other windows does not count, so you can switch away in the middle of a match.
    """

    def __init__(self, after_sec, min_match_sec):
        self.after_sec, self.min_match_sec = after_sec, min_match_sec
        self.played = self.gone = 0.0  # seconds with and without a top bar
        self.last = None

    def update(self, state, in_match, now):
        passed = 0 if self.last is None else min(now - self.last, 2.0)
        self.last = now
        if in_match:
            self.played += passed
            self.gone = 0.0
        elif state == "front":
            self.gone += passed
        return self.played >= self.min_match_sec and (state == "closed" or self.gone >= self.after_sec)
