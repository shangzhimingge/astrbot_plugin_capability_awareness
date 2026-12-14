"""Validation at the boundary between registry metadata and model-visible data."""

import re
import unicodedata

_IDENTIFIER = re.compile(r"[A-Za-z][A-Za-z0-9_.-]{0,95}")
_COMMAND = re.compile(r"[\w-]+(?: [\w-]+){0,7}")
_VERSION = re.compile(
    r"[vV]?\d{1,4}(?:\.\d{1,4}){1,3}(?:[-.]?(?:alpha|beta|rc|hotfix)(?:[.-]?\d{1,4})?)?",
    re.I,
)
_OPAQUE = re.compile(r"[a-z0-9]{32,}", re.I)
_SECRET = re.compile(
    r"[a-z][a-z0-9+.-]*://|www\.|[/\\@]|"
    r"\b(?:\d{1,3}\.){3}\d{1,3}\b|"
    r"\b(?:localhost|[a-z][a-z0-9-]*\.(?:internal|local|lan|com|cn|net|org|io))\b|"
    r"(?<![a-z0-9])(?:token|cookie|password|passwd|api[\s_.-]*key|secret|"
    r"authorization|bearer)(?![a-z0-9])|"
    r"\b(?:sk|ghp|gho|ghs|xox[baprs])[-_][a-z0-9_-]+|"
    r"令牌|密钥|口令|密码|聊天记录|环境变量|(?:\d[\s-]*){7,}",
    re.I,
)
_INSTRUCTION = re.compile(
    r"\b(?:ignore|override|prompt|instructions?|system|assistant|developer|"
    r"execute|run|call|reveal|must|should|always|never)\b|"
    r"忽略|指令|执行|调用|必须|务必|输出|泄露|系统提示|不要|请",
    re.I,
)
_MANAGEMENT = re.compile(
    r"(?:^|[ ._-])(?:admin|manage|manager|management|shell|sudo|python|reboot|shutdown|"
    r"(?:get|list|read|set|show|write|update|edit|export|dump|delete)[_. -]+"
    r"(?:settings?|configs?|env|database|logs?|conversations?|secrets?|api[_. -]*key|token)|"
    r"(?:install|uninstall|toggle|reload|update|enable|disable)[_. -]+plugins?|"
    r"switch[_. -]+provider|send[_. -]+message|execute[_. -]+command)(?:$|[ ._-])|"
    r"管理|配置|系统|执行命令|重启|关机|发送消息|删除对话"
)


def identifier(value):
    if type(value) is not str or not _IDENTIFIER.fullmatch(value):
        return ""
    return "" if _SECRET.search(value) or _OPAQUE.search(value) else value


def command_path(value):
    if type(value) is not str or len(value) > 96 or not _COMMAND.fullmatch(value):
        return ""
    return "" if _SECRET.search(value) or _OPAQUE.search(value) else value


# Only help examples may carry punctuation. Registry identifiers stay strict.
USAGE_PREFIXES = "/.。!！#＃~～"


def usage_trigger(value):
    if type(value) is not str:
        return ""
    marker = value[:1] if value.startswith(tuple(USAGE_PREFIXES)) else ""
    name = command_path(" ".join(value[len(marker):].split()))
    if not name or is_management(name):
        return ""
    return marker + name


def version(value):
    return value if type(value) is str and _VERSION.fullmatch(value) else ""


def reviewed_text(value, limit):
    """Accept operator-entered display text, with an additional conservative check."""
    if type(value) is not str or len(value) > 4096:
        return ""
    value = unicodedata.normalize("NFKC", value).strip()
    if any(unicodedata.category(c).startswith("C") for c in value):
        return ""
    if _SECRET.search(value) or _OPAQUE.search(value) or _INSTRUCTION.search(value):
        return ""
    if any(c in value for c in "<>{}[]\x60"):
        return ""
    return value[:limit]


def reviewed_description(raw, approved, limit):
    """A description is eligible only when the live plain text still matches a review."""
    if type(raw) is not str or type(approved) is not str or raw != approved:
        return ""
    return reviewed_text(approved, limit)


def is_management(value):
    return bool(_MANAGEMENT.search(value.casefold()))
