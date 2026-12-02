"""Permission snapshots are scoped to one genuine incoming event."""

from collections.abc import Mapping
from dataclasses import dataclass, field

from .config import PLUGIN_NAME


@dataclass(slots=True)
class Access:
    operator: bool
    platform: str | None
    plugin_allowlists: tuple[frozenset, ...]
    disabled_plugins: frozenset | None
    tool_permissions: Mapping | None
    actual_tools: dict | None
    builtin_commands_disabled: bool
    command_context_known: bool
    event: object = field(repr=False)
    tool_source_permissions: Mapping = field(default_factory=dict)

    def plugin_state(self, name, activated, platforms=(), reserved=False):
        if not activated:
            return "disabled"
        if self.disabled_plugins is None:
            return "unknown"
        if not reserved and (
            name in self.disabled_plugins or any(name not in names for names in self.plugin_allowlists)
        ):
            return "blocked"
        if platforms and self.platform is not None and self.platform not in platforms:
            return "blocked"
        return "available"

    def tool_permission(self, name, module=None):
        if self.tool_permissions is None:
            return "unknown"
        permission = self.tool_source_permissions.get((name, module), self.tool_permissions.get(name, "member"))
        return permission if permission in ("member", "admin") else "unknown"

    def can_query(self, settings, name, own_plugin):
        if own_plugin is None or self.plugin_state(PLUGIN_NAME, own_plugin.active) != "available":
            return False
        permission = self.tool_permission(name, own_plugin.metadata.module_path)
        return (settings.allow_public_query or self.operator) and (
            permission == "member" or (permission == "admin" and self.operator)
        )
