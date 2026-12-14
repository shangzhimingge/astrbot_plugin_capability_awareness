"""Read-only integration with AstrBot 4.29 and 4.30 registry and pipeline interfaces."""

import asyncio
from collections import defaultdict
from collections.abc import Mapping
from weakref import ReferenceType, ref

from astrbot.core import sp
from astrbot.core.platform.message_type import MessageType
from astrbot.core.star.filter.command import CommandFilter
from astrbot.core.star.filter.command_group import CommandGroupFilter
from astrbot.core.star.filter.custom_filter import CustomFilter
from astrbot.core.star.filter.event_message_type import EventMessageType, EventMessageTypeFilter
from astrbot.core.star.filter.permission import PermissionType, PermissionTypeFilter
from astrbot.core.star.filter.platform_adapter_type import PlatformAdapterTypeFilter
from astrbot.core.star.star_handler import EventType, star_handlers_registry
from astrbot.core.utils.astrbot_path import get_astrbot_builtin_plugin_path, get_astrbot_plugin_path

try:
    from astrbot.core import resource_settings
except ImportError:  # AstrBot 4.29 stores the settings in legacy preferences.
    resource_settings = None

from .commands import command_nodes
from .help_candidates import public_trigger
from .permissions import Access
from .readme import plugin_help_evidence, plugin_inline_examples, plugin_readme, plugin_root_command_candidates
from .source_help import plugin_source_evidence

_REQUEST_KEY = "_capability_awareness_request"


def observe_request(event, request):
    """Remember a weak reference on this event, without modifying the request."""
    try:
        request_ref = ref(request)
    except TypeError:
        request_ref = None
    event.set_extra(_REQUEST_KEY, request_ref)


def checked_names(value):
    if not isinstance(value, (list, tuple)) or any(type(item) is not str for item in value):
        raise ValueError("Invalid AstrBot name list")
    return frozenset(value)


class AstrBotAdapter:
    command_type = CommandFilter
    group_type = CommandGroupFilter

    def __init__(self, context, debug=None):
        self.context = context
        self.debug = debug or (lambda _: None)

    def stars(self):
        return tuple(self.context.get_all_stars())

    def tools(self):
        return tuple(self.context.get_llm_tool_manager().func_list)

    @staticmethod
    def _documentation_root(metadata):
        base = get_astrbot_builtin_plugin_path() if metadata.reserved else get_astrbot_plugin_path()
        return base, getattr(metadata, "root_dir_name", None)

    async def documentation(self, metadata):
        base, directory = self._documentation_root(metadata)
        return await asyncio.to_thread(plugin_readme, base, directory) if directory else ((), ())

    async def help_documentation(self, metadata, commands, include_overview):
        base, directory = self._documentation_root(metadata)
        if not directory:
            return (), {}
        return await asyncio.to_thread(plugin_help_evidence, base, directory, commands, include_overview)

    @staticmethod
    def commands():
        # Iteration retains disabled handlers, which get_handlers_by_event_type omits.
        return tuple(star_handlers_registry)

    async def help_source_index(self):
        access = await self.preview_access()
        commands = defaultdict(dict)
        listeners = defaultdict(dict)
        custom_handlers = defaultdict(dict)
        registered = defaultdict(dict)
        for handler, name, is_group, state, permission, segments in command_nodes(self, access):
            try:
                module = handler.handler_module_path
                if type(module) is not str:
                    continue
                registered[module].setdefault(name, [])
                kind = self.group_type if is_group else self.command_type
                node = next((f for f in handler.event_filters if type(f) is kind), None)
                aliases = getattr(node, "alias", None)
                paths = set()
                if isinstance(aliases, (set, frozenset, list, tuple)) and len(aliases) <= 128:
                    for alias in aliases:
                        if public_trigger(alias):
                            path = " ".join([*reversed(segments[1:]), alias])
                            if public_trigger(path):
                                paths.add(path)
                registered[module][name] = sorted(paths)
                handler_name = getattr(handler, "handler_name", None)
                if type(handler_name) is str and state == "available" and permission == "member":
                    commands[module][name] = handler_name
            except Exception:
                # A broken alias accessor must not disable config discovery for every plugin.
                self.debug("help command aliases")
        for handler in self.commands():
            try:
                if not self.is_message_handler(handler) or handler.enabled is not True:
                    continue
                filters = handler.event_filters
                if len(filters) != 1:
                    continue
                current_filter = filters[0]
                if type(current_filter) is EventMessageTypeFilter:
                    message_type = current_filter.event_message_type
                    if type(handler.handler_name) is str and message_type in (
                        EventMessageType.GROUP_MESSAGE, EventMessageType.ALL,
                    ):
                        listeners[handler.handler_module_path][handler.handler_name] = (
                            "group" if message_type == EventMessageType.GROUP_MESSAGE else "all"
                        )
                elif isinstance(current_filter, CustomFilter):
                    filter_class = type(current_filter)
                    if (
                        type(handler.handler_name) is str
                        and filter_class.__module__ == handler.handler_module_path
                        and type(getattr(handler, "handler_module_path", None)) is str
                    ):
                        custom_handlers[handler.handler_module_path][handler.handler_name] = filter_class.__name__
            except Exception:
                self.debug("source help handler")
        return commands, listeners, custom_handlers, registered

    async def inline_examples(self, metadata):
        base, directory = self._documentation_root(metadata)
        return await asyncio.to_thread(plugin_inline_examples, base, directory) if directory else {}

    async def help_source(self, metadata, command_handlers, listeners, custom_handlers=None, prefixes=None):
        base, directory = self._documentation_root(metadata)
        custom_handlers = custom_handlers or {}
        if not directory or not (command_handlers or listeners or custom_handlers):
            return {}, []
        return await asyncio.to_thread(
            plugin_source_evidence, base, directory, metadata.module_path, set(command_handlers), listeners, custom_handlers, prefixes,
        )

    async def help_command_candidates(self, metadata, roots):
        base, directory = self._documentation_root(metadata)
        if not directory or not roots:
            return []
        return await asyncio.to_thread(plugin_root_command_candidates, base, directory, roots)

    @staticmethod
    def is_message_handler(handler):
        return handler.event_type is EventType.AdapterMessageEvent

    async def access(self, event):
        operator = False
        platform = ""
        allowlists = []
        disabled = None
        builtin_disabled = True
        command_context_known = False
        try:
            operator = (
                event.is_admin() is True
                and event.get_message_type() is MessageType.FRIEND_MESSAGE
                and not event.get_group_id()
            )
            platform = event.get_platform_name()
        except Exception:
            self.debug("event")

        try:
            umo = event.unified_msg_origin
            if type(umo) is not str or not umo:
                raise ValueError("Missing AstrBot session")
            cfg = self.context.get_config(umo)
            active_plugins = checked_names(cfg.get("plugin_set", ["*"]))
            if event.plugins_name is not None:
                allowlists.append(checked_names(event.plugins_name))
            if resource_settings is not None:
                session_disabled = checked_names(cfg.get("disabled_plugins", []))
            else:
                session_prefs = await sp.get_async(
                    scope="umo", scope_id=umo, key="session_plugin_config", default={},
                )
                session_disabled = checked_names(session_prefs.get(umo, {}).get("disabled_plugins", []))
            wildcard = active_plugins == {"*"} or (
                resource_settings is not None and bool(session_disabled) and "*" in active_plugins
            )
            if not wildcard:
                allowlists.append(active_plugins)
            builtin_setting = cfg.get("disable_builtin_commands", False)
            builtin_disabled = builtin_setting is not False
            command_context_known = type(builtin_setting) is bool
            disabled = session_disabled
        except Exception:
            self.debug("session")

        permissions, by_source = await self.tool_permissions()
        return Access(
            operator, platform, tuple(allowlists), disabled, permissions,
            self.actual_tools(event), builtin_disabled, command_context_known, event, by_source,
        )

    async def tool_permissions(self):
        try:
            if resource_settings is None:
                raw = await sp.global_get("tool_permissions", {})
            else:
                raw = await resource_settings.legacy_setting("tool_permissions", {})
            default = raw.get("_default", {})
            if not isinstance(default, Mapping):
                return None, {}
            if resource_settings is None:
                return default, {}
            records = await resource_settings.global_settings()
            overrides = {}
            for tool in self.tools():
                try:
                    name, module = tool.name, tool.handler_module_path
                    if type(name) is not str or (module is not None and type(module) is not str):
                        continue
                    key = (name, module)
                except Exception:
                    self.debug("tool metadata")
                    continue
                try:
                    record = records.get(resource_settings.tool_ref(tool).key, {})
                    if "permission" in record:
                        overrides[key] = record["permission"]
                except Exception:
                    overrides[key] = "unknown"
                    self.debug("tool resource permission")
            return default, overrides
        except Exception:
            self.debug("tool permissions")
        return None, {}

    async def preview_access(self):
        # A dashboard preview has no chat platform, persona or event.
        permissions, by_source = await self.tool_permissions()
        return Access(
            False, None, (), frozenset(), permissions, None, False, True, None, by_source,
        )

    def actual_tools(self, event):
        try:
            reference = event.get_extra(_REQUEST_KEY)
            request = reference() if isinstance(reference, ReferenceType) else None
            if request is None:
                return None
            if request.func_tool is None:
                return {}
            tools = {}
            for tool in tuple(request.func_tool.tools):
                try:
                    if tool.active is True and type(tool.name) is str:
                        tools[tool.name] = tool.handler_module_path
                except Exception:
                    self.debug("request tool")
            return tools
        except Exception:
            self.debug("request tool set")
            return None

    @staticmethod
    def command_gate(handler, node, access):
        """Evaluate core declarative constraints only. Custom filters remain unknown."""
        state = "available"
        permission = "member"
        if not access.command_context_known:
            state = "unknown"
        if access.builtin_commands_disabled and (
            handler.handler_module_path == "astrbot.builtin_stars.builtin_commands.main"
        ):
            state = "blocked"
        if node.custom_filter_list:
            state = "unknown" if state == "available" else state
        for constraint in handler.event_filters:
            constraint_type = type(constraint)
            if constraint_type is PermissionTypeFilter:
                if constraint.permission_type is PermissionType.MEMBER:
                    continue
                if constraint.permission_type in (
                    PermissionType.ADMIN, PermissionType.GROUP_ADMIN, PermissionType.SHARED_GROUP_ADMIN,
                ):
                    permission = "admin"
                    if not access.operator and state != "unknown":
                        state = "blocked"
                else:
                    state = "unknown" if state == "available" else state
            elif constraint_type in (EventMessageTypeFilter, PlatformAdapterTypeFilter):
                if access.event is not None and not constraint_type.filter(constraint, access.event, None):
                    state = "blocked"
            elif constraint is not node and state == "available":
                state = "unknown"
        if handler.enabled is not True:
            state = "disabled"
        return state, permission
