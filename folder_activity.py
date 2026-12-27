"""One page-scoped folder observation and optional, separate occupant checks."""
from pathlib import Path
import unicodedata

from PySide6.QtCore import QObject, Property, Signal, Slot

import activity_engine as engine
from operations import write_atomic
from space_analysis import size_text


def display(value):
    # Untrusted local names are plain text, never markup or bidi controls.
    return "".join("�" if unicodedata.category(c) in ("Cc","Cf","Cs") else c for c in value)


def describe(change,index):
    old,new=change.before,change.after
    title=display(old.name)+"  →  "+display(new.name) if change.kind==4 else display((new or old).name)
    sizes=[size_text(v.size) for v in (old,new) if v]
    if len(sizes)>1 and old.size==new.size:
        sizes=sizes[:1]
    return dict(key=index,title=title,kind=change.kind,label=engine.KINDS[change.kind],
                time=f"+{change.ms/1000:.1f} s",size=" → ".join(sizes),available=bool(new))


def run(action,request,sid,stop,invoke,emit):
    if sid!=request["sid"]:
        raise ValueError(engine.CHANGED)
    if action==engine.OBSERVE:
        return engine.observe(request["directory"],request["duration"],sid,stop,invoke,emit,
                              expected=request["identity"])
    if action!=engine.INSPECT:
        raise ValueError(engine.INVALID)
    return engine.occupants(request["scope"],request["entry"],sid,stop,invoke)


class FolderActivity(QObject):
    changed=Signal()
    rowsChanged=Signal()

    def __init__(self,parent):
        super().__init__(parent)
        self._directory=""
        self._identity=None
        self._duration=15
        self._serial=0
        self._reset()

    def _reset(self):
        self._serial+=1
        self._span=self._duration
        self._action=self._message=""
        self._approved=self._scope=None
        self._stopped=self._limited=False
        self._owners=[]
        self._events=[]
        self._samples=[]
        self._filter=0
        self._selected=-1

    def _page(self):
        b=self.parent()
        return b.page==4 and b.spaceSection==12

    def _free(self):
        b=self.parent()
        return self._page() and not (b.busy or b._pending or b.picker.active or b.uninstallQueue.running)

    def _emit(self):
        self.rowsChanged.emit()
        self.changed.emit()

    def forget(self):
        b=self.parent()
        if b._pending and b._pending[0] in engine.ACTIONS:
            b._pending=None
        if b._scan_job and b._scan_job.action in engine.ACTIONS:
            b._scan_job.stop.set()
        self._directory=""
        self._identity=None
        self._reset()
        self._emit()

    @Slot()
    def clear(self):
        if self._free():
            self.forget()

    @Slot()
    def choose(self):
        if not self._free():
            return
        serial=self._serial
        def selected(path):
            if not self._page() or self._serial!=serial:
                return
            self.forget()
            try:
                self._identity=engine.root_id(path)
                self._directory=path
            except (OSError,ValueError):
                self._message=engine.INVALID
            self.changed.emit()
        self.parent().picker.request("folder","选择观察目录",selected)

    @Slot(int)
    def duration(self,value):
        if self._free() and value in engine.DURATIONS and value!=self._duration:
            self._duration=value
            self.changed.emit()

    @Slot(int)
    def selectFilter(self,kind):
        if kind!=self._filter and 0<=kind<len(engine.KINDS) and self._page() and not self._action:
            self._filter=kind
            self._selected=-1
            self._owners=[]
            self._message=self._outcome() if self._scope else ""
            self._emit()

    @Slot(int)
    def select(self,index):
        if self._free() and self._selected!=index and self._visible(index):
            self._selected=index
            self._owners=[]
            self._message=self._outcome()
            self.changed.emit()

    def _visible(self,i):
        return 0<=i<len(self._events) and (not self._filter or self._events[i].kind==self._filter)

    def _selected_entry(self):
        if not self._scope or not self._visible(self._selected):
            return None
        item=self._events[self._selected].after
        if not item or any((change.before and change.before.name==item.name)
                           or (change.after and change.after.name==item.name)
                           for change in self._events[self._selected+1:]):
            return None
        return item

    def _request(self,action):
        if not self._directory or not self._identity:
            return None
        common=dict(serial=self._serial,sid=self.parent()._session.process)
        if action==engine.OBSERVE:
            return dict(common,directory=self._directory,duration=self._duration,identity=self._identity)
        entry=self._selected_entry()
        if action==engine.INSPECT and entry:
            return dict(common,scope=self._scope,entry=entry)

    @Slot()
    def preview(self):
        if not self._free():
            return
        request=self._request(engine.OBSERVE)
        if not request:
            self.choose()
            return
        b=self.parent()
        tr=b.ui_text
        desc=display(self._directory)+f"   ·   {self._duration} s\n\n"+tr(engine.CONFIRM)
        b._confirm(engine.OBSERVE,tr("开始短时观察？"),desc+"\n\n"+tr(engine.READ_LIMIT),request=request)

    @Slot()
    def inspect(self):
        if not self._free():
            return
        request=self._request(engine.INSPECT)
        if request:
            b=self.parent()
            path=display(str(Path(self._directory)/request["entry"].name))
            b._confirm(engine.INSPECT,b.ui_text("核对当前占用？"),path+"\n\n"+b.ui_text(engine.OWNERS),request=request)

    def confirm(self,action,request):
        if not self._free() or not request or request!=self._request(action):
            return
        if action==engine.OBSERVE:
            self._reset()
        self._action=action
        self._owners=[]
        self._message=engine.RUNNING if action==engine.OBSERVE else engine.QUERYING
        self._approved=request
        if not self.parent()._submit(action,request=request):
            self._approved=None
            self._action=""
            self._message=engine.UNAVAILABLE if action==engine.OBSERVE else engine.LOCK_ERROR
        self._emit()

    def valid_job(self,action,payload):
        return (self._page() and action==self._action and self._approved is not None
                and payload==dict(request=self._approved))

    def sample(self,frame):
        if (not self._page() or self._action!=engine.OBSERVE or not isinstance(frame,engine.Sample)
                or self._samples and frame.ms<=self._samples[-1].ms):
            return
        self._samples.append(frame)
        if frame.changes:
            self._events.extend(frame.changes)
            self.rowsChanged.emit()
        self.changed.emit()

    def _outcome(self):
        if not self._samples:
            return engine.STOPPED if self._stopped else ""
        return engine.STOPPED if self._stopped else engine.LIMITED if self._limited else engine.DONE

    def finish(self,action,result,error,stopped):
        self._approved=None
        self._action=""
        if error or not result:
            if action==engine.INSPECT and (stopped or error in (engine.STALE,engine.LOCK_ERROR)):
                self._message=self._outcome() if stopped else error
            else:
                self._reset()
                self._message=error if error in engine.ERRORS else engine.UNAVAILABLE
        elif action==engine.OBSERVE:
            self._scope=result["scope"]
            self._stopped=result["cancelled"] or stopped
            self._limited=result["limited"]
            self._message=self._outcome()
        elif stopped or result["cancelled"]:
            self._message=self._outcome()
        else:
            self._owners=[f'{display(row["image"])}  PID {row["pid"]}'.strip() for row in result["owners"]]
            self._message="当前占用进程" if self._owners else engine.NO_LOCKS
        self._emit()
        return self._message or engine.IDLE

    @Property("QVariantList",notify=rowsChanged)
    def rows(self):
        return [describe(self._events[i],i) for i in reversed(range(len(self._events))) if self._visible(i)]

    @Property("QVariantMap",notify=changed)
    def state(self):
        last=self._samples[-1] if self._samples else None
        rates=[]
        for i in range(2):
            now=last.rates[i] if last else None
            rates.append(dict(value=size_text(now)+"/s" if now is not None else "—",
                              series=[s.rates[i] if s.rates[i] is not None else -1 for s in self._samples[1:]]))
        return dict(folder=display(self._directory),drive=self._directory[:2].upper(),durations=list(engine.DURATIONS),
                    duration=self._duration,span=self._span,kinds=list(engine.KINDS),kind=self._filter,selected=self._selected,
                    observing=self._action==engine.OBSERVE,working=bool(self._action),
                    canInspect=bool(self._selected_entry()),owners=self._owners,
                    elapsed=round(last.ms/1000,1) if last else 0,count=len(self._events),
                    files=last.count if last else -1,omitted=last.skipped if last else -1,
                    message=self._message,problem=self._message in engine.ERRORS,rates=rates,
                    help=engine.READ_LIMIT,independent=engine.INDEPENDENT)

    @Slot()
    def exportEvents(self):
        if not self._free() or not self._scope:
            return
        items=[item for index,item in enumerate(self._events) if self._visible(index)]
        if not items:
            return
        b=self.parent()
        scope=self._scope
        kind=self._filter
        raw=engine.export_csv(items,self._stopped,self._limited,b.ui_text)
        def write(path):
            if not self._page() or self._scope is not scope or self._filter!=kind:
                return
            try:
                engine.verify(scope,b._session.process)
            except (ValueError,OSError):
                self.forget()
                self._message=engine.CHANGED
            else:
                try:
                    if Path(path).suffix.casefold()!=".csv":
                        raise ValueError()
                    write_atomic(Path(path),raw)
                    self._message="已导出当前筛选的变化，不含名称和路径。"
                except (OSError,ValueError):
                    self._message="保存失败。请检查目录权限与文件占用后重试。"
            self.changed.emit()
        b.picker.request("save","导出脱敏变化记录",write,extension=".csv",filename="ClearSweep-changes.csv")
