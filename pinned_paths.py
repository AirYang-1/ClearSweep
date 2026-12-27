"""Hold Windows directories during bounded local file operations without following reparse points."""
from contextlib import ExitStack, contextmanager
import ctypes as ct
from ctypes import wintypes as w
import msvcrt
import os
from pathlib import Path

RECALL=0x400|0x1000|0x40000|0x400000
_KERNEL=ct.WinDLL("kernel32",use_last_error=True)


def _bind(name,ret,*args):
    fn=getattr(_KERNEL,name)
    fn.restype=ret
    fn.argtypes=args
    return fn


_open=_bind("CreateFileW",w.HANDLE,w.LPCWSTR,w.DWORD,w.DWORD,w.LPVOID,w.DWORD,w.DWORD,w.HANDLE)
_query=_bind("GetFileInformationByHandleEx",w.BOOL,w.HANDLE,ct.c_int,w.LPVOID,w.DWORD)
_final=_bind("GetFinalPathNameByHandleW",w.DWORD,w.HANDLE,w.LPWSTR,w.DWORD,w.DWORD)
_close=_bind("CloseHandle",w.BOOL,w.HANDLE)
_set=_bind("SetFileInformationByHandle",w.BOOL,w.HANDLE,ct.c_int,w.LPVOID,w.DWORD)


class _Rename(ct.Structure):
    _fields_=[("flags",w.DWORD),("dir",w.HANDLE),("length",w.DWORD),("first",w.WCHAR)]


def rename_new(stream,target,*,error):
    """No replace. Caller holds both ancestor chains and checked the open source."""
    name=str(target).encode("utf-16-le")
    data=ct.create_string_buffer(ct.sizeof(_Rename)+len(name))
    info=_Rename.from_buffer(data)
    info.length=len(name)
    ct.memmove(ct.addressof(data)+_Rename.first.offset,name,len(name))
    if not _set(msvcrt.get_osfhandle(stream.fileno()),3,ct.byref(data),ct.sizeof(data)):
        raise OSError(error)


def discard_staged(stream,*,error):
    """Remove only a caller-verified staging file held with exclusive move access."""
    data=w.BYTE(1)
    if not _set(msvcrt.get_osfhandle(stream.fileno()),4,ct.byref(data),ct.sizeof(data)):
        raise OSError(error)


@contextmanager
def pin(path,folder,*,invalid='Invalid local path',missing='Could not open path',for_move=False):
    # Do not follow the final component. Directory handles deny rename and deletion.
    flags=0x00200000|(0x02000000 if folder else 0)
    if for_move and folder:
        raise ValueError(invalid)
    access,share=(0x80,3) if folder else (0x80010000,0) if for_move else (0x80000000,1)
    handle=_open(str(path),access,share,None,3,flags,None)
    if handle==w.HANDLE(-1).value:
        raise OSError(missing)
    try:
        tag=(w.DWORD*2)()
        buf=ct.create_unicode_buffer(32768)
        count=_final(handle,buf,len(buf),0)
        if (not _query(handle,9,tag,ct.sizeof(tag)) or tag[0]&RECALL or bool(tag[0]&16)!=folder
                or not 0<count<len(buf) or not buf.value.startswith("\\\\?\\")
                or os.path.normcase(buf.value[4:])!=os.path.normcase(str(path))):
            raise ValueError(invalid)
        if folder:
            yield None
        else:
            fd=msvcrt.open_osfhandle(handle,os.O_RDONLY|os.O_BINARY)
            handle=None
            with os.fdopen(fd,"rb") as stream:
                yield stream
    finally:
        if handle is not None:
            _close(handle)


@contextmanager
def directory(root,**errors):
    with ExitStack() as stack:
        for path in (*reversed(root.parents),root):
            if path!=Path(root.anchor):
                stack.enter_context(pin(path,True,**errors))
        yield
