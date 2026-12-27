"""Portable, opt-in inventory preferences and scan exclusions. Runs in a Qt worker."""
from contextlib import nullcontext
from copy import deepcopy
import json
from pathlib import Path
import re

from PySide6.QtCore import QIODevice, QSaveFile

from bridge_client import invoke, UnverifiedResult
from config_history import ConfigHistory, RULES, require_local
from desktop_account import require_account
from operations import InventoryView, settings_lock, write_atomic
from space_analysis import linked


FORMAT = "ClearSweep.Configuration"
MAX_BYTES = 2 * 1024 * 1024
SCOPES = {"layout": "列与分组显示", "assignments": "分组与收藏", "scanExclusions": "扫描排除规则"}
COLUMNS = {"publisher": "发布者", "size": "占用空间", "date": "安装 / 维护日期", "version": "版本"}
PROGRESS = {"export-config": "正在导出配置…", "preview-config": "正在核对配置差异…", "import-config": "正在应用配置…",
            "preview-undo-config":"正在核对配置差异…","undo-config":"正在撤回所选配置…"}


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _digest(value):
    from hashlib import sha256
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
    from hashlib import sha256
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


def _row(kind, key, target, before, after):
    return dict(kind=kind, key=key, target=target, before=before, after=after)


def _assignments(doc, view, apps):
    details, changes = [], []
    if "layout" in doc:
        layout = doc["layout"]
        for name, label in COLUMNS.items():
            old = name in view.state["columns"]
            new = name in layout["columns"]
            if old != new:
                changes.append(_row("column",name,label,old,new))
                details.append(label + "　" + ("关闭 → 开启" if new else "开启 → 关闭"))
        if layout["grouped"] != view.state["grouped"]:
            changes.append(_row("grouped","","按分组显示",view.state["grouped"],layout["grouped"]))
            details.append("按分组显示　" + ("关闭 → 开启" if layout["grouped"] else "开启 → 关闭"))
    products = _products(apps)
    labels = {row["name"].casefold(): row["name"] for row in view.state["groups"].values()
              if isinstance(row, dict) and isinstance(row.get("name"), str)}
    missed = 0
    for tag, entry in doc.get("assignments",{}).items():
        app = products.get(tag)
        if not app:
            missed += 1
            continue
        identity = app["id"].casefold()
        bitness = {"Registry64": "64-bit", "Registry32": "32-bit"}.get(app.get("view"))
        label = " · ".join(filter(None, (app["name"],app.get("publisher"),bitness,app.get("version"))))
        # An obsolete record for a different product at this ID is not a
        # blank setting. Keep it intact rather than discarding an unknown value.
        if ((entry["group"] and identity in view.state["groups"] and not view.group_for(app)) or
                (entry["favorite"] and identity in view.state["favorites"] and not view.is_favorite(app))):
            missed += 1
            continue
        if entry["group"]:
            group = labels.setdefault(entry["group"].casefold(), entry["group"])
            current = view.group_for(app)
            if group != current:
                changes.append(_row("group",tag,label,current,group))
                details.append(("覆盖分组　" if current else "新增分组归属　") + label + "　" + current + " → " + group)
        if entry["favorite"] and not view.is_favorite(app):
            changes.append(_row("favorite",tag,label,False,True))
            details.append("新增收藏　" + label)
    if missed:
        details.append(f"跳过 {missed} 条未匹配当前可见桌面软件的记录。")
    return changes, details, missed


def _profile(rows):
    return _json(dict(format=FORMAT,version=1,scanExclusions=dict(
        paths=[r["key"] for r in rows if r["kind"]=="path"],
        keys=[r["key"] for r in rows if r["kind"]=="registry"])))


def _current(row, view, products, rules):
    kind, key = row["kind"], row["key"]
    if kind in RULES:
        return key in rules["paths" if kind=="path" else "keys"]
    if kind == "column":
        return key in view.state["columns"]
    if kind == "grouped":
        return view.state["grouped"]
    app = products.get(key)
    if not app:
        return None
    identity = app["id"].casefold()
    if kind == "group":
        value = view.group_for(app)
        return None if not value and identity in view.state["groups"] else value
    starred = view.is_favorite(app)
    return None if not starred and identity in view.state["favorites"] else starred


def _updated_view(view, changes, apps, undo):
    state = deepcopy(view.state)
    products = _products(apps)
    for row in changes:
        kind, key = row["kind"], row["key"]
        value = row["before" if undo else "after"]
        if kind == "column":
            state["columns"] = [name for name in view.columns if (value if name==key else name in state["columns"])]
        elif kind == "grouped":
            state["grouped"] = value
        elif kind in ("group","favorite"):
            app = products[key]
            identity, product = app["id"].casefold(), view.product_identity(app)
            bucket = state["groups" if kind=="group" else "favorites"]
            if not value:
                bucket.pop(identity,None)
            elif kind == "favorite":
                bucket[identity] = product
            else:
                bucket[identity] = dict(name=view.checked_group(value),product=product)
    return state


def _picks(picks, rows, undo):
    if picks is None and not undo:
        return list(range(len(rows)))
    if (not isinstance(picks,list) or not picks
            or any(type(i) is not int or not 0 <= i < len(rows) or rows[i].get("block") for i in picks)
            or len(picks)!=len(set(picks))):
        raise ValueError("请在本次预览中选择仍可应用的项目。")
    return sorted(picks)


def _apply(view, history, original, changes, picks, apps, rules, profile):
    undo = original is not None
    rows = [changes[i] for i in picks]
    selected_rules = [r for r in rows if r["kind"] in RULES]
    state = _updated_view(view,rows,apps,undo)
    changed = state != view.state
    account = history.account
    result, warnings = {}, []
    outcome = dict(rules="failed",view="failed")
    output = None
    entry = history.begin(rows,original[0] if original else None)
    try:
        if original:
            history.reserve(original,set(picks))
        if changed:
            output = QSaveFile(str(view.path))
            data = _json(state).encode("utf-8")
            if not output.open(QIODevice.WriteOnly) or output.write(data) != len(data):
                raise OSError(output.errorString())
        if selected_rules:
            require_account(account)
            receipt = invoke("undo-exclusions" if undo else "import-exclusions",profile=profile,
                             selection=_profile(selected_rules),revision=rules["revision"],expectedAccount=account)
            actual = receipt["rules"]
            if (receipt.get("removed" if undo else "added") != len(selected_rules)
                    or any((row["key"] in actual["paths" if row["kind"]=="path" else "keys"])==undo
                           for row in selected_rules)):
                raise UnverifiedResult("排除规则回执与所选内容不一致，请刷新核对。")
            result["rules"] = actual
            outcome["rules"] = "done"
        if changed:
            try:
                require_account(account)
                if not output.commit():
                    raise OSError(output.errorString())
            except OSError as error:
                if not selected_rules:
                    raise
                warnings.append(str(error))
            else:
                result["view"] = state
                outcome["view"] = "done"
                output = None
    except UnverifiedResult:
        outcome["rules"] = "pending"
        raise
    finally:
        if output is not None and output.isOpen():
            output.cancelWriting()
        try:
            history.finish(entry,outcome,original)
        except (OSError,ValueError):
            warnings.append("配置记录未能完整写回，请核对实际设置。")
    count = len(selected_rules)
    summary = []
    if selected_rules:
        summary.append(f"已撤回 {count} 条规则，请重新扫描" if undo else f"已合并 {count} 条规则，请重新扫描")
    if changed:
        summary.append(("软件视图已恢复" if undo else "软件视图已更新") if "view" in result else "软件视图未保存，请重新核对")
    if warnings:
        result["warning"] = "\n".join(warnings)
    return dict(result,status="，".join(summary)+"。",operation=entry[0]["id"])


def transfer(action, filename, scopes, view_path, apps, revision=None, picks=None):
    scopes = set(scopes)
    if action not in PROGRESS or not scopes or not scopes <= SCOPES.keys():
        raise ValueError("请选择要迁移的配置。")
    view = InventoryView(view_path)
    undo = action in ("preview-undo-config","undo-config")
    apply = action in ("import-config","undo-config")
    if not undo:
        path = _checked_path(filename,view_path.parent,action=="export-config")
        if action=="export-config":
            return _export(path, scopes, view, apps)
        doc, source_digest = _read(path)
        selected = {key: doc[key] for key in scopes if key in doc}
        if not selected:
            raise ValueError("文件中没有勾选的内容。文件包含" + "、".join(SCOPES[k] for k in SCOPES if k in doc) + "。")
    history = ConfigHistory(view_path.parent)
    lock = settings_lock(view_path.parent/"ConfigurationChanges","另一实例正在更新配置记录。")
    with lock if apply else nullcontext():
        original = None
        if undo:
            record, changes = original = history.load(filename)
            source_digest = _digest([record,changes])
            with_view = any(row["kind"] not in RULES for row in changes)
        else:
            with_view = bool(selected.keys() & {"layout","assignments"})
        if with_view:
            require_local(view_path)
            if not apply:
                view.load()
        with view.locked_state() if apply and with_view else nullcontext(view.state) as current:
            view.state = current
            profile = rules = None
            if undo:
                eligible = [row for row in changes if row["kind"] in RULES and row["result"]=="done"]
                if eligible:
                    profile = _profile(eligible)
                    rules = invoke("preview-undo-exclusions",profile=profile)
                products = _products(apps)
                preview = []
                for row in changes:
                    status = row["result"]
                    block = "" if status=="done" else status
                    if record["action"]=="undo-config" and not block:
                        block = "undone"
                    current_value = None
                    if not block:
                        current_value = _current(row,view,products,rules)
                        if current_value is None:
                            block = "unmatched"
                        elif current_value != row["after"]:
                            block = "conflict"
                    preview.append(dict(row,block=block,current=current_value))
            else:
                changes, details, missed = _assignments(selected,view,apps)
                if "scanExclusions" in selected:
                    profile = _json(dict(format=FORMAT,version=1,scanExclusions=selected["scanExclusions"]))
                    rules = invoke("preview-exclusions",profile=profile)
                    added = len(rules["paths"])+len(rules["keys"])
                    details.append(f"扫描排除规则　新增 {added} 条，跳过 {rules['skipped']} 条重复项。")
                    for kind, key in (("path","paths"),("registry","keys")):
                        for value in rules[key]:
                            changes.append(_row(kind,value,value,False,True))
                            details.append(value)
                preview = changes
            check = _digest([source_digest, sorted(scopes), history.account, current, preview, rules and rules["revision"]])
            if len(preview)>20000:
                raise ValueError("配置变更过多，请分批确认。")
            if apply:
                if not revision or revision != check:
                    raise ValueError("文件、本机设置或软件匹配结果已变化，请重新导入并核对预览。" if not undo
                                     else "记录、配置或软件匹配结果已变化，请重新核对。")
                selection = _picks(picks,preview,undo)
                return _apply(view,history,original,changes,selection,apps,rules,profile)
            if undo:
                return dict(status="核对配置差异",revision=check,message=record["time"],changes=preview,
                            receipt=record["action"]=="undo-config",caption=record["time"])
            if not changes:
                return dict(status="没有需要导入的变更。" + " ".join(details))
            summary = "、".join(SCOPES[k] for k in SCOPES if k in selected)
            return dict(status="等待确认导入",revision=check,changes=changes,caption=path.name,
                        skipped=missed+(rules["skipped"] if rules else 0),message="\n\n".join([
                f"{path.name}\n本次导入　{summary}", *details,
                "保留未列出的分组、收藏与排除规则。仅应用上面列出的变更。"]))
