"""Windows registry reads and guarded, non-overwriting current-user shell edits.

Paths are checked one component at a time. A failed or abandoned transaction
rolls back. Caller verifies the account and exact expected values before commit.
"""
from contextlib import contextmanager
import ctypes as ct
from ctypes import wintypes as w
import re
import winreg as reg

USER=reg.HKEY_CURRENT_USER
MACHINE=reg.HKEY_LOCAL_MACHINE
NATIVE=reg.KEY_WOW64_64KEY
WOW=reg.KEY_WOW64_32KEY
MENU=r"Software\Classes\DesktopBackground\shell"
APPS=r"Software\Microsoft\Windows\CurrentVersion\App Paths"
ENVIRONMENT="Environment"
BASES=(MENU.rsplit("\\",1)[0],MENU,APPS)
_EXTENSION=re.compile(r"ClearSweep\.App\.[a-z0-9]{1,16}(?:\\command)?")
_ALIAS=re.compile(r"cs-[a-z][a-z0-9-]{0,15}\.exe")
_ADV=ct.WinDLL("advapi32",use_last_error=True)
_KTM=ct.WinDLL("ktmw32",use_last_error=True)
_KERN=ct.WinDLL("kernel32",use_last_error=True)


def _bind(lib,name,ret,*types):
    fn=getattr(lib,name)
    fn.restype=ret
    fn.argtypes=types
    return fn


_P=ct.c_void_p
_D=w.DWORD
_S=w.LPCWSTR
_OUT=ct.POINTER(_D)
_begin=_bind(_KTM,"CreateTransaction",_P,_P,_P,_D,_D,_D,_D,_S)
_finish=_bind(_KTM,"CommitTransaction",w.BOOL,_P)
_abort=_bind(_KTM,"RollbackTransaction",w.BOOL,_P)
_close=_bind(_KERN,"CloseHandle",w.BOOL,_P)
_open=_bind(_ADV,"RegOpenKeyTransactedW",w.LONG,_P,_S,_D,_D,ct.POINTER(_P),_P,_P)
_create=_bind(_ADV,"RegCreateKeyTransactedW",w.LONG,_P,_S,_D,_S,_D,_D,_P,ct.POINTER(_P),_OUT,_P,_P)
_delete=_bind(_ADV,"RegDeleteKeyTransactedW",w.LONG,_P,_S,_D,_D,_P,_P)
_query=_bind(_ADV,"RegQueryValueExW",w.LONG,_P,_S,_P,_OUT,_P,_OUT)


def _status(code):
    if code:
        raise ct.WinError(code)


def _allow(path,empty=False):
    if path in BASES:
        return empty
    if path.startswith(MENU+"\\"):
        return bool(_EXTENSION.fullmatch(path[len(MENU)+1:]))
    return path.startswith(APPS+"\\") and bool(_ALIAS.fullmatch(path[len(APPS)+1:]))


def read_dword(handle,name):
    """Read at most four bytes, preserving zero, missing and invalid separately."""
    kind,size,value=_D(),_D(4),_D()
    code=_query(handle,name,None,ct.byref(kind),ct.byref(value),ct.byref(size))
    if code==2:
        return None
    if code==234 or (not code and (kind.value!=reg.REG_DWORD or size.value!=4)):
        raise ValueError("Invalid DWORD")
    _status(code)
    return value.value


def has_strings(handle,name):
    """Probe the presence of a MULTI_SZ list without fetching its elements."""
    kind,size=_D(),_D()
    code=_query(handle,name,None,ct.byref(kind),None,ct.byref(size))
    if code==2:
        return False
    _status(code)
    if kind.value!=reg.REG_MULTI_SZ or size.value%2:
        raise ValueError("Invalid string list")
    return size.value>4


def read_string(handle,name,*,maximum=4096,kinds=(reg.REG_SZ,),typed=False):
    """Reject non-strings, extra terminators and oversized values."""
    kind,size=_D(),_D(maximum*2+2)
    raw=ct.create_string_buffer(size.value)
    code=_query(handle,name,None,ct.byref(kind),raw,ct.byref(size))
    if code==2:
        return None
    _status(code)
    if kind.value not in kinds or size.value<2 or size.value%2:
        raise ValueError("Invalid registry data")
    data=raw.raw[:size.value].decode("utf-16-le")
    if data[-1:]!="\0" or "\0" in data[:-1]:
        raise ValueError("Invalid registry string")
    return (data[:-1],kind.value) if typed else data[:-1]


def _link(handle,root,name,sid,view):
    kind,size=_D(),_D(1024)
    raw=ct.create_string_buffer(size.value)
    code=_query(handle,"SymbolicLinkValue",None,ct.byref(kind),raw,ct.byref(size))
    if code==2:
        return
    _status(code)
    # Only Windows' own same-account Classes hive and shared App Paths are expected.
    expected=None
    if root==USER and name==r"Software\Classes" and sid:
        expected="\\Registry\\User\\"+sid+"_Classes"
    elif root==MACHINE and name==APPS and view==WOW:
        expected="\\Registry\\Machine\\"+APPS
    if (not expected or kind.value!=reg.REG_LINK or
            raw.raw[:size.value].decode("utf-16-le").rstrip("\0").casefold()!=expected.casefold()):
        raise ValueError("Unexpected registry link")
    return True


class Transaction:
    def __init__(self,sid):
        self.sid=sid
        self.handle=None
        self.done=False

    def __enter__(self):
        if self.handle or self.done:
            raise ValueError("Invalid transaction state")
        self.handle=_begin(None,None,0,0,0,15000,"ClearSweep")
        if not self.handle or self.handle==_P(-1).value:
            raise ct.WinError(ct.get_last_error())
        return self

    def __exit__(self,*exc):
        if not self.done:
            _abort(self.handle)
        _close(self.handle)
        self.handle=None
        self.done=True

    def _active(self):
        if not self.handle or self.done:
            raise ValueError("Invalid transaction state")
        return self.handle

    def commit(self):
        if not _finish(self._active()):
            raise ct.WinError(ct.get_last_error())
        self.done=True

    @contextmanager
    def open(self,path,root=USER,view=NATIVE):
        parts=path.split("\\")
        if root not in (USER,MACHINE) or view not in (NATIVE,WOW) or "" in parts or "\0" in path:
            raise ValueError("Invalid registry request")
        handle=None
        try:
            for i in range(1,len(parts)+1):
                current="\\".join(parts[:i])
                result=_P()
                code=_open(root,current,8,reg.KEY_READ|view,ct.byref(result),self._active(),None)
                if code in (2,3):
                    yield None
                    return
                _status(code)
                handle=result.value
                if _link(handle,root,current,self.sid,view) and i==len(parts):
                    reg.CloseKey(handle)
                    handle=None
                    _status(_open(root,current,0,reg.KEY_READ|view,ct.byref(result),self._active(),None))
                    handle=result.value
                if i<len(parts):
                    reg.CloseKey(handle)
                    handle=None
            yield handle
        finally:
            if handle is not None:
                reg.CloseKey(handle)

    def create(self,path,values):
        if not _allow(path,not values):
            raise ValueError("Invalid entry location")
        with self.open(path.rsplit("\\",1)[0]) as parent:
            if parent is None:
                raise FileNotFoundError()
        key,disposition=_P(),_D()
        _status(_create(USER,path,0,None,0,reg.KEY_READ|reg.KEY_SET_VALUE|NATIVE,None,ct.byref(key),
                        ct.byref(disposition),self._active(),None))
        try:
            if disposition.value!=1:
                raise FileExistsError()
            for name,value in values.items():
                if not isinstance(value,str) or "\0" in value or len(value)>4096:
                    raise ValueError("Invalid registry data")
                reg.SetValueEx(key.value,name,0,reg.REG_SZ,value)
        finally:
            reg.CloseKey(key.value)

    def replace_path(self,before,after,kind,stamp):
        """Only a literal, repeated user PATH segment can be removed or restored."""
        def repeated(longer,shorter):
            old=longer.split(";")
            new=shorter.split(";")
            if len(old)!=len(new)+1 or len(old)>1024:
                return False
            # The first differing position or the last entry is the extra element.
            i=next((i for i,n in enumerate(new) if old[i]!=n),len(new))
            return bool(old[i].strip()) and old[i] in old[:i] and old[:i]+old[i+1:]==new
        if (kind not in (reg.REG_SZ,reg.REG_EXPAND_SZ) or
                any(not isinstance(x,str) or "\0" in x or len(x.encode("utf-16-le"))>65534 for x in (before,after))
                or not (repeated(before,after) or repeated(after,before))):
            raise ValueError("Not a repeated PATH entry")
        handle=_P()
        _status(_open(USER,ENVIRONMENT,8,reg.KEY_READ|reg.KEY_SET_VALUE|NATIVE,ct.byref(handle),
                      self._active(),None))
        key=handle.value
        try:
            _link(key,USER,ENVIRONMENT,self.sid,NATIVE)
            def read():
                return read_string(key,"Path",maximum=32767,kinds=(kind,))
            if reg.QueryInfoKey(key)[2]!=stamp or read()!=before:
                raise ValueError("PATH changed")
            reg.SetValueEx(key,"Path",0,kind,after)
            if read()!=after:
                raise ValueError("PATH could not be verified")
        finally:
            reg.CloseKey(key)

    def remove(self,path,expected):
        if not _allow(path,not expected):
            raise ValueError("Invalid entry location")
        with self.open(path) as key:
            if (key is None or reg.QueryInfoKey(key)[:2]!=(0,len(expected)) or
                    any(read_string(key,name)!=value for name,value in expected.items())):
                raise ValueError("Entry changed")
        _status(_delete(USER,path,NATIVE,0,self._active(),None))
