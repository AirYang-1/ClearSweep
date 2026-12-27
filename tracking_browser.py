"""Qt model for reading and comparing local sessions and untrusted log previews."""
from datetime import datetime
from pathlib import Path
from threading import Event
from uuid import uuid4

from PySide6.QtCore import QObject, Property, QRunnable, QThreadPool, Signal, Slot

import desktop_account
from install_tracking import (CHANGE_LABELS, KINDS, describe_summary, describe_value, _range, _time,
                              describe_observation, describe_evidence, STAGES, ROLES)
import tracking_logs as logs


class Events(QObject):
    done = Signal(object,str)


class ReadLogs(QRunnable):
    def __init__(self,op,sid,home,**params):
        super().__init__()
        self.op,self.sid,self.home,self.params = op,sid,home,params
        self.stop = Event()
        self.signals = Events()

    @Slot()
    def run(self):
        result,error = None,""
        try:
            desktop_account.require_account(self.sid)
            if self.op=="index":
                result = logs.catalog(self.home,self.stop)
            elif self.op=="import":
                result = logs.preview(self.params["path"])
                if (len(result)>self.params["remaining"] or
                        sum(row["bytes"] for row in result)>self.params["capacity"]):
                    raise ValueError(logs.LIMIT)
            elif self.op=="view":
                reports = logs.resolve(self.home,self.params["rows"],self.stop)
                result = dict(logs.combine(reports,self.stop),reports=reports)
            elif self.op=="export":
                result = logs.export(home=self.home,sid=self.sid,**self.params)
            else:
                raise ValueError(logs.INVALID)
            desktop_account.require_account(self.sid)
        except Exception as failure:
            error = str(failure) or logs.INVALID
        self.signals.done.emit(result,error)


class LogLibrary(QObject):
    changed = Signal()

    def __init__(self,owner):
        super().__init__(owner)
        self.owner = owner
        self._visible = False
        self._job = None
        self._clear()

    def _clear(self):
        self._epoch = uuid4().hex
        self._rows = []
        self._selected = []
        self._query = self._error = ""
        self._page = 1
        self._skipped = 0
        self._limited = self._conflicts = False
        self._view = self._destination = None

    @Property(bool,notify=changed)
    def visible(self): return self._visible

    @Property(bool,notify=changed)
    def busy(self): return self._job is not None

    @Property(bool,notify=changed)
    def exporting(self): return self.busy and self._job.op=="export"

    @Property(str,notify=changed)
    def error(self): return self._error

    def _allowed(self):
        return (self.owner.page==8 and self.visible and not self.busy and not self.owner._pending
                and not self.owner.picker.active and not self.owner.busy and not self.owner.uninstallQueue.running)

    def _notify(self):
        self.changed.emit()
        self.owner.changed.emit()

    def _start(self,op,**kwargs):
        self._error = ""
        self._job = ReadLogs(op,self.owner._session.process,self.owner._journal.root.parent,**kwargs)
        self._job.signals.done.connect(self._complete)
        QThreadPool.globalInstance().start(self._job)
        self._notify()

    @Slot(object,str)
    def _complete(self,data,error):
        if not self._job or self.sender() is not self._job.signals:
            return
        job,self._job = self._job,None
        job.signals.deleteLater()
        if error:
            self._error = error
        elif job.op=="index":
            self._skipped,self._limited = data["skipped"],data["limited"]
            self._rows = [row for row in self._rows if row["imported"]] + data["rows"]
        elif job.op=="import":
            self._rows = data+self._rows
            self._query,self._page = "",1
            self._selected = [row["key"] for row in data]
        elif job.op=="view":
            self._view = data
            self._view["origins"] = job.params["rows"]
            self._previous = self._query,self._page
            self._query,self._page,self._conflicts = "",1,False
        elif job.op=="export":
            self._destination = None
            self.owner.information.emit(self.owner.ui_text("跟踪日志已导出"),str(data))
        self._notify()

    @Slot()
    def show(self):
        if (self.owner.page!=8 or self.owner.tracking.active or self.owner._pending or self.busy
                or self.owner.picker.active or self.owner.uninstallQueue.running):
            return
        if not self._visible:
            self._visible = True
            self._start("index")

    @Slot()
    def dismiss(self):
        if self.exporting or not self._visible:
            return
        self._visible = False
        if self._job:
            job,self._job = self._job,None
            job.stop.set()
            job.signals.done.connect(job.signals.deleteLater)
        self._clear()
        self._notify()

    @Slot()
    def refresh(self):
        if self._allowed() and not self._view:
            self._selected = []
            self._page = 1
            self._start("index")

    @Slot()
    def back(self):
        if not self._allowed():
            return
        if self._view:
            self._view = self._destination = None
            self._error = ""
            self._query,self._page = self._previous
            self._conflicts = False
            self._notify()
        else:
            self.dismiss()

    @Slot()
    def chooseImport(self):
        if not self._allowed() or self._view:
            return
        epoch = self._epoch
        def chosen(path):
            if self._allowed() and self._epoch==epoch and not self._view:
                imported = [row for row in self._rows if row["imported"]]
                capacity = logs.MAX_BUNDLE - sum(row["bytes"] for row in imported)
                if len(imported)>=logs.MAX_SESSIONS:
                    self._error = logs.LIMIT
                    self.changed.emit()
                    return
                self._start("import",path=Path(path),capacity=capacity,remaining=logs.MAX_SESSIONS-len(imported))
        self.owner.picker.request("open","导入跟踪日志预览",chosen,extension=".json")

    @Slot()
    def clearImports(self):
        if self._allowed() and not self._view:
            self._rows = [row for row in self._rows if not row["imported"]]
            self._selected = []
            self._error = self._query = ""
            self._page = 1
            self.changed.emit()

    @Slot(str)
    def toggle(self,key):
        if not self._allowed() or self._view or not any(row["key"]==key for row in self._rows):
            return
        self._error = ""
        if key in self._selected:
            self._selected.remove(key)
        elif len(self._selected)<logs.MAX_SESSIONS:
            self._selected.append(key)
        else:
            self._error = logs.LIMIT
        self.changed.emit()

    @Slot(str)
    def inspect(self,key):
        if not self._allowed() or self._view:
            return
        keys = [key] if key else self._selected
        index = {row["key"]:row for row in self._rows}
        if keys and all(k in index for k in keys):
            self._start("view",rows=[index[k] for k in keys])

    @Slot(str,bool,int)
    def filter(self,query,conflicts,page):
        self._query,self._page,self._conflicts = query[:128],max(1,page),bool(conflicts and self._view)
        self.changed.emit()

    @Property("QVariantMap",notify=changed)
    def model(self):
        query = self._query.strip().casefold()
        view = self._view
        if view:
            indices = [i for i,row in enumerate(view["groups"])
                       if (not self._conflicts or row["conflict"]) and
                       (not query or query in row["path"].casefold() or query in row["title"].casefold())]
        else:
            indices = [i for i,row in enumerate(self._rows) if not query or query in row["search"]]
        pages = max(1,(len(indices)+59)//60)
        page = min(self._page,pages)
        display = []
        for i in indices[(page-1)*60:page*60]:
            if view:
                group = view["groups"][i]
                row = group["entries"][0][1]
                display.append(dict(index=i,key="",title=group["title"],detail=group["path"],
                                    count=len(group["entries"]),conflict=group["conflict"],
                                    change=CHANGE_LABELS[row["change"]],selected=False,external=False))
            else:
                row = self._rows[i]
                display.append(dict(index=i,key=row["key"],title=row["name"],detail=_time(row["when"])+"  ·  "
                                    +self.owner.ui_text(STAGES[row["stage"]])+"  ·  "+row["batch"][:8]+"  ·  "
                                    +(row["directory"] or row["source"]),external=row["imported"],
                                    count=row["size"],partial=row["incomplete"],selected=row["key"] in self._selected))
        return dict(rows=display,view=bool(view),page=page,pages=pages,total=len(indices),query=self._query,
                    selected=len(self._selected),hasImports=any(row["imported"] for row in self._rows),
                    conflictsOnly=self._conflicts,conflicts=view["conflicts"] if view else 0,
                    collisions=view["collisions"] if view else 0,sources=len(view["reports"]) if view else 0,
                    local=bool(view and len(view["origins"])==1 and not view["origins"][0]["imported"]),
                    skipped=self._skipped,limited=self._limited)

    @Slot()
    def openLocal(self):
        if self._allowed() and self._view and self.model["local"] and not self.owner.tracking.active:
            report = self._view["reports"][0]
            self.dismiss()
            self.owner.tracking.load_local(report)


    def _origin(self,index):
        tr = self.owner.ui_text
        report = self._view["reports"][index]
        origin = self._view["origins"][index]
        source = tr("导入预览") if origin["imported"] else tr("本机记录")
        label = origin["source"]
        if origin.get("original",label)!=label:
            label += "  ←  "+origin["original"]
        return "\n".join((f"#{index+1}  ·  {source}  ·  {label}",report["id"],
                          _range(report["started"]["start"],report["finished"]["end"]),
                          report["package"] or report["directory"] or tr("仅登记")))

    @Slot()
    def sources(self):
        if not self._view:
            return
        tr = self.owner.ui_text
        sections = []
        for n,report in enumerate(self._view["reports"]):
            lines = [self._origin(n),report["directory"] if report["package"] else ""]
            lines.append(tr("跟踪批次")+" "+logs.batch(report))
            if "continuation" in report:
                lines.append(tr(STAGES[report["continuation"]["stage"]])+" · "+tr("上次会话")+" "+report["continuation"]["parent"])
            if "affinity" in report:
                lines.append(describe_observation(report["affinity"],tr))
            for key,label in (("started","安装前"),("finished","安装后")):
                data = describe_summary(report[key],tr)
                lines += [tr(label)+" · "+data["counts"],data["gaps"]]
            if report["omitted"]:
                lines.append(tr("达到日志上限，未保留 %1 条明细。").replace("%1",str(report["omitted"])))
            sections.append("\n".join(filter(None,lines)))
        self.owner.information.emit(tr("会话来源"),"\n\n".join(sections))

    @Slot(int)
    def detail(self,index):
        if not self._view or not 0<=index<len(self._view["groups"]):
            return
        tr = self.owner.ui_text
        group = self._view["groups"][index]
        sections = [group["path"]]
        if group["conflict"]:
            sections.append(tr("同一对象的记录不同。已保留每次观察，未自动选择覆盖版本。"))
        for pos,row in group["entries"]:
            lines = [self._origin(pos),tr(KINDS[row["kind"]])+" · "+tr(CHANGE_LABELS[row["change"]])]
            report = self._view["reports"][pos]
            for label in report.get("roles",[]):
                if report["changes"][label["index"]] is row:
                    lines.append(tr("用户标注")+" · "+tr(ROLES[label["role"]]))
            for link in report.get("affinity",{}).get("rows",[]):
                if report["changes"][link["index"]] is row:
                    lines.append(describe_evidence(link,tr))
            if row["shared"]:
                lines.append(tr("可能有共用目录或硬链接。"))
            for key,label in (("before","安装前"),("after","安装后")):
                lines.append(tr(label)+"\n"+describe_value(row[key],tr))
            sections.append("\n\n".join(lines))
        self.owner.information.emit(tr("变化详情"),"\n\n──────────\n\n".join(sections))

    @Slot()
    def chooseExport(self):
        if not self._allowed() or not self._view:
            return
        view = self._view
        def chosen(folder):
            if self._allowed() and view is self._view:
                tr = self.owner.ui_text
                name = "ClearSweep-Tracking-"+datetime.now().strftime("%Y%m%d-%H%M%S-")+uuid4().hex[:8]+".json"
                self._destination = (view,Path(folder),name,uuid4().hex)
                msg = tr("将导出全部 %1 份会话，包含路径、软件名与变更明细。筛选条件不会隐藏导出内容。").replace("%1",str(len(view["reports"])))
                self.owner._confirm("tracking-export",tr("导出跟踪日志？"),
                    msg+"\n\n"+str(Path(folder)/name)+"\n\n"+"\n".join(self._origin(n)
                    for n in range(len(view["reports"]))),token=self._destination[3])
        self.owner.picker.request("folder","选择日志导出目录",chosen)

    def confirmed(self,token):
        destination,self._destination = self._destination,None
        if (destination and self._allowed() and destination[0] is self._view and token==destination[3]):
            self._start("export",folder=destination[1],filename=destination[2],reports=self._view["reports"],
                        sources=[item.get("original",item["source"]) for item in self._view["origins"]])
