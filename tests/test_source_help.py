import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from .support import project_module

source_help = project_module("core.source_help")


class SourceHelpTests(unittest.TestCase):
    def test_session_waiter_prompts_are_attached_to_registered_handler_only(self):
        code = """
class Plugin:
    async def bind(self, event):
        if hidden:
            yield event.plain_result("回复隐藏分支")
        try:
            yield event.plain_result("请在 120 秒内发送 PNG/JPG/WEBP。若只有周次，可先发「补充 第一周周一 YYYY-MM-DD」；发送「退出」取消。")
            yield event.plain_result("请回复 /home/operator/.ssh/id_rsa")
            yield event.plain_result("请发送密钥")
            yield event.plain_result(f"回复{private_data}")
            @session_waiter(timeout=120)
            async def waiter(controller, evt):
                await evt.send(evt.plain_result("回复隐藏回调"))
            await waiter(event)
        finally:
            pass

    async def restricted(self, event):
        if not event.is_admin():
            return
        yield event.plain_result("请回复隐藏权限")
        @session_waiter(timeout=120)
        async def waiter(controller, evt):
            pass
"""
        with TemporaryDirectory() as tmp:
            root = Path(tmp) / "demo"
            root.mkdir()
            (root / "main.py").write_text(code, encoding="utf-8")
            evidence, candidates = source_help.plugin_source_evidence(
                tmp, "demo", "plugins.demo.main", {"bind", "restricted"}, {},
            )
        self.assertFalse(candidates)
        usage = "；".join(evidence["bind"][2])
        for expected in ("PNG、JPG、WEBP", "补充 第一周周一 YYYY-MM-DD", "退出"):
            self.assertIn(expected, usage)
        for forbidden in ("隐藏", "id_rsa", "密钥", "private_data"):
            self.assertNotIn(forbidden, usage)
        self.assertEqual(evidence["restricted"][2], ())

    def test_only_extracts_safe_information_from_requested_functions(self):
        code = """
raise RuntimeError("the file must never be imported")

class Plugin:
    async def show(self, event):
        '''发送一张当前成绩卡。
        API key: private_key_placeholder
        '''
        return event.image_result(self.secret_location)

    async def dice(self, event):
        await self._send_dice(event)

    async def _send_dice(self, event):
        pass_to_platform(Dice())

    async def restricted(self, event):
        '''PRIVATE_OBSERVATION'''
        pass

    async def on_group(self, event):
        msg = event.message_str.strip()
        if msg.startswith("投稿权限"):
            if not self.is_admin(event.get_sender_id()):
                return
        elif msg == "/语录" or msg == "语录":
            yield event.image_result(self.secret_location)
        elif msg.startswith("语录投稿"):
            if self.mode == 1:
                if not self.is_admin(event.get_sender_id()):
                    return
        elif msg == "隐藏设置":
            pass
        elif msg == "内部操作":
            if event.is_admin():
                pass
"""
        with TemporaryDirectory() as tmp:
            root = Path(tmp) / "quote"
            (root / "commands").mkdir(parents=True)
            (root / "commands" / "handler.py").write_text(code, encoding="utf-8")
            evidence, candidates = source_help.plugin_source_evidence(
                tmp, "quote", "data.plugins.quote.commands.handler", {"show", "dice"}, {"on_group": "group"},
            )
        self.assertEqual(evidence, {
            "show": (("发送一张当前成绩卡。",), ("图片",), ()),
            "dice": ((), ("骰子",), ()),
        })
        self.assertEqual(candidates, [
            {"text": "/语录", "match": "完整匹配", "scope": "group"},
            {"text": "语录", "match": "完整匹配", "scope": "group"},
            {"text": "语录投稿", "match": "前缀匹配", "scope": "group", "condition": "含权限条件，需核对"},
        ])

    def test_prefix_router_extracts_defaults_and_filters_management_keys(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp) / "meme"
            root.mkdir()
            (root / "main.py").write_text("""
class Plugin:
    def __init__(self):
        self.prefix = self.config.get("command_prefix", "-")
        self.cmd_map = {"表情列表": self.show, "禁用表情": self.disable}
    async def listen(self, event):
        try:
            text = event.get_message_str().strip()
            if not text.startswith(self.prefix):
                return
            for cmd in self.cmd_map:
                if text.startswith(cmd):
                    await self.cmd_map[cmd](event)
        finally:
            pass
""", encoding="utf-8")
            _, candidates = source_help.plugin_source_evidence(
                tmp, "meme", "plugins.meme.main", set(), {"listen": "all"},
            )
            _, custom = source_help.plugin_source_evidence(
                tmp, "meme", "plugins.meme.main", set(), {"listen": "all"},
                prefixes={"command_prefix": ("!", "表情")},
            )
            self.assertEqual(custom[0]["variants"], ["!表情列表", "表情 表情列表"])
            _, cleared = source_help.plugin_source_evidence(
                tmp, "meme", "plugins.meme.main", set(), {"listen": "all"},
                prefixes={"command_prefix": ()},
            )
            self.assertFalse(cleared)
        self.assertEqual(candidates, [{
            "text": "-表情列表", "match": "默认前缀示例",
            "condition": "实际前缀与可用性由插件配置决定", "scope": "all",
        }])

    def test_ambiguous_wrong_root_and_corrupt_source_returns_no_evidence(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp) / "demo"
            root.mkdir()
            source = root / "main.py"
            source.write_text("""
def same(event):
    '''第一种用法。'''

class Plugin:
    def same(self, event):
        '''第二种用法。'''
""", encoding="utf-8")
            for directory, module in (("demo", "data.plugins.demo.main"), ("../demo", "demo.main"),
                                      ("demo", "other.main"), ("demo", "demo...main")):
                self.assertEqual(
                    source_help.plugin_source_evidence(tmp, directory, module, {"same"}, {}),
                    ({}, []),
                )
            source.write_text("plain ! not Python", encoding="utf-8")
            self.assertEqual(
                source_help.plugin_source_evidence(tmp, "demo", "demo.main", {"same"}, {}), ({}, []),
            )
