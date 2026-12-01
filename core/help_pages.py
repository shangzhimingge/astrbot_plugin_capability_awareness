"""Published help text is attached to verified catalog entries by ID."""

from collections.abc import Mapping

from .sanitizer import command_path, reviewed_text

HELP_KEY = "help_pages"
TEXT_LIMIT = 240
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


def read_help(config):
    raw = config.get(HELP_KEY) if isinstance(config, Mapping) else None
    raw = raw if isinstance(raw, dict) else {}
    notes = raw.get("descriptions")
    return {
        "published": raw.get("published") is True,
        "title": reviewed_text(raw.get("title"), 60) or DEFAULT_TITLE,
        "provider_id": raw.get("provider_id") if type(raw.get("provider_id")) is str else "",
        "list_trigger": trigger_text(raw.get("list_trigger")) or DEFAULT_LIST,
        "help_trigger": trigger_text(raw.get("help_trigger")) or DEFAULT_HELP,
        "descriptions": {
            key: value for key, text in list(notes.items())[:4096]
            if type(key) is str and len(key) <= 210 and (value := reviewed_text(text, TEXT_LIMIT))
        } if isinstance(notes, dict) else {},
    }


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

    def note(entry):
        description = draft["descriptions"].get(entry.id) or entry.description
        return description[:description_limit]

    def matching_groups(value):
        key = value.casefold()
        return [
            (index, group) for index, group in enumerate(groups, 1)
            if key in {str(index), group[0].casefold() or "general", group[1].casefold()}
        ]

    if not groups:
        return "当前会话没有可公开的功能。"

    if kind == "list":
        lines = []
        for i, (_, label, entries) in enumerate(groups, 1):
            intro = next((entry for entry in entries if entry.kind == "plugin"), None)
            if intro:
                summary = note(intro)
            elif entries[0].id in draft["descriptions"]:
                summary = f"{entries[0].name} · {note(entries[0])}"
            else:
                summary = "、".join(entry.name for entry in entries[:3])
            lines.append(f"{i}. {label} · {summary}")
        hint = f"查看帮助：{help_trigger} <编号或插件名>\n翻页：{draft['list_trigger']} <页码>"
        return page_text(draft["title"], lines, page_number(arg) or 1, hint)

    if not arg:
        return f"用法：{help_trigger} <编号、插件名或注册名> [页码]\n查看编号：{draft['list_trigger']}"
    matches = matching_groups(arg)
    page = 1
    if not matches:
        target, sep, last = arg.rpartition(" ")
        if sep and (parsed_page := page_number(last)):
            page = parsed_page
            matches = matching_groups(target)
    if len(matches) != 1:
        message = "有重名的插件，请使用编号或注册名。" if matches else "当前会话没有可查看的对应帮助。"
        return f"{message}\n查看列表：{draft['list_trigger']}"

    index, (source, label, entries) = matches[0]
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
    hint = f"注册名：{source or 'general'}\n翻页：{help_trigger} {index} <页码>"
    return page_text(f"{label} · 指令帮助", lines, page, hint)
