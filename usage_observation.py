"""Opt-in foreground observations. Nothing is recorded for unmatched windows."""
from collections import Counter
from datetime import date, datetime, timedelta
import json
import ntpath
import os
import re
import stat

from PySide6.QtCore import QObject, Property, QTimer, Qt, Signal, Slot

import desktop_account
from operations import HiddenListings, settings_lock, write_atomic
from rescue_inputs import foreground_executable, local_path


WINDOW = 30
MIN_DAYS, MIN_SAMPLES = 7, 60
MAX_SIZE = 4 * 1024 * 1024
BAD = "观察数据异常，已暂停。可重试或清除统计。"
BUSY = "另一窗口正在更新使用观察，请稍后重试。"
STALE = "使用观察已变化，请核对后重试。"
UNAVAILABLE = "无法读写使用统计，已在本窗口暂停，请重试。"
PAUSED = "软件清单不完整，已暂停采样。请刷新清单。"
UNKNOWN = "使用情况未知"
LOW = "低频使用"
OFTEN = "已观察到使用"
_HEX = re.compile(r"[0-9a-f]{64}")


def _digest(*parts):
    from hashlib import sha256
    return sha256(json.dumps(parts,ensure_ascii=False,separators=(",",":")).encode()).hexdigest()


def _location(value):
    try:
        return ntpath.normcase(ntpath.normpath(local_path(value)))
    except (ValueError,AttributeError,TypeError):
        return ""


def _ancestors(path):
    while path and len(path)>3:
        yield path
        path = ntpath.dirname(path)


class Owners:
    """Keep ambiguous, hidden and component roots as vetoes, never as owners."""
    def __init__(self, apps, hidden, salt):
        self.roots, self.keys = {}, {}
        excluded = {_location(os.getenv(n,"")) for n in (
            "ProgramFiles", "ProgramFiles(x86)", "ProgramData", "USERPROFILE",
            "LOCALAPPDATA", "APPDATA", "TEMP", "TMP")}
        excluded.update(ntpath.join(p,"programs") for p in tuple(excluded) if p)
        windows = _location(os.getenv("SystemRoot",""))
        candidates = {}
        for app in apps:
            root = _location(app.get("location"))
            if len(root)<=3 or root in excluded or windows in _ancestors(root):
                continue
            if root in candidates:
                candidates[root] = None
                continue
            candidates[root] = app if (app.get("category")=="apps" and not app.get("readOnly")
                and not hidden.contains(app) and app.get("id") and app.get("source")
                and app.get("registryRevision")) else None
        for root,app in candidates.items():
            if app and not any(p in candidates for p in _ancestors(ntpath.dirname(root))):
                key = _digest(salt,root,*(app.get(k,"") for k in
                        ("id","name","publisher","version","source","view","registryRevision")))
                self.keys[app["id"]] = key
                self.roots[root] = key
            else:
                self.roots[root] = None

    def match(self, executable):
        path = _location(executable)
        if path.endswith(".exe"):
            for parent in _ancestors(ntpath.dirname(path)):
                if parent in self.roots:
                    return self.roots[parent]
        return None


def _inactive():
    """Display only. A persistent identity is created inside the write lock."""
    return dict(enabled=False, salt=None, days={})


def _empty(sid):
    import secrets
    return dict(schema=1, account=_digest(sid), enabled=False, salt=secrets.token_hex(32),
                minute=0, days={})


def _unique(pairs):
    result = dict(pairs)
    if len(result)!=len(pairs):
        raise ValueError(BAD)
    return result


def _decode(raw, sid, today):
    if not raw:
        raise ValueError(BAD)
    state = json.loads(raw,object_pairs_hook=_unique)
    if (not isinstance(state,dict) or set(state)!={"schema","account","enabled","salt","minute","days"}
            or type(state["schema"]) is not int or state["schema"]!=1
            or not isinstance(state["salt"],str) or not _HEX.fullmatch(state["salt"])
            or type(state["enabled"]) is not bool or type(state["minute"]) is not int
            or not 0<=state["minute"]<10**10 or not isinstance(state["days"],dict)
            or len(state["days"])>WINDOW):
        raise ValueError(BAD)
    if state["account"]!=_digest(sid):
        raise PermissionError(desktop_account.BLOCKED)
    for day,counts in list(state["days"].items()):
        observed = date.fromisoformat(day)
        if (observed.isoformat()!=day or observed>today or not isinstance(counts,dict)
                or not counts or len(counts)>1500
                or any(not _HEX.fullmatch(k) or type(v) is not int or v<=0 for k,v in counts.items())
                or sum(counts.values())>1500):
            raise ValueError(BAD)
        if (today-observed).days>=WINDOW:
            del state["days"][day]
    return state


def summarize(days):
    """Do not use samples taken before we first observed this particular install."""
    seen, hits, detail = Counter(), Counter(), {}
    total = 0
    for i,day in enumerate(sorted(days,reverse=True),1):
        total += sum(days[day].values())
        for key,count in days[day].items():
            hits[key] += count
            seen[key] += 1
            status = UNKNOWN
            if i>=MIN_DAYS and total>=MIN_SAMPLES:
                status = LOW if seen[key]*4<=i and hits[key]*10<=total else OFTEN
            detail[key] = dict(status=status,since=day,days=i,total=total,active=seen[key],hits=hits[key])
    return detail


def _check_location(path):
    for component in (path.parent,path):
        try:
            info = component.lstat()
        except FileNotFoundError:
            continue
        if (info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT
                or (component==path and (not stat.S_ISREG(info.st_mode) or info.st_nlink!=1))
                or (component==path.parent and not stat.S_ISDIR(info.st_mode))):
            raise OSError(UNAVAILABLE)


class UsageObservation(QObject):
    changed = Signal()
    filterChanged = Signal()

    def __init__(self, parent, path, sid):
        super().__init__(parent)
        self.path, self.sid = path, sid
        self._state = _inactive()
        self._stamp = None
        self._error = ""
        self._coverage = False
        self._apps, self._hidden, self._owners = [], None, None
        self._details, self.low = {}, set()
        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.setInterval(60_000)
        self._timer.timeout.connect(self.sample)
        self.reload()

    def inventory(self, apps, hidden, complete):
        self._apps, self._hidden, self._coverage = apps, hidden, complete
        self._owners = None
        self._publish(notify_filter=False)

    def _read(self):
        desktop_account.require_account(self.sid)
        _check_location(self.path)
        try:
            with self.path.open("rb") as stream:
                raw = stream.read(MAX_SIZE+1)
        except FileNotFoundError:
            return None, None
        if len(raw)>MAX_SIZE:
            raise OSError(UNAVAILABLE)
        from hashlib import sha256
        return raw, sha256(raw).digest()

    def _publish(self,notify_filter=True):
        active = self._state["enabled"] and not self._error
        if active and self._coverage:
            if self._owners is None:
                self._owners = Owners(self._apps,self._hidden,self._state["salt"])
            self._details = summarize(self._state["days"])
            if not self._timer.isActive():
                self._timer.start()
        else:
            self._timer.stop()
            self._owners = None
            self._details = {}
        previous = self.low
        self.low = {identity for identity,token in self._owners.keys.items()
                    if self._details.get(token,{}).get("status")==LOW} if self._owners else set()
        self.changed.emit()
        if notify_filter and previous!=self.low:
            self.filterChanged.emit()

    def _load(self,state,stamp):
        if state["salt"]!=self._state["salt"]:
            self._owners = None
        self._state, self._stamp, self._error = state, stamp, ""
        self._publish()

    def _failed(self,reason):
        self._error = reason
        self._publish()

    @Slot()
    def reload(self):
        self._stamp = None
        try:
            if not self._state["enabled"] and not self.path.exists() and not self.path.is_symlink():
                self._load(_inactive(),None)
                return
            raw, self._stamp = self._read()
            self._load(_decode(raw,self.sid,date.today()) if raw is not None else _inactive(),self._stamp)
        except PermissionError:
            self._stamp = None
            self._failed(desktop_account.BLOCKED)
        except OSError:
            self._failed(UNAVAILABLE)
        except (ValueError,RecursionError):
            self._failed(BAD)

    @Property("QVariantMap",notify=changed)
    def stats(self):
        days = self._state["days"]
        return dict(enabled=self._state["enabled"], running=self._timer.isActive(),
                    error=self._error or (PAUSED if self._state["enabled"] and not self._coverage else ""),
                    retry=bool(self._error), canClear=self._stamp is not None,
                    since=min(days,default=""),until=max(days,default=""),
                    total=sum(sum(c.values()) for c in days.values()),days=len(days),low=len(self.low))

    @Slot(str,result="QVariantMap")
    def evidence(self,identity):
        key = self._owners.keys.get(identity) if self._owners else None
        return self._details.get(key,dict(status=UNKNOWN,since="",total=0,days=0,active=0,hits=0))

    @Slot(str,result=bool)
    def change(self,action):
        if action not in ("enable","stop","clear") or (action=="clear" and self._stamp is None):
            return False
        if self._error and action!="clear":
            return False
        return self._update(action,datetime.now())

    @Slot()
    def sample(self):
        if self._timer.isActive() and not self._error:
            self._update("sample",datetime.now())

    def _update(self,action,now):
        try:
            desktop_account.require_account(self.sid)
            _check_location(self.path)
            with settings_lock(self.path,BUSY,timeout=0):
                return self._locked(action,now)
        except BlockingIOError:
            if action!="sample":
                self._failed(BUSY)
        except PermissionError:
            self._failed(desktop_account.BLOCKED)
        except OSError:
            self._failed(UNAVAILABLE)
        except (ValueError,RecursionError):
            self._failed(BAD)
        return False

    def _locked(self,action,now):
        raw, stamp = self._read()
        if action!="sample" and self._stamp!=stamp:
            self._failed(STALE)
            return False
        if action=="clear":
            desktop_account.require_account(self.sid)
            _check_location(self.path)
            self.path.unlink()
            self._load(_inactive(),None)
            return True
        today = now.date()
        state = _decode(raw,self.sid,today) if raw is not None else _empty(self.sid)
        if action!="sample":
            state["enabled"] = action=="enable"
        else:
            minute = int(now.timestamp())//60
            if (not self._coverage or not state["enabled"] or self._state["salt"]!=state["salt"]
                    or minute<=state["minute"] or self._owners is None):
                self._load(state,stamp)
                return False
            # A second copy of ClearSweep may have hidden a program since the last refresh.
            hidden = HiddenListings(self._hidden.path)
            hidden.load()
            if hidden.records!=self._hidden.records:
                self._hidden = hidden
                self._owners = Owners(self._apps,hidden,state["salt"])
            token = self._owners.match(foreground_executable(self.sid))
            if not token:
                self._load(state,stamp)
                return False
            counts = state["days"].setdefault(today.isoformat(),{})
            if sum(counts.values())>=1500:
                return False
            counts[token] = counts.get(token,0)+1
            state["minute"] = minute
        data = json.dumps(state,separators=(",",":")).encode()
        if len(data)>MAX_SIZE:
            raise OSError(UNAVAILABLE)
        _check_location(self.path)
        desktop_account.require_account(self.sid)
        write_atomic(self.path,data)
        from hashlib import sha256
        self._load(state,sha256(data).digest())
        return True
