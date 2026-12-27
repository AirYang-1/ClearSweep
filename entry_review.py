"""An explicit, account-bound review for user-facing Windows app entries."""
from dataclasses import dataclass
from uuid import uuid4
from pathlib import Path

from PySide6.QtCore import QObject, Property, QRunnable, QThreadPool, Signal, Slot

import desktop_account
import desktop_entries as desktop
from bridge_client import invoke
import entry_targets as targets
import startup_entries as startup
from operations import TRACKED

LISTING="正在核对入口与标准安装目录…"
REVIEWING="正在复核本机签名、目标和同名入口…"
EMPTY="未找到支持的标准安装位置。可在 Windows 中管理其他启动应用。"
PROMPT="选择程序后可添加备注。只创建当前账户可见的启动快捷方式。"
ASK="下次登录时 Windows 会尝试打开该应用。请确认目标和账户。"
RENAME="只调整快捷方式名称，原目标不变。可在启动管理中备份并禁用。"
FAILED="无法记录本次操作，未修改入口。"
UNRECORDED="未能保存结果，操作记录保留为待核对。请刷新入口状态。"
MENU_HINT="给指定应用添加桌面空白处的右键入口，可选填备注。"
ALIAS_HINT="按 Win+R 输入别名即可打开应用。保留 cs- 前缀以减少重名。"
WITHDRAW="仅撤回本账户创建的这一条入口。程序文件不受影响。"
DESKTOP_EMPTY="未发现适用的本机程序或可撤回的入口。"
ADD="请核对应用、发布者、入口名称和登记位置。只添加当前用户入口。"


def _current():
    result=invoke("startup")
    return startup.inventory(result["items"],not result.get("warnings"))


def _error(exc):
    if isinstance(exc,targets.Issue):
        return str(exc)
    if isinstance(exc,PermissionError) and str(exc)==desktop_account.BLOCKED:
        return desktop_account.BLOCKED
    if str(exc) in (targets.NO_ACCESS,targets.CHANGED,targets.SCOPE,startup.CONFLICT):
        return str(exc)
    return targets.NO_ACCESS


@dataclass(frozen=True)
class Result:
    value: object=None
    message: str=""
    failed: bool=False
    modified: bool=False


class Signals(QObject):
    done=Signal(str,object)


class Job(QRunnable):
    def __init__(self,sid,journal,action,key,note,plan,mode="startup",item=None):
        super().__init__()
        self.token=uuid4().hex
        self.signals=Signals()
        self.sid=sid
        self.action=action
        self.key=key
        self.note=note
        self.plan=plan
        self.journal=journal
        self.mode=mode
        self.item=item

    def save(self,rows):
        plan=self.plan
        if (self.key!=plan.app.key or self.note!=plan.label or self.mode!=getattr(plan,"mode","startup")
                or (self.mode in desktop.MODES and self.item!=plan.item)):
            raise targets.Issue(targets.CHANGED)
        data=dict(name=targets.PROGRAMS[self.key].title,source=str(plan.app.path),
                  location=str(plan.destination))
        try:
            doc=self.journal.start(plan.action,{},data,"")
        except (ValueError,OSError):
            return Result(message=FAILED,failed=True)
        try:
            msg=(desktop.commit(plan,self.sid) if self.mode in desktop.MODES
                 else startup.commit(plan,self.journal.root.parent,self.sid,rows))
            result=Result(plan,msg,modified=True)
        except Exception as error:
            msg=_error(error)
            result=Result(message=msg,failed=True,modified=msg in (startup.UNKNOWN,desktop.UNKNOWN))
        try:
            self.journal.complete(doc,dict(message=msg,unverified=result.failed and result.modified),
                                  msg if result.failed else "")
        except (ValueError,OSError):
            return Result(message=UNRECORDED,failed=True,modified=True)
        return result

    def run(self):
        try:
            targets.guard(self.sid)
            shell=self.mode in desktop.MODES
            rows=() if shell else _current()
            if self.action=="list":
                result=Result(desktop.collect(self.mode,self.sid) if shell else startup.collect(self.sid,rows))
            elif self.action=="preview":
                result=Result(desktop.preview(self.mode,self.key,self.note,self.sid,self.item) if shell else
                              startup.preview(self.key,self.note,self.sid,rows))
            elif self.action=="save" and self.plan:
                result=self.save(rows)
            else:
                raise targets.Issue(targets.CHANGED)
        except Exception as exc:
            result=Result(message=_error(exc),failed=True)
        self.signals.done.emit(self.token,result)


class EntryReview(QObject):
    changed=Signal()
    presented=Signal()
    focused=Signal()

    def __init__(self,backend):
        super().__init__(backend)
        self.b=backend
        self.sid=backend._session.process
        self._active=False
        self._job=None
        self._focus=None
        self._mode="startup"
        self._clear()

    def _clear(self):
        self._rows=[]
        self._selected=None
        self._plan=None
        self._saved=None
        self._note=""
        self._message=""
        self._warning=False
        self._dirty=False

    @Property(bool,notify=changed)
    def active(self):
        return self._active

    @property
    def writing(self):
        if self._job and self._job.action=="save":
            return TRACKED[self._job.plan.action]
        return ""

    def _available(self):
        b=self.b
        return (not b._pending and not b.busy and not b._picker.active and not b._uninstall_queue.running
                and not b.sources.packages.active and not self._job and b._account_ok("app-entries",{}))

    @Property("QVariantMap",notify=changed)
    def info(self):
        item=self._selected
        plan=self._plan or self._saved
        shell=self._mode in desktop.MODES
        label=""
        if shell and item and not item.reason:
            try:
                label=desktop.name(self._mode,item.app.key,self._note)
            except targets.Issue:
                pass
        return dict(loading=bool(self._job),saving=bool(self.writing),note=self._note,message=self._message,
                    mode=self._mode,desktop=shell,alias=self._mode==desktop.ALIAS,entryName=label,
                    remove=bool(shell and item and item.ownership),
                    warning=self._warning,review=bool(self._plan),saved=bool(self._saved),
                    rows=[dict(key=r.app.key,title=r.app.title,reason=r.reason,managed=bool(r.ownership)) for r in self._rows],
                    key=item.app.key if item else "",title=item.app.title if item else "",
                    path=str(item.app.path) if item and item.app.path else "",reason=item.reason if item else "",
                    before=str(item.before) if item and item.before else "",
                    edit=bool(item and item.ownership),
                    destination=str(plan.destination) if plan else "",
                    publisher=plan.app.publisher if plan else "",digest=plan.app.digest if plan else "")

    @Slot()
    def show(self):
        self._open("startup")

    @Slot(str)
    def showDesktop(self,mode):
        if mode in desktop.MODES:
            self._open(mode)

    def _open(self,mode):
        if self._active or not self._available():
            return
        self._mode=mode
        self._clear()
        self._active=True
        self._start("list",LISTING)
        self.presented.emit()

    @Slot(str)
    def switchDesktop(self,mode):
        if (self._active and self._mode in desktop.MODES and mode in desktop.MODES
                and mode!=self._mode and not self._plan and not self._saved and self._available()):
            self._mode=mode
            self.reload()

    @Slot()
    def terminal(self):
        if (self._active and self._mode in desktop.MODES and not self._plan and not self._saved
                and self._available()):
            try:
                desktop.terminal(self.sid)
            except (ValueError,OSError) as exc:
                self._message=_error(exc)
                self._warning=True
                self.changed.emit()

    def _prompt(self):
        if self._mode not in desktop.MODES:
            return PROMPT
        if self._selected and self._selected.ownership:
            return WITHDRAW
        return ALIAS_HINT if self._mode==desktop.ALIAS else MENU_HINT

    @Slot()
    def dismiss(self):
        if not self._active or self.writing:
            return
        dirty=self._dirty
        result=self._saved
        self._active=False
        self._job=None
        self._clear()
        self.changed.emit()
        if dirty and self._mode=="startup":
            self.b._startup_loaded=False
            self.b._origins=None
            if result:
                self._focus=result.destination
                self.b.setStartupBackups(False)
                self.b.navigate(2)
            else:
                self.b._load_startup_if_needed()

    def focus(self,rows):
        dest,self._focus=self._focus,None
        if dest and self.b.page==2 and not self.b.startupBackups:
            self.focused.emit()
            return next((i for i,row in enumerate(rows) if row.get("kind")=="File" and not row.get("disabled")
                         and row.get("account")==self.sid and row.get("path") and Path(row["path"])==dest),-1)
        return None

    @Slot(str)
    def select(self,key):
        if not self._active or self._job or self._plan or self._saved:
            return
        item=next((r for r in self._rows if r.app.key==key),None)
        if item:
            self._selected=item
            self._note=item.note
            self._message=item.reason or self._prompt()
            self._warning=bool(item.reason)
            self.changed.emit()

    @Slot(str)
    def edit(self,note):
        if (self._active and self._selected and not self._job and not self._saved and note!=self._note
                and not (self._mode in desktop.MODES and self._selected.ownership)):
            self._note=note
            self._plan=None
            self._message=self._selected.reason or self._prompt()
            self._warning=bool(self._selected.reason)
            self.changed.emit()

    @Slot()
    def reload(self):
        if self._active and not self._saved and not self._plan and self._available():
            self._rows=[]
            self._selected=None
            self._note=""
            self._start("list",LISTING)

    @Slot()
    def preview(self):
        if (self._active and self._selected and not self._selected.reason
                and not self._saved and not self._plan and self._available()):
            self._start("preview",REVIEWING)

    @Slot(bool)
    def confirm(self,yes):
        if not self._active or not self._plan or self._job:
            return
        if not yes or not self._available():
            self._plan=None
            self._message=self._prompt()
            self.changed.emit()
            return
        self._start("save",TRACKED[self._plan.action])

    @Slot()
    def settings(self):
        if self._active and self._mode=="startup" and self._available() and not self._plan:
            self.b.openSystemTool(3)

    def _start(self,action,label):
        job=self._job=Job(self.sid,self.b._journal,action,self._selected.app.key if self._selected else "",
                          self._note,self._plan,self._mode,self._selected)
        self._message=label
        self._warning=False
        self.changed.emit()
        if action=="save":
            self.b.changed.emit()
        job.signals.done.connect(self._finished)
        QThreadPool.globalInstance().start(job)

    @Slot(str,object)
    def _finished(self,token,result):
        if not self._job or self._job.token!=token or not self._active:
            return
        job,self._job=self._job,None
        self._dirty|=result.modified
        self._plan=None
        self._message=result.message
        self._warning=result.failed
        if job.action=="save":
            self.b.changed.emit()
        if not self.b._account_ok("app-entries",{}):
            self.dismiss()
            return
        if result.failed:
            if result.modified:
                self._selected=None
                self._rows=[]
        elif job.action=="list":
            self._rows=result.value
            if self._rows:
                self.select(next((r for r in self._rows if not r.reason),self._rows[0]).app.key)
                return
            self._message=DESKTOP_EMPTY if self._mode in desktop.MODES else EMPTY
        elif job.action=="preview":
            plan=result.value
            if plan.item!=self._selected or plan.label!=self._note:
                self._warning=True
                self._message=targets.CHANGED
            else:
                self._plan=plan
                self._message=((WITHDRAW if plan.item.ownership else ADD) if self._mode in desktop.MODES else
                               (RENAME if plan.item.before else ASK))
        else:
            self._saved=result.value
        self.changed.emit()
