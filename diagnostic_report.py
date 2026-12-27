"""Opt-in, local-only diagnostics. Never copy raw logs or provider errors to the report."""
from collections import Counter
from ctypes import windll
from pathlib import Path
import sys
from threading import Event

from PySide6.QtCore import QObject, Property, QRunnable, QThreadPool, Signal, Slot
from bridge_client import invoke, valid_snapshot
import desktop_account
from operations import write_atomic


SECTIONS = {"system":"系统与版本", "timing":"启动耗时", "hardware":"硬件摘要",
            "storage":"磁盘与卷", "history":"操作统计"}
STATES = ("完成", "部分完成", "失败", "已取消", "待重启", "待核对")
HISTORY_FIELDS = ("记录总数", *STATES, "其他状态", "无法读取的记录")


def count_history(journal, stop):
    records, skipped = journal.list_entries(stop, discover_backups=False)
    counts = Counter(row["state"] if row["state"] in STATES else "其他状态" for row in records)
    return {"记录总数":len(records), **{key:counts[key] for key in (*STATES,"其他状态")},
            "无法读取的记录":skipped}


def hardware_lines(section, result, tr):
    if not valid_snapshot("diagnostic-" + section, result):
        return [tr("无法读取此项，请刷新重试。")]

    def size(n):
        return f"{n / 2**30:,.2f} GiB"

    def name(value):
        return tr("其他或未知") if value == "other" else value

    lines = []
    for key, title in (("processors","处理器"), ("memory","系统物理内存"), ("graphics","图形适配器"),
                       ("disks","物理磁盘"), ("volumes","本地固定卷")):
        if key not in result:
            continue
        rows = result[key]
        if not rows:
            lines.append(tr(title)+"  ·  "+tr("无法读取" if rows is None else "未发现"))
            continue
        for number, row in enumerate(rows, 1):
            label = tr(title) + (f" {number}" if len(rows)>1 else "")
            if key == "processors":
                info = [name(row["vendor"]), tr("核心数")+" "+str(row["cores"]),
                        tr("逻辑处理器")+" "+str(row["threads"])]
            elif key == "memory":
                info = [size(row["size"])]
            elif key == "graphics":
                info = [name(row["vendor"])]
            elif key == "disks":
                info = [name(row["media"]), name(row["bus"]), size(row["size"])]
            elif row["size"] is None:
                info = [tr("无法读取")]
            else:
                info = [size(row["size"]), tr("可用空间")+" "+size(row["free"])]
            lines.append("  ·  ".join([label, *info]))
    if section == "storage":
        lines.append(tr("磁盘和卷分别编号，编号不表示对应关系。"))
    return lines


class Result(QObject):
    done = Signal(str, object)


class ReadSection(QRunnable):
    def __init__(self, key, sid, journal):
        super().__init__()
        self.key, self.sid, self.journal = key, sid, journal
        self.stop = Event()
        self.signal = Result()

    @Slot()
    def run(self):
        try:
            desktop_account.require_account(self.sid)
            if self.key == "history":
                data = count_history(self.journal, self.stop)
            else:
                data = invoke("diagnostic-"+self.key, expectedAccount=self.sid, scan_stop=self.stop)
            desktop_account.require_account(self.sid)
        except Exception:
            # No raw exception text: providers can return file names, accounts and host names.
            data = None
        if not self.stop.is_set():
            self.signal.done.emit(self.key, data)


class DiagnosticReport(QObject):
    changed = Signal()

    def __init__(self, parent):
        super().__init__(parent)
        self._jobs = {}
        self._selected = set()
        self._lines = {}
        self._notice = ""
        self._revision = 0
        self._active = False

    @Property("QStringList", notify=changed)
    def selected(self):
        return [key for key in SECTIONS if key in self._selected]

    @Property(bool, notify=changed)
    def loading(self):
        return bool(self._jobs)

    @Property(str, notify=changed)
    def notice(self):
        return self._notice

    @Property(str, notify=changed)
    def preview(self):
        tr = self.parent().ui_text
        if not self._selected:
            return ""
        lines = [tr("ClearSweep 本机诊断报告")]
        for key in self.selected:
            lines.extend(["", "— "+tr(SECTIONS[key])+" —"])
            lines.extend(self._lines.get(key, [tr("正在读取…")]))
        return "\n".join(lines)

    @Property(bool, notify=changed)
    def ready(self):
        return self._active and bool(self._selected) and not self._jobs and self._selected == self._lines.keys()

    def _forget(self, key):
        if key in self._jobs:
            self._jobs.pop(key).stop.set()
        self._lines.pop(key, None)

    def _read(self, key):
        backend = self.parent()
        if key in ("system","timing"):
            system, timing = backend.startup_sections()
            if key == "system":
                version = sys.getwindowsversion()
                system.append("Windows NT  " + ".".join(map(str,(version.major,version.minor,version.build))))
                system.append(backend.ui_text("管理员进程" if windll.shell32.IsUserAnAdmin() else "普通权限进程"))
            self._lines[key] = system if key == "system" else timing
            return
        job = ReadSection(key, backend._session.process, backend._journal)
        self._jobs[key] = job
        job.signal.done.connect(self._received)
        QThreadPool.globalInstance().start(job)

    @Slot(str, object)
    def _received(self, key, data):
        job = self._jobs.get(key)
        if not self._active or not job or job.signal is not self.sender() or job.stop.is_set():
            return
        del self._jobs[key]
        tr = self.parent().ui_text
        if data is None or (key == "history" and (not isinstance(data,dict) or set(data) != set(HISTORY_FIELDS)
                or not all(type(value) is int and value >= 0 for value in data.values()))):
            self._lines[key] = [tr("无法读取此项，请刷新重试。")]
        elif key == "history":
            self._lines[key] = [tr(label)+"  ·  "+str(data[label]) for label in HISTORY_FIELDS]
        else:
            self._lines[key] = hardware_lines(key, data, tr)
        self.changed.emit()

    @Slot()
    def begin(self):
        self.close()
        self._active = True
        self._selected = {"system","timing"}
        self.refresh()

    @Slot()
    def close(self):
        self._active = False
        self._revision += 1
        for key in self.selected:
            self._forget(key)
        self._selected.clear()
        self._notice = ""
        self.changed.emit()

    @Slot(str)
    def toggle(self, key):
        if not self._active or key not in SECTIONS:
            return
        self._revision += 1
        self._notice = ""
        if key in self._selected:
            self._selected.remove(key)
            self._forget(key)
        else:
            self._selected.add(key)
            self._read(key)
        self.changed.emit()

    @Slot()
    def refresh(self):
        if not self._active:
            return
        self._revision += 1
        self._notice = ""
        for key in self.selected:
            self._forget(key)
            self._read(key)
        self.changed.emit()

    @Slot()
    def save(self):
        backend = self.parent()
        if not self.ready or backend.picker.active or not backend._account_ok("diagnostics", {}):
            return
        revision, preview = self._revision, self.preview
        backend.picker.request("save", "保存本机诊断报告",
            lambda path:self._write(path, revision, preview), extension=".txt", filename="ClearSweep-diagnostics.txt")

    def _write(self, path, revision, preview):
        if not self._active:
            return
        if not self.ready or revision != self._revision or self.preview != preview:
            self._notice = "内容已变化，请重新预览后保存。"
        elif self.parent()._account_ok("diagnostics", {}):
            try:
                write_atomic(Path(path), preview.encode("utf-8-sig"))
                self._notice = "诊断报告已保存。"
            except OSError:
                self._notice = "保存失败。请检查目录权限与文件占用后重试。"
        self.changed.emit()
