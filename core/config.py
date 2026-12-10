"""Configuration parsing for the WebUI and existing JSON configurations."""

from collections.abc import Mapping
from dataclasses import dataclass

from .sanitizer import command_path, identifier, reviewed_text

PLUGIN_NAME = "astrbot_plugin_capability_awareness"
VERSION = "v1.10.3"
QUERY_TOOLS = frozenset({"bot_list_capabilities", "bot_capability_details"})
BOOLEAN_SETTINGS = (
    "allow_public_query", "discover_plugins", "discover_llm_tools", "discover_commands",
    "hide_admin_only", "include_disabled_plugins", "debug",
)
NUMERIC_SETTINGS = {
    "cache_ttl_seconds": (300, 0, 3600),
}
OPTIONAL_LIMITS = {
    "max_capabilities": (1, 100),
    "max_description_chars": (32, 400),
}


def bounded_int(value, default, low, high):
    if type(value) not in (int, float):
        return default
    if low <= value <= high:
        return int(value)
    if value < low:
        return low
    if value > high:
        return high
    return default


def strings(value):
    if not isinstance(value, (list, tuple)):
        return ()
    return tuple(item for item in value[:2048] if type(item) is str)


@dataclass(frozen=True, slots=True)
class Manual:
    id: str
    name: str
    description: str
    category: str
    source_plugin: str
    requires_enabled_plugin: bool
    public: bool
    invocable: bool
    permission: str
    tool_name: str
    command_name: str
    platforms: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Settings:
    allow_public_query: bool = True
    discover_plugins: bool = True
    discover_llm_tools: bool = True
    discover_commands: bool = True
    hide_admin_only: bool = True
    include_disabled_plugins: bool = False
    cache_ttl_seconds: int = 300
    max_capabilities: int | None = None
    max_description_chars: int | None = None
    public_entries: frozenset[str] = frozenset()
    reviewed_descriptions: tuple[tuple[str, str], ...] = ()
    manual_capabilities: tuple[Manual, ...] = ()
    debug: bool = False

    def excludes(self, plugin_name: str) -> bool:
        return f"exclude:{plugin_name}" in self.public_entries

    def publishes(self, entry_id: str) -> bool:
        scope, _, _ = entry_id.rpartition(":")
        kind, separator, _ = scope.partition(":")
        return (
            entry_id in self.public_entries
            or f"{scope}:*" in self.public_entries
            or (bool(separator) and f"{kind}:*:*" in self.public_entries)
        )

    @classmethod
    def read(cls, raw):
        if not isinstance(raw, Mapping):
            return cls()
        flags = {
            name: value
            for name in BOOLEAN_SETTINGS
            if type(value := raw.get(name)) is bool
        }
        numbers = {
            name: bounded_int(raw.get(name), *bounds) for name, bounds in NUMERIC_SETTINGS.items()
        }
        limits = {
            name: bounded_int(value, None, *bounds)
            if type(value := raw.get(name)) in (int, float) and value > 0 else None
            for name, bounds in OPTIONAL_LIMITS.items()
        }
        max_chars = limits["max_description_chars"]
        manual = {}
        source = raw.get("manual_capabilities")
        for item in source[:512] if isinstance(source, (list, tuple)) else ():
            entry = parse_manual(item, max_chars)
            if entry is not None:
                manual.setdefault(entry.id, entry)
        reviewed = raw.get("reviewed_descriptions")
        reviews = []
        for row in reviewed[:512] if isinstance(reviewed, (list, tuple)) else ():
            if isinstance(row, Mapping):
                key, description = row.get("id"), row.get("description")
                if type(key) is str and len(key) <= 210 and reviewed_text(description, max_chars):
                    reviews.append((key, description))
        return cls(
            **flags,
            **numbers,
            **limits,
            public_entries=frozenset(item for item in strings(raw.get("public_entries")) if len(item) <= 210),
            reviewed_descriptions=tuple(reviews),
            manual_capabilities=tuple(manual.values()),
        )


def parse_manual(item, max_chars):
    if not isinstance(item, Mapping):
        return None
    entry_id = identifier(item.get("id"))
    name = reviewed_text(item.get("name"), 80)
    description = reviewed_text(item.get("description"), max_chars)
    category = identifier(item.get("category"))
    source = identifier(item.get("source_plugin"))
    tool = identifier(item.get("tool_name"))
    command = command_path(item.get("command_name"))
    requires_source = item.get("requires_enabled_plugin") is not False
    invocable = item.get("invocable") is True
    raw_platforms = item.get("platforms", [])
    platforms = strings(raw_platforms)
    if (
        not (entry_id and name and description and category)
        or ((requires_source or item.get("source_plugin") or invocable) and not source)
        or (tool and command)
        or (item.get("tool_name") and not tool)
        or (item.get("command_name") and not command)
        or not isinstance(raw_platforms, (list, tuple))
        or len(platforms) != len(raw_platforms)
        or any(not identifier(platform) for platform in platforms)
    ):
        return None
    return Manual(
        entry_id, name, description, category, source, requires_source,
        item.get("public") is True, invocable,
        "member" if item.get("permission") == "member" else "admin",
        tool, command, platforms,
    )
