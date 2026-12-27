"""Bounded, read-only observation of one explicitly launched installer and its children."""
from collections import defaultdict
import ctypes as c
from ctypes import wintypes as w
from datetime import datetime
import ntpath
from threading import Event, Lock, Thread
from time import monotonic, time_ns

import desktop_account
from tracking_engine import _normal, _under


MAX_CHILDREN = 128
MAX_SECONDS = 1800
MAX_EVIDENCE = 256
MAX_DEPTH = 12


class ProcessEntry(c.Structure):
    _fields_ = [("size",w.DWORD),("usage",w.DWORD),("pid",w.DWORD),("heap",c.c_size_t),
                ("module",w.DWORD),("threads",w.DWORD),("parent",w.DWORD),("priority",w.LONG),
                ("flags",w.DWORD),("name",w.WCHAR*260)]


def _api(kernel,name,result,*args):
    fn = getattr(kernel,name)
    fn.restype,fn.argtypes = result,args
    return fn


_kernel = c.WinDLL("kernel32",use_last_error=True)
_snapshot = _api(_kernel,"CreateToolhelp32Snapshot",w.HANDLE,w.DWORD,w.DWORD)
_first = _api(_kernel,"Process32FirstW",w.BOOL,w.HANDLE,c.POINTER(ProcessEntry))
_next = _api(_kernel,"Process32NextW",w.BOOL,w.HANDLE,c.POINTER(ProcessEntry))
_open = _api(_kernel,"OpenProcess",w.HANDLE,w.DWORD,w.BOOL,w.DWORD)
_close = _api(_kernel,"CloseHandle",w.BOOL,w.HANDLE)
_times = _api(_kernel,"GetProcessTimes",w.BOOL,w.HANDLE,*([c.POINTER(w.FILETIME)]*4))
_image = _api(_kernel,"QueryFullProcessImageNameW",w.BOOL,w.HANDLE,w.DWORD,w.LPWSTR,w.LPDWORD)


def parents():
    """Collect parent IDs only. Never inspect the command lines of other processes."""
    handle = _snapshot(2,0)
    if not handle or handle==w.HANDLE(-1).value:
        raise OSError("snapshot")
    child_ids = defaultdict(list)
    try:
        row = ProcessEntry(size=c.sizeof(ProcessEntry))
        if not _first(handle,c.byref(row)):
            raise OSError("snapshot")
        while True:
            if row.pid and row.pid!=row.parent:
                child_ids[int(row.parent)].append(int(row.pid))
            if not _next(handle,c.byref(row)):
                if c.get_last_error()!=18:
                    raise OSError("snapshot")
                return child_ids
    finally:
        _close(handle)


def identity(pid,read_image=False):
    handle = _open(0x1000,False,pid)
    if not handle:
        return None
    try:
        first,exit_time,kernel,user = [w.FILETIME() for _ in range(4)]
        if not _times(handle,c.byref(first),c.byref(exit_time),c.byref(kernel),c.byref(user)):
            return None
        if exit_time.dwHighDateTime or exit_time.dwLowDateTime:
            return None
        birth = (int(first.dwHighDateTime)<<32)|int(first.dwLowDateTime)
        path = ""
        if read_image:
            size = w.DWORD(32768)
            text = c.create_unicode_buffer(size.value)
            if _image(handle,0,text,c.byref(size)):
                path = text.value
        return birth,path
    finally:
        _close(handle)


class Tree:
    """Require a live matching parent and a child born no earlier than that parent."""
    def __init__(self,pid,created):
        self.alive = {pid:(int(created),0)}
        self.observed = []
        self.missed = set()

    def sample(self,edges,read=identity,*,cutoff=None):
        next_alive = {}
        todo = list(self.alive.items())
        seen = set()
        while todo and len(self.observed)<MAX_CHILDREN:
            parent,(started,depth) = todo.pop()
            if parent in seen:
                continue
            seen.add(parent)
            parent_info = read(parent)
            if not parent_info or parent_info[0]!=started:
                continue
            next_alive[parent] = (started,depth)
            if depth>=MAX_DEPTH:
                if edges.get(parent):
                    self.missed.add(parent)
                continue
            for pid in edges.get(parent,()):
                if len(self.observed)>=MAX_CHILDREN:
                    break
                if pid in seen:
                    continue
                child = read(pid,True)
                if not child or child[0]<started or (cutoff is not None and child[0]>cutoff):
                    self.missed.add(pid)
                    continue
                created,path = child
                if path:
                    self.missed.discard(pid)
                if self.alive.get(pid)!=(created,depth+1):
                    if not path:
                        self.missed.add(pid)
                    self.observed.append((created,path,depth+1))
                todo.append((pid,(created,depth+1)))
        self.alive = next_alive


class Observer:
    def __init__(self,pid,created,sid):
        self.stop = Event()
        self._lock = Lock()
        self._result = dict(state="starting",children=[],samples=0,skipped=0)
        self._thread = Thread(target=self._run,args=(pid,created,sid),daemon=True,name="Installer links")
        self._thread.start()

    def _run(self,pid,created,sid):
        tree = Tree(pid,created)
        start,check,samples = monotonic(),0,0
        try:
            while not self.stop.is_set():
                if monotonic()>=check:
                    desktop_account.require_account(sid)
                    check = monotonic()+10
                cutoff = time_ns()//100+116444736000000000
                tree.sample(parents(),cutoff=cutoff)
                samples += 1
                with self._lock:
                    self._result = dict(state="watching",children=tree.observed[:],samples=samples,
                                        skipped=len(tree.missed))
                if not tree.alive:
                    state = "ended" if samples>1 or tree.observed else "unavailable"
                    break
                if monotonic()-start>=MAX_SECONDS or len(tree.observed)>=MAX_CHILDREN:
                    state = "limit"
                    break
                self.stop.wait(.35)
            else:
                state = "stopped"
        except Exception:
            state = "unavailable"
        with self._lock:
            self._result["state"] = state

    def snapshot(self):
        with self._lock:
            return self._result.copy()

    def finish(self):
        self.stop.set()
        self._thread.join(2)
        return self.snapshot()


def event_map(data,apps):
    state = data.get("state") if isinstance(data,dict) else ""
    if state not in ("checked","partial","unavailable") or not isinstance(data.get("matches"),list):
        return "unavailable",{}
    result = {}
    for row in data["matches"]:
        try:
            key = row["view"]+"\0"+row["source"].casefold()
            when = datetime.fromisoformat(row["time"])
            if not when.tzinfo or key not in apps or key in result:
                return "unavailable",{}
            result[key] = when.isoformat(timespec="seconds")
        except (ValueError,TypeError,KeyError,AttributeError):
            return "unavailable",{}
    return state,result


def evidence(report,second,observation,enabled):
    """A process under one exact install root is a clue, never authority to remove."""
    facts = observation or {}
    state = facts.get("state","manual" if enabled else "off")
    events,msi = event_map(second.get("events"),second["apps"]) if enabled else ("off",{})
    roots = defaultdict(list)
    for key,app in second["apps"].items():
        path = _normal(app["location"]) if app["location"] else ""
        if len(path)>3:
            roots[path].append(key)
    children = {}
    excluded = [_normal(path) for path in second.get("excluded",())]
    for created,path,depth in facts.get("children",()) if enabled else ():
        if not path or not ntpath.isabs(path) or len(ntpath.splitdrive(path)[0])!=2:
            continue
        path = _normal(path)
        if any(_under(path,rule) for rule in excluded):
            continue
        matches = [key for folder in roots if _under(path,folder) for key in roots[folder]]
        if len(matches)==1:
            children.setdefault(matches[0],(created,ntpath.basename(path),depth))
    rows,omitted = [],0
    for i,row in enumerate(report["changes"]):
        if row["kind"]!="registration" or not row["after"] or row["change"] not in ("added","changed"):
            continue
        if len(rows)>=MAX_EVIDENCE:
            omitted += 1
            continue
        app = row["after"]
        key = app["view"]+"\0"+app["source"].casefold()
        child = children.get(key) if not row["shared"] else None
        created,exe,depth = child or (0,"",0)
        event = msi.get(key,"")
        rows.append(dict(index=i,kind="child" if child else "msi" if event else "time",image=exe,
                         created=str(created) if child else "",depth=depth,event=event))
    return dict(state=state,samples=facts.get("samples",0),skipped=facts.get("skipped",0),
                observed=len(facts.get("children",[])),events=events,rows=rows,omitted=omitted)
