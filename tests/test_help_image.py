import unittest
from io import BytesIO

from PIL import Image

from .support import project_module

help_pages = project_module("core.help_pages")
help_image = project_module("core.help_image")


class HelpImageTests(unittest.TestCase):
    def test_png_is_in_memory_and_canvas_is_bounded(self):
        try:
            help_image._font(28)
        except OSError:
            self.skipTest("No supported CJK font is installed")
        page = help_pages.HelpPage(
            "功能列表", "1. 天气查询\n2. 图片生成\n3. 查课表", "查看帮助：帮助 <编号>\n翻页：帮助 第<页码>页", 1, 1,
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
        page = help_pages.HelpPage("帮助", "\n".join("• 命令说明" for _ in range(25)), "帮助 1", 1, 1, "")
        with self.assertRaises(ValueError):
            help_image.render_help_png(page)

    def test_image_pagination_keeps_all_names_in_global_order(self):
        groups = [help_pages.HelpGroup(f"tool{i}", f"插件功能{i}", []) for i in range(82)]
        draft = help_pages.read_help({"help_pages": {"published": True}})
        texts = []
        for number in range(1, 5):
            match = help_pages.HelpMatch("list", str(number), "功能列表")
            page = help_pages.help_page(groups, draft, match, image_mode=True)
            self.assertIsInstance(page, help_pages.HelpPage)
            self.assertEqual((page.page, page.pages, page.is_list), (number, 4, True))
            self.assertLessEqual(len(page.body.splitlines()), 24)
            texts.extend(page.body.splitlines())
        self.assertEqual(texts, [f"{i + 1}. 插件功能{i}" for i in range(82)])
