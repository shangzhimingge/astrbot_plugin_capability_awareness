"""AstrBot-shaped fixtures with tripwires for accidental execution."""

import importlib
import sys
from contextlib import closing
from dataclasses import dataclass, field
from functools import wraps
from enum import Enum, auto
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT.parent))
PACKAGE = ROOT.name


def project_module(name):
    return importlib.import_module(f"{PACKAGE}.{name}")


def run_without_io(test):
    @wraps(test)
    def run(self):
        # The mocked coroutines complete without opening an event loop or a socket.
        with closing(test(self)) as coroutine:
            try:
                coroutine.send(None)
            except StopIteration:
                return
        self.fail("The mock unexpectedly attempted to wait for I/O")
    return run


class EventType(Enum):
    AdapterMessageEvent = auto()
    OnCallingFuncToolEvent = auto()


class MessageType(Enum):
    FRIEND_MESSAGE = auto()
    GROUP_MESSAGE = auto()
    ALL = auto()


class PermissionType(Enum):
    MEMBER = auto()
    ADMIN = auto()
    GROUP_ADMIN = auto()
    SHARED_GROUP_ADMIN = auto()


def forbidden(*args, **kwargs):
    raise AssertionError("A third-party handler or custom filter was executed")


@dataclass
class CommandFilter:
    command_name: str
    custom_filter_list: list = field(default_factory=list)
    alias: set = field(default_factory=set)

    filter = forbidden
    get_complete_command_names = forbidden


@dataclass
class CommandGroupFilter:
    group_name: str
    sub_command_filters: list = field(default_factory=list)
    custom_filter_list: list = field(default_factory=list)
    parent_group: object = None
    alias: set = field(default_factory=set)

    filter = forbidden
    get_complete_command_names = forbidden


@dataclass
class PermissionTypeFilter:
    permission_type: PermissionType

    filter = forbidden


@dataclass
class EventMessageTypeFilter:
    message_type: MessageType

    @property
    def event_message_type(self):
        return self.message_type

    def filter(self, event, _):
        return self.message_type is event.get_message_type()


@dataclass
class PlatformAdapterTypeFilter:
    platform: str

    def filter(self, event, _):
        return self.platform == event.get_platform_name()


class CustomFilter:
    filter = forbidden


class Event:
    def __init__(self, admin=False, group=False, session=None):
        self.admin = admin
        self.group = group
        self.unified_msg_origin = session or ("group-test" if group else "private-test")
        self.plugins_name = None
        self.extra = {}
        self.platform = "aiocqhttp"
        self.stopped = False
        self.result = None

    def is_admin(self):
        return self.admin

    def get_message_type(self):
        return MessageType.GROUP_MESSAGE if self.group else MessageType.FRIEND_MESSAGE

    def get_group_id(self):
        return "group" if self.group else ""

    def get_platform_name(self):
        return self.platform

    def get_extra(self, key):
        return self.extra.get(key)

    def set_extra(self, key, value):
        self.extra[key] = value

    def get_message_str(self):
        return getattr(self, "message_str", "")

    def plain_result(self, text):
        return FakeMessageResult(text)

    def chain_result(self, chain):
        result = FakeMessageResult("")
        result.chain = chain
        return result

    def set_result(self, result):
        self.result = result

    def is_stopped(self):
        return self.stopped or (self.result is not None and self.result.stopped)

    def stop_event(self):
        self.stopped = True

    send = forbidden
    request_llm = forbidden


class FakeImage:
    @classmethod
    def fromBytes(cls, value):
        item = cls()
        item.data = value
        return item


class FakeMessageResult:
    def __init__(self, text):
        self.text = text
        self.markdown = True
        self.stopped = False

    def use_markdown(self, value):
        self.markdown = value
        return self

    def stop_event(self):
        self.stopped = True
        return self


class Prefs:
    def __init__(self):
        self.disabled = {}
        self.permissions = {}
        self.broken_session = False
        self.broken_permissions = False

    async def get_async(self, *, scope, scope_id, key, default):
        assert (scope, key, default) == ("umo", "session_plugin_config", {})
        if self.broken_session:
            raise RuntimeError("Unavailable")
        return {scope_id: {"disabled_plugins": self.disabled.get(scope_id, [])}}

    async def global_get(self, key, default):
        assert (key, default) == ("tool_permissions", {})
        if self.broken_permissions:
            raise RuntimeError("Unavailable")
        return {"_default": self.permissions}


class FakeContext:
    def __init__(self, stars, tools):
        self.stars = stars
        self.tools = tools
        self.config = {}
        self.registered_web_apis = []
        self.providers = []
        self.generation_calls = []
        self.generate_text = ""

    def get_all_providers(self):
        return self.providers

    async def llm_generate(self, **kwargs):
        self.generation_calls.append(kwargs)
        return SimpleNamespace(completion_text=self.generate_text)

    def register_web_api(self, route, callback, methods, description):
        for index, item in enumerate(self.registered_web_apis):
            if item[0] == route and item[2] == methods:
                self.registered_web_apis[index] = (route, callback, methods, description)
                return
        self.registered_web_apis.append((route, callback, methods, description))

    def get_all_stars(self):
        return self.stars

    def get_llm_tool_manager(self):
        return SimpleNamespace(func_list=self.tools)

    def get_config(self, umo):
        assert umo
        return self.config


@dataclass
class ProviderRequest:
    func_tool: object = None
    prompt: str = "unchanged"
    system_prompt: str = "unchanged"


def star(name, *, active=True, platforms=(), desc="课程表查询", module=None):
    return SimpleNamespace(
        name=name, activated=active, reserved=False, support_platforms=list(platforms),
        version="v1.2.3", module_path=module or f"plugins.{name}.main", desc=desc,
    )


def tool(name, source, *, active=True, description="图片生成"):
    return SimpleNamespace(
        name=name, handler_module_path=source.module_path if source else None,
        active=active, description=description, handler=forbidden, call=forbidden,
    )


def handler(source, node, *filters, enabled=True, sub=False, desc="课程表查询"):
    return SimpleNamespace(
        handler_module_path=source.module_path, enabled=enabled, extras_configs={"sub_command": sub},
        event_type=EventType.AdapterMessageEvent, event_filters=[node, *filters],
        handler=forbidden, desc=desc,
    )


class FakeStar:
    def __init__(self, context):
        self.context = context


class FakeDashboardRequest:
    def __init__(self):
        self.username = "dashboard-admin"
        self.payload = None

    async def json(self, default=None):
        return self.payload if self.payload is not None else default


class FakePluginConfig(dict):
    writes = 0
    fail = False

    def save_config(self, patch):
        self.update(patch)
        if self.fail:
            raise OSError("simulated disk error")
        self.writes += 1


class Decorators:
    CustomFilter = object

    def __init__(self):
        self.tools = {}
        self.hooks = {}
        self.message_filters = {}

    def custom_filter(self, predicate, **kwargs):
        def decorator(function):
            self.message_filters[function.__name__] = predicate()
            return function
        return decorator

    def llm_tool(self, *, name):
        def decorator(function):
            self.tools[name] = function
            return function
        return decorator

    def on_llm_request(self):
        def decorator(function):
            self.hooks["on_llm_request"] = function
            return function
        return decorator


def setup_plugin():
    prefs, handlers, decorators = Prefs(), [], Decorators()
    module_values = {
        "astrbot": {},
        "astrbot.api": {"AstrBotConfig": dict, "logger": SimpleNamespace(debug=lambda *args: None, warning=lambda *args: None)},
        "astrbot.api.event": {"AstrMessageEvent": Event, "filter": decorators},
        "astrbot.api.message_components": {"Image": FakeImage},
        "astrbot.api.star": {"Context": FakeContext, "Star": FakeStar, "register": lambda *args: lambda cls: cls},
        "astrbot.api.web": {
            "request": FakeDashboardRequest(),
            "json_response": lambda data, **kwargs: (200, data),
            "error_response": lambda message, *, status_code: (status_code, {"message": message}),
        },
        "astrbot.core": {"sp": prefs},
        "astrbot.core.utils.astrbot_path": {
            "get_astrbot_builtin_plugin_path": lambda: ROOT / "builtin_stars",
            "get_astrbot_plugin_path": lambda: ROOT / "plugins",
        },
        "astrbot.core.provider.entities": {"ProviderRequest": ProviderRequest},
        "astrbot.core.platform.message_type": {"MessageType": MessageType},
        "astrbot.core.star.star": {"star_map": {}},
        "astrbot.core.star.filter.command": {"CommandFilter": CommandFilter},
        "astrbot.core.star.filter.custom_filter": {"CustomFilter": CustomFilter},
        "astrbot.core.star.filter.command_group": {"CommandGroupFilter": CommandGroupFilter},
        "astrbot.core.star.filter.event_message_type": {
            "EventMessageType": MessageType, "EventMessageTypeFilter": EventMessageTypeFilter,
        },
        "astrbot.core.star.filter.permission": {
            "PermissionType": PermissionType, "PermissionTypeFilter": PermissionTypeFilter,
        },
        "astrbot.core.star.filter.platform_adapter_type": {"PlatformAdapterTypeFilter": PlatformAdapterTypeFilter},
        "astrbot.core.star.star_handler": {"EventType": EventType, "star_handlers_registry": handlers},
    }
    modules = {}
    for name, values in module_values.items():
        modules[name] = ModuleType(name)
        vars(modules[name]).update(values)
    adapter_name, main_name = f"{PACKAGE}.core.astrbot_adapter", f"{PACKAGE}.main"
    try:
        with patch.dict(sys.modules, modules):
            sys.modules.pop(adapter_name, None)
            sys.modules.pop(main_name, None)
            # Import via the package path so this exercises the plugin entry point.
            main = importlib.import_module(main_name)
    finally:
        sys.modules.pop(adapter_name, None)
        sys.modules.pop(main_name, None)
    return main, prefs, handlers, decorators
