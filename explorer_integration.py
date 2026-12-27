"""Fixed, current-account Explorer verbs. No shell or user commands are evaluated."""
from __future__ import annotations

import ntpath
import os
import re
import sys

READ = "explorer-menu"
ENABLE = "enable-menu"
DISABLE = "disable-menu"
WRITES = frozenset((ENABLE, DISABLE))
ACTIONS = WRITES | {READ}
LANGUAGES = {
    "zh-CN": "用 ClearSweep 定位软件", "zh-TW": "用 ClearSweep 定位軟體",
    "en-US": "Locate app in ClearSweep", "ja-JP": "ClearSweep でアプリを特定",
}
TYPES = {"exe": r"SystemFileAssociations\.exe", "lnk": r"SystemFileAssociations\.lnk", "directory": "Directory"}
SCOPES = {"exe": "EXE", "lnk": "快捷方式", "directory": "文件夹"}
MARKS = {"off": "未启用", "active": "已启用", "moved": "其他位置", "conflict": "登记冲突", "overlap": "系统同名"}
DONE = {ENABLE: "已启用资源管理器定位入口。", DISABLE: "已撤回核对通过的定位入口。"}
INVALID = "无法核对资源管理器菜单。请刷新检查登记状态。"


def take_launch(argv):
    """Remove Explorer input before the CLI, Qt or diagnostic options parse it."""
    if not any(arg == "--locate" or arg.startswith("--locate=") for arg in argv[1:]):
        return None
    args = argv[1:]
    del argv[1:]
    if len(args) != 2 or args[0] != "--locate":
        return ""
    value = args[1]
    if (not value or value != value.strip() or '"' in value or len(value) > 32767 or
            not re.fullmatch(r"[a-zA-Z]:[\\/].+", value) or ntpath.isreserved(value)):
        return ""
    value = value.replace("/", "\\").rstrip("\\")
    parts = value[3:].split("\\")
    if any(not part or part in (".", "..") or part.endswith((" ", ".")) for part in parts):
        return ""
    return value


def _command(exe):
    return f'"{exe}" --locate "%1"'


def _key(kind):
    return "HKCU\\Software\\Classes\\" + TYPES[kind] + r"\shell\ClearSweep.Locate"


def valid_report(data, action, payload):
    origin = os.environ.get("CLEARSWEEP_HOST") or sys.executable
    if (not isinstance(data, dict) or set(data) != {"account", "target", "command", "caption", "revision", "rows"}
            or data["account"] != payload["desktopSid"] or not isinstance(data["target"],str)
            or ntpath.normcase(data["target"]) != ntpath.normcase(origin)
            or data["command"] != _command(data["target"]) or data["caption"] != LANGUAGES.get(payload.get("language"))
            or not data["caption"] or not isinstance(data["revision"], str)
            or not re.fullmatch("[0-9a-f]{64}", data["revision"])
            or not isinstance(data["rows"], list) or len(data["rows"]) != len(TYPES)):
        return False
    for kind, row in zip(TYPES, data["rows"]):
        if (not isinstance(row, dict) or set(row) != {"kind", "state", "label", "key", "command"}
                or not all(isinstance(v, str) for v in row.values())
                or row["kind"] != kind or row["key"] != _key(kind) or row["state"] not in MARKS):
            return False
        if row["state"] in ("off", "conflict"):
            if row["command"] or row["label"]:
                return False
        else:
            match = re.fullmatch(r'"([a-zA-Z]:\\[^"%\r\n]{1,256}\.[eE][xX][eE])" --locate "%1"', row["command"])
            if (not match or row["label"] not in LANGUAGES.values() or
                    take_launch(["program", "--locate", match[1]]) != match[1]):
                return False
            same = ntpath.normcase(match[1]) == ntpath.normcase(data["target"])
            if (row["state"] == "active" and not same) or (row["state"] == "moved" and same):
                return False
    if action in WRITES and payload.get("revision") == data["revision"]:
        return False
    if action == ENABLE:
        return all(r["state"] == "active" and r["label"] == data["caption"] and r["command"] == data["command"]
                   for r in data["rows"])
    if action == DISABLE:
        return not any(r["command"] for r in data["rows"])
    return action == READ


def available(report):
    if not report:
        return ""
    if all(r["state"] == "off" for r in report["rows"]):
        return ENABLE
    if any(r["command"] for r in report["rows"]):
        return DISABLE
    return ""


def preview(report, tr):
    enable = available(report) == ENABLE
    rows = [r for r in report["rows"] if enable or r["command"]]
    paths = list(dict.fromkeys(report["command"] if enable else r["command"] for r in rows))
    labels = list(dict.fromkeys(report["caption"] if enable else r["label"] for r in rows))
    title = "启用右键定位？" if enable else "撤回右键定位？"
    purpose = ("只添加下列菜单。选择后打开卸载救援，不会运行或卸载所选文件。" if enable else
               "只撤回所列菜单。保留冲突项、其他命令和所有文件。")
    lines = [tr(purpose), "\n".join(labels), "\n".join(paths), "\n".join(r["key"] for r in rows)]
    return tr(title), "\n\n".join(lines)
