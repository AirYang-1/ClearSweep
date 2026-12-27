"""Labels for reviewed cache rules and checks at the engine and history boundaries."""
from datetime import date
import re


CACHE_RULES = {
    "apps": (
        ("browser", "浏览器缓存", "Chrome、Edge 和 Brave，按配置档显示"),
        ("editors", "编辑器缓存", "Visual Studio Code 渲染缓存"),
        ("ai", "AI 工具", "常见客户端的缓存、诊断日志与较早版本目录"),
        ("social", "社交软件", "微信、QQ 的账户占用与渲染缓存"),
    ),
    "system": (
        ("temp", "用户临时文件", "七天未修改的文件可审阅"),
        ("shader", "DirectX 着色器缓存", "可重建的图形缓存"),
        ("thumbnails", "资源管理器缩略图", "资源管理器关闭后可审阅"),
        ("windows", "Windows 管理的目录", "可在 Windows 存储设置中处理"),
    ),
}
RULE_LABELS = {key:label for rules in CACHE_RULES.values() for key,label,_ in rules}
SECTIONS = frozenset((*CACHE_RULES, "models"))
MISMATCH = "清理规则版本或扫描范围无法核对，请重新扫描。"


def selected_keys(section):
    return sorted(key for key,_,_ in CACHE_RULES.get(section,()))


def valid_rule_set(value):
    if not isinstance(value,dict) or set(value) != {"section","version","rules"}:
        return False
    section, version, rules = value["section"],value["version"],value["rules"]
    if (not isinstance(section,str) or section not in SECTIONS or not isinstance(version,str)
            or not re.fullmatch(r"[0-9]{4}\.[0-9]{2}\.[0-9]{2}\.[1-9][0-9]{0,3}",version)
            or not isinstance(rules,list) or len(rules)>4 or not all(isinstance(key,str) for key in rules)):
        return False
    try:
        date.fromisoformat(version[:10].replace(".","-"))
    except ValueError:
        return False
    return rules == sorted(set(rules)) and set(rules).issubset(selected_keys(section))


def matches(value, section, choices):
    if not valid_rule_set(value) or value["section"] != section:
        return False
    if choices is None:
        choices = selected_keys(section)
    return (isinstance(choices,list) and all(isinstance(key,str) for key in choices)
            and value["rules"] == sorted(choices))


def summary(value, tr):
    if not value:
        return tr("未记录清理规则版本")
    if not valid_rule_set(value):
        return tr("清理规则记录无法核对")
    labels = [tr(RULE_LABELS[key]) for key in value["rules"]]
    if value["section"]=="models":
        labels=[tr("AI 模型")]
    return tr("规则版本")+"  "+value["version"]+"\n"+tr("扫描类别")+"  "+" · ".join(labels)
