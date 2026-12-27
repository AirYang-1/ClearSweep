"""Persist user-approved desktop uninstall targets and dispatch them serially."""

import json
import re

from PySide6.QtCore import QObject, Property, QLockFile, Signal, Slot

from operations import write_atomic
from desktop_account import require_account
from ui_strings import review_text


WAITING = "排队中"
RUNNING = "卸载中"
REVIEW = "待审阅残留"
VERIFY = "待核对"
TERMINAL = {REVIEW, VERIFY, "已取消", "待重启", "失败", "登记已变化", "已不在清单"}
CHECK = "queue-assess"
CHECK_STATES = {"found":"找到原卸载器", "msi":"Windows Installer 入口", "changed":"登记缺失或已变化",
                "unverified":"未能核实原卸载器", "missing":"原卸载器文件缺失"}
DECLARATIONS = {"declared":"同一程序另有静默参数", "identical":"静默与常规命令相同",
                "other":"静默声明指向其他程序", "none":"未登记静默命令",
                "invalid":"静默声明无法核对", "unknown":"未核对静默声明"}
INVALID = "队列检查结果与当前项目不一致，请重新检查。"
APP_FIELDS = ("id", "name", "publisher", "version", "location", "command", "key",
              "hive", "view", "source", "category", "registryRevision")


def desktop_ready(app):
    """Only the details and rescue pages also accept removable runtime components."""
    return (isinstance(app, dict) and app.get("readOnly") is False
            and app.get("category") in ("apps", "components")
            and app.get("hive") in ("CurrentUser", "LocalMachine")
            and app.get("view") in ("Registry32", "Registry64")
            and all(isinstance(app.get(field), str) and (field == "location" or app[field].strip())
                    for field in APP_FIELDS)
            and re.fullmatch(r"[1-9][0-9]{0,18}", app["registryRevision"]) is not None)


def registration_index(apps):
    """A duplicate registry identity is ambiguous even if the first row matches."""
    index = {}
    for app in apps:
        key = app["id"].casefold()
        index[key] = None if key in index else app
    return index


def matches_confirmation(current, target):
    return desktop_ready(current) and all(current[key] == target.get(key) for key in APP_FIELDS)


def assessment(data, targets):
    rows=data.get("items") if isinstance(data,dict) else None
    if (not isinstance(rows,list) or data.get("incomplete") is not False or not targets
            or len(rows)!=len(targets)):
        return None
    checked={}
    for row,app in zip(rows,targets):
        if (not isinstance(row,dict) or set(row)!={"id","revision","state","declaration"}
                or row["id"]!=app["id"] or row["revision"]!=app["registryRevision"]
                or row["id"] in checked or not isinstance(row["state"],str) or row["state"] not in CHECK_STATES
                or not isinstance(row["declaration"],str) or row["declaration"] not in DECLARATIONS
                or (row["state"]=="changed" and row["declaration"]!="unknown")):
            return None
        checked[row["id"]]=dict(status=CHECK_STATES[row["state"]],hint=DECLARATIONS[row["declaration"]],
                                attention=row["state"] not in ("found","msi") or row["declaration"] in ("other","invalid"))
    return checked


def review_metadata(result):
    """Pass original paths and a native removal receipt only to residual reviews."""
    paths = result.get("previousPaths")
    metadata = {"previousPaths": [p for p in paths if isinstance(p, str)]} if isinstance(paths, list) else {}
    if result.get("msiProduct"):
        metadata["msiProduct"] = result["msiProduct"]
        if (result.get("exitCode") == 0 and result.get("msiRemoved") is True
                and result.get("recordPresent") is False and result.get("canReview") is True):
            metadata["msiReceipt"] = result.get("msiReceipt", "")
    return metadata


class UninstallQueue(QObject):
    changed = Signal()

    def __init__(self, backend):
        super().__init__(backend)
        self._backend = backend
        self._rows = []
        self._marked = {}
        self._lock = None
        self._selecting = False
        self._running = False
        self._pause = False
        self._active_id = ""
        self._feedback = ""
        self._single = self._review_after = False
        self._active_options = (False,False)
        self._removed_ids = set()
        self._checks = {}
        self._check_message = ""
        self._generation = 0

    @property
    def _path(self):
        return self._backend._journal.root.parent / "UninstallQueue.json"

    @Property("QVariantList", notify=changed)
    def rows(self):
        return [
            dict(id=row["app"]["id"], name=row["app"]["name"], version=row["app"]["version"],
                 source=row["app"]["source"], view=row["app"]["view"], command=row["app"]["command"],
                 state=row["state"], message=row["message"], canReview=row["state"] == REVIEW,
                 check=self._checks.get(row["app"]["id"],{}))
            for row in self._rows
        ]

    @Property("QVariantMap", notify=changed)
    def marked(self):
        return dict.fromkeys(self._marked, True)

    @Property("QVariantMap", notify=changed)
    def queued(self):
        return {row["app"]["id"]: True for row in self._rows}

    @Property(int, notify=changed)
    def markedCount(self):
        return len(self._marked)

    @Property(int, notify=changed)
    def pendingCount(self):
        return sum(row["state"] == WAITING for row in self._rows)

    @Property("QVariantMap",notify=changed)
    def options(self):
        return dict(single=self._single,review=self._review_after,checked=len(self._checks),
                    attention=sum(row["attention"] for row in self._checks.values()),message=self._check_message)

    def _can_start(self):
        b=self._backend
        return self.available and not self.running and not b.busy and not b._pending and not b._picker.active

    def _can_configure(self):
        return self._can_start() and self._backend.queuePage and not self._backend.batchResidualPage

    @Slot(str,bool)
    def choose(self,option,enabled):
        if not self._can_configure():
            return
        if option=="single":
            self._single=enabled
        elif option=="review":
            self._review_after=enabled
        else:
            return
        self.changed.emit()

    def invalidate_checks(self):
        self._generation+=1
        if self._checks or self._check_message:
            self._checks={}
            self._check_message=""
            self.changed.emit()

    def check_scope(self):
        return self._generation,tuple(tuple(a[key] for key in APP_FIELDS) for a in self._waiting_apps())

    @Slot()
    def inspect(self):
        if not self._can_configure() or not self.pendingCount:
            return
        self.invalidate_checks()
        targets=[dict(a) for a in self._waiting_apps()]
        if len(targets)>1024:
            self._check_message="单次最多核对 1024 项。"
        elif not self._backend._submit(CHECK,targets=targets):
            self._check_message="无法开始核对，请重试。"
        self.changed.emit()

    def checked(self,data,error):
        self._checks={}
        if error or not isinstance(data,dict) or not isinstance(data.get("scan",{}),dict):
            self._check_message="未完成核对，请重试。"
        elif data.get("scan",{}).get("cancelled"):
            self._check_message="检查已停止，未更改队列。"
        elif data.get("incomplete"):
            self._check_message="清单读取不完整，请重新检查。"
        else:
            self._checks=assessment(data,self._waiting_apps()) or {}
            self._check_message="" if self._checks else INVALID
        self.changed.emit()
        return self._check_message or "队列检查完成，未运行卸载器。"

    @Property(bool, notify=changed)
    def needsCheck(self):
        return any(row["state"] == VERIFY for row in self._rows)

    @Property(int, notify=changed)
    def reviewableCount(self):
        return sum(row["state"] == REVIEW for row in self._rows)

    @Property(bool, notify=changed)
    def selecting(self):
        return self._selecting

    @Property(bool, notify=changed)
    def running(self):
        return self._running

    @Property(bool, notify=changed)
    def pauseRequested(self):
        return self._pause

    @Property(bool, notify=changed)
    def available(self):
        return self._lock is not None

    @Property(str, notify=changed)
    def feedback(self):
        return self._feedback

    def _status(self, text):
        self._feedback = text
        self.changed.emit()

    def _notify(self, title):
        tr = self._backend.ui_text
        self._backend.information.emit(tr(title), review_text(self._feedback, tr))

    @staticmethod
    def _valid_row(row):
        app = row.get("app") if isinstance(row, dict) else None
        return (isinstance(app, dict) and all(isinstance(app.get(key), str) for key in APP_FIELDS)
                and app["id"] and row.get("state") in TERMINAL | {WAITING, RUNNING}
                and isinstance(row.get("message"), str) and isinstance(row.get("operationId", ""), str)
                and isinstance(row.get("previousPaths", []), list)
                and all(isinstance(path, str) for path in row.get("previousPaths", [])))

    @Slot(result=bool)
    def open(self):
        if self.available:
            return True
        lock = QLockFile(str(self._path) + ".lock")
        lock.setStaleLockTime(0)
        try:
            require_account()
            self._path.parent.mkdir(parents=True, exist_ok=True)
            if not lock.tryLock(0):
                self._status("另一实例正在使用卸载队列。关闭该实例后可重新读取。")
                return False
            try:
                saved = json.loads(self._path.read_text(encoding="utf-8"))
            except FileNotFoundError:
                saved = []
            if (not isinstance(saved, list) or not all(self._valid_row(row) for row in saved)
                    or len({row["app"]["id"].casefold() for row in saved}) != len(saved)):
                raise ValueError("队列记录格式无效")
        except (OSError, ValueError, TypeError) as error:
            lock.unlock()
            self._status("无法读取卸载队列。\n" + str(error))
            return False
        self._lock = lock
        self._rows = [
            dict(row, state=VERIFY, message="上次运行中断。请核对清单和卸载历史。")
            if row["state"] == RUNNING else row for row in saved
        ]
        self._status("请先核对上次的操作结果。继续时只运行排队中的项目。" if self.needsCheck else "")
        return True

    def _save(self, rows):
        try:
            write_atomic(self._path, json.dumps(rows, ensure_ascii=False, indent=2).encode("utf-8"))
        except OSError as error:
            if self._active_id:
                # RUNNING was committed before dispatch. Keep the same conservative
                # state as a restart, even if a subsequent save succeeds this session.
                self._rows = [
                    dict(row, state=VERIFY, message="未保存卸载结果，请核对清单和操作历史。")
                    if row["app"]["id"] == self._active_id else row for row in self._rows
                ]
                self._status("队列已暂停，未保存当前结果。请核对清单和操作历史。\n" + str(error))
            else:
                self._status("无法保存卸载队列。\n" + str(error))
            return False
        self._rows = rows
        self.invalidate_checks()
        self.changed.emit()
        return True

    def _eligible(self, app):
        return desktop_ready(app) and self._backend._listing_category(app) == "apps"

    def _matches(self, current, target):
        return matches_confirmation(current, target) and self._backend._listing_category(current) == "apps"

    @staticmethod
    def _snapshot(app):
        return {key: app.get(key) or "" for key in APP_FIELDS}

    @Slot()
    def toggleSelection(self):
        if self._backend.busy or self.running:
            return
        if not self.open():
            self._notify("无法使用卸载队列")
            return
        self._selecting = not self._selecting
        self._marked.clear()
        self.changed.emit()

    @Slot(str)
    def toggleApp(self, identity):
        if not self.selecting or self.running or self._backend.busy:
            return
        if identity in self._marked:
            self._marked.pop(identity)
        elif identity not in self.queued:
            app = next((a for a in self._backend.apps if a["id"] == identity), {})
            if self._eligible(app):
                self._marked[identity] = self._snapshot(app)
        self.changed.emit()

    @Slot()
    def addSelected(self):
        if not self.selecting or not self._marked or self._backend.busy or self.running:
            return
        additions = []
        queued = self.queued
        index = registration_index(self._backend._all)
        for identity, target in self._marked.items():
            if identity not in queued and self._matches(index.get(identity.casefold()), target):
                additions.append(dict(app=target, state=WAITING, message="等待确认后启动原卸载器。"))
        if not additions:
            self._marked.clear()
            self._status("所选软件的登记已变化，请刷新后重新选择。")
            self._notify("未加入队列")
            return
        if self._save(self._rows + additions):
            skipped = len(self._marked) - len(additions)
            self._selecting = False
            self._marked.clear()
            self._status(f"已加入 {len(additions)} 项" + (f" · {skipped} 项登记已变化" if skipped else ""))
            self._backend.openUninstallQueue()
        else:
            self._notify("未加入队列")

    @Slot(str)
    def remove(self, identity):
        if self.available and not self.running and not self._backend.busy:
            remaining = [row for row in self._rows if row["app"]["id"] != identity]
            if len(remaining) != len(self._rows) and self._save(remaining):
                self._backend.batchResiduals.forget(identity)
                self._status("已移出队列")

    def _waiting_apps(self):
        return [row["app"] for row in self._rows if row["state"] == WAITING]

    @Slot()
    def requestStart(self):
        if not self._can_start():
            return
        items = [dict(app) for app in self._waiting_apps()]
        if not items:
            return
        if self._single:
            items=items[:1]
        details = "\n\n".join(f"{index}. {app['name']} · {app['version']} · {app['publisher']}\n{app['source']} [{app['view']}]\n{app['command']}"
                               for index, app in enumerate(items, 1))
        tr = self._backend.ui_text
        notes = [tr("按下列顺序逐个重新核对登记并启动原卸载器。卸载器中的步骤由你确认。"),
                 tr("遇到未完成或待重启的结果会暂停队列。残留可在结果中按软件审阅。")]
        options=(self._single,self._review_after)
        if self._single:
            notes.append(tr("本次只运行第一项，其他软件继续排队。"))
        if self._review_after:
            notes.append(tr("确认移除后打开批量审阅页。扫描和处理需要手动选择。"))
        if any(self._checks.get(item["id"],{}).get("attention") for item in items):
            notes.append(tr("检查发现需核对的项目。可先取消，回到高级选项查看。"))
        if any(row["state"] in (VERIFY, "待重启") for row in self._rows):
            notes.append(tr("仍有待核对或待重启的项目。确认相关原卸载器已经结束，再运行剩余项。"))
        self._backend._confirm("start-uninstall-queue", tr("运行 {count} 项卸载队列？").format(count=len(items)),
                               "\n".join(notes) + "\n\n" + details, items=items,options=options)

    def start_confirmed(self, items, options=(False,False)):
        if not self._can_start():
            return
        waiting=self._waiting_apps()
        if options!=(self._single,self._review_after) or items!=(waiting[:1] if self._single else waiting):
            self._status("所选软件的登记已变化，请刷新后重新选择。")
            self._notify("未启动卸载")
            return
        if not items:
            return
        self._active_options=options
        self._removed_ids.clear()
        self._running = True
        self.invalidate_checks()
        self._pause = False
        self._refresh()

    @Slot()
    def pause(self):
        if self.running and not self._pause:
            self._pause = True
            self._status("完成当前步骤后暂停")

    def _finish(self, message):
        self._running = False
        self._active_id = ""
        self._pause = False
        self._active_options = (False,False)
        self._removed_ids.clear()
        self._status(message)

    def _refresh(self):
        if not self._pause:
            self._status("正在核对最新软件清单…")
        if not self._backend._submit("inventory", queued=True):
            self._finish("无法刷新软件清单，队列已暂停。")

    def _update_row(self, identity, **values):
        return self._save([dict(row, **values) if row["app"]["id"] == identity else row for row in self._rows])

    def inventory_finished(self, data, error):
        if not self.running or self._active_id:
            return
        if error or data.get("warnings") != []:
            self._finish("清单读取不完整，队列已暂停。" + ("\n" + error if error else "请刷新后再继续。"))
            return
        if self._pause:
            message = self._feedback
            self._finish("队列已暂停" if message == "完成当前步骤后暂停" else message)
            return
        items = self._waiting_apps()
        if not items or (self._active_options[0] and self._removed_ids):
            review=(self._active_options[1] and bool(self._removed_ids) and self._backend.queuePage
                    and not self._backend.batchResidualPage and not self._backend._pending)
            if review and self._removed_ids.intersection(registration_index(self._backend._all)):
                self._finish("刷新后仍发现原登记，请先核对卸载结果。")
                return
            self._finish("已完成一项，其余软件仍在排队。" if items else "本批卸载已结束，可按软件审阅残留。")
            if review:
                self._backend.openBatchResiduals()
            return
        target = items[0]
        identity = target["id"]
        index = registration_index(self._backend._all)
        current = index.get(identity.casefold())
        if not self._matches(current, target):
            state = "登记已变化" if identity.casefold() in index else "已不在清单"
            detail = "请在最新清单中核对该软件，再决定是否重新加入。"
            stored = self._update_row(identity, state=state, message=detail)
            self._finish(f"队列已暂停 · {target['name']} · {state}" if stored else self._feedback)
            return
        if not self._update_row(identity, state=RUNNING, message="正在等待原卸载器结束。"):
            self._finish(self._feedback)
            return
        self._active_id = identity
        self._status("正在卸载 · " + current["name"])
        if not self._backend._submit("uninstall", queued=True, fromQueue=True, app=dict(current)):
            stored = self._update_row(identity, state=VERIFY, message="本次调用未能启动，请核对操作提示。")
            self._finish("无法开始已确认的卸载，队列已暂停。" if stored else self._feedback)

    def uninstall_finished(self, data, error, record):
        if not self.running or not self._active_id:
            return
        result = data or {}
        code = result.get("exitCode")
        state = (VERIFY if error else "已取消" if code == 1602 else "待重启" if code in (1641, 3010)
                 else REVIEW if code == 0 and result.get("canReview") else VERIFY if code == 0 else "失败")
        detail = error or f"原卸载器退出代码 {code}。"
        if state == "待重启":
            detail += "请重启 Windows 后核对清单。"
        elif state == REVIEW:
            detail += "可打开此软件的残留审阅。"
        elif state == VERIFY and not error:
            detail += "尚未确认软件移除，请核对登记。"
        if not self._update_row(self._active_id, state=state, message=detail,
                                operationId=record["id"] if record else "", **(review_metadata(result) if state == REVIEW else {})):
            self._finish(self._feedback)
            return
        if state == REVIEW:
            self._removed_ids.add(self._active_id.casefold())
        self._active_id = ""
        if state != REVIEW:
            self._pause = True
            self._status(f"队列已暂停 · {state}")
        self._refresh()

    def residual_targets(self):
        targets = []
        for row in self._rows:
            if row["state"] != REVIEW:
                continue
            app = dict(row["app"], previousPaths=list(row.get("previousPaths", [])))
            for field in ("msiProduct", "msiReceipt"):
                if isinstance(row.get(field), str):
                    app[field] = row[field]
            targets.append(dict(app=app, group=row.get("operationId", "")))
        return targets

    @Slot(str)
    def review(self, identity):
        if self.running or self._backend.busy:
            return
        for target in self.residual_targets():
            if target["app"]["id"] == identity:
                self._backend._begin_residual_review(target["app"], group=target["group"])
                break
