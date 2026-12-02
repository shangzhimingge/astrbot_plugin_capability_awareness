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

    def test_documents_matching_paths_and_skips_unpublished_and_restricted_material(self):
        fence = chr(96)
        document = f"""# 海龟汤推理
通过提问还原故事的真相。
## 聊天命令
| 功能 | 命令 | 说明 |
| --- | --- | --- |
| 游戏 | {fence}/汤{fence} <编号> | 开始一局，获得故事的初始线索。 |
| 游戏 | /汤状态 | 查看当前谜题的进度。 |
| 游戏 | /隐藏命令 | 非公开能力。 |
| 游戏 | /查看 | 通过 https://private.example 查阅。 |
- **{fence}/提示{fence}**：获得一条额外的线索。
### 揭晓
结束当前谜题并公布答案。
## 配置
### 命令
- 查看：内部配置值。
~~~sh
- 查看：示例文件中的文字。
~~~
"""
        with TemporaryDirectory() as tmp:
            root = Path(tmp) / "turtle"
            (root / "docs").mkdir(parents=True)
            (root / "README.md").write_text(document, encoding="utf-8")
            (root / "docs" / "commands.md").write_text("## 用法\n- 查看：重看当前故事的题面。\n", encoding="utf-8")
            overview, notes = readme.plugin_help_evidence(
                tmp, "turtle", {"汤", "提示", "揭晓", "查看"}, True,
            )
        self.assertEqual(overview, ("通过提问还原故事的真相。",))
        self.assertEqual(notes, {
            "汤": "开始一局,获得故事的初始线索。",
            "提示": "获得一条额外的线索。",
            "揭晓": "结束当前谜题并公布答案。",
            "查看": "重看当前故事的题面。",
        })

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
