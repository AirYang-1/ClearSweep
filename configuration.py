"""Portable, opt-in inventory preferences and scan exclusions. Runs in a Qt worker."""
from contextlib import nullcontext
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import re

from PySide6.QtCore import QIODevice, QSaveFile

from bridge_client import invoke
from desktop_account import require_account
from operations import InventoryView, write_atomic
from space_analysis import linked


FORMAT = "ClearSweep.Configuration"
MAX_BYTES = 2 * 1024 * 1024
SCOPES = {"layout": "列与分组显示", "assignments": "分组与收藏", "scanExclusions": "扫描排除规则"}
COLUMNS = {"publisher": "发布者", "size": "占用空间", "date": "安装 / 维护日期", "version": "版本"}
PROGRESS = {"export-config": "正在导出配置…", "preview-config": "正在核对配置差异…", "import-config": "正在应用配置…"}


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _digest(value):
    return sha256(_json(value).encode("utf-8")).hexdigest()


def _products(apps):
    # No raw registry paths, app names, command lines or install directories in assignments.
    return {_digest([app["id"].casefold(), *InventoryView.product_identity(app)]): app for app in apps}


def _unique_fields(pairs):
    values = dict(pairs)
    if len(values) != len(pairs):
        raise ValueError("配置文件含有重复字段，请重新导出。")
    return values


def _checked_path(filename, data_root, saving):
    path = Path(filename)
    if (not path.is_absolute() or len(path.drive) != 2 or path.suffix.lower() != ".json"
            or ":" in str(path)[2:] or ".." in path.parts):
        raise ValueError("请选择本机磁盘上的 JSON 配置文件。")
    for parent in (*reversed(path.parents), path):
        try:
            if linked(parent.lstat()):
                raise ValueError("请选择未经过链接的配置文件。")
        except FileNotFoundError:
            if parent != path or not saving:
                raise
    if saving and path.resolve().is_relative_to(data_root.resolve()):
        raise ValueError("请将配置导出到 ClearSweep 用户数据目录之外。")
    return path


def _read(path):
    with path.open("rb") as source:
        raw = source.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("配置文件超过 2 MB。")
    try:
        doc = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unique_fields)
    except (UnicodeError, json.JSONDecodeError, RecursionError) as error:
        raise ValueError("无法读取配置，请选择 ClearSweep 导出的 UTF-8 JSON 文件。") from error
    if not isinstance(doc, dict) or doc.get("format") != FORMAT or type(doc.get("version")) is not int:
        raise ValueError("请选择 ClearSweep 导出的配置文件。")
    sections = doc.keys() - {"format", "version"}
    if not (doc["version"] == 1 and sections == {"scanExclusions"} or
            doc["version"] == 2 and sections and sections <= SCOPES.keys()):
        raise ValueError("不支持此配置版本或内容，请重新导出。")
    if "layout" in doc:
        layout = doc["layout"]
        if (not isinstance(layout, dict) or layout.keys() != {"columns", "grouped"}
                or type(layout["grouped"]) is not bool or not isinstance(layout["columns"], list)
                or layout["columns"] != [key for key in InventoryView.columns if key in layout["columns"]]):
            raise ValueError("配置中的列或分组显示设置无效。")
    if "assignments" in doc:
        entries = doc["assignments"]
        if not isinstance(entries, dict):
            raise ValueError("配置中的软件分组与收藏格式无效。")
        for tag, entry in entries.items():
            if (not re.fullmatch("[0-9a-f]{64}", tag) or not isinstance(entry, dict)
                    or entry.keys() != {"group", "favorite"} or type(entry["favorite"]) is not bool
                    or not isinstance(entry["group"], str) or not (entry["group"] or entry["favorite"])
                    or InventoryView.checked_group(entry["group"]) != entry["group"]):
                raise ValueError("配置中的软件标识、分组名或收藏格式无效。")
    if "scanExclusions" in doc:
        rules = doc["scanExclusions"]
        if (not isinstance(rules, dict) or rules.keys() != {"paths", "keys"}
                or not all(isinstance(items, list) and all(isinstance(x, str) and x for x in items)
                           for items in rules.values())):
            raise ValueError("配置中的扫描排除规则格式无效。")
    return doc, sha256(raw).hexdigest()


def _export(path, scopes, view, apps):
    if scopes == {"scanExclusions"}:
        count = invoke("export-exclusions", filename=str(path))["count"]
        return dict(status=f"已导出 {count} 条扫描规则。")
    view.load()
    doc = dict(format=FORMAT, version=2)
    summary = []
    if "layout" in scopes:
        doc["layout"] = {key: view.state[key] for key in ("columns", "grouped")}
        summary.append(SCOPES["layout"])
    if "assignments" in scopes:
        entries = {}
        for tag, app in _products(apps).items():
            group, favorite = view.group_for(app), view.is_favorite(app)
            if group or favorite:
                entries[tag] = dict(group=InventoryView.checked_group(group), favorite=favorite)
        if not entries and len(scopes) == 1:
            raise ValueError("当前可见的桌面软件没有分组或收藏可导出。")
        doc["assignments"] = entries
        summary.append(f"{len(entries)} 款软件的分组或收藏")
    if "scanExclusions" in scopes:
        rules = invoke("exclusions")
        doc["scanExclusions"] = {key: rules[key] for key in ("paths", "keys")}
        summary.append(f"{len(rules['paths']) + len(rules['keys'])} 条规则")
    data = _json(doc).encode("utf-8")
    if len(data) > MAX_BYTES:
        raise ValueError("配置超过 2 MB，请分项导出。")
    write_atomic(path, data)
    return dict(status="已导出" + "、".join(summary) + "。")


def _merge_view(doc, view, apps):
    state = deepcopy(view.state)
    details = []
    if "layout" in doc:
        layout = doc["layout"]
        def columns(settings):
            return "、".join(["名称", *(COLUMNS[key] for key in settings["columns"])])
        if state["columns"] != layout["columns"]:
            details.append(f"显示列\n{columns(state)}\n→ {columns(layout)}")
        if state["grouped"] != layout["grouped"]:
            details.append("按分组显示　" + ("关闭 → 开启" if layout["grouped"] else "开启 → 关闭"))
        state.update(layout)
    if "assignments" not in doc:
        return state, details
    products = _products(apps)
    labels = {row["name"].casefold(): row["name"] for row in state["groups"].values()
              if isinstance(row, dict) and isinstance(row.get("name"), str)}
    created, replaced, starred = [], [], []
    missed = 0
    for tag, entry in doc["assignments"].items():
        app = products.get(tag)
        if not app:
            missed += 1
            continue
        identity, product = app["id"].casefold(), view.product_identity(app)
        bitness = {"Registry64": "64 位", "Registry32": "32 位"}.get(app.get("view"))
        label = " · ".join(filter(None, (app["name"], app.get("publisher"), bitness, app.get("version"))))
        if entry["group"]:
            group = labels.setdefault(entry["group"].casefold(), entry["group"])
            current = view.group_for(app)
            if group != current:
                state["groups"][identity] = dict(name=group, product=product)
                if current:
                    replaced.append(f"{label}　{current} → {group}")
                else:
                    created.append(f"{label} → {group}")
        if entry["favorite"] and not view.is_favorite(app):
            state["favorites"][identity] = product
            starred.append(label)
    for title, changes in (("覆盖分组", replaced), ("新增分组归属", created), ("新增收藏", starred)):
        if changes:
            details.append(f"{title} · {len(changes)} 项\n" + "\n".join(changes))
    if missed:
        details.append(f"跳过 {missed} 条未匹配当前可见桌面软件的记录。")
    return state, details


def transfer(action, filename, scopes, view_path, apps, revision=None):
    scopes = set(scopes)
    if action not in PROGRESS or not scopes or not scopes <= SCOPES.keys():
        raise ValueError("请选择要迁移的配置。")
    path = _checked_path(filename, view_path.parent, action == "export-config")
    view = InventoryView(view_path)
    if action == "export-config":
        return _export(path, scopes, view, apps)
    doc, source_digest = _read(path)
    selected = {key: doc[key] for key in scopes if key in doc}
    if not selected:
        raise ValueError("文件中没有勾选的内容。文件包含" + "、".join(SCOPES[k] for k in SCOPES if k in doc) + "。")
    apply = action == "import-config"
    with_view = bool(selected.keys() & {"layout", "assignments"})
    if with_view and not apply:
        view.load()
    # Hold the same lock as every other inventory edit through the final revision check and commit.
    with view.locked_state() if apply and with_view else nullcontext(view.state) as current:
        view.state = current
        state, details = _merge_view(selected, view, apps)
        changed = state != current
        rules, added = None, 0
        if "scanExclusions" in selected:
            profile = _json(dict(format=FORMAT, version=1, scanExclusions=selected["scanExclusions"]))
            rules = invoke("preview-exclusions", profile=profile)
            added = len(rules["paths"]) + len(rules["keys"])
            details.append(f"扫描排除规则　新增 {added} 条，跳过 {rules['skipped']} 条重复项。")
            for title, key in (("文件与目录", "paths"), ("注册表", "keys")):
                if rules[key]:
                    details.append(title + "\n" + "\n".join(rules[key]))
        check = _digest([source_digest, sorted(selected), current, state, details, rules and rules["revision"]])
        if not apply:
            if not changed and not added:
                return dict(status="没有需要导入的变更。" + " ".join(details))
            summary = "、".join(SCOPES[k] for k in SCOPES if k in selected)
            return dict(status="等待确认导入", revision=check, message="\n\n".join([
                f"{path.name}\n本次导入　{summary}", *details,
                "保留未列出的分组、收藏与排除规则。仅应用上面列出的变更。"]))
        if not revision or revision != check:
            raise ValueError("文件、本机设置或软件匹配结果已变化，请重新导入并核对预览。")
        result = {}
        # Stage the inventory file before merging rules. A rejected rule revision discards the staged file.
        if changed:
            account = require_account()
            output = QSaveFile(str(view.path))
            data = _json(state).encode("utf-8")
            if not output.open(QIODevice.WriteOnly) or output.write(data) != len(data):
                raise OSError(output.errorString())
        if added:
            result["rules"] = invoke("import-exclusions", profile=profile, revision=rules["revision"])["rules"]
        if changed:
            try:
                require_account(account)
                if not output.commit():
                    raise OSError(output.errorString())
            except OSError as error:
                output.cancelWriting()
                if not added:
                    raise
                return dict(result, status=f"已合并 {added} 条规则，请重新扫描。软件视图未保存，请重新导入。",
                            warning=str(error))
            result["view"] = state
        summary = (["软件视图已更新"] if changed else []) + ([f"已合并 {added} 条规则，请重新扫描"] if added else [])
        return dict(result, status="，".join(summary) + "。")
