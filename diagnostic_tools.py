"""Account-checked, page-bound background work shared by configuration diagnostics."""
from uuid import uuid4
from threading import Event

from PySide6.QtCore import QObject, Property, QRunnable, QThreadPool, Signal, Slot

import desktop_account
from operations import TRACKED
import path_review as paths
import network_review as network
import hosts_review as hosts
import privacy_policy as policy
import repair_guides as repairs
import windows_tools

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
        except (paths.Issue,network.Issue,hosts.Issue) as exc:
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


HOSTS_IDLE="同名多地址可能是正常配置。仅可暂停仍有相同有效副本的简单重复行。"
HOSTS_BACKUPS="备份按当前账户保存在本机。按行号对照，最多显示前 100 处差异。"
HOSTS_PREVIEW={hosts.BACKUP:"备份完整原文，使用当前 Windows 账户保护。不会修改系统文件。",
               hosts.PAUSE:"先备份当前文件，再申请管理员权限，仅在重复行前加注释标记。",
               hosts.RESUME:"先备份当前文件，再申请管理员权限。仅移除本次暂停标记，恢复备份原文。"}


def _hosts_save(sid,journal,plan):
    message=hosts.commit(sid,journal,plan)
    try:
        return message,hosts.collect(sid,journal)
    except (OSError,ValueError):
        return message,None


class Hosts(Section):
    PAGE=100

    def __init__(self,parent):
        super().__init__(parent,"hosts")
        self.clear()

    def clear(self):
        self.snapshot=None
        self.rows=[]
        self.problems=[]
        self.labels=[]
        self.filtered=[]
        self.partial=False
        self.mode="all"
        self.query=""
        self.offset=self.index=0
        self.comparison={}
        self.plan=self.undo=None

    def idle(self):
        self.warning=self.mode=="backups" and self.partial
        self.message=(hosts.PARTIAL if self.warning else HOSTS_BACKUPS) if self.mode=="backups" else HOSTS_IDLE

    def _info(self):
        rows=self.filtered[self.offset:self.offset+self.PAGE]
        active=self.selected()
        plan=self.plan
        preview={}
        if plan:
            preview=dict(action=plan.action,number=plan.number,first=plan.first,
                         old=self.rows[plan.number-1]["text"] if plan.number else "",
                         new=hosts._lines(plan.desired)[plan.number-1] if plan.number else "")
        return dict(mode=self.mode,rows=[dict(r,text=r["text"][:250]) for r in rows],row=active,
                    count=len(self.rows),issues=len(self.problems),backups=len(self.labels),
                    number=self.offset//self.PAGE+1,pages=(len(self.filtered)+self.PAGE-1)//self.PAGE,
                    selected=self.index-self.offset,ready=self.snapshot is not None,comparison=self.comparison,
                    undo=self.undo is not None,plan=preview,message=self.message,warning=self.warning)

    def selected(self):
        return self.filtered[self.index] if 0<=self.index<len(self.filtered) else {}

    def refresh(self):
        if not self.available():
            return
        self.clear()
        self.resetSearch.emit()
        self.start("read-hosts","正在核对 Hosts 和本机备份…",hosts.collect,self.b._journal)

    def receive(self,task,result,error):
        if error:
            if task.action!="compare":
                self.clear()
                self.resetSearch.emit()
            self.warning=True
            self.message=error
            return
        if task.action=="compare":
            self.comparison,self.undo=result
            self.idle()
            return
        if task.action=="preview":
            self.plan=result
            self.message=HOSTS_PREVIEW[self.plan.action]
            self.warning=False
            return
        self.clear()
        self.resetSearch.emit()
        message=HOSTS_IDLE
        if task.write:
            message,result=result
        if result is None:
            self.warning=True
            self.message=hosts.PENDING
            return
        self.snapshot,self.rows,labels,self.partial=result
        self.problems=[r for r in self.rows if r["state"] in ("完全重复","同名多地址","格式待核对","带暂停标记")]
        self.labels=[dict(identity=key,number=0,state=label,text=(
            f"{key[:4]}-{key[4:6]}-{key[6:8]}  {key[9:11]}:{key[11:13]}:{key[13:15]}"))
            for key,label in labels]
        self.filtered=self.rows
        self.message=message
        self.warning=False
        if task.write and task.args[1].number:
            self.index=min(len(self.rows)-1,task.args[1].number-1)
            self.offset=max(0,self.index//self.PAGE)*self.PAGE

    def _position(self,index):
        self.index=index
        self.offset=index//self.PAGE*self.PAGE
        self.comparison={}
        self.undo=None
        self.idle()
        if self.mode=="backups" and self.selected():
            self.start("compare","正在核对原值和恢复条件…",hosts.compare,self.b._journal,
                       self.snapshot,self.selected()["identity"])
        else:
            self.changed.emit()

    @Slot(str,str)
    def filter(self,mode,query):
        if (not self.available() or self.plan or not self.snapshot
                or mode not in ("all","issues","backups")):
            return
        self.mode=mode
        self.query=query[:256].casefold() if mode!="backups" else ""
        items={"all":self.rows,"issues":self.problems,"backups":self.labels}[mode]
        self.filtered=[r for r in items if self.query in r["text"].casefold()] if self.query else items
        self._position(0)

    @Slot(int)
    def choose(self,index):
        if (self.available() and not self.plan and 0<=index<self.PAGE
                and self.offset+index<len(self.filtered)):
            self._position(self.offset+index)

    @Slot(int)
    def step(self,direction):
        index=self.offset+direction*self.PAGE
        if self.available() and not self.plan and direction in (-1,1) and 0<=index<len(self.filtered):
            self._position(index)

    @Slot(str)
    def preview(self,action):
        if not self.available() or self.plan or not self.snapshot:
            return
        if action==hosts.BACKUP:
            self.start("preview",CHECKING,hosts.preview,self.snapshot,0)
        elif self.b.machineActionsAvailable:
            if action==hosts.PAUSE and self.selected().get("editable"):
                self.start("preview",CHECKING,hosts.preview,self.snapshot,self.selected()["number"])
            elif action==hosts.RESUME and self.undo and self.selected().get("identity")==self.undo.backup:
                self.plan=self.undo
                self.message=HOSTS_PREVIEW[action]
                self.warning=False
                self.changed.emit()

    @Slot(bool)
    def confirm(self,yes):
        if not self.plan or self.job:
            return
        plan,self.plan=self.plan,None
        if (not yes or not self.available() or plan.snapshot is not self.snapshot
                or (plan.action!=hosts.BACKUP and not self.b.machineActionsAvailable)):
            self.idle()
            self.changed.emit()
            return
        label=TRACKED[plan.action]
        self.start(plan.action,label,_hosts_save,self.b._journal,plan,write=label)


class PrivacyPolicies(Section):
    def __init__(self,parent):
        super().__init__(parent,"policy")
        self.clear()

    def clear(self):
        self.rows=[]
        self.filtered=[]
        self.index=-1
        self.group="all"
        self.focused=False
        self.found=0
        self.query=""
        self.reselect=""

    def refresh(self):
        if not self.available():
            return
        self.reselect=self.filtered[self.index]["code"] if 0<=self.index<len(self.filtered) else ""
        self.rows=[]
        self.filtered=[]
        self.found=0
        self.index=-1
        self.start("policy","正在核对本机隐私策略…",policy.collect)

    def _info(self):
        selected=self.filtered[self.index] if 0<=self.index<len(self.filtered) else {}
        return dict(items=[{k:r[k] for k in ("code","title","product","tag","problem","present","mixed")}
                           for r in self.filtered],
                    row=selected,index=self.index,group=self.group,focused=self.focused,
                    found=self.found,
                    total=len(self.rows),message=self.message,warning=self.warning)

    def idle(self):
        self.warning=any(r["problem"] for r in self.filtered)
        self.message=policy.PARTIAL if self.warning else policy.IDLE

    def receive(self,task,result,error):
        if error:
            self.warning=True
            self.message=policy.UNAVAILABLE
            return
        self.rows=result
        self.apply()
        self.index=next((i for i,row in enumerate(self.filtered) if row["code"]==self.reselect),self.index)
        self.reselect=""

    def apply(self):
        if not self.rows:
            return
        text=self.b.ui_text
        def match(r):
            if self.group!="all" and self.group!=r["group"]:
                return False
            return not self.query or self.query in " ".join((r["code"],r["title"],text(r["title"]),
                text(r["tag"]),r["name"]," ".join(s["path"] for s in r["sources"]))).casefold()
        self.filtered=[r for r in self.rows if match(r)]
        focused=[r for r in self.filtered if r["present"] or r["problem"]]
        self.found=len(focused)
        if self.focused:
            self.filtered=focused
        self.filtered.sort(key=lambda r:(not r["problem"] and not r["mixed"],not r["present"]))
        self.index=0 if self.filtered else -1
        self.idle()

    @Slot(str,str,bool)
    def filter(self,group,query,focused):
        if self.available() and group in ("all","windows","office","browser"):
            self.group,self.query,self.focused=group,query[:160].strip().casefold(),focused
            self.apply()
            self.changed.emit()

    @Slot(int)
    def select(self,index):
        if self.available() and 0<=index<len(self.filtered):
            self.index=index
            self.idle()
            self.changed.emit()

    @Slot(str,str)
    def use(self,code,action):
        if (action not in ("open","copy") or not self.available() or not 0<=self.index<len(self.filtered)
                or self.filtered[self.index]["code"]!=code or code not in policy.BY_ID):
            return
        if not self.b._account_ok("configuration-tools",{}):
            self.forget()
            return
        try:
            if action=="copy":
                if not self.filtered[self.index]["portal"]:
                    return
                policy.copy_portal(self.sid,code)
                self.warning=False
                self.message=policy.COPIED
            else:
                policy.open_reference(self.sid,code)
                self.idle()
        except (OSError,ValueError,RuntimeError):
            self.message=policy.FAILED
            self.warning=True
        self.changed.emit()


class RepairGuides(Section):
    """Only numeric readings and fixed status names survive a trip to another tool."""
    def __init__(self,parent):
        super().__init__(parent,"repair")
        self.baselines={}
        self.recent={}
        self.failed=set()
        self.last=repairs.GUIDES[0].key
        self.clear()

    def clear(self):
        if not self.b.accountVerified:
            self.baselines.clear()
            self.recent.clear()
            self.failed.clear()
        self.group="all"
        self.entries=[]
        self.selected=""

    @Slot()
    def resume(self):
        if not self.entries and not self.selected:
            self.opened("")

    def opened(self,key):
        if not self.available():
            return
        if not self.b._account_ok("configuration-tools",{}):
            self.forget()
            return
        self.selected=self.last=key or self.last
        self.resetSearch.emit()
        self.filter("all","")

    def _info(self):
        item=repairs.BY_ID.get(self.selected)
        row={}
        first=self.baselines.get(self.selected)
        latest=self.recent.get(self.selected)
        if item:
            row=dict(key=item.key,title=item.title,summary=item.summary,step=item.step,verify=item.verify,
                     detail=repairs.DETAILS[item.detail],tool=repairs.TOOLS[item.tool],
                     services=bool(item.services),supported=repairs.supported(item),build=item.minimum)
        readings,paired=repairs.comparison(first,latest)
        return dict(items=[dict(key=g.key,title=g.title,tool=repairs.TOOLS[g.tool],
                                checked=g.key in self.baselines,warning=g.key in self.failed or
                                (g.key in self.recent and not self.recent[g.key].complete)) for g in self.entries],
                    row=row,group=self.group,readings=readings,paired=paired,
                    baseline=first.time if first else "",latest=latest.time if latest else "",
                    count=sum(r["changed"] for r in readings),message=self.message,warning=self.warning)

    def idle(self):
        first=self.baselines.get(self.selected)
        last=self.recent.get(self.selected)
        self.warning=False
        self.message=repairs.IDLE
        if not self.selected:
            return
        if not repairs.supported(repairs.BY_ID[self.selected]):
            self.message=repairs.UNSUPPORTED
            self.warning=True
        elif self.selected in self.failed:
            self.warning=True
            self.message=repairs.FAILED
        elif last and not last.complete:
            self.warning=True
            self.message=repairs.PARTIAL
        elif first:
            self.message=repairs.ONCE if last is first else repairs.AGAIN

    @Slot(str,str)
    def filter(self,group,query):
        if not self.available() or group not in ("all","system","device","apps","network"):
            return
        self.group=group
        words=query[:160].casefold().split()
        def matches(g):
            if group!="all" and g.group!=group:
                return False
            raw=" ".join((g.title,g.summary,self.b.ui_text(g.title),self.b.ui_text(g.summary),
                          self.b.ui_text(repairs.TOOLS[g.tool]),g.aliases,*g.services)).casefold()
            return all(word in raw for word in words)
        self.entries=[g for g in repairs.GUIDES if matches(g)]
        if not any(g.key==self.selected for g in self.entries):
            self.selected=self.entries[0].key if self.entries else ""
        self.idle()
        self.changed.emit()

    @Slot(str)
    def select(self,key):
        if self.available() and any(g.key==key for g in self.entries):
            self.last=self.selected=key
            self.idle()
            self.changed.emit()

    def refresh(self):
        if not self.available() or not self.selected:
            return
        item=repairs.BY_ID[self.selected]
        if repairs.supported(item):
            self.last=item.key
            self.start("repair",repairs.PROGRESS,repairs.check,item.key)
        else:
            self.idle()
            self.changed.emit()

    def receive(self,task,result,error):
        key=task.args[0]
        if key!=self.selected:
            return
        if error or not isinstance(result,repairs.Reading) or result.case!=key:
            self.recent.pop(key,None)
            self.failed.add(key)
        else:
            self.failed.discard(key)
            self.recent[key]=result
            if result.complete:
                self.baselines.setdefault(key,result)
        self.idle()

    @Slot(str,str)
    def act(self,key,action):
        if (not self.available() or key!=self.selected or key not in repairs.BY_ID or
                action not in ("reset","system","detail")):
            return
        if not self.b._account_ok("configuration-tools",{}):
            self.forget()
            return
        self.last=key
        item=repairs.BY_ID[key]
        if action=="reset":
            self.baselines.pop(key,None)
            self.recent.pop(key,None)
            self.failed.discard(key)
            self.idle()
        elif repairs.supported(item):
            try:
                if action=="system":
                    repairs.open_tool(self.sid,key)
                elif item.detail in ("path","network","hosts"):
                    self.manager.open(item.detail)
                    return
                elif item.detail in ("updates","options"):
                    self.b.openSystemReview(item.detail)
                    return
                elif item.detail=="index":
                    self.b.locateSystemTool(windows_tools.KEYS.index("index"))
                    return
                elif item.detail=="services":
                    windows_tools.launch_console("service")
                else:
                    return
                self.message=repairs.OPENED
                self.warning=False
            except (OSError,ValueError):
                self.message=repairs.NO_LAUNCH
                self.warning=True
        self.changed.emit()


class ConfigurationTools(QObject):
    changed=Signal()

    def __init__(self,backend):
        super().__init__(backend)
        self.b=backend
        self.key="path"
        self.sections={"path":PathReview(self),"network":Network(self),"hosts":Hosts(self),
                       "policy":PrivacyPolicies(self),"repair":RepairGuides(self)}

    @Property(QObject,constant=True)
    def paths(self):
        return self.sections["path"]

    @Property(QObject,constant=True)
    def network(self):
        return self.sections["network"]

    @Property(QObject,constant=True)
    def hosts(self):
        return self.sections["hosts"]

    @Property(QObject,constant=True)
    def privacyPolicy(self):
        return self.sections["policy"]

    @Property(QObject,constant=True)
    def repairs(self):
        return self.sections["repair"]

    @Property("QVariantList",constant=True)
    def guideRoutes(self):
        return [dict(title=g.title,area="系统工具 · 修复指引",terms=g.summary,
                     aliases=" ".join([g.aliases,*g.services]),configuration="repair:"+g.key)
                for g in repairs.GUIDES]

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
        guide=key[7:] if key.startswith("repair:") else ""
        if guide in repairs.BY_ID:
            key="repair"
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
        if key=="repair":
            self.active.opened(guide)
            return
        if key=="network" and self.active.detail!=("lookup" if lookup else "adapters"):
            self.active.show("lookup" if lookup else "adapters")
            return
        self.refresh()
