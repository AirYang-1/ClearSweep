"""Shared inventory category, search and ordering rules, independent of the GUI."""
from datetime import timedelta
import re

from inventory_timeline import activity_date


APP_CATEGORY_NAMES = {
    "apps": "应用程序", "system": "系统组件", "hidden": "隐藏项目", "recent": "最近安装",
    "store": "商店应用", "components": "驱动与运行库", "across": "全部可见软件", "favorites": "收藏软件",
}
APP_CATEGORY_KEYS = tuple(APP_CATEGORY_NAMES)
ALL_APPS_CATEGORY = APP_CATEGORY_KEYS.index("across")
FAVORITES_CATEGORY = APP_CATEGORY_KEYS.index("favorites")
VERSION_DESC, VERSION_ASC = 4, 5
STORE_SORTS = (0, 2, VERSION_DESC, VERSION_ASC)
EMPTY_VERSIONS = frozenset(("", "—", "–", "-", "未提供", "未知", "unknown", "n/a"))


def version_label(app):
    value = str(app.get("version") or "").strip()
    return "" if value.casefold() in EMPTY_VERSIONS else value


def _version_number(digits):
    # A registry value can contain far more digits than int() accepts.
    value = digits.lstrip("0") or "0"
    return len(value), value


def _version_chunks(value):
    return tuple((0, _version_number(chunk)) if "0" <= chunk[0] <= "9" else (1, chunk)
                 for chunk in re.findall(r"[0-9]+|[^0-9]+", value))


def sorted_by_version(rows, descending):
    """Sort local display versions. Keep text-only labels and then blanks at the end."""
    numeric, named, missing = [], [], []
    for row in sorted(rows, key=lambda item: (item["name"].casefold(), item["id"])):
        value = version_label(row).casefold()
        if not value:
            missing.append(row)
            continue
        match = re.fullmatch(r"v?\s*([0-9]+(?:\.[0-9]+)*)(.*)", value, re.DOTALL)
        if not match:
            named.append((_version_chunks(value), row))
            continue
        parts = [_version_number(part) for part in match[1].split(".")]
        while len(parts) > 1 and parts[-1] == (1, "0"):
            parts.pop()
        tail = match[2].strip(" ._-")
        pre = re.match(r"(dev|alpha|beta|preview|pre|rc)(?![a-z])", tail)
        rank = ("dev", "alpha", "beta", "preview", "pre", "rc").index(pre[1]) if pre else 6
        numeric.append(((tuple(parts), rank, _version_chunks(tail)), row))
    for group in (numeric, named):
        group.sort(key=lambda pair: pair[0], reverse=descending)
    return [row for group in (numeric, named) for _, row in group] + missing


def listing_category(app, hidden):
    return "hidden" if hidden.contains(app) else app.get("category")


def category_records(desktop, store, category, hidden, view, current):
    if category == "store":
        return store
    if category == "across":
        return [a for a in desktop if listing_category(a, hidden) != "hidden"] + store
    if category == "favorites":
        return [a for a in desktop if listing_category(a, hidden) == "apps" and view.is_favorite(a)]
    if category == "recent":
        since = (current - timedelta(days=30)).isoformat()
        return [a for a in desktop if listing_category(a, hidden) == "apps"
                and activity_date(a, current.isoformat()) >= since]
    return [a for a in desktop if listing_category(a, hidden) == category]


def filter_records(records, category, search, sort, view, today):
    q = search.strip().casefold()
    path_query = q.replace("/", "\\")
    filtered = [a for a in records if any(q in (a.get(field) or "").casefold()
                                          for field in ("name","publisher"))
                or path_query in (a.get("location") or "").casefold().replace("/", "\\")]
    keys = [lambda a:a["name"].casefold(), lambda a:a["sizeMB"], lambda a:a["publisher"].casefold(),
            lambda a:activity_date(a,today) if category == "recent" else a["date"] if a["date"] != "未提供" else ""]
    if sort in (VERSION_DESC, VERSION_ASC):
        filtered = sorted_by_version(filtered, sort == VERSION_DESC)
    else:
        filtered.sort(key=keys[sort], reverse=sort in (1, 3))
    groups = ({a["id"]:view.group_for(a) for a in filtered}
              if view.state["grouped"] and category != "store" else {})
    if any(groups.values()):
        filtered.sort(key=lambda a:(not groups[a["id"]], groups[a["id"]].casefold()))
    return filtered, groups
