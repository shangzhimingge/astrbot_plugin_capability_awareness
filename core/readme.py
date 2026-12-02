"""Read a bounded, local plugin README and extract its opening title and overview."""

import re
from functools import lru_cache
from pathlib import Path

from .sanitizer import reviewed_text

_LIMIT = 48 * 1024
_READMES = (
    "README.zh-CN.md", "README_zh-CN.md", "README_zh.md", "README_CN.md",
    "README.md", "readme.md", "README.rst", "README.txt", "README",
)
_HEADING = re.compile(r"^\s*(#{1,6})\s+(.+?)\s*#*\s*$")
_SETEXT = re.compile(r"^\s*(?:={3,}|-{3,})\s*$")
_LINK = re.compile(r"(?<!!)\[([^]\n]+)\]\([^()\n]+\)")
_IMAGE = re.compile(r"!\[[^]\n]*\]\([^()\n]+\)")
_HTML_TAG = re.compile(r"<[^>\n]+>")
_INTRO_HEADING = re.compile(r"(?:插件)?(?:简介|介绍|概述|功能|主要功能)|about|overview|features|introduction", re.I)
_STOP_HEADING = re.compile(r"安装|配置|使用|命令|指令|示例|部署|致谢|更新|许可|installation|usage|config|license|example", re.I)


def clean_line(value):
    value = _LINK.sub(r"\1", _IMAGE.sub("", value))
    value = _HTML_TAG.sub("", value)
    value = value.replace(chr(96), "").replace("**", "").replace("__", "")
    return reviewed_text(value.strip("#* \t"), 220)


def extract_readme(text):
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    lines = text.splitlines()[:160]
    title, overview = [], []
    fence = None
    in_overview = False
    for index, row in enumerate(lines):
        line = row.strip()
        if line.startswith((chr(96) * 3, "~~~")):
            mark = line[0]
            if fence is None:
                fence = mark
            elif fence == mark:
                fence = None
            continue
        if fence or not line or line.startswith((">", "|", "![", "[![", "<img", "<a ")):
            continue
        heading = _HEADING.match(line)
        setext = index + 1 < len(lines) and _SETEXT.fullmatch(lines[index + 1])
        html_title = line.lower().startswith("<h1")
        if heading or setext or html_title:
            value = clean_line(heading.group(2) if heading else line)
            if not value:
                continue
            if _INTRO_HEADING.fullmatch(value):
                in_overview = True
            elif _STOP_HEADING.match(value) and (title or overview):
                break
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


@lru_cache(maxsize=256)
def _read(path, updated_ns, size):
    with path.open("rb") as stream:
        content = stream.read(_LIMIT)
    for encoding in ("utf-8-sig", "gb18030"):
        try:
            return extract_readme(content.decode(encoding))
        except UnicodeDecodeError:
            continue
    return extract_readme(content.decode("utf-8", errors="replace"))


def plugin_readme(base, directory):
    if (
        type(directory) is not str or not directory or directory in (".", "..")
        or any(char in directory for char in ("/", "\\", ":", "\0"))
    ):
        return (), ()
    try:
        base = Path(base).resolve()
        root = base / directory
        if root.resolve() != root or not root.is_dir():
            return (), ()
        for filename in _READMES:
            path = root / filename
            if path.resolve() == path and path.is_file():
                try:
                    info = path.stat()
                    titles, overview = _read(path, info.st_mtime_ns, info.st_size)
                except OSError:
                    continue
                if titles or overview:
                    return titles, overview
    except (OSError, ValueError, RuntimeError):
        pass
    return (), ()
