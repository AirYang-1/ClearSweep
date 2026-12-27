"""State and presentation for user-started, local installation observations."""
from datetime import datetime
from pathlib import Path
from threading import Event
from uuid import uuid4

from PySide6.QtCore import QObject, Property, QRunnable, QThreadPool, Signal, Slot

import stat

import desktop_account
from bridge_client import invoke
from space_analysis import linked, size_text
import tracking_engine as engine
import tracking_logs as logs
import tracking_recovery as recovery
from install_observation import Observer, evidence


class Events(QObject):
    done = Signal(object,str)
    progress = Signal(str,int)


class Task(QRunnable):
    def __init__(self, operation, sid, **args):
        super().__init__()
        self.op, self.sid, self.args = operation,sid,args
        self.signals = Events()
        self.stop = Event()

    @Slot()
    def run(self):
        error, data = "", None
        try:
            desktop_account.require_account(self.sid)
            emit = self.signals.progress.emit
            if self.op=="launch":
                data = invoke("tracking-launch",expectedAccount=self.sid,**self.args)
            elif self.op=="save":
                data = engine.save_report(self.args["home"],self.sid,self.args["report"])
            elif self.op=="note":
                data = logs.save_role(sid=self.sid,**self.args)
            elif self.op=="inspect":
                data = recovery.inspect(self.args["home"],self.args["report"],self.args["index"],self.sid,self.stop)
            elif self.op=="baseline":
                data = engine.capture(self.args["directory"],self.args["package"],self.sid,self.stop,emit)
            elif self.op=="compare":
                first = self.args["baseline"]
                enabled = self.args["observe"]
                second = engine.capture(first["directory"],"",self.sid,self.stop,emit,
                                        since=first["summary"]["end"] if enabled else "")
                emit("正在比较前后变化",0)
                data = engine.compare(first,second,self.args["launch"],self.stop,emit)
                data["affinity"] = evidence(data,second,self.args["observation"],enabled)
                if self.args["continuation"]:
                    data["continuation"] = self.args["continuation"]
                recovery.seal(data,self.sid,self.stop,emit)
            else:
                raise ValueError(engine.INVALID)
            desktop_account.require_account(self.sid)
        except Exception as failure:
            error = str(failure) or engine.INVALID
        self.signals.done.emit(data,error)


GAP_LABELS = {"links":"链接或特殊文件", "excluded":"路径排除项", "registryExcluded":"排除的登记",
              "registryErrors":"登记读取失败", "depth":"达到深度上限", "unreadable":"读取失败",
              "unstable":"目录身份变化", "limit":"达到数量上限", "timeout":"达到时间上限"}
CHANGE_LABELS = {"added":"新增","changed":"发生变化","missing":"未再发现","unknown":"无法比较"}
KINDS = {"registration":"卸载登记","file":"文件","folder":"文件夹"}
LINKS = {"child":"子进程与目录匹配","msi":"同期 MSI 事件","time":"仅时间相邻"}
ROLES = {"main":"主程序","extra":"附带软件","independent":"同期独立安装","unset":"未标注"}
STAGES = {"install":"安装记录","firstRun":"首启续录","update":"更新续录"}
WATCH = {"off":"未开启关联观察","manual":"未通过本工具启动","starting":"正在启动观察",
         "watching":"比较时仍在运行","ended":"观察到进程结束","stopped":"已停止观察",
         "limit":"达到观察上限","unavailable":"未能核对安装进程"}
EVENTS = {"off":"未读取 MSI 事件","checked":"已核对 MSI 事件","partial":"仅读取部分 MSI 事件",
          "unavailable":"MSI 事件不可用"}
PAGE_SIZE = 100


def describe_observation(affinity,tr):
    if not affinity:
        return tr("未开启关联观察")
    counts = tr("采样 %1 次 · 子进程 %2 个 · 跳过 %3 个").replace("%1",str(affinity["samples"])).replace(
        "%2",str(affinity["observed"])).replace("%3",str(affinity["skipped"]))
    return "\n".join(filter(None,(tr(WATCH[affinity["state"]]),counts,tr(EVENTS[affinity["events"]]),
            tr("另有 %1 项未做关联分析。").replace("%1",str(affinity["omitted"])) if affinity["omitted"] else "")))


def describe_evidence(link,tr):
    parts = [tr(LINKS[link["kind"]])]
    if link["image"]:
        when = datetime.fromtimestamp((int(link["created"])-116444736000000000)/10000000).astimezone()
        parts.append(tr("子进程层级 %1").replace("%1",str(link["depth"]))+" · "+link["image"]+" · "+str(when))
    if link["event"]:
        parts.append(tr("Windows Installer 成功事件")+" · "+str(datetime.fromisoformat(link["event"]).astimezone()))
    parts.append(tr("这些线索不能证明捆绑安装或卸载归属。"))
    return "\n".join(parts)


def _time(value):
    return value.replace("T"," ")[:19]


def _range(first,last):
    return _time(first)+" — "+(_time(last)[11:] if first[:10]==last[:10] else _time(last))


def describe_summary(summary, tr):
    counts = tr("文件及目录 %1 · 卸载登记 %2").replace("%1",str(summary["files"])).replace("%2",str(summary["registrations"]))
    if summary["rootState"]=="absent":
        counts += " · "+tr("目录尚不存在")
    elif summary["rootState"]=="off":
        counts += " · "+tr("仅登记")
    return dict(counts=counts, when=_range(summary["start"],summary["end"]),
                gaps=" · ".join(tr(GAP_LABELS[k])+" "+str(n) for k,n in summary["gaps"].items()))


def describe_value(row, tr):
    if row is None:
        return tr("此次未观察到")
    if "source" in row:
        return "\n".join(filter(None,(row["name"],row["publisher"],row["version"],row["location"],row["view"],
            tr("登记修订")+ "  " + row["revision"] if row.get("revision") else tr("缺少登记修订"),
            tr("受保护的登记") if row.get("restricted") else "")))
    text = tr(KINDS[row["kind"]])
    if row["kind"]=="file":
        try:
            modified = str(datetime.fromtimestamp(row["modified"]/1_000_000_000))
        except (OSError,ValueError,OverflowError):
            modified = tr("未知")
        text += " · "+size_text(row["size"])+"\n"+tr("修改时间")+"  "+modified
    return text+"\n"+tr("对象标识")+"  "+(row["identity"][:16] or tr("无法核对"))


class InstallTracking(QObject):
    changed = Signal()
    progressChanged = Signal()

    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner
        self._session = uuid4().hex
        self._directory = self._package = self._error = ""
        self._baseline = self._report = self._task = self._saved = None
        self._launch = dict(state="manual")
        self._progress = ("",0)
        self._filter = ("","all",1)
        self._observe = False
        self._watch = self._observation = None
        self._review = None
        self._continuation = None

    @Property(bool,notify=changed)
    def observe(self):
        return self._observe

    @Slot(bool)
    def setObserve(self,value):
        if self._allowed() and self.phase=="draft":
            self._observe = value
            self.changed.emit()

    def endWatch(self):
        if self._watch:
            self._watch.stop.set()
            self._observation = self._watch.snapshot()
            self._watch = None

    @Property(bool,notify=changed)
    def active(self):
        return bool(self._task or self._baseline or (self._report and not self._saved))

    @Property(bool,notify=changed)
    def busy(self):
        return self._task is not None

    @Property(str,notify=changed)
    def phase(self):
        return self._task.op if self._task else "review" if self._report else "waiting" if self._baseline else "draft"

    @Property(str,notify=changed)
    def directory(self): return self._directory

    @Property(str,notify=changed)
    def package(self): return self._package

    @Property(str,notify=changed)
    def error(self): return self._error

    @Property(bool,notify=changed)
    def saved(self): return self._saved is not None

    @Property(str,notify=changed)
    def launchState(self):
        return self._report["launch"] if self._report else self._launch["state"]

    @Property("QVariantMap",notify=progressChanged)
    def progress(self):
        return dict(stage=self._progress[0],count=self._progress[1])

    def _notify(self):
        self.changed.emit()
        self.owner.changed.emit()

    def _allowed(self):
        return (self.owner.page==8 and not self.owner.trackingLogs.visible and not self.busy and not self.owner.busy and not self.owner._pending
                and not self.owner.uninstallQueue.running)

    def _run(self,op,**args):
        self._error = ""
        self._progress = ("",0)
        self.progressChanged.emit()
        self._task = Task(op,self.owner._session.process,**args)
        self._task.signals.done.connect(self._finished)
        self._task.signals.progress.connect(self._step)
        QThreadPool.globalInstance().start(self._task)
        self._notify()

    @Slot(str,int)
    def _step(self,stage,count):
        if self._task and self.sender() is self._task.signals and not self._task.stop.is_set():
            self._progress = stage,count
            self.progressChanged.emit()

    @Slot(object,str)
    def _finished(self,data,error):
        if not self._task or self.sender() is not self._task.signals:
            return
        task,self._task = self._task,None
        task.signals.deleteLater()
        if task.stop.is_set():
            self._error = engine.CANCELLED
        elif error:
            self._error = error
            if task.op=="launch":
                self._launch = dict(state="uncertain")
        elif task.op=="baseline":
            self._baseline = data
        elif task.op=="launch":
            self._launch = dict(state="requested",pid=data["pid"],created=data["created"])
            if self._observe:
                self._observation = dict(state="unavailable")
                if data["pid"]:
                    try:
                        self._watch = Observer(data["pid"],data["created"],task.sid)
                    except (OSError,RuntimeError):
                        pass
        elif task.op=="compare":
            self._baseline,self._report = None,data
            self._observation = None
            self._save()
            return
        elif task.op=="save":
            self._saved = data
        elif task.op=="note":
            self._report = data
        elif task.op=="inspect":
            if not self._allowed() or task.args["report"] is not self._report:
                self._error = logs.STALE
            elif "approved" in task.args:
                if task.args["approved"]!=data:
                    self._error = recovery.COMMAND
                else:
                    self.owner._submit(data[0],**data[1])
            else:
                self._review_action(data,task.args["index"])
        self._notify()

    @Slot()
    def stop(self):
        if self._task and self._task.op in ("baseline","compare","inspect"):
            self._task.stop.set()
            self._progress = ("正在停止…",0)
            self.progressChanged.emit()

    @Slot(str)
    def editDirectory(self,text):
        if self.phase=="draft" and self._allowed():
            self._directory = text
            self._error = ""
            self.changed.emit()

    @Slot(bool)
    def choose(self, installer):
        if not self._allowed() or self.phase!="draft":
            return
        session = self._session
        def selected(filename):
            if not self._allowed() or self.phase!="draft" or session!=self._session:
                return
            if installer:
                self._package = filename
            else:
                self._directory = filename
            self._error = ""
            self.changed.emit()
        if installer:
            self.owner.picker.request("open","选择 EXE 或 MSI 安装包",selected,extensions=(".exe",".msi"))
        else:
            self.owner.picker.request("folder","选择跟踪目录",selected)

    @Slot()
    def clearPackage(self):
        if self._allowed() and self.phase=="draft":
            self._package = self._error = ""
            self.changed.emit()

    @Slot()
    def begin(self):
        if not self._allowed() or self.phase!="draft":
            return
        try:
            self._directory = engine.local_path(self._directory.strip().strip('"'))
            self._package = engine.local_path(self._package)
        except ValueError as error:
            self._error = str(error)
            self.changed.emit()
            return
        self._session = uuid4().hex
        self._run("baseline",directory=self._directory,package=self._package)

    @Slot()
    def askLaunch(self):
        if not self._allowed() or self.phase!="waiting" or not self._package or self.launchState!="manual":
            return
        tr = self.owner.ui_text
        self.owner._confirm("tracking-launch",tr("打开已核对的安装包？"),
            "\n\n".join((self._package,size_text(self._baseline["proof"]["bytes"]),
                          tr("请确认安装包来源。安装器可能单独请求管理员权限，也可取消后自行安装。"),
                          tr("完成或取消安装后，请返回比较变化。"))),session=self._session)

    @Slot()
    def finish(self):
        if self._allowed() and self.phase=="waiting":
            self.endWatch()
            self._run("compare",baseline=self._baseline,launch=self._launch,
                      observe=self._observe,observation=self._observation,continuation=self._continuation)

    def _save(self):
        self._run("save",home=self.owner._journal.root.parent,report=self._report)

    @Slot()
    def retrySave(self):
        if self._allowed() and self._report and not self.saved:
            self._save()

    @Slot()
    def openLog(self):
        if self._allowed() and self.saved:
            try:
                desktop_account.require_account(self.owner._session.process)
                home = self.owner._journal.root.parent
                if self._saved!=home/"InstallTracking"/(self._report["id"]+".json"):
                    raise ValueError(engine.INVALID)
                for node in (home,self._saved.parent,self._saved):
                    info = node.lstat()
                    if linked(info) or not (stat.S_ISREG if node==self._saved else stat.S_ISDIR)(info.st_mode):
                        raise ValueError(engine.INVALID)
                self.owner._open_recovery_location("/select,"+str(self._saved))
            except (OSError,ValueError) as failure:
                self._error = str(failure)
                self.changed.emit()

    @Slot()
    def reset(self):
        if not self._allowed():
            return
        if self.active:
            tr = self.owner.ui_text
            self.owner._confirm("tracking-discard",tr("放弃本次跟踪？"),
                tr("将放弃尚未保存的记录，不会关闭安装器或撤销安装。"),session=self._session)
        else:
            self._discard()

    def _discard(self,*,notify=True):
        self.endWatch()
        self._continuation = None
        self._observe = False
        self._review = None
        self._observation = None
        self._session = uuid4().hex
        self._baseline = self._saved = self._report = None
        self._launch = dict(state="manual")
        self._error = self._package = self._directory = ""
        self._filter = ("","all",1)
        if notify:
            self._notify()

    def confirmed(self,action,session):
        if self._session!=session or not self._allowed():
            return
        if action=="tracking-discard" and self.active:
            self._discard()
        elif action=="tracking-launch" and self._baseline and self._package and self.launchState=="manual":
            self._run("launch",package=self._baseline["package"],stamp=self._baseline["proof"]["stamp"])


    @Property(str,notify=changed)
    def stage(self):
        return self._continuation["stage"] if self._continuation else "install"

    @Slot(str)
    def follow(self,stage):
        if (not self._allowed() or not self.saved or self.phase!="review" or stage not in logs.STAGES):
            return
        report = self._report
        self._discard(notify=False)
        self._continuation = logs.next_session(report,stage)
        self._directory = report["directory"]
        self._notify()

    def load_local(self,report):
        if not self._allowed() or self.active:
            return
        self._discard(notify=False)
        self._report = report
        self._continuation = report.get("continuation")
        self._saved = self.owner._journal.root.parent/"InstallTracking"/(report["id"]+".json")
        self._directory = report["directory"]
        self._package = report["package"]
        if report.get("affinity",{}).get("rows"):
            self._filter = ("","affinity",1)
        self._notify()

    @Slot(str,int,str)
    def markRole(self,session,index,role):
        if (not self._allowed() or not self.saved or not self._report or self._report["id"]!=session
                or role not in ROLES or index not in {r["index"] for r in self._report.get("affinity",{}).get("rows",[])}):
            return
        self._run("note",home=self.owner._journal.root.parent,report=self._report,index=index,role=role)

    @Slot(str,int)
    def checkAction(self,session,index):
        if not self._allowed() or not self.saved or not self._report or self._report["id"]!=session:
            return
        self._review = None
        try:
            recovery.request(self._report,index)
        except ValueError as error:
            self.owner.information.emit(self.owner.ui_text("本项仅供审阅"),self.owner.ui_text(str(error)))
            return
        self._run("inspect",home=self.owner._journal.root.parent,report=self._report,index=index)

    def _review_action(self,data,index):
        tr = self.owner.ui_text
        action,payload = data
        if action=="tracking-recycle":
            title = tr("将这一个跟踪文件移入回收站？")
            details = [payload["tracking"]["name"],payload["path"],tr("可在回收站还原。不会处理同目录下的其他文件。")]
        else:
            app = payload["app"]
            details = [app["name"],app["publisher"]+" · "+app["version"],app["source"]+" · "+app["view"]]
            if action=="uninstall":
                title = tr("卸载 {name}？").format(name=app["name"])
                details.extend([tr("将启动此软件自带的卸载程序。后续选项由你确认。"),app["command"]])
            else:
                title = tr("备份并移除这条记录？")
                if app.get("hive")=="LocalMachine":
                    if not self.owner.machineActionsAvailable:
                        self.owner.information.emit(tr("按操作申请管理员权限"),
                                                    tr("请使用本机固定磁盘上的 ClearSweep 单文件程序完成此操作。"))
                        return
                    details.append(tr("仅为这一条系统登记请求管理员权限。请使用当前桌面账户，在 Windows 授权后再次核对目标。"))
                details.append(tr("先导出 .reg 备份，成功后移除孤立卸载记录。"))
        self._review = (self._report,uuid4().hex,action,payload,index)
        self.owner._confirm("tracking-action",title,"\n\n".join(details),token=self._review[1],
                            accept={"uninstall":"启动卸载","remove-registry":"备份并移除",
                                    "tracking-recycle":"移入回收站"}[action])

    def acceptAction(self,token):
        review,self._review = self._review,None
        if (review and self._allowed() and review[0] is self._report and review[1]==token
                and self.saved and self.owner._account_ok(review[2],review[3])):
            self._run("inspect",home=self.owner._journal.root.parent,report=self._report,
                      index=review[4],approved=(review[2],review[3]))

    @Property("QVariantMap",notify=changed)
    def overview(self):
        tr = self.owner.ui_text
        if not self._report:
            return describe_summary(self._baseline["summary"],tr) if self._baseline else {}
        report = self._report
        first,last = describe_summary(report["started"],tr),describe_summary(report["finished"],tr)
        counts = " · ".join(tr(label)+" "+str(report["counts"].get(key,0)) for key,label in CHANGE_LABELS.items())
        return dict(counts=counts,when=_range(report["started"]["end"],report["finished"]["end"]),
                    incomplete=bool(first["gaps"] or last["gaps"] or report["omitted"]),
                    omitted=report["omitted"])

    @Slot()
    def showScope(self):
        if not self._report and not self._baseline:
            return
        tr = self.owner.ui_text
        sections = [self._directory or tr("仅登记"),self._package]
        sections.append(tr("只读取前后两个时点。期间创建后又删除的项目、目录外的文件和其他登记不在结果内。"))
        if self._report:
            report = self._report
            sections.append(describe_observation(report.get("affinity"),tr))
            sections.append(tr(STAGES[self.stage])+" · "+tr("跟踪批次")+" "+logs.batch(report))
            sections.append(tr("已核对原生标识的新增文件：%1").replace("%1",str(len(report.get("recovery",{}).get("files",[])))))
            if self._continuation:
                sections.append(tr("上次会话")+" "+self._continuation["parent"])
            parts = [(tr("安装前"),report["started"]),(tr("安装后"),report["finished"])]
            concurrent = report["concurrent"]
            sections.append(tr("同时期新出现的进程编号数：%1").replace("%1",str(concurrent) if concurrent>=0 else tr("未知")))
            sections.append(tr("仅比较前后两次进程清单。短时进程可能未被观察到，变化不证明由该安装器产生。"))
            if report["omitted"]:
                sections.append(tr("达到日志上限，未保留 %1 条明细。").replace("%1",str(report["omitted"])))
        else:
            parts = [(tr("安装前"),self._baseline["summary"])]
        for label,summary in parts:
            info = describe_summary(summary,tr)
            sections.append("\n".join(filter(None,(label+" · "+info["when"],info["counts"],
                              tr("目录标识")+"  "+summary["rootId"][:16] if summary["rootId"] else "",info["gaps"]))))
        sections.append(tr("每次最多读取 15,000 项、12 层目录、15 秒文件信息。最多保留 4,000 条差异，日志上限 12 MB。"))
        self.owner.information.emit(tr("跟踪范围"),"\n\n".join(filter(None,sections)))

    @Property("QVariantMap",notify=changed)
    def results(self):
        if not self._report:
            return {}
        query,kind,page = self._filter
        term = query.strip().casefold()
        links = {item["index"]:item for item in self._report.get("affinity",{}).get("rows",[])}
        roles = {item["index"]:item["role"] for item in self._report.get("roles",[])}
        matches = []
        for index,row in enumerate(self._report["changes"]):
            app = row["kind"]=="registration"
            if kind=="affinity" and index not in links:
                continue
            if (kind=="registry" and not app) or (kind=="files" and app):
                continue
            if term and term not in row["path"].casefold() and not (app and any(
                    term in reg[field].casefold() for reg in (row["before"],row["after"]) if reg
                    for field in ("name","publisher","version","location"))):
                continue
            matches.append(index)
        pages = max(1,(len(matches)+PAGE_SIZE-1)//PAGE_SIZE)
        page = min(page,pages)
        rows = []
        verified = {item["index"] for item in self._report.get("recovery",{}).get("files",[])}
        for index in matches[(page-1)*PAGE_SIZE:page*PAGE_SIZE]:
            row = self._report["changes"][index]
            value = row["after"] or row["before"]
            name = value.get("name") or Path(row["path"]).name
            label = LINKS[links[index]["kind"]] if kind=="affinity" else CHANGE_LABELS[row["change"]]
            action = ""
            if self.saved and row["change"]=="added" and row["kind"]=="registration":
                try:
                    recovery.request(self._report,index)
                    action = "核对卸载"
                except ValueError:
                    action = "查看条件"
            elif self.saved and index in verified:
                action = "核对回退"
            rows.append(dict(index=index,title=name,path=row["path"],kind=KINDS[row["kind"]],
                             action=action,
                             role=roles.get(index,"unset"),roleText=ROLES[roles.get(index,"unset")],
                             label=label,shared=row["shared"],code=row["change"]))
        return dict(rows=rows,page=page,pages=pages,total=len(matches),kind=kind,query=query,affinity=len(links),
                    session=self._report["id"],stage=self.stage)

    @Slot(str,str,int)
    def search(self,query,kind,page):
        if self._report and kind in ("all","files","registry","affinity"):
            self._filter = (query[:256],kind,max(1,page))
            self.changed.emit()

    @Slot(int)
    def detail(self,index):
        if not self._report or not 0<=index<len(self._report["changes"]):
            return
        tr = self.owner.ui_text
        row = self._report["changes"][index]
        label = tr(KINDS[row["kind"]])+" · "+tr(CHANGE_LABELS[row["change"]])
        path = row["path"] if row["kind"]=="registration" else str(Path(self._directory)/row["path"])
        lines = [path]
        try:
            recovery.request(self._report,index)
        except ValueError as error:
            lines.append(tr(str(error)))
        else:
            lines.append(tr("操作前仍须重新核对当前登记、归属和排除项。"))
        for role in self._report.get("roles",[]):
            if role["index"]==index:
                lines.append(tr("用户标注")+" · "+tr(ROLES[role["role"]]))
        for link in self._report.get("affinity",{}).get("rows",[]):
            if link["index"]==index:
                lines.append(describe_evidence(link,tr))
        if row["shared"]:
            lines.append(tr("可能有共用目录或硬链接。"))
        if any(v and v.get("source") and v["shared"] for v in (row["before"],row["after"])):
            lines.append(tr("此登记由两个注册表视图共用。"))
        if row["change"]=="unknown":
            lines.append(tr("部分范围未读取，无法判断出现或消失。"))
        for key,title in (("before","安装前"),("after","安装后")):
            lines.append(tr(title)+"\n"+describe_value(row[key],tr))
        self.owner.information.emit(label,"\n\n".join(lines))
