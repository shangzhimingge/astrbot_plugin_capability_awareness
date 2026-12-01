import json
import unittest

from .support import (
    Event,
    FakeContext,
    FakePluginConfig,
    project_module,
    run_without_io,
    setup_plugin,
    star,
)

PLUGIN_NAME = project_module("core.config").PLUGIN_NAME


class DashboardTests(unittest.TestCase):
    def setUp(self):
        self.main, _, _, _ = setup_plugin()
        self.course = star("astrbot_plugin_course")
        self.course.display_name = "大学课表"
        self.course.config = {"hidden_test_field": "private-example"}
        self.disabled = star("astrbot_plugin_disabled", active=False)
        self.context = FakeContext([star(PLUGIN_NAME), self.course, self.disabled], [])
        self.config = FakePluginConfig({
            "public_entries": ["tool:astrbot_plugin_course:read_course", "plugin:*"],
            "discover_commands": False,
            "manual_capabilities": [{"id": "old-record"}],
            "reviewed_descriptions": [{"id": "old-description"}],
        })
        self.plugin = self.main.CapabilityAwareness(self.context, self.config)

    async def snapshot(self):
        code, data = await self.plugin.get_publication()
        self.assertEqual(code, 200)
        return data

    async def save(self, revision, changes):
        self.main.request.payload = {"revision": revision, "changes": changes}
        return await self.plugin.save_publication()

    @run_without_io
    async def test_loads_installed_plugins_and_existing_settings(self):
        route = f"/{PLUGIN_NAME}/publication"
        self.assertEqual(
            {(path, tuple(methods)) for path, _, methods, _ in self.context.registered_web_apis},
            {
                (route, ("GET",)), (route, ("POST",)),
                (f"/{PLUGIN_NAME}/help", ("GET",)), (f"/{PLUGIN_NAME}/help", ("POST",)),
                (f"/{PLUGIN_NAME}/help/generate", ("POST",)),
            },
        )
        self.context.stars.append(star("astrbot_plugin_added_later"))
        data = await self.snapshot()
        plugins = {item["name"]: item for item in data["plugins"]}
        self.assertIn("astrbot_plugin_added_later", plugins)
        self.assertEqual(plugins[self.course.name]["label"], "大学课表")
        self.assertFalse(plugins[self.disabled.name]["active"])
        self.assertTrue(plugins[PLUGIN_NAME]["intro_fixed"])
        self.assertFalse(data["settings"]["discover_commands"])
        self.assertIsNone(data["settings"]["max_capabilities"])
        self.assertIsNone(data["settings"]["max_description_chars"])
        self.assertIn("plugin:*", data["settings"]["public_entries"])
        self.assertNotIn("manual_capabilities", data["settings"])
        self.assertNotIn("private-example", json.dumps(data))

    @run_without_io
    async def test_saves_shared_config_and_updates_live_catalog(self):
        original = await self.snapshot()
        self.config["legacy_example"] = 5
        code, result = await self.save(original["revision"], {
            "public_entries": [f"plugin:{self.course.name}", "tool:astrbot_plugin_course:read_course"],
            "discover_commands": True,
        })
        self.assertEqual(code, 200)
        self.assertEqual(self.config["public_entries"], result["settings"]["public_entries"])
        self.assertEqual(self.config["manual_capabilities"], [{"id": "old-record"}])
        self.assertEqual(self.config["reviewed_descriptions"], [{"id": "old-description"}])
        self.assertEqual(self.config["legacy_example"], 5)
        self.assertTrue(self.plugin.settings.discover_commands)
        response = json.loads(await self.plugin.bot_list_capabilities(Event()))
        self.assertEqual({row["id"] for row in response["results"]}, {f"plugin:{self.course.name}", f"plugin:{PLUGIN_NAME}"})
        self.assertEqual(self.config.writes, 1)
        code, _ = await self.save(result["revision"], {"public_entries": self.config["public_entries"]})
        self.assertEqual((code, self.config.writes), (200, 1))

    @run_without_io
    async def test_rejects_unauthenticated_stale_and_unbounded_updates(self):
        data = await self.snapshot()
        key = data["revision"]
        self.main.request.username = None
        self.assertEqual((await self.plugin.get_publication())[0], 401)
        self.assertEqual((await self.save(key, {"allow_public_query": False}))[0], 401)
        self.main.request.username = "dashboard-admin"
        self.config["discover_plugins"] = False
        self.assertEqual((await self.save(key, {"allow_public_query": False}))[0], 409)
        fresh = (await self.snapshot())["revision"]
        for invalid in (
            {"manual_capabilities": []},
            {"max_capabilities": 200},
            {"max_description_chars": True},
            {"discover_plugins": 1},
            {"public_entries": ["tool:*"]},
            {"public_entries": ["exclude:*"]},
            {"public_entries": ["exclude:../name"]},
            {"public_entries": ["tool:*:read_course"]},
            {"max_capabilities": -1},
            {"max_capabilities": " "},
            {"public_entries": ["plugin:../../bad"]},
            {"public_entries": ["plugin:*"] * 2049},
        ):
            self.assertEqual((await self.save(fresh, invalid))[0], 400)
        self.assertEqual(self.config.writes, 0)

    @run_without_io
    async def test_save_new_global_rules_and_clear_an_existing_limit(self):
        self.config["max_capabilities"] = 20
        snapshot = await self.snapshot()
        self.assertEqual(snapshot["settings"]["max_capabilities"], 20)

        code, latest = await self.save(snapshot["revision"], {
            "max_capabilities": None,
            "public_entries": ["plugin:*", "tool:*:*", "command:*:*"],
        })
        self.assertEqual(code, 200)
        self.assertIsNone(latest["settings"]["max_capabilities"])
        self.assertIsNone(self.plugin.settings.max_capabilities)
        self.assertEqual(self.config["max_capabilities"], 0)
        self.assertEqual(set(latest["settings"]["public_entries"]), {"plugin:*", "tool:*:*", "command:*:*"})

    @run_without_io
    async def test_dashboard_saves_exclusion_and_unlimited_description(self):
        self.config["max_description_chars"] = 160
        data = await self.snapshot()
        self.assertEqual(data["settings"]["max_description_chars"], 160)
        code, saved = await self.save(data["revision"], {
            "max_description_chars": None,
            "public_entries": ["plugin:*", f"exclude:{self.course.name}"],
        })
        self.assertEqual(code, 200)
        self.assertIsNone(saved["settings"]["max_description_chars"])
        self.assertEqual(self.config["max_description_chars"], 0)
        self.assertTrue(self.plugin.settings.excludes(self.course.name))
        self.assertIn(f"exclude:{self.course.name}", (await self.snapshot())["settings"]["public_entries"])

    @run_without_io
    async def test_failed_save_rolls_back_and_existing_unknown_rules_remain(self):
        self.config["public_entries"].append("obsolete-rule")
        start = await self.snapshot()
        self.config.fail = True
        code, _ = await self.save(start["revision"], {
            "public_entries": [f"plugin:{self.course.name}"], "max_capabilities": 10,
        })
        self.assertEqual(code, 500)
        self.assertIn("obsolete-rule", self.config["public_entries"])
        self.assertNotIn("max_capabilities", self.config)
        self.assertEqual((await self.snapshot())["revision"], start["revision"])
        self.config.fail = False
        code, latest = await self.save(start["revision"], {"public_entries": [f"plugin:{self.course.name}"]})
        self.assertEqual(code, 200)
        self.assertEqual(latest["settings"]["public_entries"], [f"plugin:{self.course.name}"])
        self.assertIn("obsolete-rule", self.config["public_entries"])

    @run_without_io
    async def test_terminate_leaves_routes_for_new_instance_intact(self):
        replacement = self.main.CapabilityAwareness(self.context, self.config)
        await self.plugin.terminate()
        self.assertEqual((await self.plugin.get_publication())[0], 503)
        self.assertEqual(len(self.context.registered_web_apis), 5)
        self.assertTrue(all(callback.__self__ is replacement for _, callback, _, _ in self.context.registered_web_apis))
        await replacement.terminate()
        self.assertEqual(self.context.registered_web_apis, [])
