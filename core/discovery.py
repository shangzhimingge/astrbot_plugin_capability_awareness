"""Combine live framework registries with an operator-curated catalog."""

from dataclasses import dataclass, replace

from .cache import DisplayCache
from .commands import ambiguous_commands, command_nodes, restrictive_state
from .config import PLUGIN_NAME, QUERY_TOOLS
from .registry import Entry
from .sanitizer import identifier, is_management, reviewed_description, version

_UNAVAILABLE_REASONS = {
    "blocked": "当前会话的权限、平台、插件范围或模型工具集限制了这项能力。",
    "disabled": "来源插件、工具或命令未启用，或来源插件未安装。",
    "unknown": "当前会话的可用性无法核实。",
}


@dataclass(frozen=True, slots=True)
class Plugin:
    name: str
    active: bool
    reserved: bool
    platforms: tuple[str, ...]
    version: str
    metadata: object

    def state(self, access):
        return access.plugin_state(self.name, self.active, self.platforms, self.reserved)


class Discovery:
    def __init__(self, adapter, settings, cache=None):
        self.adapter = adapter
        self.settings = settings
        self.cache = cache if cache is not None else DisplayCache(settings.cache_ttl_seconds)
        self.descriptions = dict(settings.reviewed_descriptions)

    def description(self, key, source, attribute, default):
        approved = self.descriptions.get(key)
        raw = getattr(source, attribute, None) if approved is not None else None
        if type(raw) is not str or raw != approved:
            return default[:self.settings.max_description_chars]
        return self.cache.get(
            (key, approved),
            lambda: reviewed_description(
                raw, approved, self.settings.max_description_chars,
            ),
        ) or default[:self.settings.max_description_chars]

    def plugins(self):
        by_name = {}
        by_module = {}
        duplicates = set()
        try:
            stars = self.adapter.stars()
        except Exception:
            self.adapter.debug("plugin registry")
            return by_name, by_module
        for star in stars:
            try:
                name = identifier(star.name)
                if not name or type(star.activated) is not bool:
                    continue
                platforms = star.support_platforms
                if not isinstance(platforms, (list, tuple)) or any(
                    not identifier(platform) for platform in platforms
                ):
                    continue
                if name in by_name:
                    duplicates.add(name)
                plugin = Plugin(
                    name, star.activated, star.reserved is True, tuple(platforms),
                    version(star.version), star,
                )
                by_name[name] = plugin
                module = star.module_path
                if type(module) is str and module:
                    by_module[module] = plugin
            except Exception:
                self.adapter.debug("plugin metadata")
        return (
            {key: item for key, item in by_name.items() if key not in duplicates},
            {key: item for key, item in by_module.items() if item.name not in duplicates},
        )

    def plugin_entries(self, plugins, access):
        for plugin in plugins.values():
            try:
                key = f"plugin:{plugin.name}"
                state = plugin.state(access)
                yield Entry(
                    key, "Bot 能力认知" if plugin.name == PLUGIN_NAME else plugin.name,
                    "plugin", "plugin", plugin.name,
                    self.description(key, plugin.metadata, "desc", "已登记的 AstrBot 插件。"),
                    plugin.active, state,
                    public=plugin.name == PLUGIN_NAME or self.settings.publishes(key),
                    version=plugin.version, reason=_UNAVAILABLE_REASONS.get(state, ""),
                )
            except Exception:
                self.adapter.debug("plugin description")

    def tool_entries(self, by_module, access, *, for_help=False):
        try:
            tools = self.adapter.tools()
        except Exception:
            self.adapter.debug("tool registry")
            return
        by_name = {}
        for tool in tools:
            try:
                name = identifier(tool.name)
                active = tool.active
                if not name or type(active) is not bool or name in QUERY_TOOLS:
                    continue
                previous = by_name.get(name)
                if previous is None or active or not previous[1]:
                    by_name[name] = (tool, active)
            except Exception:
                self.adapter.debug("tool metadata")

        for name, (tool, active) in by_name.items():
            try:
                module = tool.handler_module_path
                plugin = by_module.get(module)
                if plugin is None and module is not None:
                    continue
                source = plugin.name if plugin else ""
                key = f"tool:{source or 'external'}:{name}"
                permission = access.tool_permission(name, module)
                if is_management(name):
                    permission = "admin"
                state = self.tool_state(name, module, active, plugin, permission, access, for_help=for_help)
                yield Entry(
                    key, name, "tool", "tool", source,
                    self.description(key, tool, "description", "已注册的 LLM 工具。"),
                    active and (plugin is None or plugin.active), state, permission,
                    plugin is not None and self.settings.publishes(key),
                    ("registered_tool" if for_help else "llm_tool") if state == "available" else "none",
                    "由 AstrBot 的模型工具链提供。" if state == "available" else "",
                    reason=_UNAVAILABLE_REASONS.get(state, ""),
                )
            except Exception:
                self.adapter.debug("tool description")

    @staticmethod
    def tool_state(name, module, active, plugin, permission, access, *, for_help=False):
        if not active:
            return "disabled"
        if plugin is not None and (state := plugin.state(access)) != "available":
            return state
        if permission == "admin" and not access.operator:
            return "blocked"
        if permission == "unknown" or plugin is None:
            return "unknown"
        if for_help:
            return "available"
        if access.actual_tools is None:
            return "unknown"
        if name not in access.actual_tools:
            return "blocked"
        if access.actual_tools[name] != module:
            return "unknown"
        return "available"

    def command_entries(self, by_module, access):
        entries = []
        try:
            for handler, name, is_group, gate, permission, segments in command_nodes(self.adapter, access):
                try:
                    plugin = by_module.get(handler.handler_module_path)
                    if plugin is None:
                        continue
                    state = restrictive_state(plugin.state(access), gate)
                    key = f"command:{plugin.name}:{name}"
                    kind = "command_group" if is_group else "command"
                    if any(is_management(segment) for segment in segments) or is_management(name):
                        permission = "admin"
                    if permission == "admin" and not access.operator:
                        state = restrictive_state(state, "blocked")
                    entries.append(Entry(
                        key, name, kind, "command", plugin.name,
                        self.description(key, handler, "desc", "聊天命令组。" if is_group else "聊天命令。"),
                        plugin.active and gate != "disabled", state, permission,
                        self.settings.publishes(key),
                        "chat_command" if state == "available" and not is_group else "none",
                        "由用户在聊天中输入命令，并按会话规则添加唤醒前缀。" if not is_group else
                        "使用下属子命令。",
                        reason=_UNAVAILABLE_REASONS.get(state, ""),
                    ))
                except Exception:
                    self.adapter.debug("command description")
        except Exception:
            self.adapter.debug("command registry")
        ambiguous = ambiguous_commands((item.name, item.status) for item in entries)
        for item in entries:
            if item.name in ambiguous and item.status == "available":
                yield replace(
                    item, status="unknown", invocation="none",
                    reason="有多个注册项使用同一命令名，当前目录无法判定路由。",
                )
            else:
                yield item

    def manual_entry(self, manual, plugins, discovered, access):
        plugin = plugins.get(manual.source_plugin) if manual.source_plugin else None
        state = "available"
        permission = manual.permission
        if manual.source_plugin and plugin is None:
            state = "disabled"
        elif plugin is not None:
            state = plugin.state(access)
        enabled = plugin.active if plugin else not manual.source_plugin
        if manual.platforms and access.platform is not None and access.platform not in manual.platforms:
            state = restrictive_state(state, "blocked")
        if any(is_management(value) for value in (manual.id, manual.name, manual.category, manual.description)):
            permission = "admin"
        if permission == "admin" and not access.operator:
            state = restrictive_state(state, "blocked")

        invocation = "background" if not manual.invocable else "unverified"
        usage = "来源插件按自身配置处理该功能。" if not manual.invocable else ""
        reason = ""
        if manual.tool_name or manual.command_name:
            prefix = "tool" if manual.tool_name else "command"
            binding_key = f"{prefix}:{manual.source_plugin}:{manual.tool_name or manual.command_name}"
            binding = discovered.get(binding_key)
            if binding is None or binding.kind not in ("tool", "command"):
                state = restrictive_state(state, "unknown")
            else:
                state = restrictive_state(state, binding.status)
                enabled = enabled and binding.enabled is True
                if binding.permission != "member":
                    permission = binding.permission
                if manual.invocable:
                    invocation, usage = binding.invocation, binding.usage
        elif manual.invocable:
            reason = "来源插件已启用，具体使用入口尚未配置。"

        return Entry(
            f"manual:{manual.id}", manual.name, "manual", manual.category, manual.source_plugin,
            manual.description, enabled,
            state, permission, manual.public, invocation if state == "available" else "none",
            usage if state == "available" else "", reason=_UNAVAILABLE_REASONS.get(state, reason),
        )

    def entries(self, by_name, by_module, access, *, for_help=False):
        settings = self.settings
        discovered = {}
        if settings.discover_plugins:
            discovered.update((entry.id, entry) for entry in self.plugin_entries(by_name, access))
        if settings.discover_llm_tools or any(item.tool_name for item in settings.manual_capabilities):
            tools = {entry.id: entry for entry in self.tool_entries(by_module, access, for_help=for_help)}
        else:
            tools = {}
        if settings.discover_commands or any(item.command_name for item in settings.manual_capabilities):
            commands = {entry.id: entry for entry in self.command_entries(by_module, access)}
        else:
            commands = {}
        bindings = tools | commands
        if settings.discover_llm_tools:
            discovered.update(tools)
        if settings.discover_commands:
            discovered.update(commands)
        for manual in settings.manual_capabilities:
            entry = self.manual_entry(manual, by_name, bindings, access)
            discovered[entry.id] = entry
        return discovered.values()
