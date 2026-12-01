"""Shared query entry point for both registered tools."""

import json

from .config import PLUGIN_NAME
from .discovery import Discovery
from .registry import visible


class Catalog:
    def __init__(self, adapter, settings):
        self.adapter = adapter
        self.settings = settings
        self.discovery = Discovery(adapter, settings)

    async def visible_entries(self, event, query_tool, *, detail=False):
        access = await self.adapter.access(event)
        by_name, by_module = self.discovery.plugins()
        if not access.can_query(self.settings, query_tool, by_name.get(PLUGIN_NAME)):
            return None
        return [
            entry for entry in self.discovery.entries(by_name, by_module, access)
            if visible(entry, access, self.settings, detail)
        ]


def reply(**payload):
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


def unavailable():
    return reply(status="unavailable", message="当前会话无法查询能力目录。")
