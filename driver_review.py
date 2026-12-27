"""Interactive driver evidence, backup and compare requests."""
from pathlib import Path
import subprocess
from uuid import uuid4

from PySide6.QtCore import QObject, Property, Signal, Slot

import activity_engine
import desktop_account
import driver_backups as backups
import driver_packages as packages
import windows_tools

FILTERS=(("all","全部"),("older","同类旧版"),("shared","多设备共用"),("used","已关联设备"),
         ("unmatched","未匹配设备"),("unknown","待核对"))
VERIFY_PROMPT="只对照本机驱动仓库与选定的备份，读取对应文件并逐项比较 SHA-256。请选包含原始 INF 的目录或其导出上级目录。不会安装驱动。"
EXPORT_PROMPT="由 Windows 导出这一个驱动包，再对照原包逐项核验。将在下方新建独立目录，不覆盖原有文件。权限不足或导出失败时可能留下部分文件。"
RECOVERY="在设备管理器选择正确的设备，打开属性查看驱动程序。需要退回时先检查回退选项。要从备份恢复，请选择更新驱动程序并浏览已核对的目录。兼容性、签名与安装由 Windows 核对。"
LIMITS="核对仅说明与当前驱动仓库的文件是否一致，不能保证适合目标设备或可成功安装。"
SAVED="已导出，核对结果如下。"
UNCONFIRMED="未能确认备份结果。请重新核对目标目录。"


def groups(row):
    count=row.get("deviceCount",-1)
    return {"all","unknown" if count<0 else "unmatched" if count==0 else "used"} | (
        {"older"} if row.get("olderThan") else set()) | ({"shared"} if count>1 else set()) | (
        set() if row.get("stamp") else {"unknown"})


def _legitimate(result):
    if (not isinstance(result,dict) or type(result.get("equal")) is not bool
            or not isinstance(result.get("path"),str) or not result["path"]
            or type(result.get("examples")) is not list or len(result["examples"])>6
            or any(type(x) is not str for x in result["examples"])
            or any(type(result.get(k)) is not int or not 0<=result[k]<=backups.MAX_ENTRIES
                   for k in ("matched","total","different","missing","extra"))):
        return False
    return (result["total"]>0 and result["matched"]+result["missing"]+result["different"]==result["total"]
            and result["equal"]==(result["matched"]==result["total"] and result["extra"]==0))


class DriverReview(QObject):
    changed=Signal()
    searchReset=Signal()

    def __init__(self,backend):
        super().__init__(backend)
        self.b=backend
        self.generation=0
        self._group="all"
        self._query=""
        self.approval=None
        self.report=None

    def reset(self):
        self.generation+=1
        self._query=""
        self._group="all"
        self.approval=self.report=None
        self.searchReset.emit()
        self.changed.emit()

    def _available(self):
        b=self.b
        return (b.page==7 and b.maintenanceMode==3 and not b.busy and not b._picker.active and not b._pending
                and not b._uninstall_queue.running)

    def subset(self,rows):
        words=self._query.casefold().split()
        def matches(r):
            terms=" ".join((r["name"],r.get("target",""),r.get("olderThan",""))).casefold()
            return all(word in terms for word in words)
        return [r for r in rows if self._group in groups(r) and (not words or matches(r))]

    @Property("QVariantList",constant=True)
    def filters(self):
        return [dict(key=k,title=t) for k,t in FILTERS]

    @Property(str,notify=changed)
    def current(self):
        return self._group

    @Property(str,notify=changed)
    def lastReport(self):
        return self.report[0] if self.report else ""

    @Slot(str)
    def filter(self,key):
        if self._available() and key in dict(FILTERS):
            self._group=key
            self.changed.emit()
            self.b.changed.emit()

    @Slot(str)
    def search(self,query):
        if self._available():
            self._query=query[:180].strip()
            self.b.changed.emit()

    def choose(self,row,action):
        if (not self._available() or not row.get("canExport") or action not in backups.ACTIONS
                or not row.get("stamp") or not row.get("original") or not self.b._account_ok(action,{})):
            return
        mark=self.generation
        label="选择驱动包备份目录" if action==backups.EXPORT else "选择要核对的驱动备份目录"
        self.b._picker.request("folder",label,lambda path:self._selected(row,action,path,mark))

    def _selected(self,row,action,path,generation):
        b=self.b
        if (not self._available() or generation!=self.generation or not row.get("canExport")
                or not any(r is row for r in b.maintenanceRows) or not b._account_ok(action,{})):
            return
        tr=b.ui_text
        try:
            identity=activity_engine.root_id(path)
        except (OSError,ValueError):
            b.operationFailed.emit(tr("无法核对目录"),tr(activity_engine.INVALID))
            return
        writing=action==backups.EXPORT
        name=("ClearSweep-"+row["id"][:-4]+"-"+uuid4().hex[:12]) if writing else ""
        self.approval=backups.Ticket(action,row["id"],row["original"],row["stamp"],path,b._session.process,
                                     generation,identity,name)
        title="备份并核对驱动包？" if writing else "核对选定的驱动备份？"
        body=tr(EXPORT_PROMPT if writing else VERIFY_PROMPT)
        destination=str(Path(path)/name)
        b._confirm(action,tr(title),body+"\n\n"+row["name"]+"\n"+row["target"]+"\n\n"+destination,ticket=self.approval)
        if not b._pending:
            self.approval=None

    def permit(self,action,payload):
        ticket,self.approval=self.approval,None
        if (not self._available() or not ticket or set(payload)!={"ticket"} or ticket is not payload["ticket"]
                or ticket.action!=action or ticket.generation!=self.generation or ticket.sid!=self.b._session.process):
            return False
        return any(r.get("canExport") and (r["id"],r.get("original"),r.get("stamp"))==(ticket.inf,ticket.original,ticket.digest)
                   for r in self.b.maintenanceRows)

    def finish(self,ticket,result,error,cancelled):
        b=self.b
        tr=b.ui_text
        self.report=None
        expected=Path(ticket.root)/ticket.destination
        try:
            desktop_account.require_account(ticket.sid)
        except PermissionError:
            b._maintenance_rows=[]
            self.reset()
            b.operationFailed.emit(tr("无法核对操作账户"),tr(desktop_account.BLOCKED))
            return "无法核对操作账户"
        if cancelled:
            self.changed.emit()
            return backups.STOPPED
        if not error and (not _legitimate(result) or Path(result["path"])!=expected and Path(result["path"]).parent!=expected):
            error=UNCONFIRMED
        if error:
            allowed={backups.CHANGED,backups.BLOCKED,backups.LIMIT,backups.NOT_FOUND,backups.NO_CATALOG,backups.FAILED,
                     backups.TIMEOUT,backups.STOPPED,activity_engine.BLOCKED,activity_engine.INVALID,packages.MISSING}
            why=tr(error if error in allowed else backups.UNAVAILABLE)
            if ticket.action==backups.EXPORT:
                why+="\n\n"+tr(UNCONFIRMED)+"\n"+str(expected)
            b.operationFailed.emit(tr("驱动包核对未完成"),why)
            self.changed.emit()
            return "驱动包核对未完成"
        title=backups.EQUAL if result["equal"] else backups.DIFFERENT
        lines=[ticket.inf+" · "+ticket.original,result["path"],""]
        if ticket.action==backups.EXPORT:
            lines.append(tr(SAVED))
        lines.append(tr("原包 {total} 个文件，匹配 {matched} 个。").format(**result))
        lines.append(tr("缺少 {missing} 个，内容不同 {different} 个，额外项目 {extra} 个。").format(**result))
        if result["examples"]:
            lines.extend(["",tr("缺少或不同的文件示例"),*result["examples"]])
        lines.extend(["",tr(LIMITS)])
        message="\n".join(lines)
        if ticket.generation!=self.generation or b.page!=7 or b.maintenanceMode!=3:
            # Never repopulate a new page, but preserve the receipt of a committed write.
            if ticket.action==backups.EXPORT:
                b.information.emit(tr(title),message)
            return title
        self.report=(title,message)
        self.changed.emit()
        self.showReport()
        return title

    @Slot()
    def showReport(self):
        if self.report and self._available():
            self.b.information.emit(self.b.ui_text(self.report[0]),self.report[1])

    @Slot()
    def recovery(self):
        if self._available():
            self.b.information.emit(self.b.ui_text("恢复驱动指引"),self.b.ui_text(RECOVERY))

    @Slot()
    def devices(self):
        if self._available():
            try:
                directory=windows_tools._system_directory()
                subprocess.Popen([str(directory/"mmc.exe"),str(directory/"devmgmt.msc")],
                                 creationflags=subprocess.CREATE_NO_WINDOW)
            except OSError:
                self.b.operationFailed.emit(self.b.ui_text("无法打开 Windows 维护入口"),self.b.ui_text(RECOVERY))
