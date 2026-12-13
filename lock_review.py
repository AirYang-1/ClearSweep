"""State for the per-file lock check and history-based uninstall review."""

import os
from pathlib import Path

from PySide6.QtCore import QObject, Property, Signal, Slot

from operations import RETRY_ACTIONS, retry_snapshot


LOCK_JOBS = frozenset(("file-locks", "lock-close", "lock-end", "retry-review"))


class LockReview(QObject):
    changed = Signal()

    def __init__(self, backend):
        super().__init__(backend)
        self._backend = backend
        self.open()

    def open(self, app=None, record=None, folder=""):
        self._app = app or {}
        self._record = record or {}
        self._folder = folder or self._record.get("location") or self._app.get("location", "")
        self._result = {}
        self._retry = {}
        self._review_input = None
        self._feedback = ""
        self._attempted = None
        self._path = ""
        self.changed.emit()

    @Property(str, notify=changed)
    def contextName(self):
        return self._record.get("app") or self._app.get("name", "")

    @Property(str, notify=changed)
    def path(self):
        return self._path

    @Property(str, notify=changed)
    def feedback(self):
        return self._feedback

    @Property("QVariantList", notify=changed)
    def rows(self):
        return [dict(row, canEnd=row["canClose"] and self._attempted == self._process_key(row))
                for row in self._result.get("rows", [])]

    @Property(bool, notify=changed)
    def canSave(self):
        return bool(self._result.get("path") or self._retry.get("message"))

    @Property(bool, notify=changed)
    def canReviewRetry(self):
        return self._record.get("action") in RETRY_ACTIONS and self._record.get("state") in ("失败", "待重启", "待核对")

    @Property("QVariantMap", notify=changed)
    def retryResult(self):
        return self._retry

    def _process_key(self, row):
        return self._result.get("path"), row["pid"], row["start"], row["image"]

    def _available(self):
        return self._backend.lockPage and not self._backend.busy and not self._backend.uninstallQueue.running

    @Slot()
    def chooseFile(self):
        if self._available():
            self._backend.picker.request("open", "选择要查询的文件", self.query, folder=self._folder)

    @Slot(str)
    def query(self, path):
        path = path.strip().strip('"')
        if path and self._available():
            if path != self._path:
                self._attempted = None
            self._path = path
            self._retry = {}
            self._result = {}
            self._review_input = None
            self._feedback = ""
            self._backend._submit("file-locks", path=path, caller=os.getpid())
            self.changed.emit()

    @Slot(int, bool)
    def release(self, index, force):
        rows = self.rows
        if not self._available() or not 0 <= index < len(rows):
            return
        row = rows[index]
        if not row["canClose"] or force and not row["canEnd"]:
            return
        path = self._result["path"]
        action = "lock-end" if force else "lock-close"
        label = "结束进程？" if force else "请求正常关闭？"
        detail = ("将立即结束此应用，未保存的内容可能丢失。" if force else
                  "应用将收到正常关闭请求，可能弹出保存提示。")
        tr = self._backend.ui_text
        message = "\n".join([tr(detail), "", f"{row['name']} · PID {row['pid']}", row["image"],
                             tr("占用文件：{path}").format(path=path)])
        self._backend._confirm(action, tr(label), message,
                               path=path, caller=os.getpid(), pid=row["pid"], start=row["start"], image=row["image"],
                               item=self._journal_target(), paths=[path], related=self._record.get("group", ""))

    def _journal_target(self):
        if self._record:
            return dict(id=self._record.get("appId", ""), name=self._record["app"], location=self._path)
        return dict(id=self._app.get("id", ""), name=self.contextName or Path(self._path).name or "文件占用诊断", location=self._path)

    @Slot(str)
    def reviewRetry(self, path):
        if not self._available() or not self.canReviewRetry:
            return
        app = retry_snapshot(self._record)
        account = self._record.get("retryAccount")
        after = self._record.get("retryCompleted") if self._record["state"] == "待重启" else ""
        self._review_input = None
        self._path = path.strip().strip('"')
        self._result = {}
        self._feedback = ""
        if not app or not isinstance(account, str) or not account or not isinstance(after, str) or (self._record["state"] == "待重启" and not after):
            self._retry = dict(state="blocked", message="此历史记录缺少可核验的原登记或账户。可从已安装清单重新定位软件。", path="")
            self.changed.emit()
            return
        self._retry = {}
        self._review_input = dict(app=app, retryAccount=account, retryAfter=after, retryPath=self._path)
        self._backend._submit("retry-review", **self._review_input, msi=self._record["action"] == "msi-uninstall")
        self.changed.emit()

    @Slot()
    def retry(self):
        if not self._available() or not self._review_input or self._retry.get("state") != "ready":
            return
        action = self._record["action"]
        app = self._review_input["app"]
        path = self._retry["path"]
        desc = "将通过 Windows Installer 卸载此产品。" if action == "msi-uninstall" else "将启动已重新核对的原卸载器。"
        tr = self._backend.ui_text
        self._backend._confirm(action, tr("重试卸载 {name}？").format(name=app["name"]),
                               tr(desc) + "\n\n" + tr("本次核对文件：{path}").format(path=path),
                               **dict(self._review_input, retryPath=path), fromRetry=True,
                               token=self._retry["msiToken"], related=self._record["group"])

    @Slot()
    def save(self):
        if not self._available() or not self.canSave:
            return
        path = self._result.get("path") or self._retry.get("path") or self._path
        lines = [path, self._result.get("message", ""), self._retry.get("message", "")]
        lines.extend(f"{row['name']} · PID {row['pid']} · {row['kind']}\n{row['image']}" for row in self.rows)
        try:
            journal = self._backend._journal
            record = journal.start("lock-diagnostic", {"paths": [path] if path else []},
                                   self._journal_target(), self._record.get("group", ""))
            journal.complete(record, {"message": "\n".join(filter(None, lines))}, "")
        except OSError as error:
            self._feedback = "未能保存诊断：" + str(error)
        else:
            self._feedback = "诊断已加入操作报告。"
            self._backend._load_history()
        self.changed.emit()

    def invalidate_retry(self):
        self._retry = {}
        self._review_input = None
        self.changed.emit()

    def completed(self, action, data, error, payload):
        if error:
            self._result = {}
            self._retry = {}
            self._feedback = error
        elif action == "file-locks":
            self._path = data["path"]
            self._result = data
            if not self._feedback:
                self._feedback = data["message"]
        elif action == "retry-review":
            self._retry = data
            self._path = data.get("path") or self._path
            self._feedback = data["message"]
        else:
            self._attempted = ((payload["path"], payload["pid"], payload["start"], payload["image"])
                               if action == "lock-close" and not data["exited"] else None)
            self._feedback = data["message"]
            self._result = {}
            self._retry = {}
            if self._available():
                self._backend._submit("file-locks", path=self._path, caller=os.getpid())
        self.changed.emit()
