"""Read-only system checks. No results or search terms are persisted."""
from dataclasses import dataclass
from uuid import uuid4

from PySide6.QtCore import QObject, Property, Signal, Slot
from PySide6.QtGui import QGuiApplication

import component_review as packages
import update_review as updates
import system_options as options
import app_permissions as permissions
import desktop_account
import windows_tools

READ = "system-review"
EXTRA = "review-update-catalog"
ACTIONS = {READ, packages.INSPECT, EXTRA}
TOPICS = {"components":packages,"updates":updates,"options":options,"permissions":permissions}
IDLE = "系统检查 · 按 F5 重新核对当前范围"
INVALID = "未取得完整的系统检查结果。请重试或打开 Windows 设置。"


@dataclass(frozen=True)
class Result:
    topic: str
    account: str
    request: str
    snapshot: object


def collect(topic,request,expectedAccount):
    module=TOPICS[topic]
    desktop_account.require_account(expectedAccount)
    value=module.collect(expectedAccount)
    desktop_account.require_account(expectedAccount)
    return Result(topic,expectedAccount,request,value)


def extra(request,expectedAccount):
    return Result("updates",expectedAccount,request,updates.expand(expectedAccount))


class SystemReview(QObject):
    changed=Signal()
    resultsChanged=Signal()
    selectionChanged=Signal()
    restartSearch=Signal()
    revealRow=Signal(int)

    def __init__(self,backend):
        super().__init__(backend)
        self.backend=backend
        self.key="components"
        self.pending=None
        self.approval=None
        self._reset()

    @property
    def module(self):
        return TOPICS[self.key]

    def _reset(self):
        self.snapshot=None
        self.provisioned=None
        self.catalog=None
        self._message=""
        self._filter="all"
        self.query=""
        self._rows=[]
        self._by_id={}
        self._visible=[]
        self._selected=None
        self._focus=""

    def forget(self):
        self.pending=self.approval=None
        self._reset()
        self._filter_rows()
        self.restartSearch.emit()

    def _available(self):
        b=self.backend
        return (b.page==7 and b.maintenanceMode==8 and not b.busy and not b._pending
                and not b._uninstall_queue.running and not b._picker.active)

    @Property("QVariantList",constant=True)
    def topics(self):
        return [dict(key=k,title=m.TITLE,hint=m.PLACEHOLDER,glyph=m.GLYPH) for k,m in TOPICS.items()]

    @Property(str,notify=changed)
    def current(self):
        return self.key

    @Property(bool,notify=changed)
    def ready(self):
        return self.snapshot is not None

    @Property(str,notify=changed)
    def message(self):
        if self.pending:
            return self.progress
        if self._message:
            return self._message
        if self.ready and self.snapshot.partial:
            return self.module.PARTIAL
        return "" if self.ready else self.module.ABOUT

    @Property(bool,notify=changed)
    def hasWarning(self):
        return not self.pending and bool(self._message or self.ready and self.snapshot.partial)

    @property
    def progress(self):
        if self.pending and self.pending[0]==EXTRA:
            return updates.MORE
        return packages.PENDING if self.pending and self.pending[0]==packages.INSPECT else self.module.CURRENT

    @Property(bool,notify=changed)
    def canCompare(self):
        return (self.key=="components" and self.ready and self.provisioned is None
                and self.backend.machineActionsAvailable and not self.pending)

    @Property(bool,notify=changed)
    def canExpand(self):
        return self.key=="updates" and self.ready and not self.pending and (not self.catalog or self.catalog.partial)

    @Property(int,notify=changed)
    def provisionedCount(self):
        return len(self.provisioned) if self.provisioned is not None else -1

    @Property(int,notify=changed)
    def userCount(self):
        return len(self.snapshot.rows) if self.ready else 0

    @Slot(str)
    def choose(self,key):
        if key in TOPICS and key!=self.key and self._available():
            self.key=key
            self.forget()

    @Slot()
    def refresh(self):
        self.refresh_for()

    def refresh_for(self,target=""):
        if not self._available():
            return
        self.forget()
        self._focus=target
        request=uuid4().hex
        self.pending=(READ,request)
        if not self.backend._submit(READ,topic=self.key,request=request):
            self.pending=None
            self._message=INVALID
        self.changed.emit()

    @Slot()
    def compare(self):
        if not self._available() or not self.canCompare:
            return
        from system_protection import GUIDANCE
        b=self.backend
        self.approval=uuid4().hex
        b._confirm(packages.INSPECT,b.ui_text("授权核对新用户预装？"),
                   b.ui_text(packages.PROMPT)+"\n\n"+b.ui_text(GUIDANCE),request=self.approval)
        if not b._pending:
            self.approval=None

    @Slot()
    def requestExtra(self):
        if not self._available() or not self.canExpand:
            return
        b=self.backend
        self.approval=uuid4().hex
        b._confirm(EXTRA,b.ui_text("补充本机更新历史？"),b.ui_text(updates.HISTORY_NOTICE),request=self.approval)
        if not b._pending:
            self.approval=None

    def permit(self,action,payload):
        if not self._available():
            return False
        if action==READ:
            return bool(self.pending and self.pending[0]==READ and
                        payload==dict(topic=self.key,request=self.pending[1]))
        approved,self.approval=self.approval,None
        allowed=(action==packages.INSPECT and self.canCompare or action==EXTRA and self.canExpand)
        return bool(allowed and approved and payload==dict(request=approved))

    def started(self,action,request):
        self.pending=(action,request)
        self._message=""
        self.changed.emit()

    def finish(self,action,data,error):
        if not self.pending or self.pending[0]!=action:
            return
        _,request=self.pending
        self.pending=None
        sid=self.backend._session.process
        try:
            desktop_account.require_account(sid)
        except (PermissionError,OSError):
            self.forget()
            self._message=desktop_account.BLOCKED
            self.changed.emit()
            return
        if action==READ:
            if (error or not isinstance(data,Result) or (data.topic,data.account,data.request)!=(self.key,sid,request)
                    or not isinstance(data.snapshot,self.module.SNAPSHOT)):
                self._message=INVALID
            else:
                self.snapshot=data.snapshot
                self._present()
        elif action==EXTRA:
            if (error or not isinstance(data,Result) or (data.topic,data.account,data.request)!=("updates",sid,request)
                    or self.key!="updates" or not isinstance(data.snapshot,updates.Catalog)):
                self._message=updates.INCOMPLETE
                self.catalog=None
            else:
                self.catalog=data.snapshot
                if self.catalog.partial:
                    self._message=updates.INCOMPLETE
            self._present()
        elif action==packages.INSPECT:
            if error or not packages.valid_report(data,dict(request=request,desktopSid=sid)):
                self._message=packages.INVALID
            elif data["state"]!="ready":
                self._message=packages.STATES[data["state"]]
            else:
                self.provisioned=data["families"]
                self._present()
        self.changed.emit()

    def _present(self):
        if not any(choice["key"]==self._filter for choice in self.filters):
            self._filter="all"
        self._rows=self.module.present(self.snapshot,self.catalog if self.key=="updates" else self.provisioned)
        self._by_id={r["id"].casefold():r for r in self._rows}
        target,self._focus=self._focus,""
        if target:
            self._selected=next((row for row in self._rows if row["id"]==target),None)
            if not self._selected:
                self._message=permissions.MISSING
        self._filter_rows(allow_default=not target)
        if target and self._selected:
            self.revealRow.emit(self._visible.index(self._selected))

    def _filter_rows(self,*,allow_default=True):
        group=self._filter
        old=self._selected
        words=self.query.casefold().split()
        self._visible=[r for r in self._rows if
                       (group=="all" or group==r["group"] or group in r.get("categories",()) or group=="provisioned" and r.get("planned"))
                       and (not words or self._matches(r,words))]
        self._selected=next((r for r in self._visible if old and r["id"]==old["id"]),
                            self._visible[0] if allow_default and self._visible else None)
        self.resultsChanged.emit()
        self.selectionChanged.emit()
        self.changed.emit()

    def _matches(self,row,words):
        terms=row["keywords"]
        if row.get("localizeTitle"):
            tr=self.backend.ui_text
            terms+=" "+" ".join((tr(row["title"]),tr(row["tag"]),tr(row["reason"])))
        if row.get("searchLabels"):
            terms+=" "+" ".join(map(self.backend.ui_text,row["searchLabels"]))
        terms=terms.casefold()
        return all(word in terms for word in words)

    @Property("QVariantList",notify=changed)
    def filters(self):
        choices=list(self.module.FILTERS)
        if self.key=="updates":
            if self.catalog is None or self.catalog.history is None:
                choices=[p for p in choices if p[0] not in ("events","failed")]
            if self.catalog is None or self.catalog.installed is None:
                choices=[p for p in choices if p[0]!="removable"]
        if self.provisioned is not None:
            choices.append(("provisioned","新用户预装"))
        return [dict(key=k,title=t) for k,t in choices]

    @Property(str,notify=resultsChanged)
    def category(self):
        return self._filter

    @Property("QVariantList",notify=resultsChanged)
    def rows(self):
        return [dict(id=r["id"],title=r["title"],subtitle=r["subtitle"],icon=r["icon"],
                     tag=r["tag"],glyph=r.get("glyph","layers"),localizeTitle=r.get("localizeTitle",False),
                     appCount=r.get("appCount",-1))
                for r in self._visible]

    @Property("QVariantMap",notify=selectionChanged)
    def selected(self):
        row=self._selected
        if not row:
            return {}
        fields,links=self.module.detail(row,self.catalog if self.key=="updates" else self.provisioned)
        return dict(id=row["id"],title=row["title"],tag=row["tag"],reason=row["reason"],canCopy=bool(row.get("copy",row["id"])),
                    localizeTitle=row.get("localizeTitle",False),
                    fields=[dict(name=k,value=v,localize=t) for k,v,t in fields],
                    links=[dict(x,found=x["target"].casefold() in self._by_id) for x in links])

    @Property("QVariantList",notify=selectionChanged)
    def destinations(self):
        return [dict(key=k,title=t,icon=i) for k,t,i in self.module.tools(self._selected)]

    @Slot(str)
    def search(self,value):
        if self._available() and self.ready:
            self.query=value[:180].strip()
            self._filter_rows()

    @Slot(str)
    def filter(self,key):
        if self._available() and self.ready and any(key==f["key"] for f in self.filters):
            self._filter=key
            self._filter_rows()

    @Slot(str)
    def select(self,identity):
        if self._available():
            row=next((r for r in self._visible if r["id"]==identity),None)
            if row is not None:
                self._selected=row
                self.selectionChanged.emit()

    @Slot(str)
    def jump(self,target):
        if self._available() and any(link["found"] and link["target"]==target for link in self.selected.get("links",())):
            self._selected=self._by_id[target.casefold()]
            self._filter="all"
            self.query=""
            self.restartSearch.emit()
            self._filter_rows()
            self.revealRow.emit(self._visible.index(self._selected))

    @Slot(result=bool)
    def copyIdentifier(self):
        if self._available() and self._selected and self.backend._account_ok(READ,{}):
            value=self._selected.get("copy",self._selected["id"])
            if value:
                QGuiApplication.clipboard().setText(value)
                return True
        return False

    @Slot(str)
    def openTool(self,key):
        if not self._available() or not any(t["key"]==key for t in self.destinations):
            return
        if self.key=="permissions" and not self.backend._account_ok(READ,{}):
            return
        if key=="app-options" and self.key in ("components","permissions"):
            if self.key=="components" and not self.backend._account_ok(READ,{}):
                return
            try:
                packages.open_options(self._selected)
            except OSError:
                tr=self.backend.ui_text
                self.backend.operationFailed.emit(tr("无法打开 Windows 维护入口"),
                                                  tr("请在 Windows 的已安装应用列表中查找此应用。"))
        elif self.key=="updates" and key in updates.UPDATE_URI:
            try:
                updates.open_settings(key)
            except OSError:
                tr=self.backend.ui_text
                self.backend.operationFailed.emit(tr("无法打开 Windows 维护入口"),
                                                  tr("请在 Windows 设置中查找更新历史或 Windows 安全中心。"))
        elif key in windows_tools.KEYS:
            self.backend.openSystemTool(windows_tools.KEYS.index(key))
        elif self.key in ("options","permissions"):
            try:
                if self.key=="permissions":
                    permissions.open_settings(self._selected,key)
                else:
                    options.open_settings(key)
            except OSError:
                tr=self.backend.ui_text
                self.backend.operationFailed.emit(tr("无法打开 Windows 维护入口"),
                                                  tr("请在 Windows 设置或控制面板中核对此项。"))
