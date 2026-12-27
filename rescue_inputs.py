"""Resolve a single explicit local file or pointed window without starting it."""
import ctypes as c
from ctypes import wintypes as w
import ntpath
import os

from PySide6.QtCore import QUrl
import desktop_account


ONE_LOCAL = "一次只能定位一个本机 EXE、快捷方式或安装目录。"
NO_WINDOW = "请按住取点按钮，拖到其他应用的窗口内再松开。"
UNREADABLE = "无法读取这个窗口的程序路径，请改用文件或目录定位。"
CHANGED = "窗口已关闭或发生变化，请重新取点。"


def local_path(text):
    value = text.strip()
    if len(value) >= 2 and value[0] == value[-1] == '"':
        value = value[1:-1]
    value = value.replace("/", "\\")
    drive, tail = ntpath.splitdrive(value)
    if (len(drive) != 2 or drive[-1] != ":" or not drive[0].isascii() or not drive[0].isalpha()
            or not tail.startswith("\\") or len(value) > 32767 or ntpath.isreserved(value)
            or any(part in (".", "..") for part in tail.split("\\"))):
        raise ValueError(ONE_LOCAL)
    # Directory, suffix and reparse checks belong to Rescue.Inspect in the worker.
    return value


def dropped_path(urls):
    if len(urls) != 1:
        raise ValueError(ONE_LOCAL)
    url = urls[0]
    if (not isinstance(url, QUrl) or not url.isValid() or not url.isLocalFile()
            or url.authority() or url.hasQuery() or url.hasFragment()):
        raise ValueError(ONE_LOCAL)
    return local_path(url.toLocalFile())


def _api(library, name, result, *args):
    api = getattr(library, name)
    api.restype, api.argtypes = result, args
    return api


_user = c.WinDLL("user32",use_last_error=True)
_kernel = c.WinDLL("kernel32",use_last_error=True)
_cursor = _api(_user,"GetCursorPos",w.BOOL,c.POINTER(w.POINT))
_at = _api(_user,"WindowFromPoint",w.HWND,w.POINT)
_root = _api(_user,"GetAncestor",w.HWND,w.HWND,w.UINT)
_desktop = _api(_user,"GetDesktopWindow",w.HWND)
_shell = _api(_user,"GetShellWindow",w.HWND)
_owner = _api(_user,"GetWindowThreadProcessId",w.DWORD,w.HWND,w.LPDWORD)
_open = _api(_kernel,"OpenProcess",w.HANDLE,w.DWORD,w.BOOL,w.DWORD)
_image = _api(_kernel,"QueryFullProcessImageNameW",w.BOOL,w.HANDLE,w.DWORD,w.LPWSTR,w.LPDWORD)
_close = _api(_kernel,"CloseHandle",w.BOOL,w.HANDLE)
_foreground = _api(_user,"GetForegroundWindow",w.HWND)
_ticks = _api(_kernel,"GetTickCount",w.DWORD)


class _LastInput(c.Structure):
    _fields_ = [("cbSize", w.UINT), ("dwTime", w.DWORD)]


_last_input = _api(_user,"GetLastInputInfo",w.BOOL,c.POINTER(_LastInput))


def _process(window):
    pid = w.DWORD()
    thread = _owner(window, pid)
    return thread, pid.value


def pointed_executable():
    # Use native screen coordinates throughout, including on mixed-DPI displays.
    point = w.POINT()
    if not _cursor(point):
        raise ValueError(UNREADABLE)
    hit = _at(point)
    window = _root(hit,2) if hit else None  # GA_ROOT
    if not window or window in (_desktop(),_shell()):
        raise ValueError(NO_WINDOW)
    return _window_path(window, lambda: _root(_at(point),2))


def foreground_executable(sid):
    """An explicit usage sample. Do not request any window text or input content."""
    event = _LastInput(c.sizeof(_LastInput), 0)
    if not sid or not _last_input(event) or (_ticks()-event.dwTime) % (1<<32) >= 60_000:
        return ""
    window = _foreground()
    if not window or window in (_desktop(),_shell()):
        return ""
    try:
        return _window_path(window, _foreground, sid)
    except (ValueError, OSError):
        return ""


def _window_path(window, current, sid=None):
    thread, pid = _process(window)
    if not thread or not pid or pid == os.getpid():
        raise ValueError(NO_WINDOW)
    handle = _open(0x1000,False,pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        raise ValueError(UNREADABLE)
    try:
        if sid and desktop_account._identity(handle) != sid:
            raise ValueError(UNREADABLE)
        image = c.create_unicode_buffer(32768)
        length = w.DWORD(len(image))
        if not _image(handle,0,image,length):
            raise ValueError(UNREADABLE)
        if _process(window) != (thread,pid) or current() != window:
            raise ValueError(CHANGED)
        path = local_path(image.value)
        if not path.lower().endswith(".exe"):
            raise ValueError(UNREADABLE)
        return path
    finally:
        _close(handle)
