"""Local operation records and export formatting for the history page."""
from contextlib import contextmanager
import csv
import io
from datetime import datetime
from html import escape
import json
import ntpath
import os
from pathlib import Path
import re
from uuid import uuid4

from bridge_client import ACTIVITY_ACTIONS, REGISTRY_CHANGES, SPACE_RECYCLES, activity_paths
import cache_rules
import system_protection as protection
from desktop_account import require_account


TRACKED = {
    "flush-dns": "刷新 DNS 缓存",
    "hosts-backup": "备份 Hosts",
    "hosts-pause": "暂停 Hosts 重复行",
    "hosts-resume": "恢复 Hosts 重复行",
    "deduplicate-user-path": "移除用户 PATH 重复项",
    "restore-user-path": "恢复用户 PATH",
    "create-startup-link": "创建登录启动快捷方式",
    "edit-startup-link": "编辑登录启动备注",
    "add-desktop-menu": "添加桌面右键入口",
    "remove-desktop-menu": "撤回桌面右键入口",
    "add-desktop-alias": "创建运行别名",
    "remove-desktop-alias": "撤回运行别名",
    "package-download": "获取并核对安装包",
    "package-open": "打开已核验的安装程序",
    protection.CREATE: "创建还原点",
    "enable-menu": "启用右键定位",
    "disable-menu": "撤回右键定位",
    "uninstall": "卸载软件",
    "uninstall-store": "卸载商店应用",
    "msi-uninstall": "MSI 卸载",
    "msi-repair": "MSI 修复",
    "msi-modify": "MSI 修改",
    "recycle": "回收残留",
    "remove-registry": "移除孤立登记",
    "backup-registry-group": "备份关联登记",
    "disable": "禁用启动入口",
    "restore": "恢复启动入口",
    "restore-files": "从备份恢复目录",
    "lock-diagnostic": "文件占用诊断",
    "lock-close": "请求关闭占用进程",
    "lock-end": "结束占用进程",
    **dict.fromkeys(SPACE_RECYCLES, "移入回收站"),
    **dict.fromkeys(REGISTRY_CHANGES, "备份并移除"),
    "recycle-bin-empty": "永久清空",
    "clipboard-clear": "清除当前内容",
}


def activity_target(action, payload):
    # Names are visible in redacted reports. Keep paths and account identifiers
    # out of the title, including names supplied by a shell extension.
    if action == "cache-recycle":
        return {"system": "临时文件", "models": "AI 模型"}.get(payload.get("section"), "应用缓存")
    if action == "shell-change":
        return "此电脑图标" if payload.get("mode") == "icons" else "右键菜单"
    if action == "remove-reference" and payload.get("referenceKind")=="应用图标登记":
        return "应用图标登记"
    return {"space-recycle": "磁盘占用", "tracking-recycle": "安装跟踪", "installer-recycle": "遗留安装包",
            "organize-recycle": "文件整理", "download-recycle": "下载文件",
            "duplicate-recycle": "重复文件", "remove-reference": "App Paths",
            "recycle-bin-empty": "回收站", "clipboard-clear": "剪贴板"}[action]

MSI_OPERATIONS = frozenset(("msi-uninstall", "msi-repair", "msi-modify"))
RETRY_ACTIONS = frozenset(("uninstall", "msi-uninstall"))
RETRY_FIELDS = ("id", "name", "publisher", "version", "location", "command", "key", "hive", "view", "source", "registryRevision")


def retry_snapshot(record):
    app = record.get("retryTarget")
    if (record.get("action") not in RETRY_ACTIONS or not isinstance(app, dict) or app.get("category") != "apps"
            or app.get("readOnly") is not False or not all(isinstance(app.get(field), str) for field in RETRY_FIELDS)
            or not app["registryRevision"] or app["id"] != record.get("appId")):
        return {}
    return app


def msi_outcome(action, result):
    code = result["exitCode"]
    if code == 0:
        if action == "msi-uninstall" and not result["canReview"]:
            return "待核对", "Windows Installer 已退出，尚未确认产品移除。请刷新软件清单。"
        if result["msiRemoved"]:
            return "完成", "Windows Installer 已确认产品移除。"
        return "完成", "Windows Installer 维护界面已结束，返回成功。"
    if code in (1641, 3010):
        return "待重启", f"Windows Installer 返回 {code}，请在重启后核对结果。"
    if code == 1602:
        return "已取消", "Windows Installer 操作已取消。"
    detail = {1605: "产品登记已失效", 1612: "无法获取安装源", 1618: "另一项安装正在进行",
              1625: "系统策略阻止操作"}.get(code, "请查看 Windows Installer 提示")
    return "失败", f"Windows Installer 返回 {code}（{detail}）。"

FILE_BACKUP_KIND = "独立文件备份"
BACKUP_ID = re.compile(r"[a-f0-9]{32}\Z")


def write_atomic(path, data, *, create_parent=False):
    from PySide6.QtCore import QIODevice, QSaveFile
    account = require_account()
    if create_parent:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    file = QSaveFile(str(path))
    if not file.open(QIODevice.WriteOnly):
        raise OSError(file.errorString())
    try:
        if file.write(data) != len(data):
            raise OSError(file.errorString())
        require_account(account)
        if not file.commit():
            raise OSError(file.errorString())
    except OSError:
        file.cancelWriting()
        raise


@contextmanager
def settings_lock(path, busy_message, *, timeout=250):
    """Serialize the read-modify-write cycle, not only the final file replacement."""
    from PySide6.QtCore import QLockFile
    require_account()
    path.parent.mkdir(parents=True, exist_ok=True)
    lock = QLockFile(str(path) + ".lock")
    if not lock.tryLock(timeout):
        if lock.error() == QLockFile.LockFailedError:
            raise BlockingIOError(busy_message)
        raise OSError("无法创建设置锁文件")
    try:
        yield
    finally:
        lock.unlock()


class HiddenListings:
    def __init__(self, path):
        self.path = path
        self.records = {}

    @staticmethod
    def identity(app):
        return [app.get(key, "") for key in ("name", "publisher", "version", "location", "command")]

    def load(self):
        try:
            records = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            records = {}
        if not isinstance(records, dict):
            raise ValueError("隐藏条目记录格式无效")
        self.records = records

    def contains(self, app):
        identity = self.records.get(app.get("id", "").casefold())
        return identity is not None and identity == self.identity(app)

    def set(self, app, hidden):
        from PySide6.QtCore import QLockFile
        require_account()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        lock = QLockFile(str(self.path) + ".lock")
        if not lock.tryLock(250):
            raise OSError("另一实例正在更新隐藏条目")
        try:
            self.load()
            records = dict(self.records)
            identity = app["id"].casefold()
            if hidden:
                records[identity] = self.identity(app)
            elif self.contains(app):
                records.pop(identity)
            write_atomic(self.path, json.dumps(records, ensure_ascii=False).encode("utf-8"))
            self.records = records
        finally:
            lock.unlock()


class InventoryView:
    columns = ("publisher", "size", "date", "version")
    default_columns = columns[:3]

    def __init__(self, path):
        self.path = path
        self.state = self._defaults()

    def _defaults(self):
        return dict(version=1, columns=list(self.default_columns), grouped=False, groups={}, favorites={})

    @staticmethod
    def group_name(text):
        return " ".join(text.split())

    @staticmethod
    def product_identity(app):
        return [str(app.get(key) or "").strip().casefold() for key in ("name", "publisher")]

    def _read(self):
        try:
            state = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return self._defaults()
        if (not isinstance(state, dict) or state.get("version") != 1 or not isinstance(state.get("columns"), list)
                or type(state.get("grouped")) is not bool or not isinstance(state.get("groups"), dict)):
            raise ValueError("软件视图设置格式无效")
        state["columns"] = [key for key in self.columns if key in state["columns"]]
        if not isinstance(state.setdefault("favorites", {}), dict):
            raise ValueError("软件收藏记录格式无效")
        return state

    def load(self):
        self.state = self._read()

    @contextmanager
    def locked_state(self):
        with settings_lock(self.path, "另一实例正在更新软件视图设置"):
            yield self._read()

    def _update(self, edit):
        with self.locked_state() as state:
            edit(state)
            write_atomic(self.path, json.dumps(state, ensure_ascii=False).encode("utf-8"))
            self.state = state

    def show_column(self, key, shown):
        if key not in self.columns:
            raise ValueError("未知列")
        def choose(state):
            current = set(state["columns"])
            if shown:
                current.add(key)
            else:
                current.discard(key)
            state["columns"] = [column for column in self.columns if column in current]
        self._update(choose)

    def reset_columns(self):
        self._update(lambda state: state.update(columns=list(self.default_columns)))

    def show_groups(self, visible):
        self._update(lambda state: state.update(grouped=visible))

    def is_favorite(self, app):
        return self.state["favorites"].get(app["id"].casefold()) == self.product_identity(app)

    def set_favorite(self, app, starred):
        def edit(state):
            identity = app["id"].casefold()
            if starred:
                state["favorites"][identity] = self.product_identity(app)
            elif state["favorites"].get(identity) == self.product_identity(app):
                state["favorites"].pop(identity)
        self._update(edit)

    def group_for(self, app):
        row = self.state["groups"].get(app.get("id", "").casefold())
        if isinstance(row, dict) and row.get("product") == self.product_identity(app):
            name = row.get("name")
            if isinstance(name, str) and 0 < len(name) <= 40 and name.isprintable():
                return name
        return ""

    @classmethod
    def checked_group(cls, name):
        name = cls.group_name(name)
        if len(name) > 40 or (name and not name.isprintable()):
            raise ValueError("分组名称最多 40 个字符")
        if name == "未分组":
            raise ValueError("请选择其他分组名称。未分组用于显示尚未分配的项目。")
        return name

    def assign_group(self, app, name):
        name = self.checked_group(name)
        def assign(state):
            groups = state["groups"]
            identity = app["id"].casefold()
            if not name:
                groups.pop(identity, None)
                return
            existing = (row.get("name") for row in groups.values() if isinstance(row, dict))
            label = next((value for value in existing if isinstance(value, str) and value.casefold() == name.casefold()), name)
            groups[identity] = dict(name=label, product=self.product_identity(app))
            state["grouped"] = True
        self._update(assign)


def _valid_review_scope(record):
    scope = record.get("reviewScope")
    if scope is None:
        return "reviewScope" not in record
    return (record["action"] == "recycle" and isinstance(scope, list)
            and all(isinstance(root, dict) and type(root.get("bytes")) is int and root["bytes"] >= 0
                    and isinstance(root.get("included"), list) and all(isinstance(p, str) for p in root["included"])
                    and isinstance(root.get("links"), list)
                    and all(isinstance(link, dict) and all(isinstance(link.get(k), str)
                            for k in ("group", "app", "appId", "path", "relation")) for link in root["links"])
                    for root in scope)
            and [root.get("path") for root in scope] == record["requested"])


def records_for_groups(records, groups):
    """Keep one operation ID and show only the roots linked to the requested uninstall groups."""
    result = []
    for record in records:
        if record["group"] in groups:
            result.append(record)
            continue
        scope = []
        for root in record.get("reviewScope", []):
            links = [link for link in root["links"] if link["group"] and link["group"] in groups]
            if links:
                scope.append(dict(root, links=links, included=[]))
        if not scope:
            continue
        owner = scope[0]["links"][0]
        paths = [root["path"] for root in scope]
        keys = {ntpath.normcase(path) for path in paths}
        items = [item for item in record["items"] if ntpath.normcase(item["path"]) in keys]
        completed = sum(item["kind"] == "回收站" for item in items)
        state = ("待核对" if record["state"] == "待核对" else "完成" if completed == len(paths)
                 else "部分完成" if items else "失败")
        # Never copy a diagnostic, install path or backup from unrelated roots.
        result.append(dict(record, group=owner["group"], app=owner["app"], appId=owner["appId"],
                           initiator=record["app"], version="", location="", source="", state=state,
                           requested=paths, reviewScope=scope, items=items, message="关联回收记录"))
    return result


HISTORY_PAGE_SIZE = 250


class StartupBackupIndex:
    """Group verified session labels without moving, rewriting or inferring old files."""

    def __init__(self, entries=()):
        groups = {}
        for index, entry in enumerate(entries):
            if not entry.get("disabled"):
                continue
            key = entry.get("batch") or ""
            utc = entry.get("savedUtc") or ""
            try:
                if (not re.fullmatch("[a-f0-9]{32}", key) or not int(key, 16)
                        or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{7}Z", utc)):
                    raise ValueError
                local = datetime.fromisoformat(utc).astimezone().strftime("%Y-%m-%d %H:%M:%S")
            except (ValueError, TypeError, OverflowError, OSError):
                key, utc, local = "unbatched", "", ""
            state = {"present": "ready", "conflict": "conflict", "startup-legacy": "legacy"}.get(
                entry.get("backupStatus"), "attention")
            filename = ntpath.basename(entry.get("record") or "")
            row = dict(entry, sourceIndex=index, savedLocal=local, batchKey=key, recordName=filename,
                       backupFilter=state)
            text = "\n".join([entry.get(k) or "" for k in ("name", "command", "path")] +
                             [filename, local, key if local else ""]).casefold()
            groups.setdefault(key, []).append((utc, text, row))
        self.batches = []
        self.rows = []
        for group in groups.values():
            group.sort(key=lambda item: item[0], reverse=True)
        for key, group in sorted(groups.items(), key=lambda pair: pair[1][0][0], reverse=True):
            self.batches.append(dict(key=key, latest=group[0][2]["savedLocal"], count=len(group)))
            self.rows.extend(group)

    def view(self, batch="", state="", query=""):
        batch = batch if any(group["key"] == batch for group in self.batches) else ""
        state = state if state in ("ready", "conflict", "attention", "legacy") else ""
        words = query.casefold().split()
        visible = [row for _, text, row in self.rows
                   if (not batch or row["batchKey"] == batch) and (not state or row["backupFilter"] == state)
                   and all(word in text for word in words)]
        return dict(batches=self.batches, total=len(self.rows), rows=visible, batch=batch, state=state, query=query,
                    conflicts=sum(row["backupFilter"] == "conflict" for row in visible))


def has_recovery(row):
    return any(item["kind"] in {"回收站", "注册表备份", "启动项备份", FILE_BACKUP_KIND}
               for item in row["items"])


class HistoryIndex:
    """One read-only snapshot. Page limits apply only after grouping and filtering."""
    def __init__(self, records):
        self.records = records
        self.backups = []
        self.by_group = {}
        for row in records:
            if has_recovery(row):
                self.backups.append(row)
            groups = {row["group"]}
            groups.update(link["group"] for root in row.get("reviewScope", []) for link in root["links"]
                          if link["group"])
            for group in groups:
                self.by_group.setdefault(group, []).append(row)

    def group(self, group):
        # Project shared receipts before exposing any directory or backup.
        return records_for_groups(self.by_group.get(group, ()), {group})

    def scope(self, app, recovery, group):
        if group:
            return [row for row in self.group(group) if has_recovery(row)]
        if not app:
            return self.backups if recovery else self.records
        groups = set()
        identity = app["id"].casefold()
        for row in self.records:
            app_id = row.get("appId")
            if isinstance(app_id, str) and app_id:
                matches = app_id.casefold() == identity
            else:
                matches = (row["app"].casefold() == app["name"].casefold() and bool(row["source"])
                           and row["source"].casefold() == app.get("source", "").casefold()
                           and row["location"].casefold() == app.get("location", "").casefold())
            if matches:
                groups.add(row["group"])
            for root in row.get("reviewScope", []):
                groups.update(link["group"] for link in root["links"]
                              if link["group"] and link["appId"].casefold() == identity)
        rows = records_for_groups(self.backups if recovery else self.records, groups)
        return [row for row in rows if has_recovery(row)] if recovery else rows

    @staticmethod
    def matches(row, query, keywords):
        name = row["app"].casefold()
        if query in name or query in row["id"].casefold() or query in row["group"].casefold():
            return True
        if any(query in link["app"].casefold() for root in row.get("reviewScope", []) for link in root["links"]):
            return True
        for item in row["items"]:
            if query in item.get("backupId", "").casefold():
                return True
            if item["kind"] in ("启动项备份", "注册表备份") and query in ntpath.basename(item["backup"]).casefold():
                return True
        terms = keywords(row["label"], row["state"]).casefold()
        if row["action"] in ACTIVITY_ACTIONS and query in keywords(row["app"], row["label"]).casefold():
            return True
        return query in terms or (" " in query and any(query in name + " " + pair for pair in terms.splitlines()))


class OperationJournal:
    def __init__(self, directory=None, backup_root=None):
        self.root = directory or Path(os.environ["LOCALAPPDATA"]) / "ClearSweep" / "Operations"
        self.backup_root = backup_root or self.root.parent / "FileBackups"

    def _save(self, record):
        write_atomic(self.root / (record["id"] + ".json"),
                     json.dumps(record, ensure_ascii=False).encode("utf-8"), create_parent=True)

    def start(self, action, payload, target, related):
        time = datetime.now().astimezone()
        identity = time.strftime("%Y%m%d-%H%M%S-%f") + "-" + uuid4().hex
        if action==protection.CREATE:
            target={"name":protection.label(payload["request"])}
            related = ""
        if action in ("enable-menu","disable-menu"):
            target = {"name":"ClearSweep", "source":"HKCU\\Software\\Classes"}
            related = ""
        if action in ACTIVITY_ACTIONS:
            target = {"name": activity_target(action, payload)}
            related = ""
        record = {
            "id": identity, "group": related or identity, "action": action, "label": TRACKED[action],
            "time": time.isoformat(timespec="seconds"), "state": "待核对",
            "app": target.get("name") or "未命名目标", "version": target.get("version") or "",
            "appId": target.get("id") or "",
            "source": target.get("source") or "", "location": target.get("location") or target.get("path") or "",
            "items": [], "requested": payload.get("paths", []),
            "message": "操作已登记，等待结果。程序中断时请核对实际状态。",
        }
        if action in ("enable-menu","disable-menu",protection.CREATE):
            record["account"]=payload["expectedAccount"]
        if action in ACTIVITY_ACTIONS:
            record.update(account=require_account(), requested=activity_paths(action, payload))
            if action == "cache-recycle" and "ruleVersion" in payload:
                applied = dict(section=payload.get("section"),version=payload["ruleVersion"],rules=payload.get("rules"))
                if not cache_rules.valid_rule_set(applied):
                    raise OSError(cache_rules.MISMATCH)
                record["cacheRuleSet"] = dict(applied,rules=list(applied["rules"]))
            if action == "duplicate-recycle":
                record["retained"] = list(dict.fromkeys(item["keepPath"] for item in payload["items"]))
            if action == "recycle-bin-empty":
                record["confirmedCount"] = payload["count"]
        if action == "recycle" and payload.get("backupFiles"):
            record["fileBatch"] = identity.rsplit("-", 1)[1]
        if action == "recycle" and "reviewScope" in payload:
            record["reviewScope"] = payload["reviewScope"]
            if not _valid_review_scope(record):
                raise OSError("审阅数据不完整，请重新扫描。")
        if action in RETRY_ACTIONS:
            candidate = dict({key: target.get(key, "") for key in RETRY_FIELDS},
                             category=target.get("category"), readOnly=target.get("readOnly"))
            if retry_snapshot(dict(record, retryTarget=candidate)):
                record["retryTarget"] = candidate
        self._save(record)
        return record

    def backup_registrations(self, record, anchor, registrations, export, stop, progress):
        items = []
        total = len(registrations)
        for registration in registrations:
            if stop.is_set():
                break
            try:
                receipt = export("backup-registry", anchor=anchor, item=registration)
            except (OSError, RuntimeError) as error:
                items.append(dict(kind="登记备份失败", path=registration["source"], view=registration["view"],
                                  backup="", error=str(error)))
            else:
                items.append(dict(kind="注册表备份", **receipt))
            self._save({**record, "items": items})
            progress("正在备份关联登记", len(items))
        completed = sum(item["kind"] == "注册表备份" for item in items)
        failed = len(items) - completed
        remaining = total - len(items)
        state = ("部分完成" if completed and (remaining or failed) else
                 "已取消" if remaining else "失败" if failed else "完成")
        message = f"备份成功 {completed} 条，失败 {failed} 条。"
        if remaining:
            message += f" 已停止，剩余 {remaining} 条未处理。"
        self._save({**record, "items": items, "state": state, "message": message})
        return dict(message=message, state=state)

    def _backup_item(self, batch, item):
        return dict(kind=FILE_BACKUP_KIND, path=item["path"],
                    backup=str(self.backup_root / batch / item["backupId"]), backupId=item["backupId"])

    def _discover_backups(self, record):
        batch = record.get("fileBatch")
        if not isinstance(batch, str) or not BACKUP_ID.fullmatch(batch) or not record["id"].endswith("-" + batch):
            return []
        root = self.backup_root / batch
        try:
            entries = list(root.iterdir()) if not (root.is_symlink() or root.is_junction()
                                                    or self.backup_root.is_symlink() or self.backup_root.is_junction()) else []
        except OSError:
            return []
        requested = {path.casefold() for path in record["requested"]}
        found = []
        for folder in entries:
            if not BACKUP_ID.fullmatch(folder.name):
                continue
            try:
                manifest = folder / "snapshot.json"
                if (folder.is_symlink() or folder.is_junction() or manifest.is_symlink()
                        or not manifest.is_file() or manifest.stat().st_size > 32768):
                    continue
                snapshot = json.loads(manifest.read_text(encoding="utf-8"))
                path = snapshot.get("path") if isinstance(snapshot, dict) else None
                if isinstance(path, str) and path.casefold() in requested:
                    found.append(self._backup_item(batch, dict(path=path, backupId=folder.name)))
            except (OSError, ValueError):
                continue
        return found

    def complete(self, record, data, error):
        result = data if isinstance(data, dict) else {}
        action = record["action"]
        if action in ACTIVITY_ACTIONS or action=="remove-registry":
            error = error or result.get("error", "")
        state, message = ("失败", error) if error else ("完成", result.get("message", str(data or "操作已完成。")))
        attachments = []
        if action in ("package-download","package-open","hosts-pause","hosts-resume") and result.get("cancelled"):
            state="已取消"
        if action==protection.CREATE:
            state = protection.history_state(result,error)
            if state=="完成":
                record["version"]="#"+str(result["sequence"])
            if error:
                message = protection.STATUS["unknown"] if state=="待核对" else protection.INVALID
        elif action=="remove-registry":
            if result.get("backup"):
                attachments.append(dict(kind="注册表备份", path=result["path"], backup=result["backup"],
                                        view=result["view"], account=result["account"], digest=result["digest"]))
            elif not error and message.startswith("已备份："):
                attachments.append(dict(kind="注册表备份", path=record["source"], backup=message[len("已备份："):]))
            if result.get("unverified"):
                state="待核对"
            elif result.get("cancelled") and not error:
                state="已取消"
            elif attachments and error:
                state="部分完成"
        elif result.get("unverified"):
            state = "待核对"
        elif action in REGISTRY_CHANGES:
            if result.get("backup"):
                attachments.append(dict(kind="注册表备份", **{field: result[field] for field in
                                    ("path", "backup", "view", "account", "digest")}))
                if error:
                    state = "部分完成"
        elif action == "recycle-bin-empty" and not error:
            state = "完成" if result.get("verifiedEmpty") is True else "待核对"
        elif action == "clipboard-clear" and not error:
            message = "已清除当前剪贴板。" if result["cleared"] else "当前剪贴板没有内容。"
        elif action == "uninstall" and not error:
            code = result.get("exitCode")
            state = {1602: "已取消", 3010: "待重启", 1641: "待重启"}.get(
                code, "完成" if result.get("canReview") else "待核对" if code == 0 else "失败")
            message = f"原卸载器退出代码 {code}。卸载登记" + ("仍存在。" if result.get("recordPresent") else "已不存在。")
        elif action == "uninstall-store" and not error:
            state = "完成" if result.get("verified") else "待核对"
        elif action in MSI_OPERATIONS and not error:
            state, message = msi_outcome(action, result)
        elif action == "recycle" or action in SPACE_RECYCLES:
            for item in result.get("items", []):
                attachments.append(dict(kind="回收站", path=item["path"], backup=item["recycledPath"]))
            if record.get("fileBatch"):
                attachments.extend(self._backup_item(record["fileBatch"], item) for item in result.get("backups", []))
            if error and attachments:
                state = "部分完成"
            message = error or result.get("message", message)
        elif action == "disable" and not error:
            attachments.append(dict(kind="启动项备份", path=record["location"], backup=result.get("record", "")))
        record = {**record, "state": state, "message": message, "items": attachments}
        if "retryTarget" in record and isinstance(result.get("account"), str) and result["account"]:
            record["retryAccount"] = result["account"]
            record["retryCompleted"] = datetime.now().astimezone().isoformat(timespec="seconds")
        self._save(record)
        return record

    def has_many_entries(self):
        # Look only far enough to decide whether to hand I/O to the worker.
        try:
            with os.scandir(self.root) as files:
                count = 0
                for entry in files:
                    if entry.name.lower().endswith(".json"):
                        count += 1
                        if count > HISTORY_PAGE_SIZE:
                            return True
        except OSError:
            pass  # list_entries reports errors other than a missing journal.
        return False

    def list_entries(self, stop=None, *, discover_backups=True):
        records = []
        skipped = 0
        try:
            paths = sorted((p for p in self.root.iterdir() if p.suffix.lower() == ".json"), reverse=True)
        except FileNotFoundError:
            return [], 0
        for path in paths:
            if stop is not None and stop.is_set():
                return [], 0
            try:
                if path.is_symlink() or path.is_junction():
                    raise ValueError("记录文件是链接")
                record = json.loads(path.read_text(encoding="utf-8"))
                if not isinstance(record, dict) or not (
                    record.get("id") == path.stem and record.get("group")
                    and all(isinstance(record.get(field), str) for field in
                        ("group", "app", "action", "label", "time", "state", "message", "version", "source", "location"))
                    and isinstance(record.get("items"), list)
                    and isinstance(record.get("requested"), list)
                    and isinstance(record.get("account", ""), str)
                    and isinstance(record.get("retained", []), list)
                    and all(isinstance(item, str) for item in record.get("retained", []))
                    and all(isinstance(item, dict) and all(isinstance(item.get(key), str)
                            for key in ("kind", "path", "backup"))
                            and isinstance(item.get("backupId", ""), str) for item in record["items"])
                    and all(isinstance(item, str) for item in record["requested"])
                    and _valid_review_scope(record)
                ):
                    raise ValueError("记录格式无效")
                if discover_backups and record.get("fileBatch") and not any(item["kind"] == FILE_BACKUP_KIND for item in record["items"]):
                    record["items"].extend(self._discover_backups(record))
                # Load protected settings details only for an explicit review.
                record.pop("settingsReceipt", None)
                counts = record.get("settingsCount")
                if not (isinstance(counts,dict) and set(counts)=={"layout","assignments","rules","applied"}
                        and all(type(n) is int and 0<=n<=20000 for n in counts.values())
                        and counts["applied"]<=counts["layout"]+counts["assignments"]+counts["rules"]):
                    record.pop("settingsCount",None)
                records.append(record)
            except (OSError, ValueError, RecursionError):
                skipped += 1
        return records, skipped


# Keep the first 15 columns and their raw values compatible with existing CSV imports.
INVENTORY_CSV_COLUMNS = (
    "应用", "发布者", "版本", "估算大小", "日期", "安装位置", "卸载命令", "注册表来源", "日期依据",
    "安装器申报日期", "登记更新时间", "首次发现", "发现类型", "最后一次观察到的版本变化", "条目状态",
    "登记视图", "稳定标识", "用户共享登记", "列表日期", "列表日期依据",
)


def _list_date(app):
    # Snapshot the date and evidence together. The category or day can change
    # while the save dialog is open.
    if "dateDisplay" in app and "dateDisplaySource" in app:
        return app["dateDisplay"], app["dateDisplaySource"] or "未提供"
    return app.get("date", "未提供"), app.get("dateSource") or "未提供"


def inventory_csv_row(app):
    store = app.get("category") == "store"
    discovery = ("首次入库" if app.get("firstCatalog") else "新发现") if app.get("firstSeen") else ""
    state = ("商店应用" if store else "受保护" if app.get("readOnly")
             else "可调用原卸载器" if app.get("command") else "无卸载命令")
    shared = "" if store else "是" if app.get("sharedUserRecord") else "否"
    return (app.get("name", ""), app.get("publisher", ""), app.get("version", ""), app.get("size", ""),
            app.get("date", ""), app.get("location", ""), app.get("command", ""), app.get("source", ""),
            app.get("dateSource", "未提供"), app.get("reportedDate", ""), app.get("registryUpdated", ""),
            app.get("firstSeen", ""), discovery, app.get("versionChanged", ""), state,
            app.get("view", ""), app["id"], shared, *_list_date(app))


def inventory_csv(rows):
    stream = io.StringIO(newline="")
    writer = csv.writer(stream)
    writer.writerow(INVENTORY_CSV_COLUMNS)
    for values in rows:
        writer.writerow(["'" + str(value) if str(value).lstrip().startswith(("=", "+", "-", "@"))
                         else value for value in values])
    return stream.getvalue().encode("utf-8-sig")


INVENTORY_HTML_COLUMNS = ("应用", "发布者", "版本", "估算大小", "登记视图", "日期", "日期依据")


def inventory_html_row(app):
    # The summary can distinguish the registry views without exposing key paths,
    # install directories, commands or account identifiers.
    if app.get("category") == "store":
        view = "商店应用 · Appx"
    elif app.get("sharedUserRecord"):
        view = "当前用户 · 32/64 位共享"
    else:
        scope = {"LocalMachine": "本机", "CurrentUser": "当前用户"}.get(app.get("hive"))
        bits = {"Registry32": "32 位", "Registry64": "64 位"}.get(app.get("view"))
        view = " · ".join(filter(None, (scope, bits))) or "未提供"
    return (app["name"], app["publisher"], app.get("version", ""), app.get("size", ""), view, *_list_date(app))


def html_table(title, headings, rows, *, language="zh"):
    def cells(tag, row):
        return "<tr>" + "".join(f"<{tag}>{escape(str(value))}</{tag}>" for value in row) + "</tr>"

    return (f'<!doctype html><html lang="{escape(language)}"><meta charset="utf-8">'
            + f'<title>{escape(title)}</title>'
            + "<style>body{font-family:system-ui,sans-serif;margin:2rem;color:#202332}"
              "table{border-collapse:collapse;width:100%;table-layout:fixed}"
              "td,th{padding:.7rem .5rem;border-bottom:1px solid #d9ddea;text-align:left;"
              "overflow-wrap:anywhere;white-space:pre-wrap;vertical-align:top}"
              "th{background:#edf0fa}</style>"
            + f"<h1>{escape(title)}</h1><table><thead>{cells('th', headings)}</thead><tbody>"
            + "".join(cells("td", row) for row in rows) + "</tbody></table></html>").encode("utf-8")
