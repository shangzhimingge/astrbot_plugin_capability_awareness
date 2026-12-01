"""Catalog records and per-query filtering."""

from dataclasses import dataclass

from .sanitizer import is_management


@dataclass(frozen=True, slots=True)
class Entry:
    id: str
    name: str
    kind: str
    category: str
    source: str
    description: str
    enabled: bool | None
    status: str
    permission: str = "member"
    public: bool = False
    invocation: str = "none"
    usage: str = ""
    version: str = ""
    reason: str = ""

    def render(self, detail=False):
        value = {
            "id": self.id,
            "name": self.name,
            "kind": self.kind,
            "category": self.category,
            "description": self.description,
            "status": self.status,
            "invocation": self.invocation,
        }
        if detail:
            value.update(
                enabled=self.enabled,
                source_plugin=self.source or None,
                permission=self.permission,
                usage=self.usage or None,
            )
            if self.version:
                value["version"] = self.version
            if self.reason:
                value["reason"] = self.reason
        return value


def visible(entry, access, settings, detail=False):
    restricted = entry.permission != "member" or is_management(entry.name)
    if not access.operator:
        return (
            entry.public and not settings.excludes(entry.source)
            and not restricted and entry.status == "available"
        )
    if restricted and settings.hide_admin_only:
        return False
    return entry.status == "available" or detail or settings.include_disabled_plugins


def search(entries, settings, category="", keyword="", limit=None):
    category = category.strip().casefold()[:96] if type(category) is str else ""
    keyword = keyword.strip().casefold()[:120] if type(keyword) is str else ""
    cap = settings.max_capabilities
    if type(limit) in (int, float) and 1 <= limit < float("inf"):
        requested = int(limit)
        cap = requested if cap is None else min(cap, requested)
    matches = [
        item for item in entries
        if (not category or category == item.category.casefold())
        and (
            not keyword
            or any(keyword in part.casefold() for part in (
                item.id, item.name, item.description, item.source, item.category,
            ))
        )
    ]
    matches.sort(key=lambda item: (item.kind != "manual", item.status != "available", item.id.casefold()))
    return matches[:cap], len(matches)
