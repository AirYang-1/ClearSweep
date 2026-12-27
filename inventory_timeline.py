"""Observation dates for desktop registrations, separate from installer dates."""
from datetime import date, timedelta
import json
import ntpath
import os
from pathlib import Path
import re

import desktop_account
from operations import write_atomic


def _identity(app, version):
    from hashlib import sha256
    # Keep the existing registration key, but do not copy locations or commands to disk.
    values = {}
    for field in ("name", "publisher", "location", "msiProduct"):
        value = (app.get(field) or "").strip().casefold()
        if not value or value == "—" or (field == "publisher" and value == "未知发布者"):
            continue
        if field == "location":
            value = ntpath.normpath(value.strip('"'))
        elif field == "msiProduct":
            value = value.strip("{}")
        else:
            value = " ".join(value.split())
        if not value:
            continue
        values[field] = value
        # Some updaters embed DisplayVersion in the title or final directory.
        # Never strip arbitrary digits (editions, architecture, product years).
        if re.fullmatch(r"\d+(?:\.\d+)+", version):
            if field == "location":
                parent, leaf = ntpath.split(value)
                if parent and leaf in (version, "v" + version, "app-" + version):
                    values["versionRoot"] = parent
            elif field == "name":
                title, _, suffix = value.rpartition(" ")
                if title and suffix in (version, "v" + version):
                    values["versionTitle"] = title
    if "name" not in values:
        raise ValueError("清单缺少软件名称")
    return {k: sha256(v.encode("utf-8")).hexdigest() for k, v in values.items()}


def _same_product(previous, current):
    # Called only for the same registration in consecutive complete inventories.
    common = previous.keys() & current.keys()
    matches = {key for key in common if previous[key] == current[key]}
    if "msiProduct" in common:
        return "msiProduct" in matches
    if "publisher" in common and "publisher" not in matches:
        return False
    if "location" in common and "location" not in matches:
        return {"versionRoot", "publisher"} <= matches and bool({"name", "versionTitle"} & matches)
    if "versionTitle" in matches and ("publisher" in matches or "location" in matches):
        return True
    # Localized display names can change while both anchors stay fixed.
    return "name" in matches or {"publisher", "location"} <= matches


def _day(value):
    if isinstance(value, str) and len(value) == 10:
        try:
            return date.fromisoformat(value).isoformat() == value
        except ValueError:
            pass
    return False


def _read(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}, [], True, set()
    if not isinstance(data, dict) or data.get("schema", 1) not in (1, 2):
        raise ValueError("清单时间记录版本无效")
    records = data["records"]
    legacy = "schema" not in data or data["schema"] == 1
    archive = data.get("archive", [])
    if not isinstance(records, dict) or not isinstance(archive, list):
        raise ValueError("清单记录格式无效")
    for row in [*records.values(), *archive]:
        if (not isinstance(row, dict) or not _day(row["firstSeen"]) or not _day(row["lastSeen"])
                or type(row["initial"]) is not bool or not isinstance(row["version"], str)
                or (row["versionChanged"] != "" and not _day(row["versionChanged"]))):
            raise ValueError("清单记录格式无效")
    if legacy:
        # The old file retained absent keys alongside current ones. Only those
        # seen in its most recent populated scan can belong to the baseline.
        latest = max((row["lastSeen"] for row in records.values()), default="")
        baseline = {key for key, row in records.items() if row["lastSeen"] == latest}
        archive.extend(dict(row, id=key) for key, row in records.items())
        return {}, archive, False, baseline
    for row in records.values():
        fields = row["identity"]
        if (not isinstance(fields, dict) or "name" not in fields
                or not all(isinstance(v, str) and re.fullmatch("[0-9a-f]{64}", v) for v in fields.values())):
            raise ValueError("清单产品标识无效")
    return records, archive, False, set()


def _update(path, apps, current):
    previous, archive, initial, baseline = _read(path)
    observed = current.isoformat()
    records = {}
    for app in apps:
        key = app["id"].casefold()
        if not key or key in records:
            raise ValueError("清单登记缺失或重复")
        version = (app.get("version") or "").strip()
        identity = _identity(app, version)
        row = previous.pop(key, None)
        if row and not _same_product(row["identity"], identity):
            archive.append(dict(row, id=key))
            row = None
        if not row:
            row = dict(firstSeen=observed, initial=initial or key in baseline,
                       versionChanged="", version="", identity={})
        # Missing fields on one refresh should not erase previously known evidence.
        if "location" in identity:
            row["identity"].pop("versionRoot", None)
        row["identity"].pop("versionTitle", None)
        row["identity"].update(identity)
        if version and version != "—":
            if row["version"] and row["version"] != version:
                row["versionChanged"] = observed
            row["version"] = version
        row["lastSeen"] = observed
        records[key] = row
    # Only records in the last complete inventory can continue. An observed
    # absence breaks continuity even when the same product returns the same day.
    archive.extend(dict(row, id=key) for key, row in previous.items())
    cutoff = (current - timedelta(days=180)).isoformat()
    data = dict(schema=2, records=records, archive=[row for row in archive if row["lastSeen"] >= cutoff])
    write_atomic(path, json.dumps(data, ensure_ascii=False).encode("utf-8"))
    for app in apps:
        row = records[app["id"].casefold()]
        app.update(firstSeen=row["firstSeen"], firstCatalog=row["initial"], versionChanged=row["versionChanged"])


def apply_known_dates(apps, directory):
    """Consult the last complete observation without recording a new one."""
    previous, _, _, _ = _read(directory / "InventoryTimeline.json")
    for app in apps:
        row = previous.get(app["id"].casefold())
        version = (app.get("version") or "").strip()
        if row and _same_product(row["identity"], _identity(app, version)):
            changed = row["versionChanged"] if version in ("", "—", row["version"]) else ""
            app.update(firstSeen=row["firstSeen"], firstCatalog=row["initial"], versionChanged=changed)


def observe_inventory(result, data_dir=None, today=None):
    from PySide6.QtCore import QLockFile
    if result.get("warnings", []) != []:
        return result
    directory = data_dir or Path(os.environ["LOCALAPPDATA"]) / "ClearSweep"
    path = directory / "InventoryTimeline.json"
    try:
        desktop_account.require_account()
        directory.mkdir(parents=True, exist_ok=True)
        lock = QLockFile(str(path) + ".lock")
        if not lock.tryLock(250):
            raise OSError("另一实例正在保存清单记录")
        try:
            _update(path, result["apps"], today or date.today())
        finally:
            lock.unlock()
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        result["timelineWarning"] = "本次未能保存清单时间记录：" + str(error)
    return result


def _activity(app, today):
    # Preserve installer evidence first on a tie, and mark only registry estimates.
    candidates = (
        (app.get("date"), app.get("dateSource", ""), bool(app.get("dateEstimated"))),
        (app.get("registryUpdated"), "卸载登记更新时间（参考）", True),
        (app.get("versionChanged"), "观察到版本变化", False),
        (None if app.get("firstCatalog") else app.get("firstSeen"), "首次发现", False),
    )
    return max((row for row in candidates if _day(row[0]) and row[0] <= today),
               key=lambda row: row[0], default=("", "", False))


def activity_date(app, today):
    return _activity(app, today)[0]


def display_date(app, today, recent):
    if recent:
        day, source, estimated = _activity(app, today)
    else:
        day, source, estimated = app["date"], app.get("dateSource", ""), app.get("dateEstimated")
    return (day or "未提供") + (" *" if estimated else ""), source
