"""Account-checked, page-bound background work shared by configuration diagnostics."""
from uuid import uuid4
from threading import Event

from PySide6.QtCore import QObject, Property, QRunnable, QThreadPool, Signal, Slot

import desktop_account
from operations import TRACKED
import path_review as paths
import network_review as network

MODE=9
IDLE="配置诊断 · 按 F5 重新核对当前范围"
READING="正在核对用户和系统 PATH…"
CHECKING="正在核对原值和恢复条件…"
READY="只读取已保存的 PATH。已打开的程序可能仍使用旧值。"
ERROR="无法完成核对，请刷新后重试。"


class Response(QObject):
    finished=Signal(str,object,str)


class Task(QRunnable):
    def __init__(self,action,sid,callback,args,write):
        super().__init__()
        self.action,self.sid=action,sid
        self.callback,self.args=callback,args
        self.write=write
        self.token=uuid4().hex
        self.cancelled=Event()
        self.signals=Response()

    def run(self):
        outcome,error=None,""
        try:
            desktop_account.require_account(self.sid)
            if self.cancelled.is_set():
                return
            outcome=self.callback(self.sid,*self.args)
        except (paths.Issue,network.Issue) as exc:
            error=str(exc)
        except Exception as exc:
            error=desktop_account.BLOCKED if str(exc)==desktop_account.BLOCKED else ERROR
        self.signals.finished.emit(self.token,outcome,error)


class Section(QObject):
    changed=Signal()
    resetSearch=Signal()

    def __init__(self,parent,key):
        super().__init__(parent)
        self.manager=parent
        self.b=parent.b
        self.sid=self.b._session.process
        self.key=key
        self.job=None
        self.message=""
        self.warning=False

    def current(self):
        return self.b.page==7 and self.b.maintenanceMode==MODE and self.manager.current==self.key

    def available(self):
        b=self.b
        return (self.current() and not b.busy and not b._pending and not self.job
                and not b._picker.active and not b._uninstall_queue.running
                and not b.entryReview.active and not b.sources.packages.active)

    @property
    def writing(self):
        return self.job.write if self.job else ""

    @Property(bool,notify=changed)
    def loading(self):
        return bool(self.job)

    # PySide requires a property's notify signal to be declared on the same
    # meta-object. Derive the data, not the Property, in each section.
    @Property("QVariantMap",notify=changed)
    def info(self):
        return self._info()

    def forget(self):
        if self.writing:
            return
        if self.job:
            self.job.cancelled.set()
        self.job=None
        self.message=""
        self.warning=False
        self.clear()
        self.changed.emit()
        self.resetSearch.emit()

    def start(self,action,title,callback,*args,write=""):
        if not self.available():
            return False
        if not self.b._account_ok("configuration-tools",{}):
            self.forget()
            return False
        task=self.job=Task(action,self.sid,callback,args,write)
        self.message=title
        self.warning=False
        if write:
            self.b._busy=True
            self.b._status=title
            self.b.changed.emit()
        self.changed.emit()
        task.signals.finished.connect(self.finished)
        QThreadPool.globalInstance().start(task)
        return True

    @Slot(str,object,str)
    def finished(self,token,result,error):
        if self.job is None or token!=self.job.token:
            return
        task,self.job=self.job,None
        if task.write:
            self.b._busy=False
            self.b._status=self.b._context_status()
            self.b.changed.emit()
        if not self.current() or not self.b._account_ok("configuration-tools",{}):
            self.forget()
            return
        self.receive(task,result,error)
        self.changed.emit()


def _save(sid,journal,plan):
    message=paths.commit(sid,journal,plan)
    try:
        return message,paths.collect(sid)
    except (OSError,ValueError):
        return message,None


class PathReview(Section):
    def __init__(self,parent):
        super().__init__(parent,"path")
        self.clear()

    def clear(self):
        self.snapshot=None
        self.plan=None
        self.system=False
        self.issues=False
        self.query=""
        self.selected=""
        self.rows=[]
        self.all_rows=[]

    def refresh(self):
        if self.available():
            self.clear()
            self.resetSearch.emit()
            self.start("load",READING,paths.collect)

    def _filter(self):
        words=self.query.casefold().split()
        self.rows=[row for row in self.all_rows if row["system"]==self.system
                   and (not self.issues or row["repeat"] or row["state"]!=paths.AVAILABLE)
                   and all(word in (row["raw"]+" "+row["expanded"]).casefold() for word in words)]
        if not any(r["key"]==self.selected for r in self.rows):
            self.selected=self.rows[0]["key"] if self.rows else ""

    def receive(self,task,result,error):
        self.plan=None
        self.warning=bool(error)
        self.message=error
        if error:
            if task.write or error==paths.CHANGED:
                self.clear()
                self.resetSearch.emit()
            return
        if task.action in ("preview","undo"):
            self.plan=result
            self.message="请核对当前账户、条目和原始位置。"
            return
        if task.write:
            self.message,result=result
            self.warning=self.message==paths.NOTIFY
        if result is None:
            self.clear()
            self.resetSearch.emit()
            self.warning=True
            self.message=paths.UNCONFIRMED
            return
        self.snapshot=result
        self.all_rows=[r.view() for r in result.rows]
        self._filter()
        if result.partial:
            self.warning=True
            self.message=paths.PARTIAL
        elif not self.message:
            self.message=READY

    def _info(self):
        plan=self.plan
        user=self.snapshot.user if self.snapshot else None
        machine=self.snapshot.system if self.snapshot else None
        value=machine if self.system else user
        original=plan.before.split(";") if plan else []
        rows=self.rows
        selected=next((row for row in rows if row["key"]==self.selected),{})
        if plan:
            # Show the original order for both directions. A restore must never
            # highlight an unrelated current row just because indices shifted.
            rows=[dict(row) for row in self.all_rows if not row["system"]]
            if plan.restore:
                rows.insert(plan.index,dict(rows[plan.first]))
            for number,row in enumerate(rows):
                row.update(key="p"+str(number),number=number+1,canRemove=False,repeat=0,
                           state=(("将恢复" if plan.restore else "待移除") if number==plan.index
                                  else "原位保留" if number==plan.first else "保持不变"))
            selected=rows[plan.index]
        return dict(rows=rows,system=self.system,issues=self.issues,ready=bool(self.snapshot),
                    selected=selected,
                    count=len(user.parts) if user else 0,systemCount=len(machine.parts) if machine else 0,
                    available=bool(self.snapshot and not self.snapshot.partial),
                    kind=("REG_SZ" if value.kind==1 else "REG_EXPAND_SZ") if value and value.kind else "",
                    message=self.message,warning=self.warning,review=bool(plan),
                    preview={} if not plan else dict(restore=plan.restore,number=plan.index+1,
                           original=original[plan.index],first=plan.first+1,backup=plan.backup,
                           oldCount=len(plan.current.parts),newCount=len(plan.desired.split(";"))))

    @Slot(bool)
    def scope(self,system):
        if self.available() and not self.plan and self.system!=system:
            self.system=system
            self._filter()
            self.changed.emit()

    @Slot(str,bool)
    def filter(self,query,issues):
        if self.available() and not self.plan:
            self.query=query[:256]
            self.issues=issues
            self._filter()
            self.changed.emit()

    @Slot(str)
    def select(self,key):
        if self.available() and not self.plan and any(key==r["key"] for r in self.rows):
            self.selected=key
            self.changed.emit()

    @Slot(bool)
    def preview(self,restore):
        if not self.available() or self.plan or self.system or not self.snapshot or self.snapshot.partial:
            return
        if restore:
            self.start("undo",CHECKING,paths.recovery,self.b._journal,self.snapshot)
        elif any(row["key"]==self.selected and row["canRemove"] for row in self.rows):
            self.start("preview",CHECKING,paths.preview,self.snapshot,self.selected)

    @Slot(bool)
    def confirm(self,yes):
        if self.job or not self.plan:
            return
        plan,self.plan=self.plan,None
        self.message=READY
        self.warning=False
        if yes and self.available() and not self.system and plan.current==self.snapshot.user:
            title=TRACKED[plan.action]
            if self.start("apply",title,_save,self.b._journal,plan,write=title):
                return
        self.changed.emit()

    @Slot()
    def properties(self):
        if not self.plan and self.available():
            try:
                paths.properties(self.sid)
            except (OSError,ValueError):
                self.message=paths.OPEN_ERROR
                self.warning=True
                self.changed.emit()


NET_IDLE="仅读取本机接口。接口已连接不代表可以访问互联网。"
NET_PART="部分网卡信息未完整读取。缺失的属性不代表功能已关闭。"
DNS_IDLE="仅使用 Windows 当前解析器。结果可能来自 Hosts、缓存或 DNS 服务器。"
DNS_REVIEW="确认后 Windows 会解析上方域名，可能向已配置的 DNS 服务器发送请求。"
ECHO_REVIEW="确认后系统会解析上方域名，并最多向一个合适的公网地址发送一次 ICMP 回显请求。"
CLEAR_REVIEW="将请求 Windows 刷新本机 DNS 解析缓存，影响其他应用的后续查询。无法撤回，不改 Hosts 或 DNS 设置。"
DNS_SKIP="没有适合进行延迟测试的完整公网结果，已保留解析信息。"
DNS_UNAVAILABLE="未收到有效回包。目标或网络策略可能不允许 ICMP，这一结果无法判断是否断网。"


class Network(Section):
    def __init__(self,parent):
        super().__init__(parent,"network")
        self.clear()

    def clear(self):
        self.adapters=[]
        self.index=-1
        self.ready=False
        self.revealed=False
        self.detail="adapters"
        self.target=""
        self.plan=None
        self.report={}

    def _info(self):
        mode,host=(self.plan or ("",""))
        return dict(items=self.adapters,detail=self.detail,target=self.target,report=self.report,
                    current=self.adapters[self.index] if 0<=self.index<len(self.adapters) else {},
                    ready=self.ready,visible=self.revealed,index=self.index,warning=self.warning,
                    message=self.message,plan=mode,host=host)

    def refresh(self):
        if not self.available():
            return
        self.plan=None
        self.report={}
        self.revealed=False
        self.warning=False
        if self.detail=="lookup":
            # A refresh never sends a query or repeats a cache change.
            self.message=DNS_IDLE
            self.changed.emit()
            return
        self.adapters=[]
        self.ready=False
        self.index=-1
        self.start("adapters","正在读取本机网卡…",network.adapters)

    def receive(self,task,result,error):
        self.warning=bool(error)
        self.message=error
        if error:
            return
        if task.action=="adapters":
            self.adapters=result["items"]
            self.ready=True
            self.index=0 if self.adapters else -1
            self.warning=result["partial"]
            self.message=NET_PART if self.warning else NET_IDLE
        elif task.action=="lookup":
            self.report=result
            self.message=DNS_IDLE
            self.warning=result["lookup"]!="ok" or result["echo"] not in ("ok","off") or result["limited"]
            if result["lookup"]!="ok":
                self.message="当前没有可用解析结果，请检查域名和系统网络设置。"
            elif result["limited"]:
                self.message="仅显示前 16 个地址，已跳过延迟测试。"
            elif result["echo"]=="skipped":
                self.message=DNS_SKIP
            elif result["echo"] in ("timeout","unavailable"):
                self.message=DNS_UNAVAILABLE
        elif task.action==network.CLEAR:
            self.message=result
            self.report={}

    @Slot(str)
    def show(self,detail):
        if detail in ("adapters","lookup") and self.available() and detail!=self.detail and not self.plan:
            self.detail=detail
            self.target=""
            self.resetSearch.emit()
            self.refresh()

    @Slot(int)
    def select(self,index):
        if self.available() and self.detail=="adapters" and 0<=index<len(self.adapters):
            self.index=index
            self.revealed=False
            self.changed.emit()

    @Slot()
    def reveal(self):
        if self.available() and self.detail=="adapters" and self.index>=0:
            self.revealed=not self.revealed
            self.changed.emit()

    @Slot(str)
    def edit(self,value):
        if self.available() and self.detail=="lookup" and self.target!=value:
            self.target=value[:254]
            self.report={}
            self.plan=None
            self.warning=False
            self.message=DNS_IDLE
            self.changed.emit()

    @Slot(str)
    def preview(self,mode):
        if self.detail!="lookup" or self.plan or not self.available() or mode not in ("resolve","echo","clear"):
            return
        self.warning=False
        try:
            self.plan=(mode,network.normalize(self.target) if mode!="clear" else "")
            self.message={"resolve":DNS_REVIEW,"echo":ECHO_REVIEW,"clear":CLEAR_REVIEW}[mode]
        except network.Issue as exc:
            self.message=str(exc)
            self.warning=True
        self.changed.emit()

    @Slot(bool)
    def confirm(self,yes):
        if self.detail!="lookup" or not self.plan or self.job:
            return
        (mode,host),self.plan=self.plan,None
        if not yes or not self.available():
            self.message=DNS_IDLE
            self.changed.emit()
            return
        if mode=="clear":
            self.start(network.CLEAR,TRACKED[network.CLEAR],network.clear,self.b._journal,write=TRACKED[network.CLEAR])
        elif host==network.normalize(self.target):
            self.report={}
            self.start("lookup","正在等待 Windows 解析结果…",network.lookup,host,mode=="echo")

    @Slot()
    def settings(self):
        if self.plan or not self.available():
            return
        try:
            network.settings(self.sid)
        except (OSError,ValueError):
            self.message=network.SETTINGS_ERROR
            self.warning=True
            self.changed.emit()


class ConfigurationTools(QObject):
    changed=Signal()

    def __init__(self,backend):
        super().__init__(backend)
        self.b=backend
        self.key="path"
        self.sections={"path":PathReview(self),"network":Network(self)}

    @Property(QObject,constant=True)
    def paths(self):
        return self.sections["path"]

    @Property(QObject,constant=True)
    def network(self):
        return self.sections["network"]

    @Property(str,notify=changed)
    def current(self):
        return self.key

    @Property(QObject,notify=changed)
    def active(self):
        return self.sections[self.key]

    @property
    def writing(self):
        return self.active.writing

    def forget(self):
        self.active.forget()

    @Slot()
    def refresh(self):
        self.active.refresh()

    @Slot(str)
    def open(self,key):
        lookup=key=="lookup"
        if lookup:
            key="network"
        if (key not in self.sections or self.b.busy or self.b._pending or self.b._picker.active
                or self.b._uninstall_queue.running or self.b.entryReview.active or self.b.sources.packages.active):
            return
        if not self.active.current():
            self.b.openMaintenance(MODE)
        if not self.active.current():
            return
        if self.key!=key:
            self.forget()
            self.key=key
            self.changed.emit()
        if key=="network" and self.active.detail!=("lookup" if lookup else "adapters"):
            self.active.show("lookup" if lookup else "adapters")
            return
        self.refresh()
