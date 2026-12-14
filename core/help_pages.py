"""Published help text is attached to verified catalog entries by ID."""

import re
from collections.abc import Mapping
from typing import NamedTuple

from .help_candidates import public_trigger
from .registry import Entry
from .sanitizer import command_path, identifier, is_management, reviewed_text, usage_trigger

HELP_KEY = "help_pages"
TEXT_LIMIT = 240
LABEL_LIMIT = 16
TRIGGER_LIMIT = 20
TRIGGER_LENGTH = 48
MODEL_TIMEOUT_DEFAULT = 50
MODEL_TIMEOUT_RANGE = (5, 300)
USAGE_LIMIT = 20
USAGE_TEXT_LIMIT = 2400

_CJK = re.compile(r"[\u3400-\u9fff]")
_INTERNAL_NAME = re.compile(r"[a-z0-9]+(?:_[a-z0-9]+)+", re.I)
_PLACEHOLDER = re.compile(r"(?:插件|功能|能力|plugin|feature|未命名功能)[\s#·-]*[0-9]+", re.I)
FALLBACK_NAME = "待命名功能"
_GENERIC_NAME = re.compile(r"(?:AstrBot\s*)?(?:插件|Plugin)|AstrBot|README|项目介绍|功能说明|功能|待命名功能", re.I)
DEFAULT_TITLE = "功能列表"
DEFAULT_LIST = "功能列表"
DEFAULT_HELP = "功能帮助"
_LIST_PAGE = re.compile(r"第\s*([0-9]{1,4})\s*页")

HELP_SECTIONS = (
    ("聊天命令", ("command", "command_group")),
    ("模型工具", ("tool",)),
    ("补充能力", ("manual",)),
)
IMAGE_WIDTH = 1320
IMAGE_MAX_HEIGHT = 4800
IMAGE_HEADER_FOOTER_SPACE = 600
IMAGE_SECTION_NAMES = frozenset(heading for heading, _ in HELP_SECTIONS) | {"群聊用法", "使用示例"}
_STOCK_PLUGIN = re.compile(r"^(?:这是(?:一个)?\s*)?已(?:登记|注册)的\s*AstrBot\s*插件(?:[,.，。:：;；\s]+|$)", re.I)
_STOCK_KIND = r"(?:已注册的\s*)?(?:AstrBot\s*插件|聊天命令(?:组)?|命令(?:组)?|指令|(?:LLM|模型)\s*工具|功能)"
_COMMAND_LEAD = re.compile(r"^(?:这是(?:一个)?\s*)?(?:已注册的\s*)?聊天命令(?:组)?(?:[,.，。:：;；·—\s]+|(?=名称))")
_ONLY_CATEGORY = re.compile(rf"[\w -]{{1,80}}(?:中|内|里)的\s*{_STOCK_KIND}", re.I)
_ONLY_REFERENCE = re.compile(r"(?:用于|可用于|用来)?(?:触发|使用|访问|操作)[\w -]{0,80}(?:对应|相关|相应)的?(?:功能|命令|操作)")


class HelpGroup(NamedTuple):
    source: str
    label: str
    entries: list[Entry]
    titles: tuple[str, ...] = ()
    overview: tuple[str, ...] = ()


class HelpMatch(NamedTuple):
    kind: str
    arg: str
    trigger: str


class HelpPage(NamedTuple):
    """One already-authorized, paginated help response."""

    heading: str
    body: str
    hint: str
    page: int
    pages: int
    text: str
    is_list: bool = False


def usage_notes(value):
    if not isinstance(value, dict) or len(value) > 512:
        return None
    cleaned = {}
    for source, item in value.items():
        if not identifier(source) or not isinstance(item, dict) or item.keys() != {"scope", "text"}:
            return None
        scope, text = item["scope"], item["text"]
        if scope not in ("group", "all") or type(text) is not str or len(text) > USAGE_TEXT_LIMIT:
            return None
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        if len(lines) > USAGE_LIMIT:
            return None
        notes = []
        for line in lines:
            if len(line) > TEXT_LIMIT:
                return None
            trigger, separator, detail = line.partition(" — ")
            name = usage_trigger(trigger)
            note = reviewed_text(detail, TEXT_LIMIT) if separator else ""
            if not name or (separator and (not note or is_management(note))):
                return None
            notes.append(f"{name} — {note}" if note else name)
        if notes:
            cleaned[source] = {"scope": scope, "text": "\n".join(dict.fromkeys(notes))}
    return cleaned


def generated_commands(value):
    """Normalized, reviewed additions to help only; never register new handlers."""
    if not isinstance(value, dict) or len(value) > 512:
        return None
    result = {}
    count = 0
    for source, rows in value.items():
        if not identifier(source) or type(rows) is not list or len(rows) > 100:
            return None
        count += len(rows)
        if count > 4096:
            return None
        unique = {}
        for row in rows:
            if not isinstance(row, dict) or row.keys() - {"text", "scope", "target", "description"}:
                return None
            text = public_trigger(row.get("text"))
            target = row.get("target", "")
            scope = row.get("scope")
            note = row.get("description", "")
            if not text or scope not in ("group", "all") or type(target) is not str:
                return None
            if target and (not command_path(target) or is_management(target)):
                return None
            if type(note) is not str or len(note) > TEXT_LIMIT:
                return None
            if note.strip() and (not reviewed_text(note, TEXT_LIMIT) or is_management(note)):
                return None
            unique.setdefault(text.casefold(), {
                "text": text, "scope": scope, "target": target, "description": reviewed_text(note, TEXT_LIMIT),
            })
        if unique:
            result[source] = list(unique.values())
    return result


def command_key_source(key):
    if type(key) is not str or len(key) > 210:
        return ""
    kind, _, path = key.partition(":")
    source, _, name = path.partition(":")
    if not identifier(source) or kind not in ("command", "configured"):
        return ""
    return source if (command_path(name) if kind == "command" else public_trigger(name)) else ""


def deleted_commands(value):
    if type(value) is not list or len(value) > 4096 or not all(map(command_key_source, value)):
        return None
    return sorted(set(value))


def command_layout(value, allowed=None, *, prune=False):
    """Order and display overrides refer to original IDs, never to edited labels."""
    if not isinstance(value, dict) or len(value) > 4096:
        return None
    result = {}
    count = 0
    for source, rows in value.items():
        if not identifier(source) or type(rows) is not list:
            return None
        count += len(rows)
        if count > 8192:
            return None
        seen = set()
        merged = set()
        targets = set()
        clean = []
        for row in rows:
            if not isinstance(row, dict) or row.keys() - {"id", "name", "merge"}:
                return None
            key = row.get("id")
            if command_key_source(key) != source or key in seen:
                return None
            seen.add(key)
            if allowed is not None and key not in allowed:
                if prune:
                    continue
                return None
            item = {"id": key}
            if "name" in row:
                name = public_trigger(row["name"])
                if not name:
                    return None
                item["name"] = name
            if "merge" in row:
                # An explicit empty value detaches an automatically mapped alias.
                target = row["merge"]
                if target != "" and not command_path(target):
                    return None
                if target and allowed is not None and f"command:{source}:{target}" not in allowed:
                    if not prune:
                        return None
                    target = ""
                item["merge"] = target
                if target and key.startswith("command:"):
                    merged.add(key.split(":", 2)[2])
                    targets.add(target)
            clean.append(item)
        if merged & targets:  # Registered commands can only join a top-level command.
            return None
        if clean:
            result[source] = clean
    return result


def group_order(value):
    """An empty source is the group for public tools without a plugin."""
    if type(value) is not list or len(value) > 4096:
        return None
    if any(source != "" and not identifier(source) for source in value):
        return None
    return value if len(set(value)) == len(value) else None


def published_groups(groups, draft):
    """Apply deletions and parent visibility without altering the editor catalog."""
    # Order the session's catalog, never reconstruct it from saved sources.
    # Stable sorting leaves new groups in catalog order at the end.
    if order := draft.get("group_order"):
        ranks = {source: i for i, source in enumerate(order)}
        groups = sorted(groups, key=lambda group: ranks.get(group.source, len(ranks)))
    deleted = set(draft.get("deleted_commands", ()))
    layouts = draft.get("command_layout", {})
    if not deleted and not layouts:
        return groups
    result = []
    for group in groups:
        visible = {entry.id for entry in group.entries} - deleted
        for row in layouts.get(group.source, ()):
            if row.get("merge") and f"command:{group.source}:{row['merge']}" not in visible:
                visible.discard(row["id"])
        entries = [entry for entry in group.entries if entry.id in visible]
        if entries:
            result.append(group._replace(entries=entries))
    return result


def command_lines(group, draft, group_chat, description_limit, note):
    commands = {entry.name: entry for entry in group.entries if entry.kind in ("command", "command_group")}
    overview = any(entry.kind == "plugin" for entry in group.entries)
    deleted = set(draft.get("deleted_commands", ()))
    usage = draft.get("usage_notes", {}).get(group.source)
    manual = set()
    if overview and usage and (group_chat or usage["scope"] == "all"):
        manual = {line.partition(" — ")[0] for line in usage["text"].splitlines()}

    rows = {entry.id: (entry.name, note(entry), "") for entry in commands.values()}
    for row in draft.get("generated_commands", {}).get(group.source, ()):
        text, target = row["text"], row["target"]
        key = f"configured:{group.source}:{text}"
        if text in manual or text in commands or key in deleted:
            continue
        # Display mapping never replaces the original permission / session checks.
        if (target and target not in commands) or (not target and not overview):
            continue
        if not group_chat and row["scope"] == "group":
            continue
        rows[key] = (text, row["description"][:description_limit], target)

    layout = {item["id"]: item for item in draft.get("command_layout", {}).get(group.source, ())}
    aliases = {}
    roots = []
    for key in dict.fromkeys([*layout, *rows]):
        if key not in rows:
            continue
        text, detail, target = rows[key]
        settings = layout.get(key, {})
        name = settings.get("name", text)
        parent = settings.get("merge", target)
        if not parent:
            roots.append((key, name, detail))
        elif parent in commands:
            parent_id = commands[parent].id
            # Configured aliases follow a registered command when it joins another.
            if root := layout.get(parent_id, {}).get("merge"):
                parent_id = commands[root].id
            aliases.setdefault(parent_id, []).append(name)
    for key, name, detail in roots:
        suffix = f" — {detail}" if detail else ""
        title = name
        # Leave room for the heading and 240-character note on a 1250-character page.
        for alias in dict.fromkeys(aliases.get(key, ())):
            if alias == name:
                continue
            if len(title) + len(alias) + 3 > 960:
                yield f"• {title}{suffix}"
                title = name
            title += f" / {alias}"
        yield f"• {title}{suffix}"


def valid_model_timeout(value):
    low, high = MODEL_TIMEOUT_RANGE
    return type(value) is int and low <= value <= high


def read_help(config):
    raw = config.get(HELP_KEY) if isinstance(config, Mapping) else None
    raw = raw if isinstance(raw, dict) else {}
    notes = raw.get("descriptions")
    labels = raw.get("labels")
    model_timeout = raw.get("model_timeout_seconds")
    return {
        "published": raw.get("published") is True,
        "require_wake_prefix": not isinstance(config, Mapping) or config.get("require_wake_prefix") is not False,
        "image_output": raw.get("image_output", True) is True,
        "title": reviewed_text(raw.get("title"), 60) or DEFAULT_TITLE,
        "provider_id": raw.get("provider_id") if type(raw.get("provider_id")) is str else "",
        "model_timeout_seconds": model_timeout if valid_model_timeout(model_timeout) else MODEL_TIMEOUT_DEFAULT,
        "list_triggers": trigger_words(raw.get("list_triggers", raw.get("list_trigger"))) or [DEFAULT_LIST],
        "help_triggers": trigger_words(raw.get("help_triggers", raw.get("help_trigger"))) or [DEFAULT_HELP],
        "labels": {
            source: name for source, text in list(labels.items())[:4096]
            if type(source) is str and len(source) <= 96 and (name := short_name(text, source))
        } if isinstance(labels, dict) else {},
        "usage_notes": usage_notes(raw.get("usage_notes")) or {},
        "generated_commands": generated_commands(raw.get("generated_commands", {})) or {},
        "group_order": group_order(raw.get("group_order", [])) or [],
        "command_layout": command_layout(raw.get("command_layout", {})) or {},
        "deleted_commands": deleted_commands(raw.get("deleted_commands", [])) or [],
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


def help_note(value, name=""):
    text = _STOCK_PLUGIN.sub("", reviewed_text(value, TEXT_LIMIT))
    text = _COMMAND_LEAD.sub("", text).strip()
    brief = text.rstrip("。.!！;；").strip().casefold()
    if (
        not brief or brief == name.casefold() or re.fullmatch(_STOCK_KIND, brief, re.I)
        or _ONLY_CATEGORY.fullmatch(brief) or _ONLY_REFERENCE.fullmatch(brief)
    ):
        return ""
    if name:
        item = rf"[「『\"“]?{re.escape(name.casefold())}[」』\"”]?"
        repeat = (
            rf"(?:名称(?:为|是)|命令名(?:为|是)|用于|可用于|用来|与|和|关于)?[:：\s]*"
            rf"(?:查看|查询|显示|参与|参加|使用|触发)?\s*{item}\s*"
            rf"(?:有关|相关)?\s*(?:的?\s*{_STOCK_KIND})?"
        )
        if re.fullmatch(repeat, brief, re.I):
            return ""
    return text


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
        if re.match(r"^(?:当前|最新)?版本[：: ]", text):
            continue
        designed = re.match(r"为\s*AstrBot\s*设计的\s*([^()（）,，。]{1,16}?)插件", text, re.I)
        if designed and (name := short_name(designed[1], source)):
            return name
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


def trigger_words(value):
    # Accept the old single string as well as a list of aliases.
    if type(value) is str and len(value) <= TRIGGER_LIMIT * (TRIGGER_LENGTH + 1):
        value = [part for part in re.split(r"[\r\n,，、]+", value) if part.strip()]
    if type(value) is not list or not 1 <= len(value) <= TRIGGER_LIMIT:
        return []
    result = {}
    for raw in value:
        if type(raw) is not str or len(raw) > TRIGGER_LENGTH:
            return []
        phrase = command_path(" ".join(raw.split()))
        if not phrase:
            return []
        result.setdefault(phrase.casefold(), phrase)
    return list(result.values())


def trigger_match(message, draft):
    if not draft["published"] or type(message) is not str or len(message) > 240:
        return None
    words = message.split()
    list_triggers = {item.casefold(): item for item in draft["list_triggers"]}
    help_triggers = {item.casefold(): item for item in draft["help_triggers"]}
    for count in range(len(words), 0, -1):
        prefix = " ".join(words[:count]).casefold()
        list_trigger, help_trigger = list_triggers.get(prefix), help_triggers.get(prefix)
        if not (list_trigger or help_trigger):
            continue
        arg = " ".join(words[count:])
        if list_trigger:
            explicit_page = _LIST_PAGE.fullmatch(arg)
            if explicit_page and (page := page_number(explicit_page[1])):
                return HelpMatch("list", str(page), list_trigger)
            if not arg or (not help_trigger and page_number(arg) is not None):
                return HelpMatch("list", arg, list_trigger)
        if help_trigger:
            return HelpMatch("help", arg, help_trigger)
        return None
    return None


def event_trigger(event, draft, config):
    """Match a published trigger under the current session’s group wake policy."""
    if not draft["published"]:
        return None
    current = event.get_message_str()
    if type(current) is not str or len(current) > 512:
        return None
    current = current.strip()
    consumed = event.get_extra("_consumed_wake_prefix")
    prefixes = config.get("wake_prefix", ()) if isinstance(config, Mapping) else ()
    prefix = ""
    if type(consumed) is str and consumed.strip():
        # AstrBot records the effective session prefix after stripping it.
        prefix = consumed
    else:
        # 4.29: compare the original message with the pipeline's stripped text.
        raw = getattr(getattr(event, "message_obj", None), "message_str", None)
        raw = raw.strip() if type(raw) is str and raw.strip() else current
        if isinstance(prefixes, (list, tuple)):
            for word in sorted((p for p in prefixes if type(p) is str and p.strip()), key=len, reverse=True):
                if raw.startswith(word):
                    body = raw[len(word):].strip()
                    if current in (raw, body):
                        prefix, current = word, body
                        break
    if draft["require_wake_prefix"] and not prefix and event.get_group_id():
        # Follow AstrBot's explicit wake signal (including @), not is_wake:
        # other listeners can mark ordinary group messages as awake.
        if getattr(event, "is_at_or_wake_command", False) is not True:
            return None
        # An empty global prefix marks *every* message as explicitly awake.
        # In that case verify that the message really addressed this bot.
        if isinstance(prefixes, (list, tuple)) and "" in prefixes:
            bot = getattr(event, "get_self_id", lambda: None)()
            parts = getattr(event, "get_messages", lambda: ())()
            if not bot or not any(
                str(getattr(part, "qq", "")) == str(bot) or str(getattr(part, "sender_id", "")) == str(bot)
                for part in parts or ()
            ):
                return None
    if match := trigger_match(current, draft):
        return match, prefix
    return None


def page_number(value):
    if value and len(value) <= 4 and value.isascii() and value.isdigit() and int(value) > 0:
        return int(value)
    return None


def pack_pages(lines, limit=1250, max_lines=None):
    pages = [[]]
    size = 0
    for line in lines:
        line = line[:limit]
        if (size + len(line) + 1 > limit or (max_lines is not None and len(pages[-1]) >= max_lines)) and pages[-1]:
            pages.append([])
            size = 0
        pages[-1].append(line)
        size += len(line) + 1
    return ["\n".join(page) for page in pages]


def _estimated_wrap_count(text, columns):
    return (max(1, len(text)) + columns - 1) // columns


def _detail_line_height(line):
    if not line:
        return 13
    if line in IMAGE_SECTION_NAMES:
        return 42
    if line.startswith("• "):
        name, _, detail = line[2:].partition(" — ")
        notes = _estimated_wrap_count(detail, 39) if detail else 0
        return 39 + _estimated_wrap_count(name, 33) * 36 + notes * 31
    return 4 + _estimated_wrap_count(line, 35) * 37


def image_rows(lines, is_list):
    """Budget body height without measuring fonts on the chat event loop."""
    if is_list:
        for index in range(0, len(lines), 2):
            pair = lines[index:index + 2]
            wraps = max(_estimated_wrap_count(line.partition(". ")[2], 15) for line in pair)
            yield pair, max(76, 24 + 40 * wraps) + 14
    else:
        for line in lines:
            # Keep an embedded section heading and its first entry together.
            yield [line], sum(_detail_line_height(row) for row in line.split("\n"))


def _pack_image_pages(lines, is_list):
    budget = IMAGE_MAX_HEIGHT - IMAGE_HEADER_FOOTER_SPACE
    pages, current, used = [], [], 0
    for chunk, cost in image_rows(lines, is_list):
        if current and used + cost > budget:
            pages.append("\n".join(current))
            current, used = [], 0
        current.extend(chunk)
        used += cost
    if current or not pages:
        pages.append("\n".join(current))
    return pages


def page_content(heading, lines, page, hint, *, image_mode=False, list_page=False):
    # Image pages use a height estimate; legacy text pagination stays unchanged.
    if image_mode:
        parts = _pack_image_pages(lines, list_page)
    else:
        parts = pack_pages(lines)
    if page > len(parts):
        return f"没有第 {page} 页。共 {len(parts)} 页。"
    counter = f"（{page}/{len(parts)}）" if len(parts) > 1 else ""
    body = parts[page - 1]
    text = f"{heading}{counter}\n\n{body}\n\n{hint}"
    if image_mode and len(parts) == 1:
        hint = "\n".join(line for line in hint.splitlines() if not line.startswith("翻页："))
    return HelpPage(heading, body, hint, page, len(parts), text, list_page)


def page_text(heading, lines, page, hint):
    """Compatibility text API; keep its historical output byte-for-byte."""
    result = page_content(heading, lines, page, hint)
    return result.text if isinstance(result, HelpPage) else result


def help_page(groups, draft, match, description_limit=None, *, group_chat=False, image_mode=False, wake_prefix=""):
    groups = published_groups(groups, draft)
    kind, arg, trigger = match
    list_triggers, help_triggers = draft["list_triggers"], draft["help_triggers"]
    list_trigger = next((item for item in list_triggers if item.casefold() == trigger.casefold()), list_triggers[0])
    help_trigger = next((item for item in help_triggers if item.casefold() == trigger.casefold()), help_triggers[0])
    shared = any(item.casefold() == list_trigger.casefold() for item in help_triggers)
    list_trigger = wake_prefix + list_trigger
    help_trigger = wake_prefix + help_trigger
    labels = draft.get("labels", {})

    def note(entry):
        description = help_note(draft["descriptions"].get(entry.id), entry.name) or help_note(entry.description, entry.name)
        return description[:description_limit]

    def matching_groups(value):
        if index := page_number(value):
            return [(index, groups[index - 1])] if index <= len(groups) else []
        key = value.casefold()
        return [
            (index, group) for index, group in enumerate(groups, 1)
            if key in {group.source.casefold() or "general", group.label.casefold(), group_name(group, labels).casefold()}
        ]

    if not groups:
        return "当前会话没有可公开的功能。"

    if kind == "list":
        lines = [f"{i}. {group_name(group, labels)}" for i, group in enumerate(groups, 1)]
        page_hint = "第<页码>页" if shared else "<页码>"
        hint = f"查看帮助：{help_trigger} <编号或功能名>\n翻页：{list_trigger} {page_hint}"
        return page_content(draft["title"], lines, page_number(arg) or 1, hint, image_mode=image_mode, list_page=True)

    if not arg:
        return f"用法：{help_trigger} <编号或功能名> [页码]\n查看编号：{list_trigger}"
    matches = matching_groups(arg)
    page = 1
    if not matches:
        target, sep, last = arg.rpartition(" ")
        if sep and (parsed_page := page_number(last)):
            page = parsed_page
            matches = matching_groups(target)
    if len(matches) != 1:
        message = "有重名的功能，请使用编号。" if matches else "当前会话没有可查看的对应帮助。"
        return f"{message}\n查看列表：{list_trigger}"

    index, group = matches[0]
    label = group_name(group, labels)
    entries = group.entries
    lines = [text for entry in entries if entry.kind == "plugin" and (text := note(entry))]
    for heading, kinds in HELP_SECTIONS:
        if "command" in kinds:
            items = list(command_lines(group, draft, group_chat, description_limit, note))
        else:
            items = []
            for entry in entries:
                if entry.kind in kinds:
                    description = note(entry)
                    items.append(f"• {entry.name} — {description}" if description else f"• {entry.name}")
        if items:
            if lines:
                lines.append("")
            lines.extend([f"{heading}\n{items[0]}", *items[1:]])
    usage = draft.get("usage_notes", {}).get(group.source)
    if usage and (usage["scope"] == "all" or group_chat) and any(entry.kind == "plugin" for entry in entries):
        if lines:
            lines.append("")
        heading = "群聊用法" if usage["scope"] == "group" else "使用示例"
        items = []
        for line in usage["text"].splitlines():
            trigger, separator, detail = line.partition(" — ")
            items.append(f"• {trigger}{separator}{detail[:description_limit]}")
        lines.extend([f"{heading}\n{items[0]}", *items[1:]])
    if not lines:
        lines.append("暂无帮助说明。")
    if any(entry.invocation == "chat_command" for entry in entries):
        lines.extend(["", "发送命令时按当前会话规则添加唤醒前缀。"])
    hint = f"翻页：{help_trigger} {index} <页码>"
    return page_content(f"{label} · 指令帮助", lines, page, hint, image_mode=image_mode)


def help_reply(groups, draft, match, description_limit=None, *, group_chat=False):
    result = help_page(groups, draft, match, description_limit, group_chat=group_chat)
    return result.text if isinstance(result, HelpPage) else result
