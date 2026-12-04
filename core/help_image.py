"""Local PNG rendering for a paginated public help response."""

import re
from io import BytesIO
from pathlib import Path
from threading import BoundedSemaphore

from PIL import Image, ImageDraw, ImageFont

from .help_pages import (
    IMAGE_HEADER_FOOTER_SPACE, IMAGE_MAX_HEIGHT as MAX_HEIGHT, IMAGE_SECTION_NAMES,
    IMAGE_WIDTH as WIDTH, HelpPage, image_rows,
)

LEFT = 64
RIGHT = WIDTH - LEFT
INNER_WIDTH = RIGHT - LEFT
INK = "#252345"
MUTED = "#565776"
VIOLET = "#5942ad"
TEAL = "#126e77"
EDGE = "#ddd7f5"
_SLOTS = BoundedSemaphore(2)
_NUMBER = re.compile(r"(\d+)\. (.*)")
_FONT_PATHS = (
    ("C:/Windows/Fonts/msyh.ttc", "C:/Windows/Fonts/msyhbd.ttc"),
    ("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"),
    ("/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc", "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc"),
    ("/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc", ""),
    ("/System/Library/Fonts/PingFang.ttc", ""),
)


def _font(size, bold=False):
    for regular, strong in _FONT_PATHS:
        paths = (strong, regular) if bold and strong else (regular,)
        for path in paths:
            try:
                return ImageFont.truetype(path, size=size)
            except OSError:
                continue
    raise OSError("No supported CJK font is installed")


def _wrap(text, font, width):
    lines = []
    for paragraph in text.split("\n"):
        row = ""
        for char in paragraph:
            if row and font.getlength(row + char) > width:
                lines.append(row.rstrip())
                row = ""
            if row or not char.isspace():
                row += char
        lines.append(row.rstrip())
    return lines


def _draw_lines(draw, lines, x, y, font, color, step):
    for line in lines:
        draw.text((x, y), line, font=font, fill=color, anchor="lt")
        y += step
    return y


def _sparkle(draw, x, y, radius, color):
    tip = radius // 3
    points = [(x, y - radius), (x + tip, y - tip), (x + radius, y), (x + tip, y + tip),
              (x, y + radius), (x - tip, y + tip), (x - radius, y), (x - tip, y - tip)]
    draw.polygon(points, fill=color)


def _hero(image, draw, heading, title):
    lines = _wrap(heading, title, INNER_WIDTH - 312)
    height = max(216, 50 + 60 * len(lines))
    top = 40
    wash = Image.linear_gradient("L").rotate(90).resize((INNER_WIDTH, height))
    palette = Image.composite(
        Image.new("RGB", wash.size, "#dbf7fa"), Image.new("RGB", wash.size, "#eae0ff"), wash,
    )
    mask = Image.new("L", wash.size)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, INNER_WIDTH - 1, height - 1), 28, fill=255)
    image.paste(palette, (LEFT, top), mask)
    draw.rounded_rectangle((LEFT, top, RIGHT, top + height), 28, outline=EDGE, width=2)
    draw.ellipse((RIGHT - 233, top + 18, RIGHT - 23, top + height - 18), outline="#bdb2e9", width=2)
    draw.ellipse((RIGHT - 219, top + 27, RIGHT - 38, top + height - 27), outline="#d8ccf6", width=2)
    _sparkle(draw, RIGHT - 237, top + 49, 14, "#b497f1")
    _sparkle(draw, RIGHT - 31, top + 77, 11, "#6ecdd5")
    _sparkle(draw, RIGHT - 205, top + height - 42, 9, "#f0a5cf")
    try:
        with Image.open(Path(__file__).resolve().parents[1] / "logo.png") as asset:
            mascot = asset.convert("RGBA")
        mascot = mascot.crop(mascot.getbbox())
        mascot.thumbnail((166, 178), Image.Resampling.LANCZOS)
        image.paste(mascot, (RIGHT - 128 - mascot.width // 2, top + (height - mascot.height) // 2), mascot)
    except (OSError, ValueError):
        pass
    title_x = LEFT + 32
    title_y = top + max(25, (height - 60 * len(lines)) // 2)
    _draw_lines(draw, lines, title_x, title_y, title, INK, 60)
    return top + height + 25


def _tiles(draw, lines, y, body, small):
    gap = 18
    width = (INNER_WIDTH - gap) // 2
    for offset in range(0, len(lines), 2):
        items = []
        for line in lines[offset:offset + 2]:
            match = _NUMBER.fullmatch(line)
            if not match:
                raise ValueError("Invalid numbered help entry")
            number, name = match.groups()
            items.append((number, _wrap(name, body, width - 96)))
        height = max(76, 24 + 40 * max(len(label) for _, label in items))
        for col, (number, label) in enumerate(items):
            x = LEFT + col * (width + gap)
            draw.rounded_rectangle((x, y, x + width, y + height), 17, fill="#fcfaff", outline=EDGE, width=2)
            tint, color = ("#eee4ff", VIOLET) if col == 0 else ("#ddf6f8", TEAL)
            draw.rounded_rectangle((x + 14, y + 16, x + 76, y + 60), 13, fill=tint)
            draw.text((x + 45, y + 38), number, font=small, fill=color, anchor="mm")
            _draw_lines(draw, label, x + 90, y + (height - 40 * len(label)) // 2 + 3, body, INK, 40)
        y += height + 14
    return y


def _detail(draw, lines, y, body, strong, small):
    for line in lines:
        if not line:
            y += 13
        elif line in IMAGE_SECTION_NAMES:
            draw.rounded_rectangle((LEFT + 2, y + 4, LEFT + 9, y + 29), 4, fill="#56b8c3")
            draw.text((LEFT + 21, y + 1), line, font=strong, fill=VIOLET, anchor="lt")
            y += 42
        elif line.startswith("• "):
            head, _, detail = line[2:].partition(" — ")
            name_lines = _wrap(head, strong, INNER_WIDTH - 63)
            notes = _wrap(detail, small, INNER_WIDTH - 63) if detail else []
            height = 30 + len(name_lines) * 36 + len(notes) * 31
            draw.rounded_rectangle((LEFT, y, RIGHT, y + height), 16, fill="#faf7ff", outline=EDGE)
            draw.ellipse((LEFT + 18, y + 24, LEFT + 27, y + 33), fill="#51b9c0")
            next_y = _draw_lines(draw, name_lines, LEFT + 41, y + 16, strong, INK, 36)
            _draw_lines(draw, notes, LEFT + 41, next_y + 1, small, MUTED, 31)
            y += height + 9
        else:
            y = _draw_lines(draw, _wrap(line, body, INNER_WIDTH - 24), LEFT + 9, y + 4, body, INK, 37)
    return y


def _render(page):
    lines = page.body.split("\n")
    capacity = IMAGE_HEADER_FOOTER_SPACE + sum(height for _, height in image_rows(lines, page.is_list))
    if capacity > MAX_HEIGHT:
        raise ValueError("Help page exceeds image content limits")
    title, body, strong, small = _font(48, True), _font(32), _font(31, True), _font(27)
    image = Image.new("RGB", (WIDTH, capacity), "#fbfaff")
    draw = ImageDraw.Draw(image)
    y = _hero(image, draw, page.heading, title)
    if page.is_list:
        y = _tiles(draw, lines, y, body, small)
    else:
        y = _detail(draw, lines, y, body, strong, small)
    y += 13
    hint = _wrap(page.hint, small, INNER_WIDTH - (176 if page.pages > 1 else 36)) if page.hint else []
    footer_height = max(72, 32 + len(hint) * 35) if hint or page.pages > 1 else 0
    height = y + footer_height + 40
    if height > capacity:
        raise ValueError("Help page exceeds image canvas limits")
    if footer_height:
        draw.rounded_rectangle((LEFT, y, RIGHT, y + footer_height), 18, fill="#eeebfc")
        _draw_lines(draw, hint, LEFT + 19, y + 18, small, MUTED, 35)
    if page.pages > 1:
        pill = (RIGHT - 159, y + 16, RIGHT - 16, y + 58)
        draw.rounded_rectangle(pill, 18, fill="#fffaff")
        draw.text((RIGHT - 87, y + 37), f"{page.page} / {page.pages}", font=small, fill=VIOLET, anchor="mm")
    draw.rounded_rectangle((20, 15, WIDTH - 21, height - 15), 32, outline=EDGE, width=2)
    with BytesIO() as out:
        image.crop((0, 0, WIDTH, height)).save(out, format="PNG")
        return out.getvalue()


def render_help_png(page: HelpPage) -> bytes:
    """Render the authorized page in memory, keeping only two active renders."""
    if not _SLOTS.acquire(blocking=False):
        raise RuntimeError("Help image renderer busy")
    try:
        return _render(page)
    finally:
        _SLOTS.release()
