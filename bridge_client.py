"""Small JSON client shared by background operations and native file dialogs."""
from pathlib import Path
from collections import deque
import json,ntpath,re,subprocess,sys
from queue import Empty, Queue
from threading import Thread
from time import monotonic
import desktop_account
from desktop_account import require_account
import cache_rules
import model_families
import explorer_integration as explorer
import system_protection as protection
import search_index
import hosts_review
import component_review
import update_review as windows_updates
import system_options
import network_review
import windows_storage
import privacy_review as privacy

BASE=Path(getattr(sys,'_MEIPASS',Path(__file__).resolve().parent))
LABELS={'inventory':'读取应用清单','startup':'读取启动项','cleanup':'扫描关联残留','uninstall':'启动或等待卸载程序','recycle':'移入回收站','remove-registry':'备份并移除孤立登记','disable':'禁用启动项','restore':'恢复启动项','cache-scan':'扫描应用缓存','cache-recycle':'缓存移入回收站'}
LABELS.update({'maintenance':'扫描历史目录和失效引用','remove-reference':'备份并移除失效引用'})
LABELS['space-recycle']='回收所选大文件'
LABELS['installer-recycle']='回收选中的旧安装包'
LABELS['organize-recycle']='回收选中的文件整理项目'
LABELS['duplicate-recycle']='回收选中的重复文件'
LABELS['download-recycle']='回收选中的下载文件'
LABELS.update({'recycle-bin-summary':'读取回收站占用','recycle-bin-empty':'清空磁盘回收站',
               'clipboard-inspect':'核对剪贴板','clipboard-clear':'清除当前剪贴板'})
LABELS.update({'shell-review':'检查外壳登记','shell-change':'备份并移除外壳登记','restore-files':'从备份恢复目录'})
LABELS['recovery-status']='核验恢复条目状态'
LABELS['rescue']='按路径定位卸载登记'
LABELS['backup-registry']='备份卸载登记'
LABELS.update({'exclusions':'读取排除规则','change-exclusion':'保存排除规则'})
LABELS.update({'export-exclusions':'导出扫描规则','preview-exclusions':'预览扫描规则','import-exclusions':'导入扫描规则'})
LABELS.update({'preview-undo-exclusions':'核对排除规则原值','undo-exclusions':'撤回选中的排除规则'})
RECOVERY_STATES = {'', 'unknown', 'offline', 'present', 'missing', 'incomplete', 'conflict', 'blocked',
                   'registry-unlinked', 'registry-clear', 'registry-conflict', 'registry-original-present', 'startup-unlinked',
                   'other-account', 'modified', 'backup-incomplete', 'shortcut-missing', 'restricted', 'startup-legacy'}
LABELS['keyword-search']='按关键词查找文件和登记'
LABELS.update({'msi-inspect':'读取 MSI 登记与组件','msi-uninstall':'MSI 卸载','msi-repair':'MSI 修复','msi-modify':'MSI 修改'})
LABELS.update({'file-locks':'查询文件占用','lock-close':'请求关闭进程','lock-end':'结束进程','retry-review':'核对卸载重试条件'})
LABELS.update({"startup-origins": "核对启动来源", "shell-catalog": "核对桌面集成", "shell-backup": "备份桌面集成"})
LABELS["advanced-evidence"] = "核对高级残留证据"
LABELS["release-evidence"] = "核对本机 EXE 与发布签名"
LABELS.update({explorer.READ:"核对右键菜单",explorer.ENABLE:"启用右键定位",explorer.DISABLE:"撤回右键定位"})
LABELS.update(protection.LABELS)
LABELS.update(search_index.LABELS)
LABELS.update({hosts_review.PAUSE:"暂停 Hosts 重复行",hosts_review.RESUME:"恢复 Hosts 重复行"})
LABELS[component_review.INSPECT]=component_review.AUTH
LABELS[system_options.ACTION]="读取系统空间与行为"
LABELS.update({windows_updates.BASE:"读取系统补丁与防护摘要",windows_updates.HISTORY:"读取更新历史",
               windows_updates.CATALOG:"读取本机更新目录"})
LABELS[privacy.ACTION]="隐私审阅"
NATIVE_SCANS = frozenset(("cleanup", "maintenance", "shell-review", "cache-scan", "keyword-search", "startup-origins", "shell-catalog","advanced-evidence","queue-assess",privacy.ACTION))
LABELS["queue-assess"]="核对队列和厂商声明"
SPACE_RECYCLES = frozenset(("cache-recycle", "space-recycle", "installer-recycle", "organize-recycle",
                            "download-recycle", "duplicate-recycle", "tracking-recycle"))
REGISTRY_CHANGES = frozenset(("remove-reference", "shell-change"))
PERMANENT_ACTIONS = frozenset(("recycle-bin-empty", "clipboard-clear"))
ACTIVITY_ACTIONS = SPACE_RECYCLES | REGISTRY_CHANGES | PERMANENT_ACTIONS
RESULT = "CLEARSWEEP_RESULT:"
PROGRESS = "CLEARSWEEP_PROGRESS:"


class UnverifiedResult(RuntimeError):
    """The worker may already have performed a write. Never infer success or retry."""


def activity_paths(action, payload):
    if action == "cache-recycle":
        return list(payload["paths"])
    if action in ("space-recycle", "shell-change", "tracking-recycle"):
        return [payload["path"]]
    if action in SPACE_RECYCLES:
        return [item["path"] for item in payload["items"]]
    if action == "remove-reference":
        if payload.get("referenceKind")=="应用图标登记":
            return [r"HKEY_CURRENT_USER\Software\Classes\Applications" + "\\" + payload["name"] + r"\DefaultIcon"]
        return [r"HKEY_CURRENT_USER\Software\Microsoft\Windows\CurrentVersion\App Paths" + "\\" + payload["name"]]
    if action == "recycle-bin-empty":
        return [payload["root"]]
    return []


def removable_reference(row):
    name, kind = row.get("name"), row.get("kind")
    target, path = row.get("target"), row.get("path")
    return (row.get("canRemove") is True and kind in ("App Paths", "应用图标登记")
            and not row.get("ownerId") and isinstance(name, str) and name.strip()==name
            and re.fullmatch(r'[^\\<>:"/|?*\[\]\x00-\x1f]{1,176}\.exe', name, re.I) is not None
            and isinstance(row.get("revision"), str) and re.fullmatch("[A-F0-9]{64}",row["revision"]) is not None
            and isinstance(target,str) and re.match(r"^[A-Za-z]:\\",target) is not None
            and ntpath.basename(target).casefold()==name.casefold() and ntpath.normpath(target)==target
            and isinstance(path,str) and path.casefold()==activity_paths(
                "remove-reference",dict(name=name,referenceKind=kind))[0].casefold())


def check_change_receipt(action, payload, data):
    if (not isinstance(data, dict) or data.get("account") != payload["desktopSid"]
            or not all(isinstance(data.get(k), str) for k in ("message", "error"))):
        raise UnverifiedResult("操作回执或账户无法核对，请检查实际结果。")
    paths = activity_paths(action, payload)
    if action in SPACE_RECYCLES:
        rows = data.get("items")
        if not isinstance(rows, list) or not all(
                isinstance(item, dict) and isinstance(item.get("path"), str)
                and isinstance(item.get("recycledPath"), str) for item in rows):
            raise UnverifiedResult("回收操作结果不完整。请在回收站核对。")
        expected = {ntpath.normcase(path) for path in paths}
        actual = {ntpath.normcase(item["path"]) for item in rows}
        if (not expected or len(expected) != len(paths) or len(actual) != len(rows) or not actual <= expected
                or (not data["error"] and actual != expected)):
            raise UnverifiedResult("回收回执与确认的项目不一致，请到回收站和恢复中心核对。")
        if action == "cache-recycle" and actual and (
                data.get("ruleVersion") != payload.get("ruleVersion") or not cache_rules.valid_rule_set(
                    dict(section=payload.get("section"),rules=payload.get("rules"),version=data.get("ruleVersion")))):
            raise UnverifiedResult("回收回执的规则版本不一致，请核对回收站。")
        return
    if data["error"] and all(data.get(k) == "" for k in ("path", "backup", "digest")):
        return  # The operation stopped before a backup was exported.
    if (not all(isinstance(data.get(k), str) for k in ("path", "backup", "digest"))
            or data.get("view") != "Registry64" or data["path"].casefold() != paths[0].casefold()
            or not re.fullmatch(r"[A-Za-z]:\\(?:[^\\]+\\)*ClearSweep\\Backups\\\d{8}-\d{6}-[a-f0-9]{32}\.reg",
                                data["backup"], re.I)
            or not (re.fullmatch(r"[0-9a-fA-F]{64}", data["digest"]) or (data["error"] and not data["digest"]))):
        raise UnverifiedResult("登记备份回执与确认的项目不一致，请检查备份目录。")


def validate_orphan_receipt(payload, data):
    app = payload.get("app", {})
    fields = {"message","backup","path","view","account","digest","error"}
    invalid = "无法确认系统操作结果。请先刷新核对，勿重复提交。"
    if (not isinstance(data,dict) or set(data)!=fields|{"cancelled","unverified"}
            or not all(isinstance(data.get(k),str) for k in fields)
            or type(data["cancelled"]) is not bool or type(data["unverified"]) is not bool
            or data["account"]!=payload["desktopSid"] or data["view"] not in ("Registry32","Registry64")
            or data["view"]!=app.get("view") or data["path"]!=app.get("source")
            or not re.fullmatch(r"HKEY_(?:CURRENT_USER|LOCAL_MACHINE)\\Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\[^\\]+",
                                data["path"],re.I)):
        raise UnverifiedResult(invalid)
    machine = app.get("hive")=="LocalMachine"
    if machine!=data["path"].upper().startswith("HKEY_LOCAL_MACHINE\\"):
        raise UnverifiedResult(invalid)
    if data["cancelled"]:
        if (not machine or data["backup"] or data["error"] or data["digest"] or data["unverified"]
                or data["message"]!="已取消管理员授权，未更改目标。"):
            raise UnverifiedResult(invalid)
        return
    if data["unverified"] and (not data["error"] or not machine):
        raise UnverifiedResult(invalid)
    if data["error"] and not data["backup"] and not data["digest"] and not data["message"]:
        return
    if (not re.fullmatch(r"[A-Za-z]:\\(?:[^\\]+\\)*ClearSweep\\Backups\\\d{8}-\d{6}-[a-f0-9]{32}\.reg",data["backup"],re.I)
            or not re.fullmatch(r"[a-fA-F0-9]{64}",data["digest"])
            or (data["error"] and data["message"]) or (not data["error"] and data["message"]!="已备份："+data["backup"])):
        raise UnverifiedResult(invalid)


def lock_scan_rows(rows):
    """Keep evidence for inspection, revoke every action granted by a scan."""
    for row in rows:
        if row.get("kind") and (row.get("canClean") or row.get("registryBackup") or row.get("parent")):
            row["risk"] = "重新扫描后可核对处理条件"
        for flag in ("canClean", "canRemove", "canReview", "canExport", "canBackup", "selected"):
            if flag in row:
                row[flag] = False
        row.pop("registryBackup", None)
        row.pop("searchReview", None)
        if "stamp" in row:
            row["stamp"] = ""


def stop_scan_result(data, reason=""):
    # A stop can arrive after the engine has finished writing a success reply.
    scan = data.setdefault("scan", {})
    scan.update(cancelled=True, reason=reason or scan.get("reason") or "已取消")
    data.pop("registryAnchor", None)
    lock_scan_rows(data["items"])

def valid_recycle_bin(row):
    if not isinstance(row, dict):
        return False
    root = row.get("root")
    return (isinstance(root, str) and len(root) == 3 and "A" <= root[0] <= "Z" and root[1:] == ":\\"
            and type(row.get("readable")) is bool
            and all(type(row.get(key)) is int and row[key] >= 0 for key in ("bytes", "count"))
            and all(isinstance(row.get(key), str) for key in ("volume", "detail")))


DIAGNOSTIC_QUERIES = {"diagnostic-hardware", "diagnostic-storage"}


def valid_snapshot(action, data):
    # Reject extra fields rather than allowing arbitrary provider text into a report.
    def positive(n):
        return type(n) is int and 0 < n < 2**63

    def valid_row(name, row):
        if not isinstance(row, dict):
            return False
        if name in ("graphics", "processors"):
            if row.get("vendor") not in ("Intel","AMD","NVIDIA","Qualcomm","Microsoft","other"):
                return False
            if name == "graphics":
                return set(row) == {"vendor"}
            return (set(row) == {"vendor","cores","threads"} and positive(row["cores"])
                    and positive(row["threads"]) and row["cores"] <= 65536 and row["threads"] <= 65536)
        if name == "memory":
            return set(row) == {"size"} and positive(row["size"])
        if name == "volumes":
            return set(row) == {"size","free"} and (
                row["size"] is row["free"] is None or
                (positive(row["size"]) and type(row["free"]) is int and 0 <= row["free"] <= row["size"]))
        return (set(row) == {"media","bus","size"} and positive(row["size"])
                and row["media"] in ("HDD","SSD","SCM","other")
                and row["bus"] in ("NVMe","SATA","USB","RAID","other"))

    keys = {"processors","graphics","memory"} if action == "diagnostic-hardware" else {"volumes","disks"}
    return (action in DIAGNOSTIC_QUERIES and isinstance(data, dict) and set(data) == keys and
            all(rows is None or (isinstance(rows, list) and len(rows) <= (1 if name == "memory" else 128)
                                  and all(valid_row(name, row) for row in rows)) for name,rows in data.items()))


def run_scan(command, request, stop, progress, timeout, *, probe=False, interrupted="备份核验已中断，请重新核对。"):
    """Controlled scans drain on cancellation. A read-only probe can stop immediately."""
    messages = Queue()
    notes = deque(maxlen=8)
    stage, count, reason = "", 0, ""
    if stop.is_set():
        return dict(items=[], scan=dict(cancelled=True, stage=stage, count=count, reason="已取消"))
    with subprocess.Popen(command if probe else [*command, "--scan-control"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
                          creationflags=subprocess.CREATE_NO_WINDOW) as process:
        def read_output():
            try:
                for line in process.stdout:
                    messages.put(line.lstrip("\ufeff").rstrip("\r\n"))
            finally:
                messages.put(None)

        reader = Thread(target=read_output, daemon=True)
        reader.start()
        deadline = monotonic() + timeout
        stop_deadline = None
        try:
            process.stdin.write(request + "\n")
            process.stdin.flush()
            if probe:
                process.stdin.close()
            while True:
                if not reason and (stop.is_set() or monotonic() >= deadline):
                    if probe:
                        raise RuntimeError(interrupted)
                    reason = "已取消" if stop.is_set() else "已达扫描时间上限"
                    process.stdin.close()
                    stop_deadline = monotonic() + 3
                if stop_deadline is not None and monotonic() >= stop_deadline:
                    return dict(items=[], scan=dict(cancelled=True, stage=stage, count=count,
                                                    reason=reason + "，系统读取未能及时返回"))
                try:
                    line = messages.get(timeout=0.05)
                except Empty:
                    continue
                if line is None:
                    return subprocess.CompletedProcess(command, process.wait(timeout=1), "\n".join(notes), ""), reason
                if line.startswith(PROGRESS):
                    update = json.loads(line[len(PROGRESS):])
                    if (not isinstance(update, dict) or not isinstance(update.get("stage"), str)
                            or type(update.get("count")) is not int or update["count"] < 0):
                        raise RuntimeError("操作引擎返回了无效的扫描进度。")
                    stage, count = update["stage"], update["count"]
                    if not reason and progress is not None:
                        progress(stage, count)
                elif line.startswith(RESULT):
                    notes.append(line)
                else:
                    notes.append(line[-2000:])
        finally:
            if process.poll() is None:
                process.kill()
            reader.join(timeout=2)


def _advanced_report(data):
    roles = {"service":("binary","library"),"com":("inproc","local"),"association":("open",),"msi":("component","product")}
    fields = {"kind","role","name","source","target","view","status","use","start"}
    gaps = {"inventory","changed","excluded","folder","service","parameters","dependency","classes","association","com",
            "msi","msi-limit","limit"}
    if (set(data)!={"origin","installer","gaps","items"} or not isinstance(data["gaps"],list)
            or not all(isinstance(g,str) and g in gaps for g in data["gaps"])
            or data["origin"] not in ("unknown","live","receipt","history")
            or data["installer"] not in ("none","installed","removed","unverified")
            or len(data["items"])>1024 or (data["origin"]=="unknown" and data["items"])):
        return False
    for row in data["items"]:
        if (row.keys()!=fields|{"references","needs","partial","shared"}
                or not all(isinstance(row[k],str) for k in fields)
                or not row["source"] or not row["name"] or row["role"] not in roles.get(row["kind"],())
                or row["view"] not in ("","32","64","both") or row["status"] not in ("present","missing","unknown")
                or row["start"] not in (("auto","disabled","manual","unknown") if row["kind"]=="service" else ("",))
                or row["use"] not in (("running","paused","pending","stopped","unknown") if row["kind"]=="service" else
                                      ("installed","source","absent","unknown") if row["role"]=="component" else
                                      ("installed","removed","unknown") if row["role"]=="product" else ("registered",))
                or type(row["shared"]) is not bool or type(row["partial"]) is not bool
                or not all(isinstance(row[k],list) and len(row[k])<=48
                           and all(isinstance(v,str) and v for v in row[k]) for k in ("references","needs"))):
            return False
    return True


def _origin_row(row, detailed):
    fields = {"kind","name","source","target","scope","account","trigger","state","owner","publisher","proof","evidence"}
    extra = {"code","runtime","complete","requires","groups","requiredBy","triggers","conditions"}
    if (row.keys() != (fields | extra if detailed else fields)
            or not all(isinstance(row[key],str) for key in fields)
            or row["proof"] not in ("program","directory","none","shared","host","inventory",
                                    "unresolved","ambiguous","non-exec")
            or not (bool(row["owner"])==bool(row["evidence"])==(row["proof"] in ("program","directory")))):
        return False
    if not detailed:
        return row["kind"] in ("run","once","link","task","service")
    if (not isinstance(row["code"],str) or not row["code"] or type(row["complete"]) is not bool
            or not isinstance(row["runtime"],str) or row["trigger"]
            or not all(isinstance(row[k],list) and len(row[k])<=4096 and all(
                isinstance(value,str) and value for value in row[k])
                for k in ("requires","groups","requiredBy","triggers","conditions"))):
        return False
    if row["kind"]=="service":
        return (row["scope"]=="service" and row["state"] in ("auto","manual","unknown","disabled")
                and row["runtime"] in ("unknown","running","stopped","paused","pending")
                and not row["triggers"] and not row["conditions"]
                and (row["complete"] or not (row["requires"] or row["groups"])))
    return (row["kind"]=="task" and row["scope"] in ("user","group","unknown") and row["complete"]
            and row["state"] in ("enabled","disabled")
            and row["runtime"] in ("unknown","running","disabled","queued","ready")
            and not (row["requires"] or row["requiredBy"] or row["groups"])
            and len(row["triggers"])<=48 and len(row["conditions"])<=3
            and all(re.fullmatch(r"(boot|logon|time|calendar|registration|idle|session|event|wnf|other)(:off)?",t)
                    for t in row["triggers"]) and all(k in ("idle","network","ac") for k in row["conditions"]))


def invoke(action, *, scan_stop=None, scan_progress=None, **payload):
    label=LABELS.get(action,'执行操作')
    if action != 'store-account':
        try:
            expected = payload.pop("expectedAccount", None)
            payload["desktopSid"] = require_account(expected) if expected else require_account()
        except PermissionError as error:
            raise RuntimeError(str(error)) from error
    try:
        timeout = None if action in ('uninstall', 'restore-files', 'msi-uninstall', 'msi-repair', 'msi-modify') or payload.get('fileBatch') else 180
        if action in ('msi-inspect', 'file-locks', 'lock-close', 'lock-end', 'retry-review', 'recycle-bin-summary'):
            timeout = 30
        if action == 'recovery-status':
            # Reading a directory tree and its file contents can take longer than metadata probes.
            timeout = 300 if any(i.get("kind") == "独立文件备份" for i in payload["items"]) else 8
        if action in ('rescue', 'startup-origins', 'shell-catalog', 'tracking-snapshot','tracking-proof','tracking-inspect'):
            timeout = 25
        if action in explorer.ACTIONS:
            timeout = 20
        if action in desktop_account.CHECKS:
            if (set(payload)!={"request","desktopSid"} or not expected
                    or not search_index.valid_request(payload["request"])):
                raise RuntimeError(desktop_account.CHECK_FAILED)
            timeout=12 if action==desktop_account.CHECK else None
        if action in protection.ACTIONS:
            if not protection.valid_request(action,payload.get("request")):
                raise RuntimeError(protection.INVALID)
            timeout = 25 if action==protection.READ else None
        if action==privacy.ACTION:
            if set(payload)!={"source","category","request","desktopSid"} or not privacy.valid_request(
                    payload["source"],payload["category"],payload["request"]):
                raise RuntimeError(privacy.INVALID)
            timeout=22
        if action in hosts_review.ACTIONS:
            if not hosts_review.valid_request(payload):
                raise RuntimeError(hosts_review.INVALID)
            timeout=None
        if action in network_review.ACTIONS:
            if not network_review.valid_request(action,payload):
                raise RuntimeError(network_review.INVALID)
            timeout=12
        if action==system_options.ACTION:
            if set(payload)!={"request","desktopSid"} or not search_index.valid_request(payload["request"]):
                raise RuntimeError(system_options.INVALID)
            timeout=12
        if action in windows_updates.ACTIONS:
            if set(payload)!={"request","desktopSid"} or not search_index.valid_request(payload["request"]):
                raise RuntimeError(windows_updates.INVALID)
            timeout={windows_updates.BASE:15,windows_updates.HISTORY:15,windows_updates.CATALOG:25}[action]
        if action==component_review.INSPECT:
            if set(payload)!={"request","desktopSid"} or not search_index.valid_request(payload["request"]):
                raise RuntimeError(component_review.INVALID)
            timeout=None
        if action in search_index.ACTIONS:
            if set(payload)!={"request","desktopSid"} or not search_index.valid_request(payload["request"]):
                raise RuntimeError(search_index.INVALID)
            timeout = 12 if action==search_index.READ else None
        if action == "remove-registry" and payload.get("app",{}).get("hive")=="LocalMachine":
            timeout = None  # Never detach a live UAC dialog and offer a second attempt.
        if action in DIAGNOSTIC_QUERIES:
            timeout = 12
        if action == "advanced-evidence":
            timeout = 45
        if action == "release-evidence":
            timeout = 45
        command = [str(BASE/'ClearSweep.Engine.exe')]
        request = json.dumps(dict(action=action,**payload),ensure_ascii=False)
        if scan_stop is not None and (action in ('recovery-status','tracking-snapshot','tracking-proof','tracking-inspect') or action in DIAGNOSTIC_QUERIES):
            message = {"recovery-status":"备份核验已中断，请重新核对。","tracking-snapshot":"已停止本次读取。"}.get(action,"诊断读取已中断。")
            outcome = run_scan(command, request, scan_stop, None, timeout, probe=True, interrupted=message)
            if isinstance(outcome, dict):
                raise RuntimeError(message)
            process, _ = outcome
        elif scan_stop is not None and action in NATIVE_SCANS:
            outcome = run_scan(command, request, scan_stop, scan_progress, timeout)
            if isinstance(outcome, dict):
                return outcome
            process, stop_reason = outcome
        else:
            process=subprocess.run(command,input=request,capture_output=True,text=True,encoding='utf-8',errors='replace',creationflags=subprocess.CREATE_NO_WINDOW,timeout=timeout)
    except subprocess.TimeoutExpired as error:
        raise UnverifiedResult(label+'超时。请稍后重试；本次未自动重试。') from error
    except OSError as error:
        raise RuntimeError(label+'失败，无法启动 Windows 操作引擎。\n\n'+str(error)) from error
    try:
        result=json.loads(process.stdout.lstrip('\ufeff').rsplit('\nCLEARSWEEP_RESULT:',1)[-1])
    except (ValueError,TypeError) as error:
        detail=process.stderr.strip()[-2000:]
        raise UnverifiedResult(label+f'失败，操作引擎未返回有效结果（退出代码 0x{process.returncode & 0xffffffff:08X}）。'+('\n\n'+detail if detail else '')) from error
    if not isinstance(result,dict) or type(result.get('ok')) is not bool:
        raise UnverifiedResult(label+'失败，操作引擎返回了不支持的数据。')
    if not result['ok']:raise RuntimeError(str(result.get('error') or label+'未完成。'))
    if process.returncode or 'data' not in result:
        raise UnverifiedResult(label+f'失败，操作引擎结果不完整（退出代码 0x{process.returncode & 0xffffffff:08X}）。')
    data=result['data']
    if action in desktop_account.CHECKS:
        if not desktop_account.valid_result(data,action,payload["request"]):
            raise UnverifiedResult(desktop_account.CHECK_FAILED)
        require_account(payload["desktopSid"])
        return data
    if action in hosts_review.ACTIONS:
        if not hosts_review.valid_report(data,action,payload):
            raise UnverifiedResult(hosts_review.PENDING)
        require_account(payload["desktopSid"])
        return data
    if action in network_review.ACTIONS:
        if not network_review.valid_report(data,action,payload):
            raise UnverifiedResult(network_review.INVALID)
        require_account(payload["desktopSid"])
        return data
    if action==system_options.ACTION:
        if not system_options.valid_report(data,payload):
            raise UnverifiedResult(system_options.INVALID)
        require_account(payload["desktopSid"])
        return data
    if action in windows_updates.ACTIONS:
        if not windows_updates.valid_report(data,action,payload):
            raise UnverifiedResult(windows_updates.INVALID)
        require_account(payload["desktopSid"])
        return data
    if action==component_review.INSPECT:
        if not component_review.valid_report(data,payload):
            raise UnverifiedResult(component_review.INVALID)
        require_account(payload["desktopSid"])
        return data
    if action in search_index.ACTIONS:
        if not search_index.valid_report(data,action,payload):
            raise UnverifiedResult(search_index.INVALID)
        require_account(payload["desktopSid"])
        return data
    if action in protection.ACTIONS:
        if not protection.valid_report(data,action,payload):
            raise UnverifiedResult(protection.INVALID)
        require_account(payload["desktopSid"])
        data["message"]=protection.status(data)
        return data
    if action in explorer.ACTIONS:
        if not explorer.valid_report(data,action,payload):
            raise UnverifiedResult(explorer.INVALID)
        if action in explorer.WRITES:
            data["message"] = explorer.DONE[action]
    if action=="release-evidence":
        fields = {"digest","windows","publisher","publisherId","signature","signerId"}
        def digest(value):
            return bool(re.fullmatch(r"[0-9a-f]{64}",value))
        if (not isinstance(data,dict) or data.keys()!=fields or not all(isinstance(v,str) for v in data.values())
                or not digest(data["digest"]) or data["windows"] not in ("trusted","absent","mismatch","untrusted","unknown")
                or (data["windows"]!="trusted" and (data["publisher"] or data["publisherId"]))
                or ((data["publisher"] or data["publisherId"]) and not digest(data["publisherId"]))
                or len(data["publisher"])>256 or (data["publisher"] and not data["publisher"].isprintable())
                or data["signature"] not in ("none","verified","invalid","unrecognized")
                or bool(payload.get("signature"))!=(data["signature"]!="none")
                or (data["signature"] in ("verified","unrecognized") and not digest(data["signerId"]))
                or (data["signature"] in ("none","invalid") and data["signerId"])):
            raise RuntimeError("文件校验回执不完整，请重新选择。")
    if action == "tracking-launch":
        if (not isinstance(data,dict) or not isinstance(data.get("stamp"),str)
                or not re.fullmatch(r"[0-9A-F]{64}",data["stamp"]) or data["stamp"]!=payload.get("stamp")
                or type(data.get("pid")) is not int or not 0<=data["pid"]<=0xffffffff
                or not isinstance(data.get("created"),str)
                or (data["pid"] and not re.fullmatch(r"[1-9][0-9]{0,18}",data["created"]))
                or (not data["pid"] and data["created"])):
            raise UnverifiedResult("启动结果无法核对，请检查安装窗口。")
    if action in DIAGNOSTIC_QUERIES and not valid_snapshot(action, data):
        raise RuntimeError("诊断摘要不完整。")
    if ((action in SPACE_RECYCLES and payload.get("receipts"))
            or (action in REGISTRY_CHANGES and payload.get("receipt"))):
        check_change_receipt(action, payload, data)
        return data
    if action == 'recycle-bin-summary' and (
            not isinstance(data, dict) or not isinstance(data.get("account"), str) or not data["account"]
            or not isinstance(data.get("items"), list) or not all(valid_recycle_bin(row) for row in data["items"])):
        raise RuntimeError("回收站占用数据不完整。")
    if action == 'recycle-bin-empty' and (
            not isinstance(data, dict) or not valid_recycle_bin(data.get("item"))
            or data["item"]["root"] != payload["root"] or not isinstance(data.get("message"), str)
            or type(data.get("verifiedEmpty")) is not bool
            or (data["verifiedEmpty"] and (not data["item"]["readable"] or data["item"]["count"] != 0
                                           or data["item"]["volume"] != payload["volume"]))):
        raise UnverifiedResult("清空结果无法核验，请重新读取回收站。")
    if action == 'clipboard-inspect' and (
            not isinstance(data, dict) or not isinstance(data.get("account"), str) or not data["account"]
            or type(data.get("sequence")) is not int or not 0 < data["sequence"] <= 0xffffffff
            or type(data.get("hasContent")) is not bool):
        raise RuntimeError("剪贴板状态无法核验。")
    if action == 'clipboard-clear' and (not isinstance(data, dict) or type(data.get("cleared")) is not bool):
        raise UnverifiedResult("剪贴板清除结果无法核验。")
    if action in ('exclusions', 'change-exclusion', 'import-exclusions', 'preview-exclusions', 'export-exclusions',
                  'preview-undo-exclusions', 'undo-exclusions'):
        invalid = UnverifiedResult if action in ('import-exclusions','undo-exclusions') else RuntimeError
        if not isinstance(data, dict):
            raise invalid(label+'失败，操作结果不完整。')
        if action == 'change-exclusion' and type(data.get('changed')) is not bool:
            raise RuntimeError(label+'失败，操作结果不完整。')
        counts = {'import-exclusions': 'added', 'preview-exclusions': 'skipped', 'export-exclusions': 'count',
                  'preview-undo-exclusions': 'skipped', 'undo-exclusions': 'removed'}
        if action in counts and (type(data.get(counts[action])) is not int or not 0<=data[counts[action]]<=256):
            raise invalid(label+'失败，操作结果不完整。')
        if action != 'export-exclusions':
            rules = data.get('rules') if action in ('change-exclusion', 'import-exclusions','undo-exclusions') else data
            if action in ('preview-exclusions','preview-undo-exclusions'):
                revision = data.get('revision')
                valid_header = isinstance(revision, str) and len(revision) == 44
            else:
                valid_header = isinstance(rules, dict) and rules.get('version') == 1
            if (not valid_header or
                    not all(isinstance(rules.get(key), list) and all(isinstance(rule, str) and rule for rule in rules[key])
                            for key in ('paths', 'keys')) or
                    len(rules["paths"])+len(rules["keys"])>256 or
                    (payload.get("directory") and not isinstance(rules.get("scope"), str))):
                raise invalid(label+'失败，排除规则数据不完整。')
    if action == 'backup-registry':
        item = payload["item"]
        if (not isinstance(data, dict) or not all(isinstance(data.get(key), str) and data[key]
                for key in ("backup", "path", "view", "account", "digest"))
                or data["path"] != item["source"] or data["view"] != item["view"] or len(data["digest"]) != 64):
            raise RuntimeError(label+'失败，备份回执与登记不匹配。')
    if action == 'rescue' and (not isinstance(data, dict) or type(data.get('complete')) is not bool
            or not all(isinstance(data.get(key), str) for key in ('input', 'target', 'kind', 'signature'))
            or data['kind'] not in ('目录', 'EXE', '快捷方式') or not data['input'] or not data['target']
            or ntpath.normcase(ntpath.normpath(data['input'])) != ntpath.normcase(ntpath.normpath(payload['path']))
            or (data['kind'] != '快捷方式' and data['target'] != data['input'])
            or not isinstance(data.get('items'), list) or not all(
                isinstance(item, dict) and isinstance(item.get('app'), dict)
                and isinstance(item['app'].get('id'), str) and item['app']['id']
                and isinstance(item.get('evidence'), list) and item['evidence']
                and all(isinstance(reason, str) and reason for reason in item['evidence'])
                and type(item.get('canReview')) is bool and type(item.get('canUninstall')) is bool
                and (data['complete'] or not (item['canReview'] or item['canUninstall'])) for item in data['items'])):
        raise RuntimeError(label+'失败，定位结果不完整。')
    if action == 'recovery-status' and (not isinstance(data, list) or len(data) != len(payload['items'])
            or not all(isinstance(state, str) and state in RECOVERY_STATES for state in data)):
        raise RuntimeError(label+'失败，状态结果不完整。')
    collection='apps' if action in ('inventory','inventory-readonly') else 'items' if action == 'startup' or action in NATIVE_SCANS else None
    if collection and (not isinstance(data,dict) or not isinstance(data.get(collection),list) or not all(isinstance(item,dict) for item in data[collection])):
        raise RuntimeError(label+'失败，清单数据不完整。请刷新重试。')
    if action==privacy.ACTION:
        scan=result.get("scan")
        if not privacy.valid(data,payload["source"],payload["category"],payload["request"],
                             isinstance(scan,dict) and scan.get("cancelled") is True):
            raise RuntimeError(privacy.INVALID_RESULT)
    if action == "shell-catalog":
        strings = {"name", "path", "kind", "scope", "target", "state", "handler", "clsid", "ownerName",
                   "ownerId", "proof", "evidence", "revision", "limit"}
        if (not isinstance(data.get("gaps"), list)
                or not all(g in ("registry", "inventory", "send", "limit") for g in data["gaps"])
                or len(data["items"]) > 4096 or not all(
                    row.keys() == strings | {"canBackup"} and all(isinstance(row[k],str) for k in strings)
                    and row["kind"] in ("send", "verb", "extension") and row["scope"] in ("user", "machine")
                    and row["state"] in ("unknown","present","missing","disabled","system")
                    and row["limit"] in ("", "excluded", "unknown", "size", "type")
                    and type(row["canBackup"]) is bool and row["path"]
                    and (not row["canBackup"] or (not row["limit"] and re.fullmatch("[A-F0-9]{64}",row["revision"])))
                    for row in data["items"])):
            raise RuntimeError("桌面集成数据不完整，请重新扫描。")
    if action == "shell-backup":
        if (not isinstance(data, dict) or not isinstance(data.get("archive"), str) or not re.fullmatch(
                r"[A-Za-z]:\\(?:[^\\:]+\\)*ClearSweep\\Backups\\DesktopIntegration\\Shell-\d{8}-\d{6}-[a-f0-9]{32}\.zip",
                data["archive"], re.I)):
            raise UnverifiedResult("未能核对备份回执，请查看桌面集成备份目录。")
    if action == "advanced-evidence" and not _advanced_report(data):
        raise RuntimeError("高级证据不完整，请重新核对。")
    if action == "startup-origins":
        detailed = payload.get("scope")=="services"
        valid_gaps = ("inventory","task","service","limit","dependency","state") if detailed else (
            "inventory","run","task","service","limit")
        if (not isinstance(data.get("gaps"), list)
                or not all(g in valid_gaps for g in data["gaps"])
                or len(data["items"])>4096 or not all(_origin_row(row,detailed) for row in data["items"])):
            raise RuntimeError("启动来源数据不完整，请重新核对。")
    if action == 'cache-scan' and payload.get("section") in ("installers", "organize", "duplicates", "downloads"):
        if not isinstance(data.get("note"), str) or not all(
                all(isinstance(row.get(key), str) for key in ("path", "browsePath", "stamp", "version", "modified", "target"))
                and type(row.get("bytes")) is int and row["bytes"] >= 0 and type(row.get("canClean")) is bool
                for row in data["items"]):
            raise RuntimeError("审阅数据不完整，请重新扫描。")
        if payload["section"] == "duplicates" and not all(
                isinstance(row.get("group"), str) and len(row["group"]) == 64
                and isinstance(row.get("groupTitle"), str) and row["groupTitle"] and row["stamp"]
                for row in data["items"]):
            raise RuntimeError("重复文件分组数据不完整，请重新扫描。")
    elif action in ("cleanup", "cache-scan"):
        if action == "cache-scan":
            gaps = data.get("coverage")
            if (not isinstance(gaps, list) or not all(
                    isinstance(gap, dict) and all(isinstance(gap.get(k), str) for k in ("rule", "app", "reason", "path"))
                    and type(gap.get("limit")) is int and gap["limit"] >= 0
                    and type(gap.get("canBrowse")) is bool
                    and (not gap["canBrowse"] or (gap["limit"] > 0 and gap["path"]))
                    for gap in gaps)):
                raise RuntimeError("审阅数据不完整，请重新扫描。")
            if not all(type(row.get("measured")) is bool and type(row.get("bytes")) is int
                       and row["bytes"] >= 0 and type(row.get("canClean")) is bool
                       and (row["measured"] or (row["bytes"] == 0 and not row["canClean"]))
                       for row in data["items"]):
                raise RuntimeError("审阅数据不完整，请重新扫描。")
        for row in data["items"]:
            if row.get("canClean") and (action == "cache-scan" or row.get("kind") == "文件夹"):
                stamp = row.get("stamp")
                if (not isinstance(row.get("path"), str) or not row["path"]
                        or not isinstance(stamp, str) or not re.fullmatch(r"[0-9A-F]{64}", stamp)):
                    raise RuntimeError("审阅数据不完整，请重新扫描。")
    if action=="cache-scan" and payload.get("section") in ("system","managed"):
        scan=result.get("scan")
        cancelled=isinstance(scan,dict) and scan.get("cancelled") is True
        if not windows_storage.validate(data["items"],payload["section"],cancelled):
            raise RuntimeError(windows_storage.INVALID)
    if action == "cache-scan" and payload.get("section") in cache_rules.SECTIONS:
        applied = data.get("ruleSet")
        if not cache_rules.matches(applied,payload["section"],payload.get("rules")):
            raise RuntimeError(cache_rules.MISMATCH)
        allowed = {"", "models"} if applied["section"]=="models" else set(applied["rules"])
        if any(not isinstance(row.get("rule"),str) or row["rule"] not in allowed
               for group in ("items","coverage") for row in data[group]):
            raise RuntimeError(cache_rules.MISMATCH)
        if applied["section"]=="models" and not all(model_families.valid(row) for row in data["items"]):
            raise RuntimeError(model_families.INVALID)
    if scan_stop is not None and action in NATIVE_SCANS:
        scan = result.get("scan")
        if (not isinstance(scan, dict) or type(scan.get("cancelled")) is not bool
                or not isinstance(scan.get("stage"), str) or type(scan.get("count")) is not int):
            raise RuntimeError(label+'失败，扫描状态不完整。')
        data["scan"] = scan
        if stop_reason or scan_stop.is_set() or scan["cancelled"]:
            stop_scan_result(data, stop_reason)
        elif action == "cleanup" and type(data.get("inventoryComplete")) is not bool:
            raise RuntimeError("审阅数据不完整，请重新扫描。")
    if action=='uninstall' and (not isinstance(data,dict) or type(data.get('exitCode')) is not int or type(data.get('canReview')) is not bool):
        raise UnverifiedResult(label+'失败，未能确认卸载结果；未启动残留清理。')
    if action in ('msi-uninstall', 'msi-repair', 'msi-modify') and (not isinstance(data, dict)
            or type(data.get('exitCode')) is not int
            or not all(type(data.get(key)) is bool for key in ('recordPresent', 'msiRemoved', 'canReview'))):
        raise UnverifiedResult(label+'结束后未能核验结果，请刷新软件清单。')
    if action in ("uninstall", "msi-uninstall") and (action == "msi-uninstall" or data.get("msiProduct") or data.get("msiReceipt")):
        if (not isinstance(data.get("msiProduct"), str) or not data["msiProduct"]
                or not isinstance(data.get("msiReceipt"), str) or len(data["msiReceipt"]) > 4096
                or type(data.get("msiRemoved")) is not bool or type(data.get("recordPresent")) is not bool
                or (data["msiReceipt"] and not data["canReview"])
                or (data["canReview"] and (data["exitCode"] != 0 or not data["msiRemoved"] or data["recordPresent"]))):
            raise UnverifiedResult("MSI 卸载结束后未能核验结果，请刷新软件清单。")
    if action == 'msi-inspect' and (not isinstance(data, dict) or not isinstance(data.get('features'), list)
            or not all(isinstance(data.get(key), str) for key in ('product', 'scope', 'state', 'token', 'cache', 'source', 'installedName', 'message', 'featureStatus'))
            or not all(type(data.get(key)) is bool for key in ('canModify', 'canRepair', 'canUninstall'))):
        raise RuntimeError(label+'失败，Windows Installer 返回的诊断数据不完整。')
    if action == 'file-locks' and (not isinstance(data,dict) or not isinstance(data.get('path'),str)
            or not isinstance(data.get('message'),str) or not isinstance(data.get('rows'),list)
            or not all(isinstance(row,dict) and type(row.get('pid')) is int and type(row.get('canClose')) is bool
                       and all(isinstance(row.get(key),str) for key in ('name','start','image','kind')) for row in data['rows'])):
        raise RuntimeError(label+'失败，Windows 返回的进程信息不完整。')
    if action == 'retry-review' and (not isinstance(data,dict) or data.get('state') not in ('ready','gone','blocked','restart','occupied')
            or not all(isinstance(data.get(key),str) for key in ('message','path','msiToken'))):
        raise RuntimeError(label+'失败，无法核对重试结果。')
    if action in ('lock-close','lock-end') and (not isinstance(data,dict) or type(data.get('exited')) is not bool
            or not isinstance(data.get('message'),str)):
        raise RuntimeError(label+'结束后未能核对进程状态，请重新查询。')
    if action == 'recycle' and payload.get('receipts'):
        if not isinstance(data,dict) or not isinstance(data.get('items'),list) or not isinstance(data.get('error'),str) or not isinstance(data.get('message'),str) or not all(
            isinstance(item,dict) and all(isinstance(item.get(key),str) for key in ('path','recycledPath')) for item in data['items']):
            raise RuntimeError(label+'失败，回收操作结果不完整。请在回收站核对。')
        if payload.get('fileBatch') and (not isinstance(data.get('backups'), list) or not all(
            isinstance(item, dict) and all(isinstance(item.get(key), str) for key in ('path', 'backupId')) for item in data['backups'])):
            raise RuntimeError('引擎未返回完整的独立备份记录，请到恢复中心核对。')
        requested = {ntpath.normcase(path) for path in payload["paths"]}
        for kind in (("items", "backups") if payload.get("fileBatch") else ("items",)):
            returned = {ntpath.normcase(item["path"]) for item in data[kind]}
            if (len(returned) != len(data[kind]) or not returned <= requested
                    or (not data["error"] and returned != requested)):
                raise RuntimeError("回收回执与确认的目录不一致，请到回收站和恢复中心核对。")
    elif action=='remove-registry' and payload.get('receipt'):
        validate_orphan_receipt(payload,data)
    elif action=='disable' and payload.get('receipt'):
        fields = ('message', 'record')
        if not isinstance(data, dict) or not all(isinstance(data.get(field), str) and data[field] for field in fields):
            raise RuntimeError(label+'未返回完整的备份记录。请到备份目录核对。')
    elif action in ('recycle','remove-registry','disable','restore','cache-recycle','installer-recycle','organize-recycle','duplicate-recycle','download-recycle','remove-reference','space-recycle','shell-change','restore-files') and not isinstance(data,str):
        raise RuntimeError(label+'失败，操作结果不完整。')
    return data
