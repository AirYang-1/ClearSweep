"""Search and page only the read-only Explorer inventory from this scan."""
from PySide6.QtCore import QObject, Property, Signal, Slot


KINDS = {"send": "发送到", "verb": "右键命令", "extension": "Shell 扩展"}
STATES = {"present": "目标存在", "missing": "目标缺失", "unknown": "无法确认",
          "disabled": "菜单已禁用", "system": "系统目标"}
LIMITS = {"excluded": "命中排除规则", "size": "登记或文件超出备份范围",
          "type": "仅备份已识别的发送到入口", "unknown": "无法核对来源"}
PROOFS = {"directory": "目标在唯一登记的安装目录内", "program": "目标与软件图标或卸载程序路径一致",
          "shared": "多个软件登记匹配该路径", "host": "共享宿主，实际程序不确定",
          "inventory": "软件清单不完整，暂不判断归属", "none": "没有匹配的软件登记",
          "unresolved": "未解析出本机目标", "ambiguous": "命令路径含空格且缺少引号",
          "non-exec": "动态命令，未解析目标"}


class ShellCatalog(QObject):
    changed = Signal()
    PAGE_SIZE = 100

    def __init__(self, backend):
        super().__init__(backend)
        self.backend = backend
        self._kind = self._query = ""
        self._missing = False
        self.reset()

    def reset(self, gaps=()):
        self._rows = []
        self._matches = []
        self._page = 0
        self._gaps = list(gaps)
        self._stopped = ""
        self._ready = False
        self.changed.emit()

    def receive(self, data, stopped):
        self._ready = True
        self._gaps = data.get("gaps", [])
        self._stopped = stopped
        self._rows = []
        for row in data["items"]:
            entry = dict(row, category=KINDS[row["kind"]], status=STATES[row["state"]],
                         location="当前用户" if row["scope"] == "user" else "系统范围",
                         note=LIMITS.get(row["limit"], ""), proofLabel=PROOFS.get(row["proof"], ""))
            words = "\n".join(entry[k] for k in ("name","path","target","ownerName","handler","clsid","evidence")).casefold()
            self._rows.append((entry, words))
        self._search()

    def _search(self):
        terms = self._query.casefold().split()
        self._matches = [row for row, words in self._rows if (not self._kind or row["kind"] == self._kind)
                         and (not self._missing or row["state"] == "missing") and all(word in words for word in terms)]
        self._page = 0
        self.changed.emit()

    def _available(self):
        b = self.backend
        return b.page == 7 and b.maintenanceMode == 7 and not b.busy

    @Slot(str, str, bool)
    def filter(self, kind, query, missing):
        if not self._available() or self.backend._pending or (kind and kind not in KINDS):
            return
        self._kind, self._query, self._missing = kind, query[:256], missing
        self._search()

    @Slot(int)
    def turn(self, offset):
        target = self._page + offset
        if (self._available() and not self.backend._pending and offset in (-1, 1)
                and 0 <= target * self.PAGE_SIZE < len(self._matches)):
            self._page = target
            self.changed.emit()

    @Property("QVariantMap", notify=changed)
    def view(self):
        start = self._page * self.PAGE_SIZE
        return dict(rows=self._matches[start:start+self.PAGE_SIZE], page=self._page+1,
                    pages=max(1,(len(self._matches)+self.PAGE_SIZE-1)//self.PAGE_SIZE),
                    total=len(self._rows), count=len(self._matches), query=self._query, missing=self._missing,
                    kind=self._kind, gaps=self._gaps, ready=self._ready, stopped=self._stopped)

    def selected(self, index):
        position = self._page*self.PAGE_SIZE + index
        if self._available() and 0 <= index < self.PAGE_SIZE and position < len(self._matches):
            return self._matches[position]
        return None

    @Slot(int)
    def details(self, index):
        row = self.selected(index)
        if not row:
            return
        b = self.backend
        tr = b.ui_text
        facts = [" · ".join(tr(row[k]) for k in ("category","location","status"))]
        for label, key in (("位置","path"),("目标","target"),("处理程序","handler"),("CLSID","clsid"),
                           ("所属软件","ownerName"),("匹配路径","evidence")):
            if row[key]:
                facts.append(tr(label) + "\n" + row[key])
        facts.extend(tr(row[k]) for k in ("proofLabel","note") if row[k])
        b._maintenance_detail = dict(row, kind=row["category"], scope=row["location"])
        b._maintenance_detail_text = "\n\n".join(facts)
        # The details dialog may open only a checked local directory. The
        # originating registry path is never sent to a shell launcher.
        folder = row["state"] in ("present","missing") and b._maintenance_folder() is not None
        b.maintenanceDetailRequested.emit(row["name"], b._maintenance_detail_text, folder, bool(row["ownerId"]))

    def reviewed(self, payload):
        if not self._available() or not self._ready or self._stopped or self._gaps:
            return False
        start = self._page*self.PAGE_SIZE
        return any(row["canBackup"] and row["path"] == payload.get("path") and row["revision"] == payload.get("revision")
                   for row in self._matches[start:start+self.PAGE_SIZE])

    @Slot(int)
    def backup(self, index):
        row = self.selected(index)
        if not row or self.backend._pending:
            return
        payload = dict(path=row["path"], revision=row["revision"])
        if not self.reviewed(payload):
            return
        tr = self.backend.ui_text
        description = ("仅保存所选发送到入口，不包含它指向的文件。" if row["kind"]=="send"
                       else "仅导出所选登记及其子项，不包含指向的程序或 DLL。")
        body = "\n\n".join((row["path"], tr(description),
                            tr("备份可能包含路径和参数。ZIP 保存在本机，不修改原项。"),
                            r"%LocalAppData%\ClearSweep\Backups\DesktopIntegration"))
        self.backend._confirm("shell-backup", tr("备份此桌面集成项？"), body, **payload)
