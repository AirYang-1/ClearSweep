"""Explicit, interruptible setup steps. Each download and launch is a separate user action."""
from dataclasses import dataclass
from threading import Event
from uuid import uuid4

from PySide6.QtCore import QObject, Property, QRunnable, QThreadPool, Signal, Slot

import desktop_account
import package_source as packages
from source_catalog import BY_ID

CHECK="package-lookup"
CHECK_LABEL="核对安装包"
DOWNLOAD_LABEL="获取并核对安装包"
OPEN_LABEL="打开已核验的安装程序"
STOPPING="正在停止，请等待当前请求返回…"
REVIEW="核对时只向 GitHub 请求此项目的正式发布信息。不会发送软件清单。"
REQUEST="请核对版本、大小、发布者和本机路径。点击后只下载或复核同名文件。"
CONFIRM="将重新验证文件，再用 Windows 打开官方安装程序。安装程序可能请求管理员权限。请在安装窗口逐步确认。"
FAILED_FOLDER="无法打开安装包目录，请检查目录是否存在。"
TITLES={CHECK:CHECK_LABEL,packages.DOWNLOAD:DOWNLOAD_LABEL,packages.OPEN:OPEN_LABEL}


class Signals(QObject):
    progress=Signal(str,str,int)
    done=Signal(str,object)


@dataclass(frozen=True)
class Outcome:
    message: str
    value: object=None
    warning: bool=False
    cancelled: bool=False


class Task(QRunnable):
    def __init__(self,key,action,sid,journal,value):
        super().__init__()
        self.key=key
        self.action=action
        self.sid=sid
        self.journal=journal
        self.value=value
        self.token=uuid4().hex
        self.stop=Event()
        self.signals=Signals()

    def _step(self):
        if self.action==CHECK:
            return Outcome(REQUEST,packages.lookup(self.key,self.sid,self.stop))
        root=self.journal.root.parent
        pkg=self.value if self.action==packages.DOWNLOAD else self.value.pkg
        if pkg.key!=self.key:
            raise packages.Problem(packages.CHANGED)
        pkg.validate()
        desktop_account.require_account(self.sid)
        target=dict(name=BY_ID[self.key].title,version=pkg.version,source=pkg.url,
                    location=str(pkg.destination(root)))
        try:
            record=self.journal.start(self.action,{},target,"")
        except (ValueError,OSError):
            raise packages.Problem(packages.UNSAVED) from None
        try:
            if self.action==packages.DOWNLOAD:
                def progress(stage,count):
                    self.signals.progress.emit(self.token,stage,count)
                receipt=packages.download(pkg,root,self.sid,self.stop,progress)
                output=Outcome(packages.READY,receipt)
            else:
                packages.launch(self.value,root,self.sid,self.stop)
                output=Outcome(packages.HANDOFF,self.value)
        except Exception as error:
            output=self._failure(error)
        try:
            self.journal.complete(record,dict(message=output.message,cancelled=output.cancelled),
                                  output.message if output.warning else "")
        except (ValueError,OSError):
            return Outcome(packages.UNKNOWN,warning=True)
        return output

    def _failure(self,error):
        message=packages.UNAVAILABLE if self.action==CHECK else packages.LOCATION
        if isinstance(error,packages.Problem):
            message=str(error)
        elif isinstance(error,PermissionError) and str(error)==desktop_account.BLOCKED:
            message=desktop_account.BLOCKED
        cancelled=message in (packages.STOPPED,packages.CANCELLED)
        return Outcome(message,warning=not cancelled,cancelled=cancelled)

    def run(self):
        try:
            output=self._step()
        except Exception as error:
            output=self._failure(error)
        self.signals.done.emit(self.token,output)


class PackageReview(QObject):
    changed=Signal()
    presented=Signal()

    def __init__(self,service):
        super().__init__(service)
        self.service=service
        self.backend=service.backend
        self.sid=service.sid
        self._job=None
        self._active=False
        self._batch=False
        self._list=()
        self._position=0
        self._saved=None
        self._checked={}
        self._sent=set()
        self._reset()

    def _reset(self):
        self._warning=False
        self._count=0
        self._stage=""
        self._phase="idle"
        self._offer=None
        self._receipt=None
        self._message=""

    @property
    def key(self):
        return self._list[self._position] if self._list else ""

    @property
    def running(self):
        return TITLES[self._job.action] if self._job else ""

    @Property(bool,notify=changed)
    def active(self):
        return self._active

    @Property(bool,notify=changed)
    def resumable(self):
        return bool(self._saved and self._saved[0]==tuple(self.service.plan))

    @Property("QStringList",constant=True)
    def supported(self):
        return list(packages.PROJECTS)

    def _permitted(self):
        return (self._active and not self._job and self.service.allowed()
                and (not self._batch or self._list==tuple(self.service.plan)))

    def _select(self):
        self._reset()
        if self.key not in packages.PROJECTS:
            self._message=packages.OFFICIAL
        elif not packages.compatible():
            self._message=packages.UNSUPPORTED
            self._warning=True
        else:
            self._message=REVIEW
            cached=self._checked.get(self.key)
            if cached:
                try:
                    cached.pkg.validate()
                except packages.Problem:
                    self._checked.pop(self.key,None)
                else:
                    self._offer=cached.pkg
                    self._receipt=cached
                    self._phase="sent" if cached in self._sent else "verified"
                    self._message=packages.HANDOFF if self._phase=="sent" else packages.READY
        self.changed.emit()

    @Property("QVariantMap",notify=changed)
    def info(self):
        pkg=self._offer
        product=BY_ID.get(self.key)
        origin=packages.PROJECTS.get(self.key)
        return dict(active=self.active,mode=self._phase,batch=self._batch,
                    busy=bool(self._job),stopping=bool(self._job and self._job.stop.is_set()),
                    interruptible=bool(self._job and self._job.action!=packages.OPEN),
                    supported=bool(origin and packages.compatible()),key=self.key,
                    title=product.title if product else "",host=product.card()["host"] if product else "",
                    position=self._position,total=len(self._list),message=self._message,warning=self._warning,
                    stage=self._stage,count=self._count,repo=origin.repo if origin else "",
                    publisher=origin.publisher if origin else "",name=pkg.name if pkg else "",
                    version=pkg.version if pkg else "",url=pkg.url if pkg else "",size=pkg.size if pkg else 0,
                    digest=pkg.digest if pkg else "",fingerprint=self._receipt.fingerprint if self._receipt else "",
                    location=str(pkg.destination(self.backend._journal.root.parent)) if pkg else "")

    @Slot(str)
    def present(self,key):
        if self.active or self._job or not self.service._ready() or self.service.info["pending"]:
            return
        if key:
            if not self.service.accessible(key) or key not in packages.PROJECTS:
                return
            self._batch=False
            self._list=(key,)
            self._position=0
        elif self.service.mode=="setup" and self.service.plan:
            self._batch=True
            self._list=tuple(self.service.plan)
            self._position=self._saved[1] if self.resumable else 0
        else:
            return
        self._active=True
        self._select()
        self.presented.emit()

    @Slot(int)
    def move(self,step):
        after=self._position+step
        if (self._permitted() and self._batch and step in (-1,1) and 0<=after<len(self._list)
                and self._phase!="confirm"):
            self._position=after
            self._select()

    @Slot()
    def pause(self):
        if not self.active or self._job:
            return
        if self._batch:
            self._saved=(self._list,self._position)
        self._active=False
        self._list=()
        self._batch=False
        self._position=0
        self._reset()
        self.changed.emit()

    def plan_changed(self):
        if self._saved and not self.resumable:
            self._saved=None
            self.changed.emit()

    @Slot()
    def website(self):
        if self._permitted() and self._phase!="confirm" and self.service.accessible(self.key):
            if not self.service.visit(self.key):
                self._message="无法打开此官网，请核对浏览器设置。"
                self._warning=True
                self.changed.emit()

    @Slot()
    def folder(self):
        if self._permitted() and self._offer and self._phase!="confirm":
            try:
                packages.open_folder(self._offer,self.backend._journal.root.parent,self.sid)
            except (OSError,ValueError):
                self._message=FAILED_FOLDER
                self._warning=True
                self.changed.emit()

    @Slot()
    def check(self):
        if (not self._permitted() or self.key not in packages.PROJECTS
                or self._phase=="confirm" or not packages.compatible()):
            return
        self._checked.pop(self.key,None)
        self._reset()
        self._start(CHECK,None,packages.CHECK)

    @Slot()
    def download(self):
        if self._permitted() and self._phase=="preview" and self._offer:
            self._start(packages.DOWNLOAD,self._offer,packages.TRANSFER)

    @Slot()
    def askOpen(self):
        if self._permitted() and self._phase=="verified" and self._receipt:
            self._warning=False
            self._message=CONFIRM
            self._phase="confirm"
            self.changed.emit()

    @Slot(bool)
    def acceptOpen(self,yes):
        if self._phase!="confirm" or not self._receipt or self._job:
            return
        self._phase="verified"
        self._message=packages.READY
        if not yes or not self._permitted():
            self.changed.emit()
            return
        self._start(packages.OPEN,self._receipt,packages.AGAIN)

    def _start(self,action,value,stage):
        job=self._job=Task(self.key,action,self.sid,self.backend._journal,value)
        self._stage=stage
        self._warning=False
        self._message=""
        self._count=0
        self.changed.emit()
        self.backend.changed.emit()
        job.signals.progress.connect(self._progress)
        job.signals.done.connect(self._done)
        QThreadPool.globalInstance().start(job)

    @Slot()
    def stop(self):
        if self._job and self._job.action!=packages.OPEN:
            self._job.stop.set()
            self._stage=STOPPING
            self.changed.emit()

    def shutdown(self):
        if self._job:
            self._job.stop.set()

    @Slot(str,str,int)
    def _progress(self,token,stage,count):
        if self._job and self._job.token==token and not self._job.stop.is_set():
            self._stage=stage
            self._count=count
            self.changed.emit()

    @Slot(str,object)
    def _done(self,token,out):
        job=self._job
        if not job or token!=job.token:
            return
        self._job=None
        self._stage=""
        self._count=0
        self._checked.pop(job.key,None)
        self.backend.changed.emit()
        if not self._permitted() or self.key!=job.key:
            self.pause()
            return
        if job.action==CHECK and job.stop.is_set():
            out=Outcome(packages.STOPPED,cancelled=True)
        self._message=out.message
        self._warning=out.warning
        self._receipt=None
        if out.warning or out.cancelled:
            self._phase="error" if out.warning else "paused"
        elif job.action==CHECK:
            self._offer=out.value
            self._phase="preview"
        else:
            self._receipt=out.value
            self._checked[job.key]=out.value
            if job.action==packages.OPEN:
                self._sent.add(out.value)
            self._phase="sent" if job.action==packages.OPEN else "verified"
        self.changed.emit()
