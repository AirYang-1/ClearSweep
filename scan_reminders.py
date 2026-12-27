"""Opt-in, in-app calendar reminders and user-confirmed read-only scan reports."""
import csv
from datetime import datetime, timedelta
from io import StringIO
import json
from pathlib import Path

from PySide6.QtCore import QObject, Property, QTimer, Signal, Slot

import cache_rules
from operations import settings_lock, write_atomic
from space_analysis import size_text
import windows_storage

ACTION="scan-plan"
DAYS=("每天","每周一","每周二","每周三","每周四","每周五","每周六","每周日")
# No custom folders, personal account directories, duplicates, clipboard, history or models.
AREAS=(("apps",("browser","editors","ai")),("system",("temp","shader","thumbnails")),("managed",("managed",)))
SCOPES={key:("系统存储" if key=="managed" else cache_rules.RULE_LABELS[key]) for _,keys in AREAS for key in keys}
SECTIONS={"apps":"应用缓存","system":"临时文件","managed":"系统存储"}
DEFAULTS=("temp","shader","thumbnails")
BAD="扫描提醒配置无法核对。原文件已保留，请检查后按 F5。"
CONFLICT="其他窗口已更改提醒，请按 F5 重新读取。"
BUSY="正在生成只读扫描报告…"
IDLE="扫描报告 · 手动确认后才读取，不执行清理"
FAILED="未能核对报告。请重新生成。"
TRUNCATED="扫描已停止，仅保留已完成的范围。"
NOTHING="没有匹配项"
SKIPPED="未执行"
ERROR="读取失败"
OK="报告已生成。"
FINISHED="报告含未完整读取的范围，请核对各行状态。"
CHANGED="扫描范围已变化，请重新生成报告。"
PROMPT="仅统计默认位置并遵循排除规则。不会回收文件、修改系统设置或自动保存报告。"
ACK="完成后将本次到期提醒标为已处理。停止或读取失败不会处理提醒。"
REMINDER_DETAIL="只在 ClearSweep 运行时提示。关闭期间错过的提醒会在下次打开时合并为一次，不会自动扫描或清理。"
SCOPE_DETAIL="选择报告要统计的默认位置。此处与清理规则的勾选相互独立，不使用手选目录。"
REPORT_DETAIL="各行统计范围不同，可能重叠。文件长度、服务报告值与可释放空间不能等同。"
STAGES={"apps":"正在核对报告中的应用缓存…","system":"正在核对报告中的临时文件…","managed":"正在核对报告中的系统存储…"}


def config():
    return dict(version=1,enabled=False,day=0,hour=18,minute=0,scopes=list(DEFAULTS),seen="",later="")


def valid_options(day,hour,minute,scopes):
    return (type(day) is int and 0<=day<=7 and type(hour) is int and 0<=hour<=23
            and type(minute) is int and 0<=minute<=59 and isinstance(scopes,list)
            and 0<len(scopes)<=len(SCOPES) and all(isinstance(k,str) and k in SCOPES for k in scopes)
            and len(scopes)==len(set(scopes)))


def stamp(when):
    return when.isoformat(timespec="minutes")


def calendar(value,now):
    """At most one local slot is due, even after sleep, clock rollback or a missed week."""
    if not value["enabled"]:
        return "",""
    latest=now.replace(hour=value["hour"],minute=value["minute"],second=0,microsecond=0)
    day=value["day"]
    if day:
        latest-=timedelta(days=(latest.isoweekday()-day)%7)
    period=timedelta(days=7 if day else 1)
    if latest>now:
        latest-=period
    if value["seen"] and latest<=datetime.fromisoformat(value["seen"]):
        return "",stamp(datetime.fromisoformat(value["seen"])+period)
    if value["later"]:
        later=datetime.fromisoformat(value["later"])
        if latest<later and now<later:
            return "",value["later"]
    return stamp(latest),stamp(latest+period)


def parse(raw):
    def unique(pairs):
        items=dict(pairs)
        if len(items)!=len(pairs):
            raise ValueError(BAD)
        return items
    value=json.loads(raw.decode("utf-8"),object_pairs_hook=unique)
    if (not isinstance(value,dict) or set(value)!=set(config()) or type(value["version"]) is not int
            or value["version"]!=1 or type(value["enabled"]) is not bool
            or not valid_options(value["day"],value["hour"],value["minute"],value["scopes"])):
        raise ValueError(BAD)
    if value["scopes"]!=[key for key in SCOPES if key in value["scopes"]]:
        raise ValueError(BAD)
    for field in ("seen","later"):
        code=value[field]
        if not isinstance(code,str):
            raise ValueError(BAD)
        if code:
            parsed=datetime.fromisoformat(code)
            if (parsed.tzinfo is not None or stamp(parsed)!=code or not 1970<=parsed.year<=9998
                    or not value["enabled"] or field=="seen" and (
                        parsed.hour!=value["hour"] or parsed.minute!=value["minute"]
                        or value["day"] and parsed.isoweekday()!=value["day"])):
                raise ValueError(BAD)
    if value["enabled"] and not value["seen"]:
        raise ValueError(BAD)
    return value


def read(path):
    try:
        if path.is_symlink() or path.is_junction():
            raise ValueError(BAD)
        with path.open("rb") as handle:
            raw=handle.read(4097)
    except FileNotFoundError:
        return config()
    if len(raw)>4096:
        raise ValueError(BAD)
    return parse(raw)


def groups(scopes):
    return [(section,[key for key in keys if key in scopes]) for section,keys in AREAS if set(keys).intersection(scopes)]


def line(title,state,count=0,measured=0,size=None,gaps=0):
    return dict(title=title,state=state,count=count,measured=measured,bytes=size,gaps=gaps)


def summarize(section,keys,data):
    entries=data["items"]
    if section=="managed":
        if not windows_storage.validate(entries,section,False):
            raise ValueError(FAILED)
        # A service report and overlapping Windows folders are never summed.
        return "",[line(windows_storage.SCOPES[r["managed"]["kind"]].name,
                        windows_storage.STATES[r["managed"]["state"]],1,int(r["measured"]),
                        r["bytes"] if r["measured"] else None,r["managed"]["skipped"]) for r in entries]
    applied=data["ruleSet"]
    if (not cache_rules.matches(applied,section,keys)
            or any(item["rule"] not in keys for item in entries+data["coverage"])):
        raise ValueError(FAILED)
    rows=[]
    for key in keys:
        here=[item for item in entries if item["rule"]==key]
        measured=[item["bytes"] for item in here if item["measured"]]
        gaps=sum(item["rule"]==key for item in data["coverage"])
        state="部分结果" if gaps or len(measured)!=len(here) else "已核对" if here else NOTHING
        rows.append(line(SCOPES[key],state,len(here),len(measured),sum(measured) if measured else None,gaps))
    return applied["version"],rows


def collect(scopes,sid,stop,invoke,progress):
    if not valid_options(0,0,0,scopes):
        raise ValueError(FAILED)
    sections=groups(scopes)
    output=[]
    cancelled=False
    for section,keys in sections:
        part=dict(section=section,version="",state=SKIPPED,rows=[])
        output.append(part)
        if stop.is_set() or cancelled:
            cancelled=True
            continue
        progress(STAGES[section],0)
        options={} if section=="managed" else dict(rules=keys)
        try:
            data=invoke("cache-scan",section=section,custom="",expectedAccount=sid,scan_stop=stop,
                        scan_progress=lambda stage,count:progress(STAGES[section],count),**options)
            if stop.is_set() or data.get("scan",{}).get("cancelled"):
                cancelled=True
                part["state"]="已取消"
                continue
            version,rows=summarize(section,keys,data)
            partial=any(row["state"] not in ("已核对","未找到",NOTHING) for row in rows)
            part.update(state="部分结果" if partial else "已核对",rows=rows,version=version)
        except (OSError,RuntimeError,ValueError,KeyError,TypeError):
            cancelled=stop.is_set()
            part["state"]="已取消" if cancelled else ERROR
    return dict(items=output,cancelled=cancelled or stop.is_set())

def csv_report(parts,when,cancelled,tr):
    out=StringIO(newline="")
    writer=csv.writer(out)
    writer.writerow([tr(key) for key in ("统计时间","扫描状态","扫描来源","规则版本","类别","状态","项目数","已测项目","已测字节","跳过或范围提示")])
    for part in parts:
        section=part["section"]
        assert section in SECTIONS
        # No measurement was made for a failed, cancelled or skipped range.
        for row in part["rows"] or [line("",part["state"],None,None,None,None)]:
            writer.writerow([when,tr("已停止" if cancelled else "已结束"),tr(SECTIONS[section]),part["version"],
                             tr(row["title"]) if row["title"] else "",tr(row["state"]),row["count"],row["measured"],
                             row["bytes"] if row["bytes"] is not None else "",row["gaps"]])
    return out.getvalue().encode("utf-8-sig")


class ScanPlan(QObject):
    changed=Signal()
    loaded=Signal()

    def __init__(self,backend,path,now=datetime.now):
        super().__init__(backend)
        self.path=Path(path)
        self.now=now
        self._loaded=False
        self._active=False
        self._config=config()
        self._due=self._next=self._issue=self._notice=""
        self._parts=[]
        self._cancelled=False
        self._time=self._summary=""
        self._approved=None
        self._progress=""
        self._timer=QTimer(self)
        self._timer.setInterval(30000)
        self._timer.timeout.connect(self._poll)

    @Slot()
    def activate(self):
        self._active=True
        self.ensure()
        self.tick()

    @Slot()
    def ensure(self):
        if not self._loaded:
            self.reload()

    @Slot()
    def reload(self):
        previous=self._config
        self._loaded=True
        self._issue=self._notice=""
        self._approved=None
        try:
            self._config=read(self.path)
        except (OSError,ValueError,OverflowError,RecursionError):
            self._config=config()
            self._issue=BAD
        if self._issue or self._config["scopes"]!=previous["scopes"]:
            self.invalidate()
        self.tick()
        self.loaded.emit()
        self.changed.emit()

    def invalidate(self):
        self._approved=None
        self._parts=[]
        self._cancelled=False
        self._summary=self._time=self._progress=""
        self.changed.emit()

    @Slot()
    def _poll(self):
        # Follow acknowledgements from another open window, without
        # replacing an unsaved draft or silently accepting another scope.
        if self._active and self._config["enabled"] and not self._issue:
            try:
                current=read(self.path)
                if current!=self._config:
                    if all(current[k]==self._config[k] for k in ("enabled","day","hour","minute","scopes")):
                        self._config=current
                        self._notice=""
                    else:
                        self._issue=CONFLICT
            except (OSError,ValueError,OverflowError,RecursionError):
                self._issue=BAD
            if self._issue:
                self.changed.emit()
        self.tick()

    @Slot()
    def tick(self):
        due,upcoming=calendar(self._config,self.now()) if not self._issue else ("","")
        if self._active and self._config["enabled"] and not self._issue:
            if not self._timer.isActive():
                self._timer.start()
        else:
            self._timer.stop()
        if (due,upcoming)!=(self._due,self._next):
            self._due,self._next=due,upcoming
            self.changed.emit()

    def _write(self,value,message):
        if self._issue or not self.parent()._account_ok(ACTION,{}):
            return False
        try:
            with settings_lock(self.path,CONFLICT):
                if read(self.path)!=self._config:
                    self._issue=CONFLICT
                else:
                    raw=json.dumps(value,ensure_ascii=False,sort_keys=True).encode("utf-8")
                    parse(raw)
                    write_atomic(self.path,raw)
                    changed=self._config["scopes"]!=value["scopes"]
                    self._config=value
                    self._notice=message
                    if changed:
                        self.invalidate()
        except (ValueError,OverflowError,RecursionError):
            self._issue=BAD
        except BlockingIOError:
            self._issue=CONFLICT
        except OSError:
            self._notice="无法保存扫描提醒，请检查写入权限。"
            self.changed.emit()
            return False
        self.tick()
        self.changed.emit()
        return not self._issue

    def _free(self):
        b=self.parent()
        return not (b.busy or b._pending or b.picker.active or b.uninstallQueue.running or self._issue)

    @Slot(bool,int,int,int,"QVariantList",result=bool)
    def save(self,enabled,day,hour,minute,scopes):
        self.ensure()
        if not self._free() or not valid_options(day,hour,minute,scopes):
            return False
        value=dict(self._config,enabled=enabled,day=day,hour=hour,minute=minute,
                   scopes=[key for key in SCOPES if key in scopes])
        if not enabled:
            value.update(seen="",later="")
        elif any(value[k]!=self._config[k] for k in ("enabled","day","hour","minute")):
            # Enabling today after the selected time must not immediately
            # present a reminder for a slot that happened while disabled.
            value.update(seen="",later="")
            value["seen"]=calendar(value,self.now())[0]
        if not self._write(value,"扫描提醒已保存。" if enabled else "提醒已关闭。仍可手动生成报告。"):
            return False
        self.loaded.emit()
        return True

    @Slot(bool)
    def dismiss(self,later):
        if not self._free() or not self._due:
            return
        due=self._due
        self.tick()
        if due==self._due:
            if later:
                self._write(dict(self._config,later=stamp(self.now()+timedelta(minutes=30))),"已延后 30 分钟。")
            else:
                self._write(dict(self._config,seen=due,later=""),"已跳过本次提醒。")

    @Property(bool,notify=changed)
    def due(self):
        return bool(self._due)

    @Property("QVariantMap",notify=changed)
    def settings(self):
        return dict(self._config,days=list(DAYS),available=[dict(key=k,title=v) for k,v in SCOPES.items()],
                    due=self._due.replace("T"," "),next=self._next.replace("T"," "),
                    notice=self._issue or self._notice,blocked=bool(self._issue),
                    help=REMINDER_DETAIL,selectionHelp=SCOPE_DETAIL)

    @Property("QVariantMap",notify=changed)
    def report(self):
        parts=[]
        for part in self._parts:
            rows=[dict(title=r["title"],state=r["state"],count=r["count"],measured=r["measured"],
                       size=size_text(r["bytes"]) if r["bytes"] is not None else "—",gaps=r["gaps"]) for r in part["rows"]]
            parts.append(dict(title=SECTIONS[part["section"]],version=part["version"],rows=rows,state=part["state"]))
        return dict(parts=parts,time=self._time,summary=self._summary,explanation=REPORT_DETAIL,
                    stopped=self._cancelled,active=self._progress,ready=bool(self._parts),
                    queue=[dict(title=SECTIONS[name],labels=[SCOPES[k] for k in keys],stage=STAGES[name])
                           for name,keys in groups(self._config["scopes"])])

    def _matches(self):
        try:
            if read(self.path)==self._config:
                return True
            self._issue=CONFLICT
        except (OSError,ValueError,OverflowError,RecursionError):
            self._issue=BAD
        self.tick()
        self.changed.emit()
        return False

    def _in_report(self):
        return self.parent().page==4 and self.parent().spaceSection==11

    @Slot()
    def preview(self):
        self.ensure()
        self.tick()
        if not self._free() or not self._in_report() or not self._matches():
            return
        b=self.parent()
        tr=b.ui_text
        lines=[tr(PROMPT)]
        for section,keys in groups(self._config["scopes"]):
            lines.append(tr(SECTIONS[section])+"  ·  "+" / ".join(tr(SCOPES[k]) for k in keys))
        if self._due:
            lines.append(tr(ACK))
        b._confirm(ACTION,tr("生成只读扫描报告？"),"\n\n".join(lines),plan=dict(self._config),slot=self._due)

    def confirm(self,request):
        self.tick()
        if (not self._free() or not self._in_report() or request!=dict(plan=self._config,slot=self._due)
                or not self._matches()):
            self._notice=CHANGED
            self.changed.emit()
            return
        b=self.parent()
        self._approved=request
        self._parts=[]
        self._summary=self._notice=self._time=""
        self._cancelled=False
        self._progress=STAGES[groups(self._config["scopes"])[0][0]]
        if not b._submit(ACTION,scopes=list(self._config["scopes"]),sid=b._session.process):
            self._approved=None
            self._summary=FAILED
            self._progress=""
        self.changed.emit()

    def valid_job(self,payload):
        return (self._in_report() and self._approved is not None and self._approved["plan"]==self._config
                and payload==dict(scopes=self._config["scopes"],sid=self.parent()._session.process))

    def progress(self,stage):
        if self._progress and stage in STAGES.values() and self._progress!=stage:
            self._progress=stage
            self.changed.emit()

    def finish(self,data,error):
        request,self._approved=self._approved,None
        self._progress=""
        self._parts=[]
        self._summary=FAILED
        if (request and not error and self._config==request["plan"] and self._matches()
                and self.parent()._account_ok(ACTION,{})):
            self._parts=data["items"]
            self._time=self.now().isoformat(sep=" ",timespec="seconds")
            self._cancelled=data["cancelled"]
            failed=any(p["state"] in (ERROR,SKIPPED,"已取消") for p in self._parts)
            partial=any(p["state"]=="部分结果" for p in self._parts)
            self._summary=TRUNCATED if self._cancelled else FINISHED if failed or partial else OK
            self.tick()
            if not self._cancelled and not failed and request["slot"] and request["slot"]==self._due:
                self._write(dict(self._config,seen=self._due,later=""),"已处理本次提醒。")
        self.changed.emit()
        return self._summary

    @Slot()
    def exportReport(self):
        b=self.parent()
        if not self._free() or not self._in_report() or not self._parts:
            return
        report=self._parts
        raw=csv_report(report,self._time,self._cancelled,b.ui_text)
        def selected(path):
            if not self._in_report() or report is not self._parts or not b._account_ok(ACTION,{}):
                return
            try:
                if Path(path).suffix.casefold()!=".csv":
                    raise ValueError()
                write_atomic(Path(path),raw)
                self._notice="扫描报告已导出。"
            except (OSError,ValueError):
                self._notice="保存失败。请检查目录权限与文件占用后重试。"
            self.changed.emit()
        b.picker.request("save","导出只读扫描报告",selected,extension=".csv",filename="ClearSweep-scan.csv")
