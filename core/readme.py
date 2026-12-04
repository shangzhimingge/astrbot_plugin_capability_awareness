"""Extract bounded help evidence from local plugin documentation."""

import re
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
        if value and (title or in_overview or index <= 12):
            overview.append(value)
        if len(overview) == 4:
            break
    return tuple(title), tuple(overview)


def documented_commands(text, commands):
    """Accept descriptions attached to exact published paths in rows, lists or headings."""
    names = {name.casefold(): name for name in commands}
    descriptions = {}
    restricted_level = None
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
            restricted_level = level if _RESTRICTED_SECTION.match(heading[2]) else None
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

        raw_name = parts[0].replace(chr(96), "").replace("**", "").strip().lstrip("/")
        raw_name = _USAGE_ARGUMENT.sub("", raw_name)
        path = command_path(" ".join(raw_name.split()))
        if name := names.get(path.casefold()):
            if len(parts) > 1:
                if note := clean_line(parts[1]):
                    descriptions.setdefault(name, note)
                pending = ""
            elif heading:
                pending = name
            continue
        if pending:
            if not line.startswith(("|", "-", "*", chr(96))) and (note := clean_line(line)):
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
