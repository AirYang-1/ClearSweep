"""Directory totals and snapshot comparison, computed from local scan results."""
from datetime import datetime, timezone
from hashlib import sha256
import heapq
import json
import os
from pathlib import Path
import re
import stat
from threading import Event
from time import monotonic
from uuid import uuid4

from PySide6.QtCore import QObject, Property, QRunnable, QThreadPool, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices
from bridge_client import invoke
from operations import write_atomic


SNAPSHOT_ENTRIES = 10_000
SNAPSHOT_MAX_BYTES = 16 * 1024 * 1024
SNAPSHOT_NAME = re.compile(r"(\d{8}T\d{12})-([fp])-[0-9a-f]{32}\.json")
SNAPSHOT_CLOCK = "%Y%m%dT%H%M%S%f"
SOCIAL_DATA_FOLDERS = frozenset(("xwechat_files", "wechat files", "tencent files"))


def linked(info):
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def scan_space(path, stop, progress, *, max_entries=500_000, max_seconds=30, excluded_paths=(), resolved_scope=""):
    root = Path(os.path.abspath(path))
    if not root.is_absolute() or (os.name == "nt" and len(root.drive) != 2):
        raise ValueError("请选择本机磁盘上的目录。")
    for item in (*reversed(root.parents), root):
        info = item.lstat()
        if not stat.S_ISDIR(info.st_mode) or linked(info):
            raise ValueError("请选择普通目录。空间分析会跳过符号链接和重解析点。")

    scope = set()
    raw_prefix = os.path.normcase(str(root)).rstrip(os.sep) + os.sep
    prefix = os.path.normcase(resolved_scope or str(root)).rstrip(os.sep) + os.sep
    if excluded_paths:
        for rule in excluded_paths:
            rule = os.path.normcase(os.path.normpath(rule))
            boundary = rule.rstrip(os.sep) + os.sep
            if prefix.startswith(boundary):
                raise ValueError("所选目录命中路径排除规则。")
            if rule.startswith(prefix):
                scope.add(rule)

    entries = skipped = unreadable = 0
    excluded = 0
    reason = limit_detail = ""
    next_progress = monotonic()
    deadline = next_progress + max_seconds
    directories, files = [], []
    snapshot = {}
    omitted = set()
    snapshot_limited = False

    def record(name, size=None):
        nonlocal snapshot_limited
        if len(snapshot) + len(omitted) >= SNAPSHOT_ENTRIES:
            snapshot_limited = True
        elif size is None:
            omitted.add(name)
        else:
            snapshot[name] = size

    def remember(results, item, limit=100):
        if len(results) < limit:
            heapq.heappush(results, item)
        else:
            heapq.heappushpop(results, item)

    def walk(directory, depth):
        nonlocal entries, skipped, unreadable, excluded, next_progress, reason, limit_detail
        total = 0
        try:
            with os.scandir(directory) as children:
                for child in children:
                    now = monotonic()
                    if stop.is_set() or entries >= max_entries or now >= deadline:
                        reason = "已取消" if stop.is_set() else "已达扫描上限"
                        if reason != "已取消":
                            limit_detail = "已达检查项数上限" if entries >= max_entries else "已达扫描时间上限"
                        break
                    entries += 1
                    if now >= next_progress:
                        progress(entries)
                        next_progress = now + 0.2
                    if scope and prefix + os.path.normcase(child.path)[len(raw_prefix):] in scope:
                        excluded += 1
                        if depth == 0:
                            record(child.name)
                        continue
                    try:
                        info = child.stat(follow_symlinks=False)
                    except OSError:
                        skipped += 1
                        unreadable += 1
                        if depth == 0:
                            record(child.name)
                        continue
                    if linked(info):
                        skipped += 1
                        if depth == 0:
                            record(child.name)
                    elif stat.S_ISDIR(info.st_mode):
                        if depth >= 95:
                            skipped += 1
                            unreadable += 1
                            continue
                        previous_unreadable = unreadable
                        size = walk(child.path, depth + 1)
                        total += size
                        if depth == 0:
                            remember(directories, (size, child.path, child.name, ""))
                            if reason or previous_unreadable != unreadable:
                                record(child.name)
                            else:
                                record(child.name, size)
                        if reason:
                            break
                    elif stat.S_ISREG(info.st_mode):
                        total += info.st_size
                        modified = str(info.st_mtime_ns // 100 + 116444736000000000)
                        remember(files, (info.st_size, child.path, child.name, modified))
                        if depth == 0:
                            record(child.name, info.st_size)
        except OSError:
            if depth == 0:
                raise
            skipped += 1
            unreadable += 1
        return total

    total = walk(root, 0)

    def rows(items):
        return [dict(bytes=size, path=path, name=name, size=size_text(size), modified=modified,
                     protectedData=bool(modified) and any(folder.casefold() in SOCIAL_DATA_FOLDERS for folder in
                         (Path(resolved_scope or root) / Path(path).relative_to(root)).parent.parts))
                for size, path, name, modified in sorted(items, reverse=True)]

    limited = bool(reason or snapshot_limited)
    details = dict(reason=limit_detail or ("已达快照记录上限" if snapshot_limited else ""),
                   skipped=skipped, excluded=excluded)
    coverage = None if stop.is_set() or (limited and not snapshot) else dict(
        entries=snapshot, omitted=sorted(omitted), complete=not limited, exclusions=sorted(scope), details=details)
    return dict(directories=rows(directories), files=rows(files), entries=entries,
                skipped=skipped, excluded=excluded, total=total, reason=reason or ("已取消" if stop.is_set() else ""),
                snapshot=coverage, limitDetail=limit_detail)


def snapshot_comparison(root, before, after):
    """Return the largest deltas and counts before the display limit is applied."""
    if before.get("exclusions", []) != after.get("exclusions", []):
        raise ValueError("两次扫描的路径排除规则不同。请选择同一口径的快照，或保存本次扫描。")
    previous, current = before["entries"], after["entries"]
    complete = before.get("complete", True) and after.get("complete", True)
    covered = previous.keys() | current.keys() if complete else previous.keys() & current.keys()
    covered -= set(before["omitted"]) | set(after["omitted"])
    changes = [(current.get(name, 0) - previous.get(name, 0), name) for name in covered]
    ranked = sorted((row for row in changes if row[0]), key=lambda row: (-abs(row[0]), row[1].casefold()))
    rows = [dict(name=name, path=str(Path(root) / name),
                 before=size_text(previous[name]) if name in previous else "—",
                 after=size_text(current[name]) if name in current else "—",
                 size=("+" if change > 0 else "−") + size_text(abs(change)))
            for change, name in ranked[:100]]
    return rows, len(ranked), len(covered)


def compare_snapshot(root, before, after):
    return snapshot_comparison(root, before, after)[0]


def partial_snapshot(snapshot):
    return not snapshot.get("complete", True) or bool(snapshot["omitted"]) or bool(snapshot.get("details", {}).get("skipped"))


def snapshot_coverage(snapshot):
    parts = ["部分范围" if partial_snapshot(snapshot) else "完整范围"]
    details = snapshot.get("details", {})
    if details.get("reason"):
        parts.append(details["reason"])
    for field, label in (("skipped", "跳过"), ("excluded", "排除")):
        if details.get(field):
            parts.append(f"{label} {details[field]:,} 项")
    return " · ".join(parts)


def read_saved_snapshot(path, scope=None):
    with path.open("rb") as stream:
        content = stream.read(SNAPSHOT_MAX_BYTES + 1)
    if len(content) > SNAPSHOT_MAX_BYTES:
        raise ValueError("快照文件过大。")
    record = json.loads(content)
    if not isinstance(record, dict) or (scope is not None and (record.get("version") != 1 or record.get("scope") != scope)):
        raise ValueError("快照版本或目录不匹配。")
    created = datetime.fromisoformat(record["created"])
    data = record["data"]
    def valid_name(name):
        return (isinstance(name, str) and name not in ("", ".", "..") and
                not any(char in name for char in ("/", "\\", ":", "\x00")))
    entries, omitted = data["entries"], data["omitted"]
    exclusions, details = data.get("exclusions", []), data.get("details", {})
    if (not isinstance(entries, dict) or not isinstance(omitted, list)
            or not isinstance(exclusions, list) or not all(isinstance(rule, str) for rule in exclusions)
            or type(data.get("complete", True)) is not bool or not isinstance(details, dict)
            or not isinstance(details.get("reason", ""), str)
            or any(type(details.get(key, 0)) is not int or details.get(key, 0) < 0 for key in ("skipped", "excluded"))
            or not all(valid_name(name) and type(size) is int and size >= 0 for name, size in entries.items())
            or not all(valid_name(name) for name in omitted)):
        raise ValueError("快照统计数据无效。")
    return created.astimezone(), data


def size_text(size):
    for unit in ("B", "KiB", "MiB", "GiB"):
        if size < 1024:
            return f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} TiB"


class ScanSignals(QObject):
    progress = Signal(int)
    done = Signal(object, str)


class SpaceScan(QRunnable):
    def __init__(self, path, stop):
        super().__init__()
        self.path, self.stop = path, stop
        self.signals = ScanSignals()

    def run(self):
        try:
            rules = invoke("exclusions", directory=os.path.abspath(self.path))
            result = scan_space(self.path, self.stop, self.signals.progress.emit,
                                excluded_paths=rules["paths"], resolved_scope=rules["scope"])
        except (OSError, ValueError, RuntimeError) as error:
            self.signals.done.emit(None, str(error))
        else:
            self.signals.done.emit(result, "")


class SpaceAnalysis(QObject):
    changed = Signal()

    def __init__(self, parent=None, *, picker):
        super().__init__(parent)
        self._path = ""
        self._status = "选择磁盘或目录，查看文件占用"
        self._scan_summary = ""
        self._operation_error = False
        self._directories, self._files = [], []
        self._stop = Event()
        self._cancelled = False
        self._limited = False
        self._rules_changed = False
        self._job = None
        self._picker = picker
        self._snapshot = None
        self._snapshot_history = []
        self._history_warning = ""
        self._clear_comparison()
        self._saved_current_snapshot = False

    def _clear_comparison(self):
        self._changes = []
        self._comparison_coverage = ""
        self._comparison_info = {}

    @Property(str, notify=changed)
    def path(self):
        return self._path

    @Property(str, notify=changed)
    def status(self):
        return self._status

    @Property(bool, notify=changed)
    def statusWarning(self):
        return not self.busy and bool(self._path) and (
            self._operation_error or self._snapshot is None or partial_snapshot(self._snapshot))

    @Property(bool, notify=changed)
    def busy(self):
        return self._job is not None

    @Property(bool, notify=changed)
    def stopping(self):
        return self.busy and self._stop.is_set()

    @Property(bool, notify=changed)
    def cancelled(self):
        return self._cancelled

    @Property(bool, notify=changed)
    def canRecycle(self):
        return bool(self._files) and not (self.busy or self._cancelled or self._limited)

    @Property(bool, notify=changed)
    def canGoUp(self):
        return bool(self._path and Path(self._path).parent != Path(self._path))

    @Property("QVariantList", notify=changed)
    def directories(self):
        return self._directories

    @Property("QVariantList", notify=changed)
    def files(self):
        return self._files

    @Property(bool, notify=changed)
    def canSnapshot(self):
        return not self.busy and self._snapshot is not None

    @Property(bool, notify=changed)
    def canSaveSnapshot(self):
        return self.canSnapshot and not self._saved_current_snapshot

    @Property("QVariantList", notify=changed)
    def snapshotHistory(self):
        return self._snapshot_history

    @Property(str, notify=changed)
    def historyWarning(self):
        return self._history_warning

    @Property(str, notify=changed)
    def comparisonCoverage(self):
        return self._comparison_coverage

    @Property("QVariantMap", notify=changed)
    def comparisonInfo(self):
        return self._comparison_info

    @Property("QVariantList", notify=changed)
    def changes(self):
        return self._changes

    def _snapshot_scope(self):
        return os.path.normcase(os.path.abspath(self._path))

    def _snapshot_file(self):
        root = Path(os.environ["LOCALAPPDATA"]) / "ClearSweep" / "DiskSnapshots"
        identity = self._snapshot_scope()
        return root / (sha256(identity.encode("utf-8")).hexdigest() + ".json")

    def _load_snapshot_history(self):
        self._snapshot_history = []
        self._history_warning = ""
        if not self._path:
            return
        legacy = self._snapshot_file()
        history = []
        try:
            for entry in legacy.with_suffix("").iterdir():
                match = SNAPSHOT_NAME.fullmatch(entry.name)
                if not match or not entry.is_file():
                    continue
                try:
                    created = datetime.strptime(match[1], SNAPSHOT_CLOCK).replace(tzinfo=timezone.utc).astimezone()
                except (ValueError, OverflowError):
                    continue
                coverage = "完整范围" if match[2] == "f" else "部分范围"
                history.append((created, entry.name, coverage))
        except FileNotFoundError:
            pass
        except OSError as error:
            self._history_warning = f"无法读取快照历史：{error}"
        try:
            created, old = read_saved_snapshot(legacy)
            history.append((created, "legacy", "旧版基线 · " + snapshot_coverage(old)))
        except FileNotFoundError:
            pass
        except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError, RecursionError):
            self._history_warning = self._history_warning or "旧版基线无法读取。"
        self._snapshot_history = [
            dict(id=identity, created=created.strftime("%Y-%m-%d %H:%M:%S"), coverage=coverage)
            for created, identity, coverage in sorted(history, reverse=True)
        ]

    @Slot()
    def refreshSnapshots(self):
        self._load_snapshot_history()
        self.changed.emit()

    @Slot()
    def saveSnapshot(self):
        if not self.canSaveSnapshot:
            return
        try:
            directory = self._snapshot_file().with_suffix("")
            created = datetime.now(timezone.utc)
            mark = "p" if partial_snapshot(self._snapshot) else "f"
            path = directory / f"{created.strftime(SNAPSHOT_CLOCK)}-{mark}-{uuid4().hex}.json"
            record = dict(version=1, scope=self._snapshot_scope(), created=created.isoformat(), data=self._snapshot)
            data = json.dumps(record, ensure_ascii=False).encode("utf-8")
            if len(data) > SNAPSHOT_MAX_BYTES:
                raise OSError("快照数据超过保存上限。")
            write_atomic(path, data, create_parent=True)
            self._saved_current_snapshot = True
            self._operation_error = False
            self._load_snapshot_history()
            self._status = f"已保存本次快照 · 本目录有 {len(self._snapshot_history)} 条记录"
            if partial_snapshot(self._snapshot):
                self._status += " · 部分范围"
        except OSError as error:
            self._operation_error = True
            self._status = f"保存快照失败：{error}"
        self.changed.emit()

    @Slot(str, result=bool)
    def compareSnapshot(self, identity):
        if not self.canSnapshot:
            return False
        self._clear_comparison()
        try:
            if not any(row["id"] == identity for row in self._snapshot_history):
                raise ValueError("请选择本目录的一条历史快照。")
            legacy = self._snapshot_file()
            path = legacy if identity == "legacy" else legacy.with_suffix("") / identity
            created, previous = read_saved_snapshot(path, None if identity == "legacy" else self._snapshot_scope())
            self._changes, count, covered = snapshot_comparison(self._path, previous, self._snapshot)
            self._comparison_info = dict(created=created.strftime("%Y-%m-%d %H:%M:%S"),
                                         count=count, covered=covered,
                                         partial=partial_snapshot(previous) or partial_snapshot(self._snapshot))
            self._status = self._scan_summary
            self._operation_error = False
            self._comparison_coverage = (
                f"逻辑大小 · 历史：{snapshot_coverage(previous)}\n"
                f"本次：{snapshot_coverage(self._snapshot)}"
            )
            self.changed.emit()
            return True
        except FileNotFoundError:
            self._load_snapshot_history()
            self._status = "这条快照已找不到，请选择本目录的其他快照。"
        except (OSError, ValueError, KeyError, AttributeError, TypeError, OverflowError, RecursionError) as error:
            self._status = f"无法对比快照：{error}"
        self._operation_error = True
        self.changed.emit()
        return False

    @Slot()
    def choose(self):
        if not self.busy:
            self._picker.request("folder", "选择要分析的磁盘或目录", self.scan, folder=self._path)

    @Slot(str)
    def scan(self, path):
        if self.busy or not path:
            return
        self._path = path
        self._snapshot_history = []
        self._history_warning = ""
        self._directories, self._files = [], []
        self._snapshot = None
        self._saved_current_snapshot = False
        self._clear_comparison()
        self._scan_summary = ""
        self._operation_error = False
        self._status = "正在读取目录…"
        self._cancelled = False
        self._limited = False
        self._rules_changed = False
        self._stop = Event()
        self._job = job = SpaceScan(path, self._stop)
        job.signals.progress.connect(self._progress)
        job.signals.done.connect(self._finished)
        self.changed.emit()
        QThreadPool.globalInstance().start(job)

    @Slot()
    def up(self):
        if self.canGoUp:
            self.scan(str(Path(self._path).parent))

    @Slot()
    def cancel(self):
        if self.busy and not self.stopping:
            self._stop.set()
            self._status = "正在停止扫描…"
            self.changed.emit()

    def invalidate_exclusions(self):
        if not self._path:
            return
        if self.busy:
            self._rules_changed = True
            self._stop.set()
        self._directories, self._files = [], []
        self._snapshot = None
        self._clear_comparison()
        self._scan_summary = ""
        self._status = "排除规则已更新，请重新扫描。"
        self.changed.emit()

    @Slot(str)
    def reveal(self, path):
        if path:
            folder = Path(path)
            if not folder.is_dir():
                folder = folder.parent
            if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder))):
                self._operation_error = True
                self._status = "无法在资源管理器打开位置"
                self.changed.emit()

    @Slot(int)
    def _progress(self, entries):
        if self.busy and not self.stopping and self.sender() is self._job.signals:
            self._status = f"统计目录内容 · 已检查 {entries:,} 项"
            self.changed.emit()

    @Slot(object, str)
    def _finished(self, result, error):
        if not self.busy or self.sender() is not self._job.signals:
            return
        job, self._job = self._job, None
        job.signals.deleteLater()
        if self._rules_changed:
            self._status = "排除规则已更新，请重新扫描。"
        elif error:
            self._status = f"扫描失败：{error}"
        else:
            self._directories, self._files = result["directories"], result["files"]
            # The cancel click can arrive after the worker queued its result.
            self._cancelled = self._stop.is_set() or result["reason"] == "已取消"
            self._limited = bool(result["reason"]) and not self._cancelled
            self._snapshot = None if self._cancelled else result.get("snapshot")
            reason = "已取消" if self._cancelled else result.get("limitDetail") or result["reason"]
            parts = [f"已检查 {result['entries']:,} 项", f"文件大小合计 {size_text(result['total'])}"]
            if result["skipped"]:
                parts.append(f"跳过 {result['skipped']:,} 项")
            if result["excluded"]:
                parts.append(f"按规则排除 {result['excluded']:,} 项")
            if reason or result["skipped"]:
                parts.append((reason + " · " if reason else "") + "部分结果")
            if reason:
                parts.append("重新扫描后才可回收文件")
            if not reason and self._snapshot and not self._snapshot.get("complete", True):
                parts.append("已达快照记录上限")
            self._status = self._scan_summary = " · ".join(parts)
        self._load_snapshot_history()
        self.changed.emit()
