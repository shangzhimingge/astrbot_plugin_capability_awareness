"""Shared query entry point for both registered tools."""

import json
from dataclasses import replace

from .config import PLUGIN_NAME
from .discovery import Discovery
from .help_pages import HelpGroup, metadata_name
from .registry import visible
from .sanitizer import reviewed_text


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


    async def help_groups(self, event=None):
        access = await (self.adapter.preview_access() if event is None else self.adapter.access(event))
        by_name, by_module = self.discovery.plugins()
        if event is not None:
            own = by_name.get(PLUGIN_NAME)
            if own is None or own.state(access) != "available" or (
                not self.settings.allow_public_query and not access.operator
            ):
                return None
            access = replace(access, operator=False)
        grouped = {}
        for entry in self.discovery.entries(by_name, by_module, access, for_help=True):
            if visible(entry, access, self.settings):
                grouped.setdefault(entry.source, []).append(entry)
        groups = []
        for source, entries in grouped.items():
            try:
                name = getattr(by_name[source].metadata, "display_name", "") if source in by_name else ""
                label = reviewed_text(name, 80)
            except Exception:
                label = ""
            label = label or source or "其他公开能力"
            ordered = sorted(entries, key=lambda item: (item.kind != "plugin", item.name))
            titles, overview = (), ()
            if source in by_name and not metadata_name(label, source):
                try:
                    titles, overview = await self.adapter.documentation(by_name[source].metadata)
                except Exception:
                    self.adapter.debug("plugin README")
                if not any(entry.kind == "plugin" for entry in ordered):
                    overview = ()
            groups.append(HelpGroup(source, label, ordered, titles, overview))
        return sorted(groups, key=lambda group: (group.label.casefold(), group.source))


def reply(**payload):
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


def unavailable():
    return reply(status="unavailable", message="当前会话无法查询能力目录。")
