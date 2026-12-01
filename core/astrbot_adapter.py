"""Read-only integration with AstrBot 4.29 registry and pipeline interfaces."""

from collections.abc import Mapping
from weakref import ReferenceType, ref

from astrbot.core import sp
from astrbot.core.platform.message_type import MessageType
from astrbot.core.star.filter.command import CommandFilter
from astrbot.core.star.filter.command_group import CommandGroupFilter
from astrbot.core.star.filter.event_message_type import EventMessageTypeFilter
from astrbot.core.star.filter.permission import PermissionType, PermissionTypeFilter
from astrbot.core.star.filter.platform_adapter_type import PlatformAdapterTypeFilter
from astrbot.core.star.star_handler import EventType, star_handlers_registry

from .permissions import Access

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
    def commands():
        # Iteration retains disabled handlers, which get_handlers_by_event_type omits.
        return tuple(star_handlers_registry)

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
            if active_plugins != {"*"}:
                allowlists.append(active_plugins)
            if event.plugins_name is not None:
                # In the event, only None means all plugins.
                allowlists.append(checked_names(event.plugins_name))
            session_prefs = await sp.get_async(
                scope="umo", scope_id=umo, key="session_plugin_config", default={},
            )
            session_disabled = checked_names(session_prefs.get(umo, {}).get("disabled_plugins", []))
            builtin_setting = cfg.get("disable_builtin_commands", False)
            builtin_disabled = builtin_setting is not False
            command_context_known = type(builtin_setting) is bool
            disabled = session_disabled
        except Exception:
            self.debug("session")

        return Access(
            operator, platform, tuple(allowlists), disabled, await self.tool_permissions(),
            self.actual_tools(event), builtin_disabled, command_context_known, event,
        )

    async def tool_permissions(self):
        try:
            raw = await sp.global_get("tool_permissions", {})
            default = raw.get("_default", {})
            if isinstance(default, Mapping):
                return default
        except Exception:
            self.debug("tool permissions")
        return None

    async def preview_access(self):
        # A dashboard preview has no chat platform, persona or event.
        return Access(
            False, None, (), frozenset(), await self.tool_permissions(), None, False, True, None,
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
