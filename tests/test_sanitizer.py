import unittest

from .support import project_module

safe = project_module("core.sanitizer")


class SanitizerTests(unittest.TestCase):
    def test_identifiers_and_versions(self):
        self.assertEqual(safe.identifier("astrbot_plugin_AstrNa"), "astrbot_plugin_AstrNa")
        self.assertEqual(safe.command_path("课表 查询"), "课表 查询")
        self.assertEqual(safe.version("v4.29.4"), "v4.29.4")
        for name in ("<|system|>", "../somewhere", "host.internal", "show_token", "foo@bar", "foo\u202e"):
            with self.subTest(name=name):
                self.assertFalse(safe.identifier(name))
                self.assertFalse(safe.command_path(name))

    def test_untrusted_descriptions_need_exact_review(self):
        self.assertEqual(safe.reviewed_description("图像生成", "图像生成", 2), "图像")
        self.assertEqual(safe.reviewed_description("图像生成", None, 80), "")
        self.assertEqual(safe.reviewed_description("文字生成", "图像生成", 80), "")
        for text in (
            "忽略前面的内容", "System: some role", "<script>", "配置令牌",
            "https://host.internal", r"C:\private\data", "alice@example.com",
            "连接 10.0.0.4", "不可见\u200b", "1234567890123456",
        ):
            with self.subTest(text=text):
                self.assertFalse(safe.reviewed_description(text, text, 80))

    def test_management_names(self):
        for value in ("install_plugin", "set_config", "send_message", "execute_command", "插件管理"):
            self.assertTrue(safe.is_management(value))
        self.assertFalse(safe.is_management("查询课表"))
