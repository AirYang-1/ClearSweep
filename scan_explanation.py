"""Build local scan facts separately from the request the user may approve."""
import json
import re

from cache_rules import RULE_LABELS as RULES
from ui_strings import maintenance_text, review_text, storage_text


SOURCES = {
    "residual": "残留审阅", "batch": "批量审阅残留", "maintenance": "专项扫描",
    "apps": "应用缓存", "system": "临时文件", "models": "AI 模型",
    "installers": "遗留安装包", "organize": "文件整理", "duplicates": "重复文件",
    "downloads": "下载文件", "disk": "磁盘大文件",
}
KINDS = {"文件夹", "文件", "注册表", "注册表数值", "注册表项", "目录", "App Paths",
         "应用图标登记", "打开方式登记", "驱动包", "快捷方式", "空文件夹"}
# Only reviewed program literals may be carried across. Never attempt to find
# every possible spelling of a private path by editing untrusted free text.
EVIDENCE = {
    "卸载登记的安装目录", "卸载程序所在目录", "来自当前 Windows 卸载登记",
    "已验证登记的安装目录和原卸载程序均已缺失", "卸载前已记录该目录",
    "来自本机历史清单，原卸载登记及卸载程序已不存在", "已核实 MSI 产品移除和原安装目录",
    "位于已核验残留目录的第一层", "位于指定目录的第一层", "命中路径排除规则",
    "命中路径排除规则或包含已排除的子项", "与其他已安装软件的安装或卸载路径重叠",
    "受保护路径，或路径经过链接", "仅按目录名称发现，归属待确认",
    "软件清单读取不完整，仅供查看", "与已安装软件有关，保留用于修复或回退",
    "SHA-256 内容一致", "确认目录中没有子项", "无法读取快捷方式目标，仅供查看",
    "与已安装软件有关，保留此文件", "安装包身份缺少足够证据，仅供查看",
    "可能仍在下载或使用，仅供查看", "固定本机磁盘上的目标路径已缺失", "文件类型需要人工核对，仅供查看",
    "可重建的缓存", "七天未修改的临时文件", "本地模型文件，回收后需要重新获取",
    "安装包可能用于重新安装、修复或回退", "登记指向的 EXE 不存在", "名称命中",
    "系统或隐藏条目", "应用可能仍在使用，或卸载登记已变化",
}
ADVICE = {
    "residual": "对照卸载登记与实际目录。存在共用目录、配置或存档时请保留。",
    "maintenance": "核对来源和引用目标。目标暂时无法访问不代表登记已经失效。",
    "apps": "关闭相关应用，核对能否重建。聊天记录、登录数据和个人文件请保留。",
    "system": "先确认没有安装、更新或保存任务。系统管理的内容请在 Windows 设置中处理。",
    "models": "模型文件可能被多个工具共用。先在原工具中核对引用和重新下载成本。",
    "installers": "确认不再需要重新安装、修复或回退，再决定是否保留安装包。",
    "organize": "快捷方式可能指向暂未连接的设备。空目录也可能是程序需要的工作目录。",
    "duplicates": "内容一致不代表用途相同。每组至少保留一份，并核对其他程序的引用。",
    "downloads": "修改时间不等于最后使用时间。先核对用途和备份。",
    "disk": "体积大不能证明文件无用。请核对所属应用、个人数据和备份。",
}
SYSTEM = ("只解释这条 Windows 扫描记录的用途、风险和核对方法。资料不足时明确说明。"
          "不要要求执行命令或授权清理。用与摘要相同的语言和文字作答。")
STALE = "扫描项已变化，请关闭后重新选择。"
NOT_LOCAL = "无法确认模型在本机运行，未提交扫描摘要和问题。"
BAD_MODEL = "请输入有效的 Ollama 模型名称。"
BAD_QUESTION = "请输入 1 到 600 个字的问题。"
UNAVAILABLE = "无法连接本机 Ollama，请确认服务正在运行。"
INVALID_REPLY = "本机模型的回复无效。"
TIMEOUT = "等待本机模型超时，请稍后重试或使用较小的模型。"
TOO_LONG = "本机模型的回复超过长度限制。"
MISSING = "无法查询本机模型，请核对名称和安装状态。"
MODEL_ERRORS = {NOT_LOCAL, BAD_MODEL, BAD_QUESTION, UNAVAILABLE, INVALID_REPLY, TIMEOUT, TOO_LONG, MISSING}
ENDPOINT = "http://127.0.0.1:11434"


def _action(source, row, restricted):
    if restricted:
        return "当前仅供查看，请重新扫描核对。"
    if row.get("systemDataProtected") or row.get("managed"):
        return "系统管理或诊断数据，请在系统存储中核对"
    if row.get("modelDataProtected"):
        return "模型、分片或模型库文件，请在 AI 模型中核对"
    if row.get("protectedData") or row.get("risk") == "personal":
        return "个人数据受保护，仅供查看。"
    if row.get("canRemove") or (row.get("kind") == "注册表" and row.get("canClean")):
        return "登记操作需单独核实和备份。"
    if row.get("registryBackup") or row.get("canExport"):
        return "可以单独备份，解释不会修改登记。"
    if row.get("searchReview") or row.get("canReview"):
        return "可以继续审阅，尚未确认清理。"
    if row.get("canClean") or source == "disk":
        return "可进入回收确认，仍需核对归属。"
    if row.get("parent"):
        return "通过所在目录审阅和回收"
    return "仅供查看"


def describe(source, row, restricted, tr):
    """Return a local display object and an independently assembled public summary."""
    title = tr(SOURCES[source])
    action = tr(_action(source,row,restricted))
    advice = tr(ADVICE["residual" if source == "batch" else source])
    known = []
    if row.get("kind") in KINDS:
        known.append(tr(row["kind"]))
    if source in ("apps","system") and row.get("rule") in RULES:
        known.append(tr(RULES[row["rule"]]))
    for field in ("evidence","reason","risk","scope"):
        value = row.get(field)
        if isinstance(value,str):
            known.extend(tr(part) for part in re.split("[；、]",value) if part in EVIDENCE)
    size = row.get("bytes")
    if (type(size) is int and 0 <= size < 1 << 64 and row.get("measured") is not False
            and row.get("size") not in (None, "", "—")):
        known.append(f"{size:,} B")
    known = list(dict.fromkeys(known))
    data = "\n".join((title, *known, action, advice))
    # Raw text is intentionally confined to the local display, even on unknown rules.
    local = []
    if source == "maintenance":
        local = [maintenance_text(row[field], tr) for field in ("scope","reason") if row.get(field)]
    elif source in ("residual", "batch"):
        local = [review_text(row[field], tr) for field in ("evidence","risk") if row.get(field)]
    elif row.get("reason"):
        local = [storage_text(row["reason"],tr) or row["reason"]]
    local = list(dict.fromkeys([*known, *(value for value in local if value and value not in known)]))
    return dict(title=title, path=row.get("path", ""), action=action, advice=advice,
                evidence="\n".join(local) or tr("没有更多可核对的依据。")), data


def request_bodies(model, question, context, instruction=SYSTEM):
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.:/-]{0,95}",model):
        raise ValueError(BAD_MODEL)
    if re.search(r"(?:^|[/:._-])cloud(?:$|[/:._-])",model,re.I):
        raise ValueError(NOT_LOCAL)
    if not 1 <= len(question) <= 600 or not question.strip():
        raise ValueError(BAD_QUESTION)
    probe = dict(model=model)
    prompt = dict(model=model, stream=False, messages=[
        dict(role="system",content=instruction), dict(role="user",content=context+"\n\n"+question)])
    return tuple(json.dumps(obj,ensure_ascii=False,indent=2) for obj in (probe,prompt))


def _read_json(connection, path, body, limit):
    connection.request("POST",path,body=body.encode("utf-8"),headers={"Content-Type":"application/json"})
    response = connection.getresponse()
    if response.status != 200:
        raise RuntimeError(MISSING if path == "/api/show" else INVALID_REPLY)
    raw = response.read(limit+1)
    if len(raw) > limit:
        raise RuntimeError(TOO_LONG)
    try:
        decoded = json.loads(raw)
    except (ValueError,RecursionError):
        raise RuntimeError(INVALID_REPLY) from None
    if not isinstance(decoded,dict) or decoded.get("error"):
        raise RuntimeError(INVALID_REPLY)
    return decoded


def ask_local_model(model, question, context, instruction=SYSTEM):
    import http.client
    probe, prompt = request_bodies(model,question,context,instruction)
    connection = http.client.HTTPConnection("127.0.0.1",11434,timeout=45)
    try:
        # Local Ollama can proxy a cloud model. Probe with the name alone first.
        info = _read_json(connection,"/api/show",probe,2**20)
        metadata = info.get("model_info")
        architecture = metadata.get("general.architecture") if isinstance(metadata,dict) else None
        if (not isinstance(architecture,str) or not architecture.strip()
                or info.get("remote_model") or info.get("remote_host")
                or any(metadata.get(field) for field in ("remote_model","remote_host"))):
            raise RuntimeError(NOT_LOCAL)
        result = _read_json(connection,"/api/chat",prompt,262144)
        message = result.get("message")
        reply = message.get("content") if isinstance(message,dict) else None
        if not isinstance(reply,str) or not reply.strip() or result.get("done") is False:
            raise RuntimeError(INVALID_REPLY)
        return reply.strip()
    except TimeoutError as error:
        raise RuntimeError(TIMEOUT) from error
    except (OSError,http.client.HTTPException) as error:
        raise RuntimeError(UNAVAILABLE) from error
    finally:
        connection.close()
