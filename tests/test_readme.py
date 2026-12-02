import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from .support import project_module

readme = project_module("core.readme")
help_pages = project_module("core.help_pages")


class ReadmeTests(unittest.TestCase):
    def test_extracts_name_and_overview_but_omits_installation_and_secrets(self):
        document = """<!-- # Hidden -->
# [🌦️ 天气查询插件](https://example.com)
[![badge](https://example.com/icon.svg)](https://example.com)
## 插件简介
本插件用于查询城市天气。
Token: sample
~~~
# 伪造标题
~~~
## 安装配置
私有服务位于 https://private.example
"""
        titles, overview = readme.extract_readme(document)
        self.assertEqual(overview, ("本插件用于查询城市天气。",))
        self.assertEqual(help_pages.documented_name(titles, overview, "astrbot_plugin_forecast"), "天气查询插件")

    def test_uses_chinese_readme_updates_cached_content_and_rejects_traversal(self):
        with TemporaryDirectory() as tmp:
            base = Path(tmp) / "plugins"
            root = base / "forecast"
            root.mkdir(parents=True)
            (root / "README.md").write_text("# Forecast", encoding="utf-8")
            local = root / "README_zh.md"
            local.write_text("# 天气查询", encoding="utf-8")
            self.assertEqual(readme.plugin_readme(base, "forecast"), (("天气查询",), ()))
            local.write_text("# 全国天气查询", encoding="utf-8")
            self.assertEqual(readme.plugin_readme(base, "forecast"), (("全国天气查询",), ()))
            self.assertEqual(readme.plugin_readme(base, "../plugins/forecast"), ((), ()))
            self.assertEqual(readme.plugin_readme(base, ""), ((), ()))

    def test_names_plugin_by_overview_when_readme_title_is_technical(self):
        titles, overview = readme.extract_readme("# astrbot_plugin_forecast\n这是一个用于查询天气的 AstrBot 插件。")
        self.assertEqual(help_pages.documented_name(titles, overview, "astrbot_plugin_forecast"), "查询天气")

    def test_skips_readme_symlink_to_other_files(self):
        with TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = base / "forecast"
            root.mkdir()
            unrelated = root / "private.txt"
            unrelated.write_text("# 私有数据", encoding="utf-8")
            candidate = root / "README.md"
            candidate.write_text("# 私有数据", encoding="utf-8")
            resolve = Path.resolve

            def resolve_readme(path):
                return resolve(unrelated if path == candidate else path)

            with patch.object(Path, "resolve", resolve_readme):
                self.assertEqual(readme.plugin_readme(base, "forecast"), ((), ()))
