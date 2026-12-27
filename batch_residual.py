"""Scan queue results separately and show filesystem evidence shared across them."""

import ntpath

from PySide6.QtCore import QObject, Property, Signal, Slot

from bridge_client import lock_scan_rows, stop_scan_result


ACTION = "batch-residuals"
FILE_KINDS = {"文件夹", "文件", "快捷方式"}


def _path_key(path):
    return ntpath.normcase(ntpath.normpath(path)) if path and ntpath.isabs(path) else ""


def _signature(row):
    return (_path_key(row["path"]), row.get("evidence"), row.get("risk"), row.get("bytes"), row.get("stamp"))


def _roots(paths):
    return tuple(key.rstrip("\\") for key in map(_path_key, paths) if key)


def _under(path, roots):
    key = _path_key(path)
    return any(key == root or key.startswith(root + "\\") for root in roots)


def _outermost(key, folders):
    """Walk Windows path components, never a raw string prefix or a common drive."""
    result = key
    while key:
        parent = ntpath.dirname(key)
        if parent == key:
            break
        if parent in folders:
            result = parent
        key = parent
    return result


def selected_roots(rows):
    chosen = {}
    for row in rows:
        if row.get("selected") and row.get("canClean") and row.get("kind") == "文件夹":
            key = _path_key(row["path"])
            if key:
                chosen.setdefault(key, row)
    return [row for key, row in chosen.items() if _outermost(key, chosen) == key]


def marked_rows(rows):
    roots = _roots(row["path"] for row in selected_roots(rows))
    if not roots:
        return rows
    return [dict(row, included=True) if row.get("kind") == "文件夹" and
            _path_key(row["path"]) not in roots and _under(row["path"], roots) else row for row in rows]


def remaining_rows(rows, recycled):
    roots = _roots(recycled)
    kept = []
    for row in rows:
        if row.get("kind") in FILE_KINDS and _under(row["path"], roots):
            continue
        if row.get("kind") == "文件夹" and any(root.startswith(_path_key(row["path"]) + "\\") for root in roots):
            row = dict(row, selected=False, canClean=False, bytes=0, size="—", stamp="", needsRescan=True,
                       risk="子目录已回收，请重新扫描")
        kept.append(row)
    return kept


def scan_batch(targets, stop, invoke, progress):
    reports = []
    for index, target in enumerate(targets, 1):
        if stop.is_set():
            break
        prefix = f"{index}/{len(targets)} · {target['app']['name']}"
        progress(prefix + " · 正在核对残留", 0)
        try:
            result = invoke("cleanup", app=target["app"], scan_stop=stop,
                            scan_progress=lambda stage, count: progress(prefix + " · " + stage, count))
        except (OSError, RuntimeError) as error:
            reports.append(dict(target=target, data={}, error=str(error)))
        else:
            reports.append(dict(target=target, data=result, error=""))
            if stop.is_set():
                stop_scan_result(result)
            if result.get("scan", {}).get("cancelled"):
                break
    cancelled = stop.is_set() or any(report["data"].get("scan", {}).get("cancelled") for report in reports)
    return dict(reports=reports, total=len(targets), cancelled=cancelled)


class BatchResidualReview(QObject):
    changed = Signal()

    def __init__(self, backend):
        super().__init__(backend)
        self._backend = backend
        self._groups = {}
        self._active = ""
        self._shared = []
        self._message = ""

    @Property("QVariantList", notify=changed)
    def groups(self):
        return [
            dict(id=identity, name=group["target"]["app"]["name"],
                 version=group["target"]["app"]["version"], count=len(group["rows"]),
                 selection=len(selected_roots(group["rows"])),
                 state=group["state"], detail=group["detail"])
            for identity, group in self._groups.items()
        ]

    @Property(str, notify=changed)
    def activeId(self):
        return self._active

    @Property("QVariantList", notify=changed)
    def rows(self):
        group = self._groups.get(self._active)
        return marked_rows(group["rows"]) if group else []

    def explanation_row(self, index):
        group = self._groups.get(self._active)
        if group and 0 <= index < len(group["rows"]):
            return group["rows"][index], group["state"] not in ("已扫描","预览部分内容")
        return None, True

    @Property("QVariantList", notify=changed)
    def shared(self):
        return self._shared

    @Property(str, notify=changed)
    def message(self):
        return self._message

    @Slot()
    def scan(self):
        if self._backend.busy or self._backend.uninstallQueue.running:
            return
        targets = self._backend.uninstallQueue.residual_targets()
        if targets:
            self._backend._submit(ACTION, targets=targets)

    def _make_group(self, target, data, error):
        app_id = target["app"]["id"]
        old = self._groups.get(app_id, {})
        checked = ({_signature(row) for row in old["rows"] if row["selected"]}
                   if old.get("target") == target else set())
        scan = data.get("scan", {})
        read_only = bool(error or scan.get("cancelled") or not data.get("inventoryComplete", True))
        rows = []
        for row in data.get("items", []):
            if not isinstance(row.get("path"), str) or not row["path"]:
                continue
            item = dict(row, canClean=not read_only and bool(row.get("canClean")), selected=False)
            if item.get("kind") == "文件夹" and item["canClean"] and _signature(item) in checked:
                item["selected"] = True
            rows.append(item)
        if read_only:
            lock_scan_rows(rows)
        if error:
            state, detail = "读取失败", error
        elif scan.get("cancelled"):
            state, detail = "扫描中断", scan.get("reason") or "保留本组的部分证据"
        elif read_only:
            state, detail = "清单读取受限", "可查看已读取的证据，重新扫描后再勾选。"
        else:
            state = "预览部分内容" if data.get("filePreviewPartial") else "已扫描"
            detail = "可在此勾选目录并打开单项审阅。"
        return dict(target=target, rows=rows, state=state, detail=detail)

    def invalidate(self, identity=None):
        if not self._groups:
            return
        for key, group in self._groups.items():
            if identity is None or key == identity:
                lock_scan_rows(group["rows"])
                group.update(state="需重新扫描", detail="可查看已读取的证据，重新扫描后再勾选。")
        if identity is None:
            self._message = "需重新扫描"
        self._rebuild_shared()

    def finished(self, result, error):
        if error:
            self._message = "批量扫描未完成 · " + error
            self.changed.emit()
            return
        self._groups = {
            report["target"]["app"]["id"]: self._make_group(report["target"], report["data"], report["error"])
            for report in result["reports"]
        }
        if self._active not in self._groups:
            self._active = next(iter(self._groups), "")
        count = len(result["reports"])
        failed = sum(group["state"] == "读取失败" for group in self._groups.values())
        state = "扫描已停止" if result["cancelled"] else "扫描已结束"
        self._message = f"{state} · 已处理 {count} / {result['total']} 组"
        if failed:
            self._message += f" · {failed} 组读取失败"
        self._rebuild_shared()

    def _rebuild_shared(self):
        # Retain per-app evidence. Preview files belong to their containing
        # folder and are not extra shared roots.
        folders = {}
        for group in self._groups.values():
            for row in group["rows"]:
                if row.get("kind") == "文件夹":
                    folders.setdefault(_path_key(row["path"]), row["path"])
        by_path = {}
        for identity, group in self._groups.items():
            app = group["target"]["app"]
            for row in group["rows"]:
                key = _path_key(row["path"])
                if not key or row.get("kind") not in FILE_KINDS or row.get("parent"):
                    continue
                kind = row["kind"]
                root = _outermost(key, folders) if kind == "文件夹" else key
                match = by_path.setdefault((kind, root), dict(key=f"{kind}:{root}", kind=kind,
                                                              path=folders.get(root, row["path"]), owners={}))
                owner = match["owners"].setdefault(identity, dict(id=identity, name=app["name"], version=app["version"],
                                                                  evidence=row.get("evidence", ""), entries=[],
                                                                  risk=row.get("risk", ""), canClean=row["canClean"]))
                owner["entries"].append(dict(path=row["path"], nested=key != root, kind=kind,
                                             evidence=row.get("evidence", ""), risk=row.get("risk", "")))
        self._shared = [
            dict(match, owners=list(match["owners"].values()))
            for match in by_path.values() if len(match["owners"]) > 1
        ]
        self._shared.sort(key=lambda row: (_path_key(row["path"]), row["kind"]))
        self.changed.emit()

    @Slot(str)
    def select(self, identity):
        if identity in self._groups and identity != self._active:
            self._active = identity
            self.changed.emit()

    @Slot(int, bool)
    def toggle(self, index, checked):
        rows = self._groups.get(self._active, {}).get("rows", [])
        if self._backend.busy or self._backend.uninstallQueue.running or not 0 <= index < len(rows):
            return
        row = rows[index]
        if row["kind"] == "文件夹" and row["canClean"]:
            row["selected"] = checked
            self.changed.emit()

    @Slot()
    def openReview(self):
        if self._backend.busy or self._backend.uninstallQueue.running or self._active not in self._groups:
            return
        target = self._groups[self._active]["target"]
        self._backend._begin_residual_review(target["app"], group=target["group"], batch_identity=self._active)

    def use_live_results(self, identity, data):
        if identity not in self._groups:
            return
        target = self._groups[identity]["target"]
        updated = self._make_group(target, data, "")
        selected = {_signature(row) for row in updated["rows"] if row["selected"]}
        for row in data["items"]:
            row["selected"] = bool(row.get("kind") == "文件夹" and row.get("canClean") and _signature(row) in selected)
        self._groups[identity] = updated
        self._rebuild_shared()

    def remember_selection(self, identity, row, checked):
        for saved in self._groups.get(identity, {}).get("rows", []):
            if saved["kind"] == "文件夹" and saved["canClean"] and _signature(saved) == _signature(row):
                saved["selected"] = checked
                self.changed.emit()
                break

    def forget(self, identity):
        if self._groups.pop(identity, None) is not None:
            if self._active == identity:
                self._active = next(iter(self._groups), "")
            self._rebuild_shared()

    def recycled(self, paths):
        if not paths or not self._groups:
            return
        for group in self._groups.values():
            group["rows"] = remaining_rows(group["rows"], paths)
            if any(row.get("needsRescan") for row in group["rows"]):
                group.update(state="需重新扫描", detail="子目录已回收，请重新扫描")
        self._rebuild_shared()

    def review_scope(self, roots, rows, identity):
        """Freeze one receipt scope per root before showing the confirmation."""
        scope = []
        for row in roots:
            key = _path_key(row["path"])
            included = {item["path"] for item in rows if item.get("kind") == "文件夹"
                        and _path_key(item["path"]) != key and _under(item["path"], (key,))}
            links = []
            for owner, group in self._groups.items():
                if owner == identity:
                    continue
                target = group["target"]
                for item in group["rows"]:
                    if item.get("kind") != "文件夹":
                        continue
                    other = _path_key(item["path"])
                    if other == key:
                        relation = "同一目录"
                    elif _under(other, (key,)):
                        relation = "随父目录处理"
                    elif other and _under(key, (other,)):
                        relation = "仅处理其中的子目录"
                    else:
                        continue
                    links.append(dict(appId=owner, app=target["app"]["name"], group=target.get("group", ""),
                                      path=item["path"], relation=relation))
            scope.append(dict(path=row["path"], bytes=row.get("bytes", 0),
                              included=sorted(included, key=_path_key), links=links))
        return scope

    def shared_in(self, paths):
        roots = [dict(path=path) for path in paths]
        return sum(bool(item["links"]) for item in self.review_scope(roots, [], self._active))

    def rules_changed(self):
        if self._groups:
            for group in self._groups.values():
                group.update(state="需重新扫描", detail="排除规则已更新，重新扫描后可核对可用操作。")
                lock_scan_rows(group["rows"])
            self._message = "排除规则已更新，可重新扫描以核对处理条件。"
            self._rebuild_shared()
