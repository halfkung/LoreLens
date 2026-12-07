"""Notice when the user brings a known game to the front, so LoreLens can show its quick bar.

What is read: the foreground window handle and its process ID (GetForegroundWindow, GetWindowThreadProcessId),
window titles for the one-time window picker, and process names from a ToolHelp snapshot. LoreLens never opens a
handle to the game process, reads its memory, hooks it, or sends it input. The only change to another window is
giving focus back to the window that had it before the subtitle picker covered the screen.
"""
import ctypes
import os
import sys
from ctypes import wintypes

from PySide6.QtCore import QObject, QTimer, Signal

TH32CS_SNAPPROCESS = 0x00000002
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value
GWL_EXSTYLE = -20
WS_EX_TOOLWINDOW = 0x00000080
DWMWA_CLOAKED = 14
# Shell and helper processes that own visible windows but are never games.
NOT_GAMES = {'explorer.exe', 'textinputhost.exe', 'applicationframehost.exe', 'shellexperiencehost.exe',
             'searchhost.exe', 'startmenuexperiencehost.exe', 'lorelens.exe', 'python.exe', 'pythonw.exe'}


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [('dwSize', wintypes.DWORD), ('cntUsage', wintypes.DWORD), ('th32ProcessID', wintypes.DWORD),
                ('th32DefaultHeapID', ctypes.c_size_t), ('th32ModuleID', wintypes.DWORD),
                ('cntThreads', wintypes.DWORD), ('th32ParentProcessID', wintypes.DWORD),
                ('pcPriClassBase', ctypes.c_long), ('dwFlags', wintypes.DWORD), ('szExeFile', ctypes.c_wchar * 260)]


def _api():
    if sys.platform != 'win32':
        return None
    user32 = ctypes.WinDLL('user32', use_last_error=True)
    kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
    user32.GetWindowTextLengthW.argtypes = (wintypes.HWND,)
    user32.GetWindowTextW.argtypes = (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
    user32.IsWindowVisible.argtypes = (wintypes.HWND,)
    user32.IsWindow.argtypes = (wintypes.HWND,)
    user32.SetForegroundWindow.argtypes = (wintypes.HWND,)
    user32.GetWindowLongW.argtypes = (wintypes.HWND, ctypes.c_int)
    kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    kernel32.CreateToolhelp32Snapshot.argtypes = (wintypes.DWORD, wintypes.DWORD)
    kernel32.Process32FirstW.argtypes = (wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W))
    kernel32.Process32NextW.argtypes = (wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W))
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    return user32, kernel32


API = _api()


def process_names():
    """Process ID -> lower-case executable name, from a ToolHelp snapshot (no process handles are opened)."""
    if API is None:
        return {}
    _, kernel32 = API
    snapshot = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if not snapshot or snapshot == INVALID_HANDLE_VALUE:
        return {}
    names = {}
    try:
        entry = PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)
        more = kernel32.Process32FirstW(snapshot, ctypes.byref(entry))
        while more:
            names[entry.th32ProcessID] = entry.szExeFile.lower()
            more = kernel32.Process32NextW(snapshot, ctypes.byref(entry))
    finally:
        kernel32.CloseHandle(snapshot)
    return names


def window_process(hwnd):
    pid = wintypes.DWORD()
    API[0].GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def window_title(hwnd):
    user32 = API[0]
    length = user32.GetWindowTextLengthW(hwnd)
    buffer = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buffer, length + 1)
    return buffer.value


def foreground_window():
    return API[0].GetForegroundWindow() if API is not None else None


def restore_foreground(hwnd):
    """Give focus back to the window that had it, typically the game after the subtitle picker closed."""
    if API is not None and hwnd and API[0].IsWindow(hwnd):
        API[0].SetForegroundWindow(hwnd)


def _cloaked(hwnd):
    value = ctypes.c_int(0)
    try:
        ctypes.windll.dwmapi.DwmGetWindowAttribute(hwnd, DWMWA_CLOAKED, ctypes.byref(value), ctypes.sizeof(value))
    except OSError:
        return False
    return bool(value.value)


def visible_windows():
    """[(title, exe)] of ordinary visible windows of other programs, one per program, for the game picker."""
    if API is None:
        return []
    user32 = API[0]
    names = process_names()
    own = os.getpid()
    found, seen = [], set()

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def visit(hwnd, _):
        if not user32.IsWindowVisible(hwnd) or user32.GetWindowLongW(hwnd, GWL_EXSTYLE) & WS_EX_TOOLWINDOW:
            return True
        title = window_title(hwnd).strip()
        pid = window_process(hwnd)
        exe = names.get(pid, '')
        if title and exe and pid != own and exe not in NOT_GAMES and exe not in seen and not _cloaked(hwnd):
            seen.add(exe)
            found.append((title, exe))
        return True

    user32.EnumWindows(visit, 0)
    return found


_last_foreground = (None, None, '')


def foreground_exe():
    """(lower-case exe of the foreground window or None for LoreLens's own windows, window handle)."""
    global _last_foreground
    hwnd = foreground_window()
    if not hwnd:
        _last_foreground = (None, None, '')
        return '', None
    pid = window_process(hwnd)
    if pid == os.getpid():
        _last_foreground = (None, None, '')
        return None, hwnd
    if (pid, hwnd) != _last_foreground[:2] or not _last_foreground[2]:
        _last_foreground = (pid, hwnd, process_names().get(pid, ''))
    return _last_foreground[2], hwnd


class GameWatcher(QObject):
    """Polls the foreground window and reports when a known game comes to the front or goes away."""
    entered = Signal(str)  # game id
    left = Signal()
    closed = Signal(str)  # the game's process is no longer running

    def __init__(self, parent=None, probe=foreground_exe, running=lambda: set(process_names().values()),
                 interval=250):
        super().__init__(parent)
        self.probe = probe
        self.running = running
        self.games = {}
        self.current = None
        self.seen = set()
        self.game_window = None
        self.ticks = 0
        self.timer = QTimer(self)
        self.timer.setInterval(interval)
        self.timer.timeout.connect(self.tick)

    def set_games(self, executables):
        """executables: lower-case exe name -> game id."""
        self.games = {exe.lower(): game for exe, game in executables.items() if exe}

    def start(self):
        if API is not None or self.probe is not foreground_exe:
            self.timer.start()

    def stop(self):
        self.timer.stop()

    def tick(self):
        self.ticks += 1
        exe, hwnd = self.probe()
        game = self.games.get(exe)
        self.game_window = hwnd if game else None
        if game != self.current:
            previous, self.current = self.current, game
            if previous:
                self.left.emit()
            if game:
                self.seen.add(game)
                self.entered.emit(game)
        away = self.seen - {game}
        if away and self.ticks % 4 == 0:
            running_games = {self.games.get(name) for name in self.running()}
            for closed in away - running_games:
                self.seen.remove(closed)
                self.closed.emit(closed)
