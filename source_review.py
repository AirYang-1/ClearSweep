"""Local source browser and ordered, explicitly exported setup plans."""
from dataclasses import dataclass
from uuid import uuid4

from PySide6.QtCore import QObject, Property, QRunnable, QThreadPool, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices

import desktop_account
from package_review import PackageReview
import source_catalog as catalog
import windows_tools

PAGE=9
IDLE="软件来源 · 本机目录，点击后才联网核对或打开官网"
EXPORTED="装机清单已导出。仅包含所选目录编号与顺序。"
MERGED="已按原顺序加入新项目。已有项目保持原位。"
FAILED="无法读写装机清单，请检查位置、权限或文件内容。"
READING="正在核对本机文件关联…"
PICK="选择一个文件，仅查询扩展名"
OPEN_SETTINGS="默认应用"
BLOCKED="此类文件可能直接执行操作。不推荐打开程序，请在 Windows 中核对。"
ACTIVE_TYPES=frozenset((".exe",".msi",".msp",".msix",".appx",".appxbundle",".msixbundle",".dll",".sys",
                        ".lnk",".url",".hta",".scr",".cpl",".bat",".cmd",".ps1",".com",".reg",".msc",
                        ".pif",".wsf",".vbs",".vbe",".js",".jse",".chm",".jar",".msu"))


class Signals(QObject):
    done=Signal(str,object)


class Lookup(QRunnable):
    def __init__(self,ext,sid):
        super().__init__()
        self.ext=ext
        self.sid=sid
        self.token=uuid4().hex
        self.signals=Signals()

    def run(self):
        try:
            result=catalog.query(self.ext,self.sid)
        except (ValueError,OSError,RuntimeError):
            result=None
        self.signals.done.emit(self.token,result)


@dataclass(frozen=True)
class Preview:
    filename: str
    keys: tuple
    raw: bytes
    base: tuple


class SourceReview(QObject):
    changed=Signal()
    modeChanged=Signal()
    inputChanged=Signal()
    resetSearch=Signal()

    def __init__(self,backend):
        super().__init__(backend)
        self.backend=backend
        self.sid=backend._session.process
        self._keys=[]
        self._mode="library"
        self.clear_session()
        self._packages=PackageReview(self)

    @Property(QObject,constant=True)
    def packages(self):
        return self._packages

    def _ready(self):
        return not self._packages.active and self.allowed()

    def allowed(self):
        b=self.backend
        return (b.page==PAGE and not b.busy and not b._pending and not b._picker.active
                and not b._uninstall_queue.running and b._account_ok("source-review",{}))

    def clear_session(self):
        self._job=None
        self._extension=""
        self._answer={}
        self._message=""
        self._warning=False
        self._recommend=False
        self._preview=None
        self.inputChanged.emit()
        self.changed.emit()

    def status(self,message="",warning=False):
        self._message=message
        self._warning=warning
        self.changed.emit()

    @Property("QVariantList",constant=True)
    def library(self):
        return [item.card() for item in catalog.CATALOG]

    @Property("QVariantList",constant=True)
    def groups(self):
        return [dict(key=k,title=v) for k,v in catalog.GROUPS.items()]

    @Property(str,notify=modeChanged)
    def mode(self):
        return self._mode

    @Property("QStringList",notify=changed)
    def plan(self):
        return list(self._keys)

    @Property(str,notify=inputChanged)
    def currentExtension(self):
        return self._extension

    @Property("QVariantMap",notify=changed)
    def info(self):
        preview=self._preview
        return dict(busy=bool(self._job),message=self._message,warning=self._warning,
                    answer=dict(self._answer),recommended=self._recommend,
                    canSuggest=bool(self._answer) and self._extension not in ACTIVE_TYPES,
                    matches=catalog.suggested(self._extension) if self._recommend else [],
                    pending=bool(preview),filename=preview.filename if preview else "",
                    preview=[dict(title=catalog.BY_ID[k].title,added=k in self._keys) for k in preview.keys] if preview else [],
                    additions=len(set(preview.keys)-set(self._keys)) if preview else 0)

    @Slot(str)
    def show(self,key):
        if key not in ("library","setup","opener") or not self._ready():
            return
        self._mode=key
        self.clear_session()
        self.modeChanged.emit()
        self.resetSearch.emit()

    def refresh(self):
        if not self._ready():
            return
        if self._mode=="opener" and self._extension:
            self.check(self._extension)
        elif self._mode=="library":
            self.resetSearch.emit()

    @Slot(str)
    def editExtension(self,text):
        if self._mode=="opener" and text!=self._extension:
            self._extension=""
            self._job=None
            self._answer={}
            self._recommend=False
            self.status()

    @Slot(str)
    def check(self,text):
        if self._mode!="opener" or not self._ready():
            return
        self._answer={}
        self._recommend=False
        self._job=None
        try:
            self._extension=catalog.extension(text)
        except ValueError:
            self._extension=""
            self.status(catalog.BAD_EXTENSION,True)
            return
        self.inputChanged.emit()
        job=self._job=Lookup(self._extension,self.sid)
        self.status(READING)
        job.signals.done.connect(self._finished)
        QThreadPool.globalInstance().start(job)

    @Slot(str,object)
    def _finished(self,token,result):
        if not self._job or self._job.token!=token:
            return
        self._job=None
        try:
            desktop_account.require_account(self.sid)
        except OSError:
            self.clear_session()
            self.status(desktop_account.BLOCKED,True)
            return
        if (self.backend.page!=PAGE or self._mode!="opener" or not isinstance(result,dict)
                or result.get("extension")!=self._extension):
            self.status(catalog.UNAVAILABLE,True)
            return
        self._answer=result
        if self._extension in ACTIVE_TYPES:
            self.status(BLOCKED,True)
        else:
            self.status(catalog.UNAVAILABLE if result["partial"] else "",result["partial"])

    def _picked(self,filename):
        try:
            ext=catalog.file_extension(filename)
        except ValueError:
            self.clear_session()
            self.status(catalog.BAD_EXTENSION,True)
            return
        self.check(ext)

    @Slot()
    def pickFile(self):
        if self._mode=="opener" and self._ready():
            self.backend._picker.request("open",PICK,self._picked)

    @Slot()
    def recommend(self):
        if (self._mode=="opener" and self._ready() and self._answer and not self._job
                and self._extension not in ACTIVE_TYPES):
            self._recommend=True
            self.changed.emit()

    @Slot()
    def defaults(self):
        if self._mode=="opener" and self._ready():
            self.backend.openSystemTool(windows_tools.KEYS.index("defaults"))

    def accessible(self,key):
        if self._preview or key not in catalog.BY_ID:
            return False
        if self._mode=="opener":
            return self._recommend and key in catalog.suggested(self._extension)
        return self._mode=="library" or key in self._keys

    @Slot(str)
    def openOfficial(self,key):
        if self._ready() and self.accessible(key):
            if not self.visit(key):
                self.status(catalog.NO_OPEN,True)

    def visit(self,key):
        # No file name, path, search term, installed version or custom command goes into a URL.
        url=QUrl(catalog.BY_ID[key].website,QUrl.StrictMode)
        return bool(url.scheme()=="https" and url.host() and not url.userInfo() and QDesktopServices.openUrl(url))

    @Slot(str)
    def toggle(self,key):
        if not self._ready() or not self.accessible(key):
            return
        if key in self._keys:
            self._keys.remove(key)
        else:
            self._keys.append(key)
        self._packages.plan_changed()
        self.status()

    @Slot(str,int)
    def move(self,key,step):
        if (not self._ready() or self._mode!="setup" or self._preview or key not in self._keys
                or step not in (-1,1)):
            return
        index=self._keys.index(key)
        if 0<=index+step<len(self._keys):
            self._keys.insert(index+step,self._keys.pop(index))
            self._packages.plan_changed()
            self.status()

    def _plan_error(self,error):
        expected=(catalog.BAD_PATH,catalog.BAD_LIST,catalog.NEW_NAME,catalog.CHANGED,desktop_account.BLOCKED)
        self.status(str(error) if str(error) in expected else FAILED,True)

    def _load(self,filename):
        if not self._ready() or self._mode!="setup" or self._preview:
            return
        try:
            items,raw=catalog.load_plan(filename,self.backend._journal.root.parent,self.sid)
            self._preview=Preview(filename,items,raw,tuple(self._keys))
            self.status()
        except (ValueError,OSError) as error:
            self._plan_error(error)

    def _export(self,filename):
        if not self._ready() or self._mode!="setup" or self._preview or not self._keys:
            return
        try:
            catalog.export_plan(filename,self.backend._journal.root.parent,self.sid,self._keys)
            self.status(EXPORTED)
        except (ValueError,OSError) as error:
            self._plan_error(error)

    @Slot(bool)
    def chooseList(self,exporting):
        if self._ready() and self._mode=="setup" and not self._preview:
            if exporting and self._keys:
                self.backend._picker.request("save","导出装机清单",self._export,
                                             extension=".json",filename="ClearSweep-Setup.json",
                                             exists_notice=catalog.NEW_NAME)
            elif not exporting:
                self.backend._picker.request("open","预览装机清单",self._load,extension=".json")

    @Slot(bool)
    def confirmList(self,approve):
        preview,self._preview=self._preview,None
        if not preview or not approve or not self._ready() or self._mode!="setup":
            self.changed.emit()
            return
        try:
            items,raw=catalog.load_plan(preview.filename,self.backend._journal.root.parent,self.sid)
            if (preview.raw!=raw or preview.keys!=items or preview.base!=tuple(self._keys)):
                raise ValueError(catalog.CHANGED)
            self._keys.extend(k for k in items if k not in self._keys)
            self._packages.plan_changed()
            self.status(MERGED)
        except (ValueError,OSError) as error:
            self._plan_error(error)
