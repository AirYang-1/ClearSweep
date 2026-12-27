"""Read-only command line inventory. Runs before the Qt desktop starts."""
import ctypes as c
from ctypes import wintypes as w
from datetime import date
import json
import math
import os
from pathlib import Path
import sys
import tempfile

from bridge_client import invoke
from desktop_account import require_account
from inventory_listing import (APP_CATEGORY_KEYS, STORE_SORTS, category_records,
                               filter_records, listing_category)
from inventory_timeline import apply_known_dates, display_date
from operations import (HiddenListings, InventoryView, INVENTORY_HTML_COLUMNS,
                        html_table, inventory_csv, inventory_csv_row, inventory_html_row)
from store_apps import store_inventory


CATEGORIES = {"all" if key == "across" else key:key for key in APP_CATEGORY_KEYS}
SORTS = ("name", "size", "publisher", "date", "version-desc", "version-asc")
USAGE = """ClearSweep --list [--category apps|components|system|hidden|recent|favorites|store|all]
                  [--search TEXT] [--sort name|size|publisher|date|version-desc|version-asc]
                  [--output NEW_FILE.json|NEW_FILE.csv|NEW_FILE.html]

Defaults: visible desktop apps, name order, UTF-8 JSON to standard output.
The Store category supports name, publisher and version sorting. All excludes hidden entries.
Use a new local file for Windows GUI builds. CSV includes paths and uninstall commands.
Exit codes: 0 success, 2 invalid options, 3 account or inventory unavailable, 4 output unavailable.
"""


def options(args):
    if not args or args[0] != "--list" or len(args) % 2 != 1:
        raise ValueError()
    values = {}
    for name, value in zip(args[1::2],args[2::2]):
        if (name not in ("--category","--sort","--search","--output") or name in values
                or not value.strip() or value.startswith("--") or "\0" in value):
            raise ValueError()
        values[name] = value
    category = CATEGORIES.get(values.get("--category","apps"))
    sort = SORTS.index(values.get("--sort","name"))
    output = values.get("--output")
    if (not category or (category == "store" and sort not in STORE_SORTS)
            or (output and Path(output).suffix.lower() not in (".json",".csv",".html"))):
        raise ValueError()
    return category, sort, values.get("--search","").strip(), Path(output) if output else None


def powershell_example(category, sort, fmt):
    # Use only fixed tokens, never the search box, user files or registry data.
    if not (0 <= category < len(APP_CATEGORY_KEYS) and 0 <= sort < len(SORTS) and 0 <= fmt < 3):
        return ""
    scope = tuple(CATEGORIES)[category]
    suffix = ("json","csv","html")[fmt]
    if scope == "store" and sort not in STORE_SORTS:
        sort = 0
    return (f"$out = Join-Path $PWD 'ClearSweep-{scope}.{suffix}'\n"
            f"$params = '--list --category {scope} --sort {SORTS[sort]} --output \"' + $out + '\"'\n"
            "$run = Start-Process -FilePath '.\\ClearSweep.exe' -ArgumentList $params "
            "-WindowStyle Hidden -Wait -PassThru\n$run.ExitCode")


def _write_stream(data, error=False):
    stream = sys.stderr if error else sys.stdout
    if stream is not None:
        if hasattr(stream, "buffer"):
            stream.buffer.write(data)
        else:
            stream.write(data.decode("utf-8"))
        stream.flush()
        return
    # PyInstaller's windowed executable has no Python stdout/stderr. A parent
    # can still redirect Win32 handles. Do not create a new console or window.
    kernel = c.WinDLL("kernel32", use_last_error=True)
    kernel.GetStdHandle.restype = w.HANDLE
    channel = -12 if error else -11
    handle = w.HANDLE(kernel.GetStdHandle(channel))
    if not handle.value or not kernel.GetFileType(handle):
        if not kernel.AttachConsole(-1):
            raise OSError()
        handle = w.HANDLE(kernel.GetStdHandle(channel))
    written, mode = w.DWORD(), w.DWORD()
    console = bool(kernel.GetConsoleMode(handle,c.byref(mode)))
    if not console and kernel.GetFileType(handle) not in (1,3):  # file or pipe
        raise OSError()
    value = data.decode("utf-8").encode("utf-16-le") if console else data
    write = kernel.WriteConsoleW if console else kernel.WriteFile
    unit = 2 if console else 1
    offset = 0
    while offset < len(value):
        part = value[offset:offset+16384]
        if console and len(part) >= 2 and 0xD8 <= part[-1] <= 0xDB:
            part = part[:-2]  # keep an astral character in one console write
        if not part or not write(handle, part, len(part)//unit, c.byref(written), None) or not written.value:
            raise OSError()
        offset += written.value * unit


def _error(code, message):
    try:
        _write_stream((message+"\n").encode("utf-8"), error=True)
    except (OSError, ValueError):
        pass
    return code


def _validate(rows, store=False):
    if not isinstance(rows,list):
        raise ValueError()
    seen = set()
    for row in rows:
        if (not isinstance(row,dict)
                or not all(isinstance(row.get(k),str) for k in ("name","id","publisher","version","size","date"))
                or not row["id"].strip() or not row["name"].strip() or row["id"].casefold() in seen
                or row.get("category") not in (("store",) if store else ("apps","components","hidden","system"))
                or type(row.get("sizeMB")) not in (float,int) or not math.isfinite(row["sizeMB"]) or row["sizeMB"] < 0):
            raise ValueError()
        seen.add(row["id"].casefold())


def read_rows(category, sort, search, sid):
    root = Path(os.environ["LOCALAPPDATA"]) / "ClearSweep"
    hidden, view = HiddenListings(root/"HiddenListings.json"), InventoryView(root/"InventoryView.json")
    desktop, store = [], []
    if category != "store":
        reply = invoke("inventory-readonly",expectedAccount=sid)
        if reply.get("warnings") != []:
            raise ValueError()
        desktop = reply["apps"]
        _validate(desktop)
        hidden.load()
        view.load()
        apply_known_dates(desktop,root)
    if category in ("store","across"):
        reply = store_inventory(icons=False)
        if reply.get("accountVerified") is not True:
            raise PermissionError()
        store = reply["apps"]
        _validate(store,store=True)
    current = date.today()
    rows = category_records(desktop,store,category,hidden,view,current)
    filtered, _ = filter_records(rows,category,search,sort,view,current.isoformat())
    for row in filtered:
        row["dateDisplay"], row["dateDisplaySource"] = display_date(row,current.isoformat(),category=="recent")
        row["listScope"] = listing_category(row,hidden)
    return filtered


def render(rows, suffix):
    if suffix == ".csv":
        return inventory_csv(inventory_csv_row(row) for row in rows)
    if suffix == ".html":
        return html_table("应用清单", INVENTORY_HTML_COLUMNS, [inventory_html_row(row) for row in rows])
    fields = ("id","name","publisher","version","size","sizeMB","view","dateDisplay","dateDisplaySource")
    items = [dict({key:row.get(key,"") for key in fields},category=row["listScope"]) for row in rows]
    return (json.dumps(dict(schema=1,count=len(items),apps=items),ensure_ascii=False,
                       allow_nan=False,indent=2)+"\n").encode("utf-8")


def _destination(path):
    if path.drive and not path.is_absolute():
        raise ValueError()
    path = Path(os.path.abspath(path))
    if (len(path.drive) != 2 or path.drive[1] != ":" or os.path.isreserved(path)
            or c.windll.kernel32.GetDriveTypeW(path.anchor) not in (2,3,6)
            or any(folder.is_symlink() or folder.is_junction() for folder in reversed(path.parents))
            or not path.parent.is_dir() or os.path.lexists(path)):
        raise OSError()
    return path


class AccountChanged(RuntimeError):
    pass


def _create(path, data, sid):
    # Windows rename fails if another program creates the destination first.
    # Never overwrite or leave an incomplete report under the requested name.
    temp = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".ClearSweep-",delete=False) as stream:
            temp = Path(stream.name)
            if stream.write(data) != len(data):
                raise OSError()
        try:
            require_account(sid)
        except PermissionError as error:
            raise AccountChanged() from error
        temp.rename(path)
        temp = None
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def main(args):
    if args in (["-h"],["--help"],["--list","--help"]):
        try:
            _write_stream(USAGE.encode("utf-8"))
            return 0
        except (OSError, ValueError):
            return 4
    try:
        category, sort, query, output = options(args)
    except ValueError:
        return _error(2,USAGE)
    if output:
        try:
            output = _destination(output)
        except (OSError,ValueError):
            return _error(4,"Choose a new file in an existing local directory.")
    try:
        sid = require_account()
        rows = read_rows(category,sort,query,sid)
        data = render(rows,output.suffix.lower() if output else ".json")
        require_account(sid)
    except Exception:
        return _error(3,"Check the desktop account, inventory and saved preferences. No report created.")
    try:
        if output:
            _create(_destination(output),data,sid)
        else:
            _write_stream(data)
    except AccountChanged:
        return _error(3,"The desktop account changed. No report created.")
    except (OSError, ValueError):
        return _error(4,"Could not write the report. Specify --output with a new local path.")
    return 0
