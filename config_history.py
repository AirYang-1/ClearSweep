"""Account-bound change details stored with the normal local operation record."""
import base64
from copy import deepcopy
import ctypes as c
from ctypes import wintypes as w
from datetime import datetime
import json
from pathlib import Path
import re
from uuid import uuid4

from desktop_account import require_account
from operations import OperationJournal
from space_analysis import linked


LIMIT = 12 * 1024 * 1024
ID = re.compile(r"[0-9]{8}-[0-9]{6}-[0-9]{6}-[0-9a-f]{32}")
INVALID = "配置差异无法核对。请检查操作记录和当前账户。"
SCOPE = ("id", "action", "time", "group", "state", "account")
RULES = ("path", "registry")


class _Blob(c.Structure):
    _fields_ = [("size", w.DWORD), ("data", c.c_void_p)]


def _local_data(value, opening=False, *, purpose=b"ClearSweep.ConfigurationReceipt.v1"):
    """Use Windows current-user DPAPI, with no credential or recovery prompts."""
    library = c.WinDLL("crypt32", use_last_error=True)
    convert = library.CryptUnprotectData if opening else library.CryptProtectData
    convert.restype = w.BOOL
    convert.argtypes = [c.POINTER(_Blob), c.c_void_p, c.POINTER(_Blob), c.c_void_p, c.c_void_p, w.DWORD, c.POINTER(_Blob)]
    release = c.WinDLL("kernel32", use_last_error=True).LocalFree
    release.argtypes, release.restype = [c.c_void_p], c.c_void_p
    buffer = c.create_string_buffer(value)
    context = c.create_string_buffer(purpose)
    source = _Blob(len(value), c.addressof(buffer))
    extra = _Blob(len(context)-1, c.addressof(context))
    result = _Blob()
    try:
        if not convert(c.byref(source), None, c.byref(extra), None, None, 1, c.byref(result)):
            raise OSError(INVALID)
        if not 0 < result.size <= LIMIT:
            raise ValueError(INVALID)
        return c.string_at(result.data, result.size)
    finally:
        c.memset(buffer,0,len(buffer))
        if result.data:
            c.memset(result.data,0,result.size)
            release(result.data)


def require_local(path):
    for part in (*reversed(path.parents), path):
        try:
            if linked(part.lstat()):
                raise OSError("配置或记录目录经过链接，无法安全核对。")
        except FileNotFoundError:
            break


def _validate_rows(rows):
    if not isinstance(rows, list) or not 0 < len(rows) <= 20000:
        raise ValueError(INVALID)
    seen = set()
    for row in rows:
        if not isinstance(row,dict) or row.keys() != {"kind","key","target","before","after","result"}:
            raise ValueError(INVALID)
        kind, key, old, new = (row[k] for k in ("kind","key","before","after"))
        if (not all(isinstance(row[k],str) for k in ("kind","key","target","result"))
                or row["result"] not in ("pending","done","failed","undone","locked")
                or (kind,key) in seen or old == new):
            raise ValueError(INVALID)
        seen.add((kind,key))
        if kind in RULES:
            valid = key and key == row["target"] and old is False and new is True
        elif kind in ("group","favorite"):
            valid = re.fullmatch("[0-9a-f]{64}",key) and (
                old is False and new is True if kind=="favorite" else
                isinstance(old,str) and isinstance(new,str) and 0 < len(new) <= 40 and len(old) <= 40)
        elif kind in ("column","grouped"):
            valid = type(old) is bool and type(new) is bool and (
                key in ("publisher","size","date","version") if kind=="column" else key=="")
        else:
            valid = False
        if not valid:
            raise ValueError(INVALID)


class ConfigHistory:
    def __init__(self, directory):
        self.account = require_account()
        self.journal = OperationJournal(Path(directory) / "Operations")
        require_local(self.journal.root)

    def _path(self, identity):
        if not isinstance(identity,str) or not ID.fullmatch(identity):
            raise ValueError(INVALID)
        path = self.journal.root / (identity + ".json")
        require_local(path)
        return path

    def save(self, record, rows):
        require_account(self.account)
        self._path(record["id"])
        _validate_rows(rows)
        detail = dict(scope={k:record[k] for k in SCOPE}, changes=rows)
        raw = json.dumps(detail, ensure_ascii=False, separators=(",",":")).encode("utf-8")
        if len(raw) > LIMIT // 2:
            raise ValueError("配置变更过多，请分批确认。")
        blob = base64.b64encode(_local_data(raw)).decode("ascii")
        self.journal._save(dict(record, settingsReceipt=blob))

    def load(self, identity):
        path = self._path(identity)
        require_account(self.account)
        with path.open("rb") as source:
            raw = source.read(LIMIT+1)
        if len(raw) > LIMIT:
            raise ValueError(INVALID)
        try:
            record = json.loads(raw)
            if (record["id"] != identity or record["account"] != self.account
                    or record["action"] not in ("import-config","undo-config")
                    or not ID.fullmatch(record["group"])):
                raise ValueError(INVALID)
            blob = base64.b64decode(record.pop("settingsReceipt"),validate=True)
            details = json.loads(_local_data(blob,True))
            if details["scope"] != {k:record[k] for k in SCOPE}:
                raise ValueError(INVALID)
            _validate_rows(details["changes"])
            return record, details["changes"]
        except (KeyError, TypeError, ValueError, RecursionError) as error:
            raise ValueError(INVALID) from error

    def begin(self, rows, original=None):
        now = datetime.now().astimezone()
        identity = now.strftime("%Y%m%d-%H%M%S-%f") + "-" + uuid4().hex
        record = dict(id=identity,group=original["id"] if original else identity,
                      action="undo-config" if original else "import-config",
                      label="撤回配置" if original else "导入配置",time=now.isoformat(timespec="seconds"),
                      app="软件视图与扫描规则",version="",appId="",source="",location="",account=self.account,
                      items=[],requested=[],state="待核对",message="配置变更尚未核实，请核对当前设置。")
        record["settingsCount"] = dict(layout=sum(r["kind"] in ("column","grouped") for r in rows),
                                       assignments=sum(r["kind"] in ("group","favorite") for r in rows),
                                       rules=sum(r["kind"] in RULES for r in rows),applied=0)
        pending = [dict(row,result="pending") for row in rows]
        self.save(record,pending)
        return record,pending

    def finish(self, entry, outcome, original=None):
        record, rows = entry
        for row in rows:
            row["result"] = outcome["rules" if row["kind"] in RULES else "view"]
        count = sum(r["result"]=="done" for r in rows)
        record["settingsCount"]["applied"] = count
        uncertain = any(r["result"]=="pending" for r in rows)
        record["state"] = ("待核对" if uncertain else "完成" if count==len(rows)
                           else "部分完成" if count else "失败")
        record["message"] = f"配置变更 · 已核实 {count} / {len(rows)} 项。"
        self.save(record,rows)
        if original:
            original_record, previous = original
            result = {(r["kind"],r["key"]):r["result"] for r in rows}
            updated = deepcopy(previous)
            for row in updated:
                status = result.get((row["kind"],row["key"]))
                if status:
                    row["result"] = {"done":"undone","failed":"done","pending":"locked"}[status]
            self.save(original_record,updated)

    def reserve(self, original, selection):
        # Persist a one-use reservation before any write. Interrupted undo
        # attempts cannot silently become eligible again after a later edit.
        record, rows = original
        locked = [dict(row,result="locked") if i in selection else row for i,row in enumerate(rows)]
        self.save(record,locked)
