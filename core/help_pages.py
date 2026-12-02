"""Published help text is attached to verified catalog entries by ID."""

import re
from collections.abc import Mapping
from typing import NamedTuple

from .registry import Entry
from .sanitizer import command_path, reviewed_text

HELP_KEY = "help_pages"
TEXT_LIMIT = 240
LABEL_LIMIT = 16

_CJK = re.compile(r"[\u3400-\u9fff]")
_INTERNAL_NAME = re.compile(r"[a-z0-9]+(?:_[a-z0-9]+)+", re.I)
_PLACEHOLDER = re.compile(r"(?:插件|功能|能力|plugin|feature|未命名功能)[\s#·-]*[0-9]+", re.I)
FALLBACK_NAME = "待命名功能"
_GENERIC_NAME = re.compile(r"(?:AstrBot\s*)?(?:插件|Plugin)|AstrBot|README|项目介绍|功能说明|功能|待命名功能", re.I)
DEFAULT_TITLE = "功能列表"
DEFAULT_LIST = "功能列表"
DEFAULT_HELP = "功能帮助"

KIND_LABELS = {
    "plugin": "简介",
    "command": "聊天命令",
    "command_group": "命令组",
    "tool": "模型工具",
    "manual": "补充能力",
}


class HelpGroup(NamedTuple):
    source: str
    label: str
    entries: list[Entry]
    titles: tuple[str, ...] = ()
    overview: tuple[str, ...] = ()


def read_help(config):
    raw = config.get(HELP_KEY) if isinstance(config, Mapping) else None
    raw = raw if isinstance(raw, dict) else {}
    notes = raw.get("descriptions")
    labels = raw.get("labels")
    return {
        "published": raw.get("published") is True,
        "title": reviewed_text(raw.get("title"), 60) or DEFAULT_TITLE,
        "provider_id": raw.get("provider_id") if type(raw.get("provider_id")) is str else "",
        "list_trigger": trigger_text(raw.get("list_trigger")) or DEFAULT_LIST,
        "help_trigger": trigger_text(raw.get("help_trigger")) or DEFAULT_HELP,
        "labels": {
            source: name for source, text in list(labels.items())[:4096]
            if type(source) is str and len(source) <= 96 and (name := short_name(text, source))
        } if isinstance(labels, dict) else {},
        "descriptions": {
            key: value for key, text in list(notes.items())[:4096]
            if type(key) is str and len(key) <= 210 and (value := reviewed_text(text, TEXT_LIMIT))
        } if isinstance(notes, dict) else {},
    }


def short_name(value, source=""):
    name = reviewed_text(value, LABEL_LIMIT + 1)
    if (
        not name or len(name) > LABEL_LIMIT or name.isdecimal()
        or _PLACEHOLDER.fullmatch(name) or _GENERIC_NAME.fullmatch(name)
    ):
        return ""
    folded = name.casefold()
    registered = source.casefold()
    if folded == registered or (len(registered) >= 8 and registered in folded) or _INTERNAL_NAME.search(name):
        return ""
    if any(mark in name for mark in "。！？；!?;"):
        return ""
    return name


def metadata_name(label, source):
    return short_name(re.split(r"[（(【\[]", label, maxsplit=1)[0], source)


def documented_name(titles, overview, source):
    for text in titles:
        choices = re.split(r"\s+[-–—]\s+|[｜|：:]", text)
        for candidate in sorted(choices, key=lambda item: not bool(_CJK.search(item))):
            candidate = re.split(r"[（(【\[]", candidate, maxsplit=1)[0].strip()
            candidate = re.sub(r"^(?:[^\w]+)|(?:\s+(?:AstrBot\s*)?插件)$", "", candidate, flags=re.I)
            if name := short_name(candidate, source):
                return name
    for text in overview:
        lead = re.split(r"[。；！？，,]", text, maxsplit=1)[0].strip()
        if not _CJK.search(lead) or lead.startswith(("已登记", "已注册", "本仓库", "支持的", "安装")):
            continue
        lead = re.sub(r"^(?:本插件|(?:这是)?(?:一款|一个))\s*(?:用于|提供|支持)?\s*", "", lead)
        lead = re.sub(r"(?:的)?\s*(?:AstrBot\s*)?插件$", "", lead, flags=re.I)
        if name := short_name(lead, source):
            return name
    return ""


def group_name(group, labels):
    name = short_name(labels.get(group.source), group.source) or metadata_name(group.label, group.source)
    if name:
        return name
    if name := documented_name(group.titles, group.overview, group.source):
        return name
    for entry in group.entries:
        if entry.kind in ("manual", "command", "command_group") and _CJK.search(entry.name):
            if name := short_name(entry.name, group.source):
                return name
    return FALLBACK_NAME


def trigger_text(value):
    if type(value) is not str or len(value) > 48:
        return ""
    return command_path(" ".join(value.split()))


def trigger_match(message, draft):
    if not draft["published"] or type(message) is not str or len(message) > 240:
        return None
    words = message.split()
    for kind, setting in (("list", "list_trigger"), ("help", "help_trigger")):
        trigger = draft[setting]
        count = len(trigger.split())
        if " ".join(words[:count]).casefold() != trigger.casefold():
            continue
        arg = " ".join(words[count:])
        if kind == "help" or not arg or page_number(arg) is not None:
            return kind, arg
    return None


def page_number(value):
    if value and len(value) <= 4 and value.isascii() and value.isdigit() and int(value) > 0:
        return int(value)
    return None


def pack_pages(lines, limit=1250):
    pages = [[]]
    size = 0
    for line in lines:
        line = line[:limit]
        if size + len(line) + 1 > limit and pages[-1]:
            pages.append([])
            size = 0
        pages[-1].append(line)
        size += len(line) + 1
    return ["\n".join(page) for page in pages]


def page_text(heading, lines, page, hint):
    parts = pack_pages(lines)
    if page > len(parts):
        return f"没有第 {page} 页。共 {len(parts)} 页。"
    counter = f"（{page}/{len(parts)}）" if len(parts) > 1 else ""
    return f"{heading}{counter}\n\n{parts[page - 1]}\n\n{hint}"


def help_reply(groups, draft, match, description_limit=None):
    kind, arg = match
    help_trigger = draft["help_trigger"]
    labels = draft.get("labels", {})

    def note(entry):
        description = draft["descriptions"].get(entry.id) or entry.description
        return description[:description_limit]

    def matching_groups(value):
        key = value.casefold()
        return [
            (index, group) for index, group in enumerate(groups, 1)
            if key in {str(index), group.source.casefold() or "general", group.label.casefold(),
                       group_name(group, labels).casefold()}
        ]

    if not groups:
        return "当前会话没有可公开的功能。"

    if kind == "list":
        lines = [f"{i}. {group_name(group, labels)}" for i, group in enumerate(groups, 1)]
        hint = f"查看帮助：{help_trigger} <编号或功能名>\n翻页：{draft['list_trigger']} <页码>"
        return page_text(draft["title"], lines, page_number(arg) or 1, hint)

    if not arg:
        return f"用法：{help_trigger} <编号或功能名> [页码]\n查看编号：{draft['list_trigger']}"
    matches = matching_groups(arg)
    page = 1
    if not matches:
        target, sep, last = arg.rpartition(" ")
        if sep and (parsed_page := page_number(last)):
            page = parsed_page
            matches = matching_groups(target)
    if len(matches) != 1:
        message = "有重名的功能，请使用编号。" if matches else "当前会话没有可查看的对应帮助。"
        return f"{message}\n查看列表：{draft['list_trigger']}"

    index, group = matches[0]
    label = group_name(group, labels)
    entries = group.entries
    lines = []
    for entry in entries:
        description = note(entry)
        if entry.kind == "plugin":
            lines.append(description)
            continue
        label_kind = (
            "模型工具" if entry.invocation == "registered_tool"
            else "聊天命令" if entry.invocation == "chat_command"
            else KIND_LABELS.get(entry.kind, "能力")
        )
        lines.append(f"• {label_kind} {entry.name} · {description}")
    if any(entry.invocation == "chat_command" for entry in entries):
        lines.append("输入聊天命令时，请按当前会话规则添加唤醒前缀。")
    if any(entry.invocation == "registered_tool" for entry in entries):
        lines.append("模型工具能否调用，取决于当前会话实际加载的模型工具。")
    hint = f"翻页：{help_trigger} {index} <页码>"
    return page_text(f"{label} · 指令帮助", lines, page, hint)
