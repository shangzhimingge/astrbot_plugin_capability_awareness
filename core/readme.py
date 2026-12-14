"""Extract bounded help evidence from local plugin documentation."""

import re
import unicodedata
from functools import lru_cache
from pathlib import Path

from .sanitizer import command_path, is_management, reviewed_text

_LIMIT = 48 * 1024
_READMES = (
    "README.zh-CN.md", "README_zh-CN.md", "README_zh.md", "README_CN.md",
    "README.md", "readme.md", "README.rst", "README.txt", "README",
)
_USAGE_FILES = (
    "USAGE.md", "HELP.md", "COMMANDS.md", "使用说明.md", "docs/usage.md", "docs/help.md",
    "docs/commands.md", "docs/使用说明.md", "docs/命令.md",
)
_RESTRICTED_SECTION = re.compile(
    r"^[^\w]*(?:安装|部署|配置|权限|管理|更新|致谢|许可|installation|setup|configuration|admin|license|changelog)", re.I,
)
_COMMAND_SECTION = re.compile(r"^(?:命令|指令|聊天命令|使用说明|commands?|usage)$", re.I)
_USER_CONFIG_SUBSECTION = re.compile(r"^(?:配置管理|配置命令|configuration commands)$", re.I)
# Only fixed, conventional attachment format labels may contain a slash.
_FORMATS = re.compile(r"(?<![\w./])(?:PNG|JPG|JPEG|WEBP|GIF|ICS|XLSX|XLS|DOCX|PDF|JSON|TXT|HTML)(?:\s*/\s*(?:PNG|JPG|JPEG|WEBP|GIF|ICS|XLSX|XLS|DOCX|PDF|JSON|TXT|HTML))+(?![\w./])")
_DOTTED_FORMATS = re.compile(r"(?<![\w./])\.(?:json|txt|ics|xlsx|xls|docx|pdf|png|jpg|jpeg|webp|html)(?:\s*/\s*\.(?:json|txt|ics|xlsx|xls|docx|pdf|png|jpg|jpeg|webp|html))+(?![\w./])", re.I)
_RESTRICTED_USAGE = re.compile(r"管理员|群管理|仅限|权限|私有|内部|敏感|\b(?:admin(?:istrator)?s?|permissions?|private|internal)\b", re.I)
_COMMAND_COLUMNS = {"命令", "指令", "聊天命令", "用法", "触发词", "command", "usage"}
_DESCRIPTION_COLUMNS = ("说明", "描述", "用途", "作用", "description", "功能")
_USAGE_SEPARATOR = re.compile(r"\s*[：:]\s*|\s+[-—–]\s+")
_USAGE_ARGUMENT = re.compile(r"(?:\s*(?:\[[^\[\]]+\]|<[^<>]+>|（[^（）]+）|\([^()]+\)))+$")
_CODE_SPAN = re.compile(r"(?<!`)`([^`\n]+)`(?!`)")
_HEADING = re.compile(r"^\s*(#{1,6})\s+(.+?)\s*#*\s*$")
_SETEXT = re.compile(r"^\s*(?:={3,}|-{3,})\s*$")
_LINK = re.compile(r"(?<!!)\[([^]\n]+)\]\([^()\n]+\)")
_IMAGE = re.compile(r"!\[[^]\n]*\]\([^()\n]+\)")
_HTML_TAG = re.compile(r"<[^>\n]+>")
_INTRO_HEADING = re.compile(r"(?:插件)?(?:简介|介绍|概述|功能|主要功能)|about|overview|features|introduction", re.I)
_STOP_HEADING = re.compile(r"安装|配置|使用|(?:聊天|常用)?命令|指令|示例|部署|致谢|更新|许可|installation|usage|commands?|config|license|example", re.I)
_RESTRICTED_COMMAND = re.compile(
    r"管理员|群管理|管理指令|仅限|权限|管理|"
    r"\b(?:admin(?:istrator)?s?|moderators?|owners?|superusers?|staff|permissions?)\b",
    re.I,
)
_RESTRICTED_COMMANDS = {"查", "查统计", "用户", "诊断", "启用", "禁用"}


def clean_line(value):
    value = _LINK.sub(r"\1", _IMAGE.sub("", value))
    value = _HTML_TAG.sub("", value)
    value = value.replace(chr(96), "").replace("**", "").replace("__", "")
    return reviewed_text(value.strip("#* \t"), 220)


def safe_command_phrase(value):
    """Sanitize short descriptive usage, without accepting arbitrary paths or instructions."""
    if type(value) is not str:
        return ""
    raw = unicodedata.normalize("NFKC", value).strip()
    if _RESTRICTED_USAGE.search(raw):
        return ""
    for pattern in (_FORMATS, _DOTTED_FORMATS):
        raw = pattern.sub(lambda match: re.sub(r"\s*/\s*", "、", match[0]), raw)
    # Only normalize literal user-facing output wording and prompt politeness.
    if raw.startswith("输出") and not is_management(raw) and re.fullmatch(r"输出[\w ]{1,36}(?:图片|图表|文本|列表|结果)[。.]?", raw):
        raw = "显示" + raw[2:]
    if re.match(r"^请(?:在|回复|发送|输入|粘贴|上传)", raw):
        raw = raw[1:]
    note = reviewed_text(raw, 221)
    return note if len(note) <= 220 else ""


def command_document_note(value):
    if _RESTRICTED_USAGE.search(unicodedata.normalize("NFKC", value)):
        return ""
    note = clean_line(value)
    if note and not _RESTRICTED_USAGE.search(note):
        return note
    # An unsafe clause is omitted, never repaired by stripping paths or keywords.
    raw = _LINK.sub(r"\1", _IMAGE.sub("", value))
    raw = _HTML_TAG.sub("", raw).replace(chr(96), "").replace("**", "").replace("__", "")
    parts = re.split(r"(?<=。)|(?<=；)", raw)
    accepted = []
    for part in parts:
        if note := safe_command_phrase(part):
            if len("".join(accepted) + note) <= 220:
                accepted.append(note)
    return "".join(accepted)


def document_lines(text, limit):
    text = re.sub(r"<!--.*?(?:-->|$)", "", text, flags=re.S)
    fence = None
    for row in text.splitlines()[:limit]:
        line = row.strip()
        if line.startswith((chr(96) * 3, "~~~")):
            marker = line[0]
            if fence is None:
                fence = marker
            elif fence == marker:
                fence = None
            continue
        if not fence and not line.startswith((">", "![", "[![", "<img", "<a ")):
            yield line


def extract_readme(text):
    lines = list(document_lines(text, 160))
    title, overview = [], []
    in_overview = False
    for index, line in enumerate(lines):
        if not line or line.startswith("|"):
            continue
        heading = _HEADING.match(line)
        setext = index + 1 < len(lines) and _SETEXT.fullmatch(lines[index + 1])
        html_title = line.lower().startswith("<h1")
        if heading or setext or html_title:
            raw_title = heading[2] if heading else line
            if (title or overview) and (_STOP_HEADING.match(raw_title) or _RESTRICTED_SECTION.match(raw_title)):
                break
            value = clean_line(raw_title)
            if not value:
                continue
            if _INTRO_HEADING.fullmatch(value):
                in_overview = True
            elif not title or (heading and len(heading.group(1)) == 1 and len(title) < 2):
                title.append(value)
            continue
        if _SETEXT.fullmatch(line) or (index > 50 and not in_overview):
            continue
        value = clean_line(line.lstrip("-*• "))
        if value and not re.match(r"^(?:当前|最新)?版本[：: ]", value) and (title or in_overview or index <= 12):
            overview.append(value)
        if len(overview) == 4:
            break
    return tuple(title), tuple(overview)


def documented_commands(text, commands):
    """Accept descriptions attached to exact published paths in rows, lists or headings."""
    names = {name.casefold(): name for name in commands}
    descriptions = {}
    restricted_level = None
    command_level = None
    config_level = None
    pending = ""
    command_column, note_column = 0, 1
    for line in document_lines(text, 800):
        if len(descriptions) == len(names):
            break
        if not line:
            continue
        if heading := _HEADING.match(line):
            level = len(heading[1])
            if restricted_level is not None and level > restricted_level:
                continue
            if command_level is not None and level <= command_level:
                command_level = None
            if config_level is not None and level <= config_level:
                config_level = None
            if _COMMAND_SECTION.fullmatch(heading[2].strip()):
                command_level = level
            in_user_config = command_level is not None and level > command_level and _USER_CONFIG_SUBSECTION.fullmatch(heading[2].strip())
            if in_user_config:
                config_level = level
            normalized_heading = unicodedata.normalize("NFKC", heading[2])
            restricted_level = level if (
                (_RESTRICTED_SECTION.match(normalized_heading) or _RESTRICTED_USAGE.search(normalized_heading))
                and not in_user_config
            ) else None
            pending = ""
            if restricted_level is not None:
                continue
            line = heading[2]
        elif restricted_level is not None:
            continue

        if "|" in line:
            cells = line.strip("|").split("|")
            headings = [cell.strip().strip("*").casefold() for cell in cells]
            path_index = next((i for i, cell in enumerate(headings) if cell in _COMMAND_COLUMNS), None)
            note_index = next((headings.index(label) for label in _DESCRIPTION_COLUMNS if label in headings), None)
            if path_index is not None and note_index is not None:
                command_column, note_column = path_index, note_index
                pending = ""
                continue
            if max(command_column, note_column) >= len(cells):
                continue
            parts = [cells[command_column], cells[note_column]]
        else:
            command_column, note_column = 0, 1
            parts = _USAGE_SEPARATOR.split(line.lstrip("-*• "), maxsplit=1)

        spans = list(_CODE_SPAN.finditer(parts[0]))
        # Multiple inline-code labels separated by punctuation share a description.
        residue = _CODE_SPAN.sub("", parts[0]).replace("**", "")
        shared = bool(spans and not re.sub(r"[\s/、，,;；]", "", residue))
        labels = [span[1] for span in spans] if shared else [parts[0]]
        matches = []
        for label in labels:
            raw_name = label.replace(chr(96), "").replace("**", "").strip()
            if config_level is not None and not raw_name.startswith("/"):
                continue
            raw_name = raw_name.removeprefix(".") if raw_name.startswith(".") else raw_name.lstrip("/")
            path = command_path(" ".join(_USAGE_ARGUMENT.sub("", raw_name).split()))
            if name := names.get(path.casefold()):
                matches.append(name)
        if matches:
            if len(parts) > 1:
                if note := command_document_note(parts[1]):
                    for name in matches:
                        descriptions.setdefault(name, note)
                pending = ""
            elif heading and config_level is None:
                pending = matches[0]
            continue
        if pending:
            if not line.startswith(("|", "-", "*", chr(96))) and (note := command_document_note(line)):
                descriptions.setdefault(pending, note)
            pending = ""
    return descriptions


def documented_root_commands(text, root):
    """Extract reviewable child-command examples from a documented command table."""
    root = command_path(root.removeprefix("/")) if type(root) is str else ""
    if not root:
        return []

    results = {}
    command_column = None
    note_column = None
    restricted_level = None
    for line in document_lines(text, 800):
        if not line:
            continue
        heading = _HEADING.match(line)
        if heading:
            level = len(heading[1])
            if restricted_level is not None and level > restricted_level:
                command_column = note_column = None
                continue
            restricted_level = level if _RESTRICTED_SECTION.match(heading[2]) else None
            command_column = note_column = None
            if restricted_level is not None:
                continue
        elif restricted_level is not None:
            continue
        if "|" not in line:
            if command_column is not None:
                command_column = note_column = None
            continue

        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        headings = [cell.strip("* ").casefold() for cell in cells]
        found_column = next((i for i, value in enumerate(headings) if value in _COMMAND_COLUMNS), None)
        found_note = next((headings.index(value) for value in _DESCRIPTION_COLUMNS if value in headings), None)
        if found_column is not None and found_note is not None:
            command_column, note_column = found_column, found_note
            continue
        if command_column is None or max(command_column, note_column) >= len(cells):
            continue

        row = " ".join(cells)
        if _RESTRICTED_COMMAND.search(row) or is_management(row):
            continue
        note = clean_line(cells[note_column])
        command_cell = cells[command_column]
        code_spans = list(_CODE_SPAN.finditer(command_cell))
        if command_cell.count(chr(96)) != 2 * len(code_spans):
            continue
        for span in code_spans:
            raw_path = _USAGE_ARGUMENT.sub("", span.group(1).strip().removeprefix("/"))
            path = command_path(" ".join(raw_path.split()))
            if not path or is_management(path) or path == root or not path.startswith(root + " "):
                continue
            words = path.split()
            if any(word in _RESTRICTED_COMMANDS for word in words[1:]):
                continue
            results.setdefault(path, {
                "text": "/" + path, "match": "文档候选", "scope": "group",
                "condition": "需核对当前会话唤醒词、插件设置和指令可用范围",
                **({"description": note} if note else {}),
            })
            if len(results) >= 20:
                return list(results.values())
    return list(results.values())


@lru_cache(maxsize=256)
def _read(path, updated_ns, size):
    with path.open("rb") as stream:
        content = stream.read(_LIMIT)
    for encoding in ("utf-8-sig", "gb18030"):
        try:
            return content.decode(encoding)
        except UnicodeDecodeError as exc:
            if exc.reason == "unexpected end of data" and exc.end == len(content):
                return content[:exc.start].decode(encoding)
    return content.decode("utf-8", errors="replace")


def _plugin_documents(base, directory, filenames):
    if (
        type(directory) is not str or not directory or directory in (".", "..")
        or any(char in directory for char in ("/", "\\", ":", "\0"))
    ):
        return
    try:
        base = Path(base).resolve()
        root = base / directory
        if root.resolve() != root or not root.is_dir():
            return
    except (OSError, ValueError, RuntimeError):
        return
    for filename in filenames:
        path = root / filename
        try:
            if path.resolve() == path and path.is_file():
                info = path.stat()
                yield _read(path, info.st_mtime_ns, info.st_size)
        except (OSError, ValueError, RuntimeError):
            continue


def plugin_readme(base, directory):
    for text in _plugin_documents(base, directory, _READMES):
        titles, overview = extract_readme(text)
        if titles or overview:
            return titles, overview
    return (), ()


def _bundled_help(base, directory):
    """Read only literal help lines in the shipped output.help section, never live YAML."""
    for text in _plugin_documents(base, directory, ("component/config.default.yaml",)):
        output = help_section = page = False
        for line in text.splitlines():
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            if not line.startswith(" "):
                output = line.rstrip() == "output:"
                help_section = page = False
            elif output and not line.startswith("    "):
                help_section = line.rstrip() == "  help:"
                page = False
            elif help_section and not line.startswith("      "):
                heading = re.fullmatch(r"    (\w+): \|[-+]?", line)
                page = bool(heading and not is_management(heading[1]) and not _RESTRICTED_USAGE.search(heading[1]))
            elif page and len(line) <= 512 and " : " in line:
                labels, detail = line.strip().split(" : ", 1)
                if _RESTRICTED_USAGE.search(line):
                    continue
                # Keep a complete purpose, not a second example with a stale prefix.
                detail = re.split(r"[。；]|，例如|，也可", detail, 1)[0]
                note = safe_command_phrase(detail)
                if not note or is_management(note) or re.search(r"[.!。！]\w", note):
                    continue
                for label in labels.split(" / "):
                    if label.startswith("."):
                        name = command_path(_USAGE_ARGUMENT.sub("", label[1:]).strip())
                        if name and not is_management(name):
                            args = re.findall(r"<([\w ]{1,12})>", label)
                            params = safe_command_phrase("参数：" + "、".join(args)) if args else ""
                            yield name, (params + "；" if params else "") + note


_CONTROL_COMMAND = re.compile(r"^bot(?: |$)|(?:^| )(?:del|delete|quit|clear|off|on)(?: |$)", re.I)


def plugin_inline_examples(base, directory):
    """Sample user examples from quick-start sections of prefix-driven listeners."""
    examples = {}
    notes = {}
    for name, note in _bundled_help(base, directory):
        notes.setdefault(name, note)
    for text in _plugin_documents(base, directory, _READMES):
        section = None
        blocked = None
        fence = ""
        for row in re.sub(r"<!--.*?(?:-->|$)", "", text, flags=re.S).splitlines()[:800]:
            line = row.strip()
            if line.startswith((chr(96) * 3, "~~~")):
                fence = "" if fence else line[3:].strip().lower() or "plain"
                continue
            if not fence and (heading := _HEADING.match(line)):
                level = len(heading[1])
                if blocked and level > blocked:
                    continue
                blocked = level if (
                    _RESTRICTED_SECTION.match(heading[2]) or _RESTRICTED_USAGE.search(heading[2])
                    or re.search("群组控制|群控|运维|调试", heading[2])
                ) else None
                if section and level <= section:
                    section = None
                if not blocked and re.fullmatch(r"(?:快速)?(?:使用示例|使用方法|用法|命令示例|指令示例|指令|命令)|usage|examples?", heading[2], re.I):
                    section = level
                continue
            if not section or blocked or _RESTRICTED_USAGE.search(line) or len(line) > 512:
                continue
            if fence and fence not in ("text", "plaintext", "plain"):
                continue
            for label in ([line] if fence else _CODE_SPAN.findall(line)):
                if not label.startswith((".", "。", "!", "！", "#")):
                    continue
                name = command_path(_USAGE_ARGUMENT.sub("", label[1:]).strip())
                if not name or is_management(name) or _CONTROL_COMMAND.search(name):
                    continue
                # Prefer the longest documented stem for compact expressions like .ra侦查50.
                stem = max((key for key in notes if name.startswith(key) and (
                    name == key or name[len(key)] == " " or not name[len(key)].isascii() or name[len(key)].isdigit()
                )), key=len, default="")
                examples.setdefault(name, notes.get(stem, ""))
        if examples:
            break
    # A long help index should not crowd out the actual command families.
    families = {}
    for name, note in notes.items():
        root = name.split()[0]
        if not _CONTROL_COMMAND.search(name):
            families.setdefault(root, (name, note))
    for name, note in families.values():
        examples.setdefault(name, note)
    return examples


def plugin_help_evidence(base, directory, commands, include_overview):
    overview = ()
    if include_overview:
        _, overview = plugin_readme(base, directory)
    descriptions = {}
    if commands:
        for text in _plugin_documents(base, directory, (*_READMES, *_USAGE_FILES)):
            missing = commands - descriptions.keys()
            descriptions.update(documented_commands(text, missing))
            if descriptions.keys() >= commands:
                break
        if not descriptions.keys() >= commands:
            for name, note in _bundled_help(base, directory):
                if name in commands:
                    descriptions.setdefault(name, note)
    return overview, descriptions


def plugin_root_command_candidates(base, directory, roots):
    if not roots:
        return []
    for text in _plugin_documents(base, directory, _READMES):
        candidates = []
        for root in dict.fromkeys(roots):
            candidates.extend(documented_root_commands(text, root))
            if len(candidates) >= 20:
                return candidates[:20]
        if candidates:
            return candidates
    return []
