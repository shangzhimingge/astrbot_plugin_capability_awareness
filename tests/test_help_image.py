import unittest
from io import BytesIO

from PIL import Image

from .support import project_module

help_pages = project_module("core.help_pages")
help_image = project_module("core.help_image")


class HelpImageTests(unittest.TestCase):
    def require_cjk_font(self):
        try:
            help_image._font(28)
        except OSError:
            self.skipTest("No supported CJK font is installed")

    def test_png_is_in_memory_and_canvas_is_bounded(self):
        self.require_cjk_font()
        page = help_pages.HelpPage(
            "功能列表", "1. 天气查询\n2. 图片生成\n3. 查课表", "查看帮助：帮助 <编号>", 1, 1,
            "功能列表\n\n1. 天气查询\n2. 图片生成\n3. 查课表\n\n查看帮助：帮助 <编号>", True,
        )
        raw = help_image.render_help_png(page)
        self.assertTrue(raw.startswith(b"\x89PNG\r\n\x1a\n"))
        with Image.open(BytesIO(raw)) as rendered:
            self.assertEqual(rendered.format, "PNG")
            self.assertEqual(rendered.width, help_image.WIDTH)
            self.assertLessEqual(rendered.height, help_image.MAX_HEIGHT)
            self.assertGreaterEqual(rendered.height, 500)

    def test_oversized_structured_page_is_rejected_without_silent_truncation(self):
        page = help_pages.HelpPage("帮助", "\n".join("• 命令说明" for _ in range(101)), "帮助 1", 1, 1, "")
        with self.assertRaises(ValueError):
            help_image.render_help_png(page)

    def test_image_pagination_keeps_all_names_in_global_order(self):
        groups = [help_pages.HelpGroup(f"tool{i}", f"插件功能{i}", []) for i in range(82)]
        draft = help_pages.read_help({"help_pages": {"published": True, "help_triggers": ["翻页"]}})
        match = help_pages.HelpMatch("list", "1", "功能列表")
        page = help_pages.help_page(groups, draft, match, image_mode=True)
        self.assertIsInstance(page, help_pages.HelpPage)
        self.assertEqual((page.page, page.pages, page.is_list), (1, 1, True))
        self.assertEqual(page.body.splitlines(), [f"{i + 1}. 插件功能{i}" for i in range(82)])
        self.assertEqual(page.hint, "查看帮助：翻页 <编号或功能名>")

        self.require_cjk_font()
        short = help_pages.help_page(groups[:3], draft, match, image_mode=True)
        short_png = help_image.render_help_png(short)
        full_png = help_image.render_help_png(page)
        with Image.open(BytesIO(short_png)) as small, Image.open(BytesIO(full_png)) as large:
            self.assertGreater(large.height, small.height)
            self.assertLessEqual(large.height, help_image.MAX_HEIGHT)

    def test_very_long_list_is_paginated_without_losing_names(self):
        groups = [help_pages.HelpGroup(f"tool{i}", f"插件功能{i}", []) for i in range(180)]
        draft = help_pages.read_help({"help_pages": {"published": True}})
        first = help_pages.help_page(
            groups, draft, help_pages.HelpMatch("list", "1", "功能列表"), image_mode=True,
        )
        self.assertGreater(first.pages, 1)
        pages = [first]
        for number in range(2, first.pages + 1):
            page = help_pages.help_page(
                groups, draft, help_pages.HelpMatch("list", str(number), "功能列表"), image_mode=True,
            )
            pages.append(page)
        self.assertEqual([line for page in pages for line in page.body.splitlines()],
                         [f"{i + 1}. 插件功能{i}" for i in range(180)])
        self.require_cjk_font()
        for page in pages:
            self.assertIn("翻页：功能列表", page.hint)
            with Image.open(BytesIO(help_image.render_help_png(page))) as rendered:
                self.assertLessEqual(rendered.height, help_image.MAX_HEIGHT)

    def test_long_detail_cards_preserve_full_descriptions(self):
        rows = ["聊天命令\n• 开始 — 查看帮助"]
        rows.extend(f"• 操作{i} — {'宽文本' * 50}{'W' * 80}" for i in range(40))
        hint = "翻页：帮助 1 <页码>"
        small = help_pages.page_content("指令帮助", rows[:3], 1, hint, image_mode=True)
        self.assertEqual((small.pages, small.hint), (1, ""))
        first = help_pages.page_content("指令帮助", rows, 1, hint, image_mode=True)
        self.assertGreater(first.pages, 1)
        pages = [help_pages.page_content("指令帮助", rows, n, hint, image_mode=True)
                 for n in range(1, first.pages + 1)]
        self.assertEqual("\n".join(page.body for page in pages), "\n".join(rows))
        self.require_cjk_font()
        for page in pages:
            with Image.open(BytesIO(help_image.render_help_png(page))) as rendered:
                self.assertLessEqual(rendered.height, help_image.MAX_HEIGHT)
