import asyncio
import json
import unittest
from contextlib import asynccontextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from .support import (
    CommandFilter,
    CustomFilter,
    Event,
    EventMessageTypeFilter,
    FakeContext,
    FakePluginConfig,
    MessageType,
    PermissionType,
    PermissionTypeFilter,
    handler,
    project_module,
    run_without_io,
    setup_plugin,
    star,
    tool,
)

PLUGIN_NAME = project_module("core.config").PLUGIN_NAME
help_dashboard = project_module("core.help_dashboard")
help_pages = project_module("core.help_pages")


@asynccontextmanager
async def no_io_timeout(_):
    yield


class HelpPageTests(unittest.TestCase):
    def setUp(self):
        self.main, self.prefs, handlers, self.decorators = setup_plugin()
        self.handlers = handlers
        self.own = star(PLUGIN_NAME)
        self.own.display_name = "Bot 能力认知"
        self.course = star("astrbot_plugin_course")
        self.course.display_name = "大学课表"
        self.other = star("astrbot_plugin_private")
        self.other.display_name = "未公开插件"
        self.regular = tool("lookup_schedule", self.course)
        self.privileged = tool("special_update", self.course)
        self.context = FakeContext([self.own, self.course, self.other], [self.regular, self.privileged])
        self.context.providers = [SimpleNamespace(meta=lambda: SimpleNamespace(id="chat-test", model="Test Model"))]
        handlers.extend([
            handler(self.course, CommandFilter("本周课表")),
            handler(self.course, CommandFilter("维护课表"), PermissionTypeFilter(PermissionType.ADMIN)),
            handler(self.other, CommandFilter("私有命令")),
        ])
        self.prefs.permissions["special_update"] = "admin"
        self.config = FakePluginConfig({
            "require_wake_prefix": False,  # Existing bare-trigger scenarios.
            "public_entries": [f"plugin:{self.course.name}", f"command:{self.course.name}:*", f"tool:{self.course.name}:*"],
        })
        self.plugin = self.main.CapabilityAwareness(self.context, self.config)
        self.main.star_map[self.main.__name__] = SimpleNamespace(activated=True, star_cls=self.plugin)

    async def snapshot(self):
        code, data = await self.plugin.get_help()
        self.assertEqual(code, 200)
        return data

    async def publish(self, snapshot, **changes):
        draft = {
            "title": "虚断功能指南",
            "provider_id": "chat-test",
            "list_triggers": ["虚断菜单"],
            "help_triggers": ["虚断帮助"],
            "descriptions": {
                f"command:{self.course.name}:本周课表": "查询此周的课程安排",
            },
        }
        draft.update(changes)
        self.main.request.payload = {"revision": snapshot["revision"], "draft": draft}
        return await self.plugin.publish_help()

    @run_without_io
    async def test_single_plugin_generation_preserves_conversation_arguments(self):
        self.course.root_dir_name = self.course.name
        records = [
            ("绑定课表", "bind", True),
            ("设置每日推送", "push", True),
            ("设置提醒时间", "remind", True),
            ("管理课表", "admin", False),
            ("关闭提醒", "disabled", False),
        ]
        for name, method, public in records:
            node = handler(self.course, CommandFilter(name), *([] if public or method == "disabled" else [PermissionTypeFilter(PermissionType.ADMIN)]), enabled=method != "disabled", desc="")
            node.handler_name = method
            self.handlers.append(node)
        code = """
class Plugin:
    async def bind(self, event):
        yield event.plain_result("请在 120 秒内发送课表图片。若只有周次，可先发「课表补充 第一周周一 YYYY-MM-DD」；发送「退出」取消。")
        @session_waiter(timeout=120)
        async def waiter(controller, evt):
            pass
    async def push(self, event):
        yield event.plain_result("请回复以下格式：\\n开启 HH:MM（例如：开启 07:00）\\n或回复关闭")
        @session_waiter(timeout=120)
        async def waiter(controller, evt):
            pass
    async def remind(self, event):
        yield event.plain_result("请回复提前提醒的分钟数")
        @session_waiter(timeout=120)
        async def waiter(controller, evt):
            pass
"""
        readme_text = """## 指令
### 配置管理
- `/设置提醒时间`：设置开课前提醒（回复分钟数，范围 1-120）。
### 管理员
- `/管理课表`：HIDDEN_ADMIN_DETAILS。
- `/关闭提醒`：HIDDEN_DISABLED_DETAILS。
"""
        async def local_thread(operation, *args):
            return operation(*args)

        with TemporaryDirectory() as tmp:
            root = Path(tmp) / self.course.name
            root.mkdir()
            (root / "main.py").write_text(code, encoding="utf-8")
            (root / "README.md").write_text(readme_text, encoding="utf-8")
            adapter_globals = self.plugin._adapter.help_source.__func__.__globals__
            with patch.dict(adapter_globals, {"get_astrbot_plugin_path": lambda: tmp}):
                with patch.object(help_dashboard.asyncio, "timeout", no_io_timeout):
                    with patch.object(help_dashboard.asyncio, "to_thread", local_thread):
                        snap = await self.snapshot()
                        for strategy in ("model", "local"):
                            self.context.generate_text = json.dumps({str(i): {"description": "操作课表。"} for i in range(1, 11)})
                            self.main.request.payload = {
                                "revision": snap["revision"], "provider_id": "chat-test", "offset": 0,
                                "source": self.course.name, "strategy": strategy,
                            }
                            status, draft = await self.plugin.generate_help()
                            self.assertEqual(status, 200)
                            self.assertFalse(draft["listener_candidates"])
                            notes = draft["descriptions"]
                            key = f"command:{self.course.name}:"
                            for name, expected in (("绑定课表", "课表补充 第一周周一 YYYY-MM-DD"), ("设置每日推送", "开启 07:00"), ("设置提醒时间", "范围 1-120")):
                                self.assertIn(expected, notes[key + name])
                            self.assertIn("退出", notes[key + "绑定课表"])
                            self.assertIn("关闭", notes[key + "设置每日推送"])
                            self.assertNotIn(key + "关闭提醒", notes)
                            self.assertNotIn(key + "管理课表", notes)
                        self.assertNotIn("HIDDEN_", self.context.generation_calls[-1]["prompt"])
                        self.assertEqual(self.config.writes, 0)

    @run_without_io
    async def test_generation_uses_selected_model_and_only_public_catalog(self):
        self.config["reviewed_descriptions"] = [{"id": f"plugin:{self.own.name}", "description": self.own.desc}]
        self.plugin._apply_config()
        snap = await self.snapshot()
        self.assertEqual(snap["providers"], [{"id": "chat-test", "model": "Test Model", "source": ""}])
        self.context.generate_text = json.dumps({"1": "能力查询说明", "2": "https://private.example", "999": "不存在"})
        self.main.request.payload = {"revision": snap["revision"], "provider_id": "chat-test", "offset": 0}
        with patch.object(help_dashboard.asyncio, "timeout", no_io_timeout):
            code, drafted = await self.plugin.generate_help()
        self.assertEqual(code, 200)
        self.assertEqual(len(drafted["descriptions"]), 1)
        self.assertIsNone(drafted["next_offset"])
        self.assertFalse((await self.snapshot())["draft"]["published"])
        self.assertEqual(self.config.writes, 0)

        call = self.context.generation_calls[0]
        self.assertEqual(call["chat_provider_id"], "chat-test")
        self.assertEqual(call["contexts"], [])
        self.assertIsNone(call["tools"])
        supplied = {entry["name"] for entry in json.loads(call["prompt"])}
        self.assertIn("本周课表", supplied)
        self.assertIn("lookup_schedule", supplied)
        self.assertNotIn("维护课表", supplied)
        self.assertNotIn("special_update", supplied)
        self.assertNotIn("私有命令", supplied)

    @run_without_io
    async def test_generate_new_public_plugin_across_batches_preserves_published_help(self):
        original = await self.snapshot()
        code, saved = await self.publish(original, labels={self.course.name: "查课表"})
        self.assertEqual(code, 200)
        self.assertNotEqual(original["draft_revision"], saved["draft_revision"])

        weather = star("astrbot_plugin_weather", desc="查询实时天气和预报")
        weather.display_name = "城市天气"
        self.context.stars.append(weather)
        self.handlers.extend(handler(weather, CommandFilter(f"城市天气{i:02d}")) for i in range(12))
        self.config["public_entries"] += [f"plugin:{weather.name}", f"command:{weather.name}:*"]
        self.plugin._apply_config()
        snapshot = await self.snapshot()
        self.assertNotEqual(snapshot["revision"], saved["revision"])
        self.assertEqual(snapshot["draft_revision"], saved["draft_revision"])

        request = {"revision": saved["revision"], "provider_id": "chat-test", "offset": 0, "source": weather.name}
        self.main.request.payload = request
        self.assertEqual((await self.plugin.generate_help())[0], 409)
        request["revision"] = snapshot["revision"]
        self.context.generate_text = json.dumps({"1": {"label": "查天气"}})
        docs = AsyncMock(return_value=(("查看实时天气和未来几天的预报。",), {}))
        results = []
        with patch.object(help_dashboard.asyncio, "timeout", no_io_timeout):
            with patch.object(self.plugin._adapter, "help_documentation", docs):
                for offset in (0, 10):
                    self.main.request.payload = dict(request, offset=offset)
                    code, generated = await self.plugin.generate_help()
                    self.assertEqual(code, 200)
                    results.append(generated)

        self.assertEqual([(r["processed"], r["total"], r["next_offset"]) for r in results], [
            (10, 13, 10), (13, 13, None),
        ])
        self.assertEqual(results[0]["labels"], {weather.name: "查天气"})
        self.assertEqual(results[0]["descriptions"], {
            f"plugin:{weather.name}": "查看实时天气和未来几天的预报。",
        })
        supplied = [row for call in self.context.generation_calls for row in json.loads(call["prompt"])]
        self.assertEqual([row["plugin"] for row in supplied], ["城市天气"] * 13)
        self.assertTrue(all(call.args[0] is weather for call in docs.await_args_list))
        self.assertEqual((await self.snapshot())["draft"], saved["draft"])
        self.assertEqual(self.config.writes, 1)

    @run_without_io
    async def test_scoped_generation_rejects_nonpublic_targets_and_supports_local_mode(self):
        disabled = star("astrbot_plugin_disabled", active=False)
        self.context.stars.append(disabled)
        self.config["public_entries"].append(f"plugin:{disabled.name}")
        self.plugin._apply_config()
        snapshot = await self.snapshot()
        request = {"revision": snapshot["revision"], "provider_id": "", "offset": 0, "strategy": "local"}
        for source in (self.other.name, disabled.name, "missing", "", None, [self.course.name]):
            with self.subTest(source=source):
                self.main.request.payload = dict(request, source=source)
                self.assertEqual((await self.plugin.generate_help())[0], 400)

        self.main.request.payload = dict(request, source=self.course.name)
        code, generated = await self.plugin.generate_help()
        self.assertEqual((code, generated["mode"], generated["total"]), (200, "local", 3))
        self.assertIsNone(generated["next_offset"])
        self.assertEqual(self.context.generation_calls, [])
        self.assertEqual(self.config.writes, 0)

    @run_without_io
    async def test_model_picker_sources_only_expose_source_id_and_public_metadata(self):
        self.context.providers = [
            SimpleNamespace(
                provider_config={"provider_source_id": "硅基", "key": ["private-key"], "api_base": "private-address"},
                meta=lambda: SimpleNamespace(id="硅基/qwen", model="qwen", type="fallback"),
            ),
            SimpleNamespace(
                provider_config={"provider_source_id": "bad\nsource"},
                meta=lambda: SimpleNamespace(id="older-model", model="older", type="openai_chat_completion"),
            ),
        ]
        snap = await self.snapshot()
        self.assertEqual(snap["providers"], [
            {"id": "older-model", "model": "older", "source": "openai_chat_completion"},
            {"id": "硅基/qwen", "model": "qwen", "source": "硅基"},
        ])

    @run_without_io
    async def test_model_timeout_settings_accept_override_and_persist(self):
        initial = await self.snapshot()
        self.assertEqual(initial["draft"]["model_timeout_seconds"], 50)
        for value in (4, 301, 50.5, "50", True):
            self.assertEqual((await self.publish(initial, model_timeout_seconds=value))[0], 400)
        code, saved = await self.publish(initial, model_timeout_seconds=120)
        self.assertEqual(code, 200)
        self.assertEqual(saved["draft"]["model_timeout_seconds"], 120)
        self.assertEqual(self.config["help_pages"]["model_timeout_seconds"], 120)
        seconds = []

        @asynccontextmanager
        async def capture_timeout(value):
            seconds.append(value)
            yield

        payload = {"revision": saved["revision"], "provider_id": "chat-test", "offset": 0}
        with patch.object(help_dashboard.asyncio, "timeout", capture_timeout):
            for extra in ({}, {"model_timeout_seconds": 75}):
                self.main.request.payload = {**payload, **extra}
                self.assertEqual((await self.plugin.generate_help())[0], 200)
        self.assertEqual(seconds, [120, 75])
        self.assertEqual(self.config["help_pages"]["model_timeout_seconds"], 120)

    @run_without_io
    async def test_timeout_shrinks_batch_then_finishes_using_local_data(self):
        self.handlers.extend(handler(self.course, CommandFilter(f"扩展{index:02d}")) for index in range(23))
        snap = await self.snapshot()
        results = []
        failing_model = AsyncMock(side_effect=TimeoutError())
        docs = AsyncMock(return_value=(("通过课表查看学校课程。",), {}))
        requests = {"revision": snap["revision"], "provider_id": "chat-test", "offset": 0, "strategy": "model"}
        with patch.object(help_dashboard.asyncio, "timeout", no_io_timeout):
            with patch.object(self.context, "llm_generate", failing_model):
                with patch.object(self.plugin._adapter, "help_documentation", docs):
                    while requests["offset"] is not None:
                        self.main.request.payload = requests.copy()
                        code, result = await self.plugin.generate_help()
                        self.assertEqual(code, 200)
                        results.append(result)
                        requests.update(offset=result["next_offset"], strategy=result["next_strategy"])

        self.assertEqual([(r["mode"], r["next_strategy"], r["processed"]) for r in results], [
            ("timeout", "small", 10), ("timeout", "local", 14), ("local", "local", 27),
        ])
        self.assertEqual(failing_model.await_count, 2)
        self.assertEqual(results[0]["descriptions"][f"plugin:{self.course.name}"], "通过课表查看学校课程。")
        self.assertEqual(self.config.writes, 0)

    @run_without_io
    async def test_local_draft_needs_no_provider_and_failed_provider_does_not_stop(self):
        snap = await self.snapshot()
        request = {"revision": snap["revision"], "provider_id": "", "offset": 0, "strategy": "local"}
        self.main.request.payload = request
        code, result = await self.plugin.generate_help()
        self.assertEqual((code, result["mode"]), (200, "local"))
        self.assertEqual(self.context.generation_calls, [])
        self.main.request.payload = dict(request, provider_id="chat-test", strategy="model")
        with patch.object(help_dashboard.asyncio, "timeout", no_io_timeout):
            with patch.object(self.context, "llm_generate", AsyncMock(side_effect=ConnectionError("private text"))):
                code, result = await self.plugin.generate_help()
        self.assertEqual((code, result["mode"], result["next_strategy"]), (200, "model_error", "local"))
        self.assertNotIn("private text", str(result))

    def test_background_batch_ticket_is_owner_bound_and_keeps_http_requests_short(self):
        async def run():
            waiting, release = asyncio.Event(), asyncio.Event()

            async def wait_for_model(**kwargs):
                waiting.set()
                await release.wait()
                return SimpleNamespace(completion_text="{}")

            snap = await self.snapshot()
            payload = {"revision": snap["revision"], "provider_id": "chat-test", "offset": 0, "defer": True}
            with patch.object(self.context, "llm_generate", wait_for_model):
                self.main.request.payload = payload
                code, started = await self.plugin.generate_help()
                self.assertEqual(code, 200)
                await asyncio.wait_for(waiting.wait(), 2)
                self.assertEqual((await self.plugin.generate_help())[0], 409)
                self.main.request.payload = started
                self.assertEqual(await self.plugin.generate_help(), (200, {"pending": True}))
                self.main.request.username = "different-admin"
                self.assertEqual((await self.plugin.generate_help())[0], 404)
                self.main.request.username = "dashboard-admin"
                release.set()
                dash = self.plugin._help_dashboard
                await dash.batches[started["ticket"]][1]
                code, finished = await self.plugin.generate_help()
                self.assertEqual(code, 200)
                self.assertFalse(finished["pending"])
                self.assertEqual(finished["result"]["mode"], "model")
                self.assertFalse(dash.generating)

        asyncio.run(run())

    @run_without_io
    async def test_generates_documented_help_for_already_named_plugin(self):
        snap = await self.snapshot()
        self.context.generate_text = json.dumps({
            "2": {"description": "已登记的 AstrBot 插件，用于查看大学课程安排。"},
            "3": {"description": "批量导入课程。"},
            "4": {"description": "用于本周课表的聊天命令。"},
        })
        doc = AsyncMock(return_value=(
            ("用于查看大学课程安排。",),
            {"本周课表": "查看本周课程的时间和上课地点。"},
        ))
        self.main.request.payload = {"revision": snap["revision"], "provider_id": "chat-test", "offset": 0}
        with patch.object(help_dashboard.asyncio, "timeout", no_io_timeout):
            with patch.object(self.plugin._adapter, "help_documentation", doc):
                code, drafted = await self.plugin.generate_help()
        self.assertEqual(code, 200)
        doc.assert_any_await(self.course, {"本周课表"}, True)
        self.assertEqual(len(doc.await_args_list), 2)
        rows = {row["name"]: row for row in json.loads(self.context.generation_calls[-1]["prompt"])}
        self.assertIn("查看本周课程的时间和上课地点。", rows["本周课表"]["documentation"])
        self.assertNotIn("documentation", rows["lookup_schedule"])
        self.assertNotIn("维护课表", rows)
        self.assertNotIn("私有命令", rows)
        self.assertEqual(drafted["descriptions"][f"command:{self.course.name}:本周课表"], "查看本周课程的时间和上课地点。")
        self.assertNotIn(f"tool:{self.course.name}:lookup_schedule", drafted["descriptions"])

    @run_without_io
    async def test_generation_uses_registered_source_and_keeps_listener_candidates_in_editor(self):
        self.course.root_dir_name = self.course.name
        self.handlers[0].handler_name = "schedule"
        self.handlers[1].handler_name = "admin_schedule"
        listener = handler(self.course, EventMessageTypeFilter(MessageType.GROUP_MESSAGE))
        listener.handler_name = "listen"
        self.handlers.append(listener)

        async def local_thread(operation, *args):
            return operation(*args)

        with TemporaryDirectory() as tmp:
            root = Path(tmp) / self.course.name
            root.mkdir()
            (root / "main.py").write_text(
                """
class Plugin:
    async def schedule(self, event):
        '查看本周课程和上课地点。'
        return event.image_result(self.unrelated_path)

    async def admin_schedule(self, event):
        'HIDDEN_ADMIN_DETAILS'

    async def listen(self, event):
        msg = event.get_message_str().strip()
        if msg == "课表速查":
            return event.plain_result("课程安排")
""",
                encoding="utf-8",
            )
            snap = await self.snapshot()
            self.main.request.payload = {"revision": snap["revision"], "provider_id": "chat-test", "offset": 0}
            self.context.generate_text = "{}"
            adapter_globals = self.plugin._adapter.help_source.__func__.__globals__
            with patch.dict(adapter_globals, {"get_astrbot_plugin_path": lambda: tmp}):
                with patch.object(help_dashboard.asyncio, "timeout", no_io_timeout):
                    with patch.object(help_dashboard.asyncio, "to_thread", local_thread):
                        code, drafted = await self.plugin.generate_help()
        self.assertEqual(code, 200)
        prompt = self.context.generation_calls[-1]["prompt"]
        rows = {row["name"]: row for row in json.loads(prompt)}
        self.assertNotIn("HIDDEN_ADMIN_DETAILS", prompt)
        self.assertNotIn("unrelated_path", prompt)
        self.assertNotIn("课表速查", prompt)
        self.assertEqual(rows["本周课表"]["source_notes"], ["查看本周课程和上课地点。"])
        self.assertEqual(rows["本周课表"]["message_types"], ["图片"])
        self.assertEqual(drafted["descriptions"][f"command:{self.course.name}:本周课表"], "查看本周课程和上课地点。")
        self.assertEqual(drafted["listener_candidates"], {
            self.course.name: [{"text": "课表速查", "match": "完整匹配", "scope": "group"}],
        })

    @run_without_io
    async def test_scoped_help_finds_documented_subcommands_from_registered_custom_filter(self):
        self.course.root_dir_name = self.course.name
        custom_class = type("InputFilter", (CustomFilter,), {"__module__": self.course.module_path})
        listener = handler(self.course, custom_class())
        listener.handler_name = "listen"
        self.handlers.append(listener)
        self.config["public_entries"] = [f"plugin:{self.course.name}"]
        self.plugin._apply_config()
        code = """
def parts(event):
    return event.get_message_str().strip().removeprefix("/").split(maxsplit=1)

class InputFilter(filter.CustomFilter):
    def filter(self, event, cfg):
        return bool(event.is_at_or_wake_command) and event.get_platform_name() == "aiocqhttp" and parts(event)[:1] == ["卫戍"]

class Plugin:
    @filter.custom_filter(InputFilter, False)
    async def listen(self, event):
        raise AssertionError("The third-party handler must not execute")
"""
        readme = """
## 指令
| 指令 | 用途 |
| --- | --- |
| `/卫戍 查询` | 查看赛季统计 |
| `/卫戍 战绩 [场数]` | 查看最近的战绩 |
| `/卫戍 绑定` / `/卫戍 解绑` | 操作自己的账号 |
| `/卫戍 周报 开` / `关` | 仅群管理可更改 |
| `/卫戍 日报 开` | 仅群管理员可更改 |
| `/卫戍 禁用` / `/卫戍 启用` | 切换 |
| `/卫戍 用户` / `/卫戍 查` / `/卫戍 查统计` / `/卫戍 诊断` | 私聊 |
| `/卫戍 测试` | admin-only |
| `/其他 公开` | 无关入口 |
| `/卫戍 假条目 | 单引号不成对 |
"""
        async def local_thread(operation, *args):
            return operation(*args)

        with TemporaryDirectory() as tmp:
            root = Path(tmp) / self.course.name
            root.mkdir()
            source = root / "main.py"
            source.write_text(code, encoding="utf-8")
            (root / "README.md").write_text(readme, encoding="utf-8")
            adapter_globals = self.plugin._adapter.help_source.__func__.__globals__
            with patch.dict(adapter_globals, {"get_astrbot_plugin_path": lambda: tmp}):
                with patch.object(help_dashboard.asyncio, "to_thread", local_thread):
                    snap = await self.snapshot()
                    self.main.request.payload = {
                        "revision": snap["revision"], "provider_id": "", "offset": 0,
                        "source": self.course.name, "strategy": "local",
                    }
                    status, draft = await self.plugin.generate_help()
                    self.assertEqual(status, 200)
                    candidates = draft["listener_candidates"][self.course.name]
                    self.assertEqual([row["text"] for row in candidates], [
                        "/卫戍", "/卫戍 查询", "/卫戍 战绩", "/卫戍 绑定", "/卫戍 解绑",
                    ])
                    self.assertTrue(all(row["scope"] == "group" for row in candidates))
                    self.assertEqual(candidates[2]["description"], "查看最近的战绩")
                    self.assertEqual([row["kind"] for row in snap["groups"][0]["entries"]], ["plugin"])
                    self.assertFalse((await self.snapshot())["draft"]["usage_notes"])

                    for unsafe in (code.replace("and parts", "or parts"), code.replace(
                        'and parts', 'and event.is_admin() and parts',
                    )):
                        source.write_text(unsafe, encoding="utf-8")
                        _, draft = await self.plugin.generate_help()
                        self.assertEqual(draft["listener_candidates"], {})
        self.assertEqual(self.config.writes, 0)

    @run_without_io
    async def test_publish_confirmed_listener_usage_only_in_selected_scope(self):
        snap = await self.snapshot()
        self.assertEqual(snap["version"], project_module("core.config").VERSION)
        note = {self.course.name: {"scope": "group", "text": "/速查 — 查看本周课程。"}}
        code, saved = await self.publish(snap, usage_notes=note)
        self.assertEqual(code, 200)
        self.assertEqual(saved["draft"]["usage_notes"], note)

        for group in (True, False):
            event = Event(group=group)
            event.message_str = "虚断帮助 大学课表"
            text = (await anext(self.plugin.send_public_help(event))).text
            self.assertEqual("/速查" in text, group)

        self.config["public_entries"].remove(f"plugin:{self.course.name}")
        self.plugin._apply_config()
        event = Event(group=True)
        event.message_str = "虚断帮助 大学课表"
        self.assertNotIn("/速查", (await anext(self.plugin.send_public_help(event))).text)
        self.assertEqual((await self.publish(await self.snapshot(), usage_notes=note))[0], 400)

    def test_discards_screenshot_templates_but_keeps_meaningful_details(self):
        cases = (
            ("聊天命令,名称为「同步分数」。", "同步分数"),
            ("聊天命令,用于听贝斯。", "听贝斯"),
            ("聊天命令，用于查看本地猜歌排行榜。", "本地猜歌排行榜"),
            ("聊天命令,用于参与猜歌。", "猜歌"),
            ("多类型消息发送插件中的聊天命令。", "music"),
            ("聊天命令,用于触发多类型消息发送中的对应功能。", "rps"),
        )
        for note, name in cases:
            self.assertEqual(help_pages.help_note(note, name), "")
        self.assertEqual(help_pages.help_note("聊天命令，随机播放一首钢琴曲。", "听钢琴"), "随机播放一首钢琴曲。")
        self.assertEqual(help_pages.help_note("查看所有游戏模式的正确率排名。", "查看统计"), "查看所有游戏模式的正确率排名。")

    @run_without_io
    async def test_existing_help_page_removes_boilerplate_without_regenerating(self):
        self.config["help_pages"] = {
            "published": True,
            "descriptions": {
                f"plugin:{self.course.name}": "已登记的 AstrBot 插件，用于查看大学课程安排。",
                f"command:{self.course.name}:本周课表": "与本周课表相关的聊天命令。",
            },
        }
        self.plugin._apply_config()
        event = Event(group=True)
        event.message_str = "功能帮助 大学课表"
        result = await anext(self.plugin.send_public_help(event))
        self.assertIn("用于查看大学课程安排。", result.text)
        self.assertIn("聊天命令\n• 本周课表\n", result.text)
        self.assertNotIn("已登记", result.text)
        self.assertNotIn("相关", result.text)
        self.assertNotIn("本周课表 —", result.text)
        snap = await self.snapshot()
        self.assertNotIn(f"command:{self.course.name}:本周课表", snap["draft"]["descriptions"])

    @run_without_io
    async def test_group_prefix_gate_private_mentions_and_saved_opt_out(self):
        self.config.pop("require_wake_prefix")
        self.plugin._apply_config()
        snap = await self.snapshot()
        self.assertIs(snap["draft"]["require_wake_prefix"], True)
        self.assertEqual((await self.publish(snap, require_wake_prefix=0))[0], 400)
        code, saved = await self.publish(snap, image_output=False)
        self.assertEqual(code, 200)
        self.assertTrue(self.config["require_wake_prefix"])
        self.context.config["wake_prefix"] = ["/", "!", "!!"]
        gate = self.decorators.message_filters["send_public_help"]

        for group, text, awake, consumed, original, expect in (
            (True, "虚断菜单", False, "", "", False),
            (True, "虚断帮助 1", False, "", "", False),
            (True, "虚断菜单 2", False, "", "", False),
            (True, "虚断菜单", True, "", "", True),  # @ bot
            (False, "虚断菜单", False, "", "", True),
            (False, "虚断帮助 1", False, "", "", True),
            (True, "虚断菜单", True, "!", "", True),
            (True, "虚断菜单", True, "", "/虚断菜单", True),
            (True, "!!虚断菜单", False, "", "", True),
            (True, "?虚断菜单", False, "", "", False),
            (True, "虚断菜单更多", True, "/", "", False),
        ):
            with self.subTest(text=text, group=group, awake=awake, consumed=consumed):
                event = Event(group=group)
                event.message_str = text
                event.message_obj = SimpleNamespace(message_str=original or text)
                event.is_at_or_wake_command = awake
                event.is_wake = True  # Passive wake is insufficient.
                if consumed:
                    event.set_extra("_consumed_wake_prefix", consumed)
                self.assertEqual(gate.filter(event, self.context.config), expect)
                result = [r async for r in self.plugin.send_public_help(event)]
                self.assertEqual(bool(result), expect)
                self.assertEqual(event.is_stopped(), expect)
                if expect and (consumed or original or text.startswith("!!")):
                    self.assertIn((consumed or original[:1] or "!!") + "虚断帮助", result[0].text)
                self.assertEqual(event.message_str, text)

        event = Event(group=True)
        event.message_str = "虚断菜单"
        event.is_at_or_wake_command = True
        event.get_self_id = lambda: "42"
        event.get_messages = lambda: [SimpleNamespace(qq="17")]
        self.assertFalse(gate.filter(event, {"wake_prefix": [""]}))
        event.get_messages = lambda: [SimpleNamespace(qq=42)]
        self.assertTrue(gate.filter(event, {"wake_prefix": [""]}))

        self.config.fail = True
        self.assertEqual((await self.publish(saved, require_wake_prefix=False))[0], 500)
        self.assertTrue(self.config["require_wake_prefix"])
        self.config.fail = False
        code, updated = await self.publish(saved, require_wake_prefix=False)
        self.assertEqual(code, 200)
        self.assertFalse(updated["draft"]["require_wake_prefix"])
        self.assertEqual((await self.publish(updated))[0], 200)
        self.assertFalse(self.config["require_wake_prefix"])
        event = Event(group=True)
        event.message_str = "虚断菜单"
        self.assertTrue(gate.filter(event, self.context.config))
        self.assertTrue([r async for r in self.plugin.send_public_help(event)])

    @run_without_io
    async def test_config_and_registry_aliases_are_review_only_and_filtered(self):
        self.course.config = {
            "command_aliases": {"本周课表": "查课、周课表", "维护课表": "不可见别名"},
            "custom_commands": [{"command": "选课", "reply": "PRIVATE_REPLY"},
                                {"trigger": "停用项", "enabled": False}],
            "trigger_words": ["今日日程", "token", "admin only", "https://private.test", "123456789"],
            "api_key": "DO_NOT_COPY", "output": {"command": "PRIVATE_TEMPLATE"},
            "command_settings": {"search_command": "自选查询", "admin_cmd": "不可见"},
            "trigger": {"publish_cron": "每周", "password": "不可见"},
            "commands": {"查询学分": "PRIVATE_BODY"},
        }
        self.handlers[0].event_filters[0].alias.update({"周课表", "课表速览"})
        self.handlers[1].event_filters[0].alias.add("维护别名")
        self.other.config = {"commands": ["未公开入口"]}
        snap = await self.snapshot()
        for strategy in ("model", "local"):
            self.main.request.payload = {
                "revision": snap["revision"], "provider_id": "chat-test", "offset": 0, "strategy": strategy,
            }
            with patch.object(help_dashboard.asyncio, "timeout", no_io_timeout):
                code, result = await self.plugin.generate_help()
            self.assertEqual(code, 200)
            rows = result["listener_candidates"][self.course.name]
            self.assertCountEqual([row["text"] for row in rows], ["查课", "周课表", "选课", "今日日程", "课表速览", "自选查询", "查询学分"])
            self.assertNotIn(self.other.name, result["listener_candidates"])
            self.assertNotIn("查课", self.context.generation_calls[-1]["prompt"])
            self.assertNotIn("DO_NOT_COPY", str(result) + str(self.context.generation_calls))
        self.course.config["trigger_words"] = ["自定义最新"]
        self.main.request.payload.update(source=self.course.name)
        _, fresh = await self.plugin.generate_help()
        self.assertIn("自定义最新", str(fresh))
        self.assertNotIn("今日日程", str(fresh))
        self.assertEqual(self.config.writes, 0)
        self.config["public_entries"].remove(f"plugin:{self.course.name}")
        self.plugin._apply_config()
        self.main.request.payload.update(revision=(await self.snapshot())["revision"])
        self.assertFalse((await self.plugin.generate_help())[1]["listener_candidates"])

    @run_without_io
    async def test_nested_settings_reach_the_draft_and_refresh_without_model_disclosure(self):
        class Config(dict):
            schema = {"feature": {"type": "object", "items": {
                "phrase": {"type": "string", "description": "自定义指令", "default": "旧默认"},
                "secret_trigger": {"type": "string", "description": "触发词", "invisible": True},
                "rules": {"type": "template_list"},
            }}}

        self.own.config = Config(manual_capabilities=[{"command_name": "未公开手工项"}])
        settings = Config(feature={
            "phrase": "实际查询词",
            "secret_trigger": "隐私字段",
            "more": {"routes": {"triggerKeywords": ["天气查询", "周末天气", "天气指令"], "lookup_command": "/查分"}},
            "rules": [{"trigger_words": "查课、查时间"}, {"enabled": False, "command": "停用项"}],
            "response": {"command": "回复正文"},
            "blacklist": {"triggers": "黑名单词"},
        })
        self.course.star_cls = SimpleNamespace(_config=settings)
        snap = await self.snapshot()
        for strategy in ("model", "local"):
            self.main.request.payload = {
                "revision": snap["revision"], "provider_id": "chat-test", "offset": 0,
                "strategy": strategy, "source": self.course.name,
            }
            with patch.object(help_dashboard.asyncio, "timeout", no_io_timeout):
                code, result = await self.plugin.generate_help()
            self.assertEqual(code, 200)
            words = {row["text"] for row in result["generated_commands"][self.course.name]}
            self.assertEqual(words, {"实际查询词", "天气查询", "周末天气", "天气指令", "/查分", "查课", "查时间"})
            self.assertNotIn("天气查询", self.context.generation_calls[-1]["prompt"])
            self.assertEqual(self.config.writes, 0)
        settings["feature"].clear()
        _, fresh = await self.plugin.generate_help()
        self.assertEqual(fresh["generated_commands"], {self.course.name: []})

    @run_without_io
    async def test_generated_alias_without_overview_tracks_command_visibility(self):
        self.config["public_entries"] = [f"command:{self.course.name}:本周课表"]
        self.plugin._apply_config()
        self.course.config = {"trigger_keywords": ["未公开触发词"], "command_aliases": {"本周课表": "查本周"}}
        self.handlers[0].event_filters[0].alias.add("周安排")
        snap = await self.snapshot()
        self.main.request.payload = {
            "revision": snap["revision"], "provider_id": "", "strategy": "local",
            "offset": 0, "source": self.course.name,
        }
        _, result = await self.plugin.generate_help()
        additions = result["generated_commands"]
        self.assertCountEqual([row["text"] for row in additions[self.course.name]], ["查本周", "周安排"])
        self.assertEqual((await self.publish(snap, generated_commands=additions))[0], 200)
        event = Event(group=True)
        event.message_str = "虚断帮助 大学课表"
        text = (await anext(self.plugin.send_public_help(event))).text
        self.assertIn("查本周", text)
        self.assertNotIn("未公开触发词", text)
        self.handlers[0].enabled = False
        self.assertNotIn("查本周", (await anext(self.plugin.send_public_help(event))).text)

    @run_without_io
    async def test_command_layout_merges_config_aliases_and_keeps_original_ids(self):
        source = self.course.name
        self.handlers.extend([
            handler(self.course, CommandFilter("motd"), desc="查询默认服务器"),
            handler(self.course, CommandFilter("motdb"), desc="基岩版查询"),
        ])
        self.course.config = {
            "motd_trigger_words": ["mc"],
            "custom_commands": [{"command": "motd", "aliases": ["查服"]}, "查游戏"],
        }
        snap = await self.snapshot()
        self.main.request.payload = {
            "revision": snap["revision"], "provider_id": "", "strategy": "local",
            "offset": 0, "source": source,
        }
        _, result = await self.plugin.generate_help()
        additions = result["generated_commands"]
        self.assertEqual({row["text"]: row["target"] for row in additions[source]},
                         {"mc": "motd", "查服": "motd", "查游戏": ""})
        main = f"command:{source}:motd"
        custom = f"configured:{source}:查游戏"
        layout = {source: [
            {"id": main, "name": "服务器"},
            {"id": custom, "name": "游戏查询", "merge": "motd"},
            {"id": f"configured:{source}:mc"},
            {"id": f"command:{source}:motdb", "merge": "motd"},
            {"id": f"configured:{source}:查服", "merge": ""},
        ]}
        code, saved = await self.publish(snap, generated_commands=additions, command_layout=layout,
                                         descriptions={main: "查询默认服务器"})
        self.assertEqual(code, 200)
        self.plugin._apply_config()
        self.assertEqual((await self.snapshot())["draft"]["command_layout"], layout)
        groups = await self.plugin.catalog.help_groups(Event(group=True))
        match = help_pages.HelpMatch("help", "大学课表", "虚断帮助")
        for image in (False, True):
            page = help_pages.help_page(groups, self.plugin._help, match, group_chat=True, image_mode=image)
            self.assertIn("• 服务器 / 游戏查询 / mc / motdb — 查询默认服务器", page.body)
            self.assertNotIn("• mc", page.body)
            self.assertLess(page.body.index("• 服务器"), page.body.index("• 查服"))
            self.assertLess(page.body.index("• 查服"), page.body.index("• 本周课表"))
        # Saving from an older client preserves the ordering and the original IDs.
        _, saved = await self.publish(saved, deleted_commands=[main])
        self.assertEqual(saved["draft"]["command_layout"], layout)
        text = help_pages.help_page(groups, self.plugin._help, match).body
        for word in ("服务器", "查服", "游戏查询", "motdb", "mc"):
            self.assertNotIn(word, text)
        _, restored = await self.publish(saved, deleted_commands=[])
        self.assertEqual(restored["draft"]["generated_commands"], additions)
        self.assertIn("服务器 / 游戏查询 / mc / motdb", help_pages.help_page(groups, self.plugin._help, match).body)
        self.assertEqual(self.handlers[-2].event_filters[0].command_name, "motd")

    @run_without_io
    async def test_display_mapping_cannot_bypass_scope_or_original_command(self):
        source = self.course.name
        self.handlers.append(handler(self.course, CommandFilter("另一课表")))
        additions = {source: [
            {"text": "本群", "scope": "group", "target": ""},
            {"text": "映射", "scope": "all", "target": "另一课表"},
        ]}
        layout = {source: [{"id": f"configured:{source}:{row['text']}", "merge": "本周课表"}
                           for row in additions[source]]}
        code, _ = await self.publish(await self.snapshot(), generated_commands=additions, command_layout=layout)
        self.assertEqual(code, 200)
        groups = await self.plugin.catalog.help_groups(Event(group=True))
        match = help_pages.HelpMatch("help", "大学课表", "虚断帮助")
        self.assertIn("本周课表 / 本群 / 映射", help_pages.help_page(groups, self.plugin._help, match, group_chat=True).body)
        private = help_pages.help_page(groups, self.plugin._help, match).body
        self.assertNotIn("本群", private)
        self.assertIn("本周课表 / 映射", private)
        self.handlers[-1].enabled = False
        groups = await self.plugin.catalog.help_groups(Event(group=True))
        self.assertNotIn("映射", help_pages.help_page(groups, self.plugin._help, match, group_chat=True).body)
        self.assertEqual((await self.snapshot())["draft"]["command_layout"][source], layout[source][:1])

    @run_without_io
    async def test_many_merged_aliases_are_not_truncated_by_pagination(self):
        source = self.course.name
        words = [f"自定义查询命令第{i:03}个" for i in range(100)]
        rows = [{"text": word, "scope": "all", "target": "本周课表"} for word in words]
        code, _ = await self.publish(await self.snapshot(), generated_commands={source: rows})
        self.assertEqual(code, 200)
        groups = await self.plugin.catalog.help_groups(Event(group=True))
        for image in (False, True):
            def page(n):
                match = help_pages.HelpMatch("help", f"大学课表 {n}", "虚断帮助")
                return help_pages.help_page(groups, self.plugin._help, match, image_mode=image)
            body = "\n".join(page(n).body for n in range(1, page(1).pages + 1))
            self.assertTrue(all(body.count(word) == 1 for word in words))
            self.assertIn("查询此周的课程安排", body)

    @run_without_io
    async def test_reject_invalid_command_layout(self):
        self.handlers.append(handler(self.course, CommandFilter("另一课表")))
        snap = await self.snapshot()
        source = self.course.name
        key = f"command:{source}:本周课表"
        for rows in (
            [{"id": key, "merge": "本周课表"}],
            [{"id": key, "merge": "维护课表"}],
            [{"id": key, "merge": "另一课表"}, {"id": f"command:{source}:另一课表", "merge": "本周课表"}],
            [{"id": key, "name": "https://example.com"}],
            [{"id": key, "name": "a" * 49}],
            [{"id": key}, {"id": key}],
            [{"id": f"command:{self.other.name}:私有命令"}],
            [{"id": f"configured:{source}:过期"}],
            [{"id": f"plugin:{source}"}],
        ):
            with self.subTest(rows=rows):
                self.assertEqual((await self.publish(snap, command_layout={source: rows}))[0], 400)
        self.assertEqual(self.config.writes, 0)

    @run_without_io
    async def test_delete_restore_registered_and_generated_commands_survives_reload(self):
        self.course.config = {"custom_commands": ["看课表", "查日程"], "command_aliases": {"本周课表": "本周别名"}}
        snap = await self.snapshot()
        self.main.request.payload = {
            "revision": snap["revision"], "provider_id": "", "strategy": "local",
            "offset": 0, "source": self.course.name,
        }
        _, result = await self.plugin.generate_help()
        additions = result["generated_commands"]
        remove = [f"command:{self.course.name}:本周课表", f"configured:{self.course.name}:查日程"]
        code, saved = await self.publish(snap, generated_commands=additions, deleted_commands=remove)
        self.assertEqual(code, 200)
        self.plugin._apply_config()
        self.assertEqual(saved["draft"]["deleted_commands"], remove)
        event = Event(group=True)
        event.message_str = "虚断帮助 大学课表"
        text = (await anext(self.plugin.send_public_help(event))).text
        self.assertIn("看课表", text)
        for word in ("查日程", "本周课表", "本周别名"):
            self.assertNotIn(word, text)
        groups = await self.plugin.catalog.help_groups(event)
        page = help_pages.help_page(groups, self.plugin._help, help_pages.HelpMatch("help", "大学课表", "虚断帮助"),
                                    group_chat=True, image_mode=True)
        self.assertIn("看课表", page.body)
        self.assertNotIn("本周别名", page.body)
        self.assertTrue(self.handlers[0].enabled)
        self.assertIn("本周课表", [e.name for g in groups for e in g.entries])
        # A legacy editor omitting both new fields must preserve the decision.
        _, saved = await self.publish(saved)
        self.assertEqual(saved["draft"]["deleted_commands"], remove)
        code, restored = await self.publish(saved, deleted_commands=[])
        self.assertEqual(code, 200)
        text = (await anext(self.plugin.send_public_help(event))).text
        self.assertIn("本周别名", text)
        self.assertIn("查日程", text)
        self.assertIn("本周课表", text)
        self.assertFalse(restored["draft"]["deleted_commands"])

    @run_without_io
    async def test_reject_invalid_or_foreign_command_edits(self):
        snap = await self.snapshot()
        for key in [f"plugin:{self.course.name}", f"tool:{self.course.name}:lookup_schedule",
                    f"command:{self.course.name}:维护课表", "configured:missing:伪造", 1]:
            self.assertEqual((await self.publish(snap, deleted_commands=[key]))[0], 400)
        for source, text, target in [(self.course.name, "新用法", "维护课表"), (self.other.name, "伪造", ""),
                                     (self.course.name, "https://example.com", ""), (self.course.name, "admin", "")]:
            rows = {source: [{"text": text, "target": target, "scope": "all"}]}
            self.assertEqual((await self.publish(snap, generated_commands=rows))[0], 400)
        self.assertEqual(self.config.writes, 0)

    @run_without_io
    async def test_inline_dice_examples_use_live_prefixes_and_publish(self):
        self.course.root_dir_name = self.course.name
        self.course.config = {"command_prefixes": "骰子\n.\n！\n。\n/\n!\n.\nhttps://bad.example"}
        listener = handler(self.course, EventMessageTypeFilter(MessageType.GROUP_MESSAGE))
        listener.handler_name = "identify_command"
        self.handlers.append(listener)

        async def local_thread(operation, *args):
            return operation(*args)

        with TemporaryDirectory() as tmp:
            root = Path(tmp) / self.course.name
            (root / "component").mkdir(parents=True)
            (root / "README.md").write_text(
                "# TRPGdice-Complete\n**当前版本：v2.3.3**\n为 Astrbot 设计的 TRPG 骰子插件，提供掷骰。\n"
                "### 快速使用示例\n#### 基本掷骰\n`.dicehelp`\n```text\n.r\n.ra侦查50\n.pc list\n```\n"
                "```sh\n.runbad\n```\n#### 群组控制\n`.bot off`\n`.hidden`\n",
                encoding="utf-8",
            )
            (root / "component" / "config.default.yaml").write_text(
                "output:\n  help:\n    dice: |\n      .ra <技能> : 技能检定，例如 .ra侦查50。\n"
                "      .r [骰式] : 投掷数值骰。\n      .bot quit : 管理员退群。\n"
                "  setting:\n    token: |\n      .private : OTHER_DATA\n", encoding="utf-8",
            )
            (root / "component" / "config.yaml").write_text("output:\n  help:\n    dice: |\n      .bad : PRIVATE", encoding="utf-8")
            adapter_globals = self.plugin._adapter.help_source.__func__.__globals__
            with patch.dict(adapter_globals, {"get_astrbot_plugin_path": lambda: tmp}), patch.object(
                help_dashboard.asyncio, "to_thread", local_thread,
            ):
                snap = await self.snapshot()
                self.main.request.payload = {
                    "revision": snap["revision"], "provider_id": "", "offset": 0,
                    "source": self.course.name, "strategy": "local",
                }
                code, result = await self.plugin.generate_help()
                self.assertEqual(code, 200)
                rows = {row["text"]: row for row in result["listener_candidates"][self.course.name]}
                self.assertEqual(set(rows), {"骰子 dicehelp", "骰子 r", "骰子 ra侦查50", "骰子 pc list", "骰子 ra"})
                self.assertIn("技能检定", rows["骰子 ra侦查50"]["description"])
                self.assertEqual(rows["骰子 r"]["variants"], ["骰子 r", ".r", "！r", "。r", "/r", "!r"])
                self.course.config["command_prefixes"] = ""
                self.assertFalse((await self.plugin.generate_help())[1]["listener_candidates"])
                lines = ".r — 掷骰\n！ra侦查50\n。pc list\n骰子 dicehelp\n!r"
                usage = {self.course.name: {"scope": "all", "text": lines}}
                code, saved = await self.publish(snap, usage_notes=usage)
                self.assertEqual(code, 200)
                self.assertEqual(saved["draft"]["usage_notes"], usage)
                for bad in ("../path", ".admin", "!token", "https://private.test", ".bot/foo"):
                    self.assertIsNone(help_pages.usage_notes({self.course.name: {"scope": "all", "text": bad}}))

    @run_without_io
    async def test_publication_and_chat_trigger_recheck_session_permissions(self):
        event = Event(group=True)
        event.message_str = "虚断菜单"
        filter_ = self.decorators.message_filters["send_public_help"]
        self.assertFalse(filter_.filter(event, {}))

        snap = await self.snapshot()
        code, saved = await self.publish(snap)
        self.assertEqual(code, 200)
        self.assertTrue(saved["draft"]["published"])
        self.assertTrue(filter_.filter(event, {}))

        result = [r async for r in self.plugin.send_public_help(event)]
        self.assertEqual(len(result), 1)
        self.assertFalse(result[0].markdown)
        self.assertTrue(event.is_stopped())
        self.assertIn("虚断功能指南", result[0].text)
        self.assertIn("大学课表", result[0].text)

        event.message_str = f"虚断帮助 {self.course.name}"
        result = [r async for r in self.plugin.send_public_help(event)]
        self.assertIn("本周课表", result[0].text)
        self.assertIn("查询此周的课程安排", result[0].text)
        self.assertIn("模型工具\n• lookup_schedule", result[0].text)
        self.assertNotIn("维护课表", result[0].text)
        self.assertNotIn("special_update", result[0].text)

        self.prefs.disabled[event.unified_msg_origin] = [self.course.name]
        result = [r async for r in self.plugin.send_public_help(event)]
        self.assertNotIn("本周课表", result[0].text)

        self.prefs.disabled.clear()
        self.config["public_entries"] += [f"exclude:{self.course.name}"]
        self.plugin._apply_config()
        result = [r async for r in self.plugin.send_public_help(event)]
        self.assertNotIn("本周课表", result[0].text)

        event.message_str = "虚断菜单帮我写代码"
        self.assertFalse(filter_.filter(event, {}))
        self.assertEqual([r async for r in self.plugin.send_public_help(event)], [])

    @run_without_io
    async def test_help_reply_runs_output_decoration_before_stopping_handlers(self):
        snap = await self.snapshot()
        self.assertEqual((await self.publish(snap))[0], 200)

        for trigger, expected in (("虚断菜单", "大学课表"), ("虚断帮助 大学课表", "本周课表")):
            with self.subTest(trigger=trigger):
                event = Event(group=True)
                event.message_str = trigger
                replies = self.plugin.send_public_help(event)
                result = await anext(replies)
                event.set_result(result)
                # AstrBot checks the stop flag before entering decoration and sending.
                self.assertFalse(event.is_stopped())
                self.assertIn(expected, result.text)

                # AstrBot clears the result after sending, before resuming the handler.
                event.set_result(None)
                with self.assertRaises(StopAsyncIteration):
                    await anext(replies)
                self.assertTrue(event.is_stopped())

    @run_without_io
    async def test_image_output_persists_strict_bool_and_legacy_omission_preserves_value(self):
        snap = await self.snapshot()
        self.assertTrue(snap["draft"]["image_output"])
        self.config["help_pages"] = {"image_output": False}
        self.plugin._apply_config()
        snap = await self.snapshot()
        self.assertFalse(snap["draft"]["image_output"])

        code, saved = await self.publish(snap, image_output=False)
        self.assertEqual(code, 200)
        self.assertIs(saved["draft"]["image_output"], False)
        self.assertIs(self.config["help_pages"]["image_output"], False)

        snap = await self.snapshot()
        self.main.request.payload = {"revision": snap["revision"], "draft": {
            "title": "功能", "provider_id": "", "descriptions": {},
            "list_triggers": ["菜单"], "help_triggers": ["帮助"],
        }}
        code, legacy_saved = await self.plugin.publish_help()
        self.assertEqual(code, 200)
        self.assertIs(legacy_saved["draft"]["image_output"], False)

        snap = await self.snapshot()
        self.assertEqual((await self.publish(snap, image_output=1))[0], 400)

    @run_without_io
    async def test_image_reply_uses_chain_result_and_reauthorizes_after_render(self):
        snap = await self.snapshot()
        self.assertEqual((await self.publish(snap, image_output=True))[0], 200)
        event = Event(group=True)
        event.message_str = "虚断菜单"
        with patch.object(self.main.asyncio, "to_thread", AsyncMock(return_value=b"png")):
            replies = self.plugin.send_public_help(event)
            result = await anext(replies)
            self.assertEqual(result.chain[0].data, b"png")
            event.set_result(result)
            self.assertFalse(event.is_stopped())
            event.set_result(None)
            with self.assertRaises(StopAsyncIteration):
                await anext(replies)
            self.assertTrue(event.is_stopped())

        event = Event(group=True)
        event.message_str = "虚断菜单"
        groups = await self.plugin.catalog.help_groups(event)
        with patch.object(self.main.asyncio, "to_thread", AsyncMock(side_effect=RuntimeError("render failed"))):
            with patch.object(self.plugin.catalog, "help_groups", AsyncMock(side_effect=[groups, None])):
                replies = self.plugin.send_public_help(event)
                with self.assertRaises(StopAsyncIteration):
                    await anext(replies)

    @run_without_io
    async def test_help_image_render_error_yields_same_page_as_text(self):
        snap = await self.snapshot()
        self.assertEqual((await self.publish(snap, image_output=True))[0], 200)
        event = Event(group=True)
        event.message_str = "虚断帮助 大学课表"
        draft = self.plugin._help
        match = help_pages.trigger_match(event.message_str, draft)
        groups = await self.plugin.catalog.help_groups(event)
        page = help_pages.help_page(groups, draft, match, image_mode=True, group_chat=True)
        with patch.object(self.main.asyncio, "to_thread", AsyncMock(side_effect=OSError("font not found"))):
            replies = [result async for result in self.plugin.send_public_help(event)]
        self.assertEqual(len(replies), 1)
        self.assertEqual(replies[0].text, page.text)
        self.assertFalse(replies[0].markdown)
        self.assertTrue(event.is_stopped())

    @run_without_io
    async def test_write_and_generation_validate_draft_and_revision(self):
        snap = await self.snapshot()
        for triggers in ([], ["/帮助"], ["字" * 49], ["帮助"] * 21, [None]):
            with self.subTest(triggers=triggers):
                self.assertEqual((await self.publish(snap, help_triggers=triggers))[0], 400)
        self.assertEqual((await self.publish(snap, descriptions={"command:private:secret": "填入说明"}))[0], 400)
        self.assertEqual((await self.publish(snap, descriptions={
            f"plugin:{self.course.name}": "https://private.example",
        }))[0], 400)
        self.assertEqual(self.config.writes, 0)

        self.main.request.payload = {"revision": snap["revision"], "provider_id": "absent", "offset": 0}
        self.assertEqual((await self.plugin.generate_help())[0], 400)
        self.assertEqual(self.context.generation_calls, [])
        self.config["public_entries"] += [f"exclude:{self.course.name}"]
        self.plugin._apply_config()
        self.assertEqual((await self.publish(snap))[0], 409)
        self.main.request.username = None
        self.assertEqual((await self.plugin.get_help())[0], 401)
        self.assertEqual((await self.plugin.generate_help())[0], 401)

    @run_without_io
    async def test_publish_shared_aliases_and_route_list_and_help(self):
        snap = await self.snapshot()
        code, saved = await self.publish(
            snap, list_triggers=["帮助", "菜单", "Menu", "menu"],
            help_triggers=["帮助", "指令帮助"],
        )
        self.assertEqual(code, 200)
        self.assertEqual(saved["draft"]["list_triggers"], ["帮助", "菜单", "Menu"])
        self.assertEqual(saved["draft"]["help_triggers"], ["帮助", "指令帮助"])
        self.assertEqual(self.config["help_pages"]["list_triggers"], ["帮助", "菜单", "Menu"])
        course_index = next(
            index for index, group in enumerate(saved["groups"], 1) if group["source"] == self.course.name
        )
        cases = (
            ("帮助", "虚断功能指南"),
            ("帮助", "翻页：帮助 第<页码>页"),
            ("菜单", "翻页：菜单 <页码>"),
            ("MENU", "虚断功能指南"),
            ("帮助 大学课表", "大学课表 · 指令帮助"),
            (f"帮助 {course_index}", "大学课表 · 指令帮助"),
            (f"指令帮助 {course_index}", f"翻页：指令帮助 {course_index} <页码>"),
            ("帮助 第2页", "没有第 2 页"),
            ("菜单 2", "没有第 2 页"),
            (f"帮助 {course_index} 3", "没有第 3 页"),
            ("指令帮助", "用法：指令帮助"),
        )
        for text, expected in cases:
            with self.subTest(text=text, expected=expected):
                event = Event(group=True)
                event.message_str = text
                filter_ = self.decorators.message_filters["send_public_help"]
                self.assertTrue(filter_.filter(event, {}))
                result = [item async for item in self.plugin.send_public_help(event)]
                self.assertEqual(len(result), 1)
                self.assertIn(expected, result[0].text)

        self.assertEqual(self.context.generation_calls, [])

    @run_without_io
    async def test_legacy_trigger_configuration_and_publish_payload(self):
        self.config["help_pages"] = {
            "published": True, "list_trigger": "旧菜单", "help_trigger": "旧指令",
        }
        self.plugin._apply_config()
        snap = await self.snapshot()
        self.assertEqual(snap["draft"]["list_triggers"], ["旧菜单"])
        self.assertEqual(snap["draft"]["help_triggers"], ["旧指令"])
        self.main.request.payload = {
            "revision": snap["revision"],
            "draft": {
                "title": "功能列表", "provider_id": "", "descriptions": {},
                "list_trigger": "旧菜单", "help_trigger": "旧指令",
            },
        }
        code, saved = await self.plugin.publish_help()
        self.assertEqual(code, 200)
        self.assertEqual(saved["draft"]["help_triggers"], ["旧指令"])

    def test_longest_alias_wins_and_shared_list_pagination(self):
        draft = help_pages.read_help({"help_pages": {
            "published": True,
            "list_triggers": "帮助，菜单、List\n机器人 帮助",
            "help_triggers": ["帮助", "机器人"],
        }})
        self.assertEqual(draft["list_triggers"], ["帮助", "菜单", "List", "机器人 帮助"])
        self.assertEqual(help_pages.trigger_match("机器人   帮助", draft), ("list", "", "机器人 帮助"))
        self.assertEqual(help_pages.trigger_match("机器人  例子", draft), ("help", "例子", "机器人"))
        self.assertIsNone(help_pages.trigger_match("机器人 帮助 查询", draft))
        self.assertIsNone(help_pages.trigger_match("麻烦帮助", draft))
        self.assertEqual(help_pages.trigger_match("帮助 2", draft), ("help", "2", "帮助"))
        match = help_pages.trigger_match("帮助 第 2 页", draft)
        self.assertEqual(match, ("list", "2", "帮助"))
        groups = [help_pages.HelpGroup(f"course{i}", f"大学课表测试条目{i}", []) for i in range(150)]
        self.assertIn("功能列表（2/", help_pages.help_reply(groups, draft, match))

    @run_without_io
    async def test_group_order_controls_published_lists_numbers_and_legacy_saves(self):
        weather = star("astrbot_plugin_weather")
        weather.display_name = "城市天气"
        self.context.stars.append(weather)
        self.handlers.append(handler(weather, CommandFilter("查天气")))
        self.config["public_entries"].append(f"command:{weather.name}:*")
        self.plugin._apply_config()
        snap = await self.snapshot()
        order = [weather.name, self.course.name, self.own.name]
        code, saved = await self.publish(snap, group_order=order, image_output=False)
        self.assertEqual(code, 200)
        self.assertNotEqual(snap["draft_revision"], saved["draft_revision"])
        self.plugin._apply_config()
        self.assertEqual((await self.snapshot())["draft"]["group_order"], order)
        event = Event(group=True)
        event.message_str = "虚断菜单"
        self.assertIn("1. 城市天气\n2. 大学课表", (await anext(self.plugin.send_public_help(event))).text)
        event.message_str = "虚断帮助 1"
        self.assertIn("查天气", (await anext(self.plugin.send_public_help(event))).text)
        event.message_str = "虚断帮助 大学课表"
        self.assertIn("翻页：虚断帮助 2 ", (await anext(self.plugin.send_public_help(event))).text)

        # Old clients preserve the order. An absent group occupies no number.
        code, saved = await self.publish(saved, labels={weather.name: "天气预报"})
        self.assertEqual(saved["draft"]["group_order"], order)
        groups = await self.plugin.catalog.help_groups(event)
        menu = help_pages.HelpMatch("list", "", "虚断菜单")
        first = help_pages.HelpMatch("help", "1", "虚断帮助")
        for image in (False, True):
            page = help_pages.help_page(groups, self.plugin._help, menu, image_mode=image)
            self.assertIn("1. 天气预报\n2. 大学课表", page.body)
            restricted = [group for group in groups if group.source != weather.name]
            page = help_pages.help_page(restricted, self.plugin._help, first, image_mode=image)
            self.assertIn("大学课表", page.heading)
            self.assertIn("本周课表", page.body)
        code, saved = await self.publish(saved, deleted_commands=[f"command:{weather.name}:查天气"])
        self.assertEqual(code, 200)
        event.message_str = "虚断帮助 1"
        self.assertIn("本周课表", (await anext(self.plugin.send_public_help(event))).text)
        self.assertEqual(saved["draft"]["group_order"], order)
        self.handlers[-1].enabled = False
        self.assertEqual((await self.snapshot())["draft"]["group_order"], order[1:])

    @run_without_io
    async def test_invalid_group_order_is_rejected_without_saving(self):
        snap = await self.snapshot()
        for order in (None, {}, "abc", [1], [[]], [self.course.name] * 2, [self.other.name]):
            with self.subTest(order=order):
                self.assertEqual((await self.publish(snap, group_order=order))[0], 400)
        self.assertEqual(self.config.writes, 0)

    def test_group_order_across_pages_and_new_sources(self):
        groups = [help_pages.HelpGroup(f"course{i}", f"大学课表测试条目{i}", []) for i in range(150)]
        original = list(groups)
        draft = help_pages.read_help({"help_pages": {"group_order": ["course149", "course50"]}})
        for image in (False, True):
            def menu(n):
                match = help_pages.HelpMatch("list", str(n), "功能列表")
                return help_pages.help_page(groups, draft, match, image_mode=image)
            self.assertGreater(menu(1).pages, 1)
            body = "\n".join(menu(n).body for n in range(1, menu(1).pages + 1))
            self.assertTrue(body.startswith("1. 大学课表测试条目149\n2. 大学课表测试条目50\n3. 大学课表测试条目0\n"))
            self.assertIn("150. 大学课表测试条目148", body)
            match = help_pages.HelpMatch("help", "150", "功能帮助")
            self.assertIn("大学课表测试条目148", help_pages.help_page(groups, draft, match, image_mode=image).heading)
        self.assertEqual(groups, original)

    @run_without_io
    async def test_short_function_names_are_used_in_lists_and_help(self):
        self.course.display_name = self.course.name
        snap = await self.snapshot()
        course = next(group for group in snap["groups"] if group["source"] == self.course.name)
        self.assertEqual(course["display_name"], "本周课表")
        code, _ = await self.publish(snap, labels={self.course.name: self.course.name})
        self.assertEqual(code, 400)
        code, saved = await self.publish(snap, labels={self.course.name: "查课表"})
        self.assertEqual(code, 200)
        self.assertEqual(saved["draft"]["labels"], {self.course.name: "查课表"})

        event = Event(group=True)
        event.message_str = "虚断菜单"
        result = [r async for r in self.plugin.send_public_help(event)]
        self.assertIn("查课表", result[0].text)
        self.assertNotIn(self.course.name, result[0].text)
        self.assertNotIn("lookup_schedule", result[0].text)
        self.assertNotIn("查询此周的课程安排", result[0].text)

        event.message_str = "虚断帮助 查课表"
        result = [r async for r in self.plugin.send_public_help(event)]
        self.assertIn("查课表 · 指令帮助", result[0].text)
        self.assertIn("本周课表", result[0].text)
        self.assertNotIn(self.course.name, result[0].text)

    @run_without_io
    async def test_readme_recovers_old_numbered_label_and_guides_model(self):
        self.course.display_name = self.course.name
        self.config["help_pages"] = {"published": True, "labels": {self.course.name: "功能 2"}}
        self.plugin._apply_config()
        read_doc = AsyncMock(return_value=(("astrbot_plugin_course — 大学课表",), ("查询大学课程安排。",)))
        with patch.object(self.plugin._adapter, "documentation", read_doc):
            snap = await self.snapshot()
            course = next(group for group in snap["groups"] if group["source"] == self.course.name)
            self.assertEqual(course["display_name"], "大学课表")
            self.assertEqual(snap["draft"]["labels"], {})
            read_doc.assert_awaited_once_with(self.course)

            event = Event(group=True)
            event.message_str = "功能列表"
            result = [r async for r in self.plugin.send_public_help(event)]
            self.assertIn("大学课表", result[0].text)
            self.assertNotIn("功能 2", result[0].text)
            self.assertNotIn(self.course.name, result[0].text)
            self.assertEqual(self.context.generation_calls, [])

            event.message_str = "功能帮助 大学课表"
            result = [r async for r in self.plugin.send_public_help(event)]
            self.assertIn("本周课表", result[0].text)

            self.context.generate_text = json.dumps({"1": {"label": "插件 1"}, "2": {"label": "功能 2"}})
            self.main.request.payload = {"revision": snap["revision"], "provider_id": "chat-test", "offset": 0}
            with patch.object(help_dashboard.asyncio, "timeout", no_io_timeout):
                code, draft = await self.plugin.generate_help()
            self.assertEqual(code, 200)
            self.assertEqual(draft["labels"], {})

            self.config["public_entries"].remove(f"plugin:{self.course.name}")
            self.plugin._apply_config()
            snap = await self.snapshot()
            course = next(group for group in snap["groups"] if group["source"] == self.course.name)
            self.assertEqual(course["display_name"], "大学课表")
            self.main.request.payload = {"revision": snap["revision"], "provider_id": "chat-test", "offset": 0}
            doc = AsyncMock(return_value=((), {"本周课表": "查看本周课程。"}))
            with patch.object(help_dashboard.asyncio, "timeout", no_io_timeout):
                with patch.object(self.plugin._adapter, "help_documentation", doc):
                    code, _ = await self.plugin.generate_help()
            self.assertEqual(code, 200)
            doc.assert_any_await(self.course, {"本周课表"}, False)
            rows = json.loads(self.context.generation_calls[-1]["prompt"])
            self.assertFalse(any(row["name"] == self.course.name for row in rows))

    def test_unknown_group_never_has_a_numbered_label(self):
        group = help_pages.HelpGroup("astrbot_plugin_example", "astrbot_plugin_example", [])
        self.assertEqual(help_pages.group_name(group, {group.source: "插件 2"}), "待命名功能")

    def test_generated_labels_are_used_only_for_the_corresponding_function(self):
        batch = [
            {"id": "plugin:astrbot_plugin_example", "source": "astrbot_plugin_example", "public_features": ["课表"],
             "description": "大学的课程安排"},
            {"id": "command:astrbot_plugin_example:查询", "source": "astrbot_plugin_example", "description": "查询本周课程"},
            {"id": "plugin:astrbot_plugin_other", "source": "astrbot_plugin_other", "public_features": []},
        ]
        notes, labels = help_dashboard.parse_generated(json.dumps({
            "1": {"description": "查询本周的课程", "label": "查课表"},
            "2": {"description": "查询课程安排", "label": "不覆盖当前名称"},
            "3": {"label": "astrbot_plugin_other"},
        }), batch)
        self.assertEqual(labels, {"astrbot_plugin_example": "查课表"})
        self.assertEqual(len(notes), 2)

    def test_pagination_and_trigger_matching(self):
        draft = help_pages.read_help({"help_pages": {"published": True}})
        self.assertIsNone(help_pages.trigger_match("讨论功能列表", draft))
        self.assertIsNone(help_pages.trigger_match("功能列表 写代码", draft))
        self.assertEqual(help_pages.trigger_match(" 功能列表  2 ", draft), ("list", "2", "功能列表"))
        long_lines = ["甲" * 640, "乙" * 640, "丙" * 640]
        self.assertIn("第 4 页", help_pages.page_text("列表", long_lines, 4, "提示"))
        self.assertIn("（2/3）", help_pages.page_text("列表", long_lines, 2, "提示"))
