"""Check the current Windows desktop without launching a helper on the UI thread."""

import ctypes as c
from ctypes import wintypes as w
from dataclasses import dataclass


BLOCKED = "无法确认运行账户与桌面账户一致。请使用登录桌面的账户重新打开 ClearSweep。"
_SERVICE_SIDS = {"S-1-5-18", "S-1-5-19", "S-1-5-20"}
_kernel = c.WinDLL("kernel32", use_last_error=True)
_user = c.WinDLL("user32", use_last_error=True)
_advapi = c.WinDLL("advapi32", use_last_error=True)


def _bind(dll, name, result, *args):
    function = getattr(dll, name)
    function.restype, function.argtypes = result, args
    return function


_shell = _bind(_user, "GetShellWindow", w.HWND)
_pid = _bind(_user, "GetWindowThreadProcessId", w.DWORD, w.HWND, w.LPDWORD)
_process = _bind(_kernel, "GetCurrentProcess", w.HANDLE)
_open = _bind(_kernel, "OpenProcess", w.HANDLE, w.DWORD, w.BOOL, w.DWORD)
_close = _bind(_kernel, "CloseHandle", w.BOOL, w.HANDLE)
_token = _bind(_advapi, "OpenProcessToken", w.BOOL, w.HANDLE, w.DWORD, c.POINTER(w.HANDLE))
_info = _bind(_advapi, "GetTokenInformation", w.BOOL, w.HANDLE, w.DWORD, w.LPVOID, w.DWORD, w.LPDWORD)
_sid_text = _bind(_advapi, "ConvertSidToStringSidW", w.BOOL, w.LPVOID, c.POINTER(w.LPWSTR))
_free = _bind(_kernel, "LocalFree", w.LPVOID, w.LPVOID)
_username = _bind(c.WinDLL("secur32", use_last_error=True), "GetUserNameExW",
                  c.c_ubyte, w.DWORD, w.LPWSTR, w.LPDWORD)


@dataclass(frozen=True)
class DesktopSession:
    process: str = ""
    desktop: str = ""
    process_name: str = ""
    desktop_name: str = ""

    @property
    def verified(self):
        return bool(self.process and self.process == self.desktop and self.process not in _SERVICE_SIDS)


def _name(fallback):
    # NameSamCompatible is for display only. Never resolve a foreign SID on the network.
    name = c.create_unicode_buffer(512)
    if _username(2, name, w.DWORD(len(name))) and name.value:
        return name.value
    return fallback


def _identity(process):
    handle = w.HANDLE()
    if not _token(process, 0x0008, handle):  # TOKEN_QUERY
        return ""
    try:
        size = w.DWORD()
        _info(handle, 1, None, 0, size)  # TokenUser
        if not size.value:
            return ""
        buffer = c.create_string_buffer(size.value)
        if not _info(handle, 1, buffer, len(buffer), size):
            return ""
        sid = c.c_void_p.from_buffer(buffer)  # first member of TOKEN_USER
        text = w.LPWSTR()
        if not _sid_text(sid, text):
            return ""
        try:
            return text.value
        finally:
            _free(text)
    finally:
        _close(handle)


def _shell_owner():
    window, pid = _shell(), w.DWORD()
    if window and _pid(window, pid) and pid.value:
        return window, pid.value
    return None, 0


def probe(*, labels=False):
    try:
        current = _identity(_process())
        name = _name(current) if current and labels else ""
        window, pid = _shell_owner()
        handle = _open(0x1000, False, pid) if pid else None  # PROCESS_QUERY_LIMITED_INFORMATION
        if handle:
            try:
                desktop = _identity(handle)
                if _shell_owner() == (window, pid):
                    owner = name if current == desktop else desktop if labels else ""
                    return DesktopSession(current, desktop, name, owner)
            finally:
                _close(handle)
        return DesktopSession(current, "", name)
    except OSError:
        return DesktopSession()


def require_account(expected=None):
    session = probe()
    if not session.verified or (expected is not None and session.process != expected):
        raise PermissionError(BLOCKED)
    return session.process
