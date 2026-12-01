"""Read-only catalog search."""

from ..core.registry import search
from ..core.service import reply, unavailable


async def list_capabilities(catalog, event, category, keyword, limit):
    entries = await catalog.visible_entries(event, "bot_list_capabilities")
    if entries is None:
        return unavailable()
    matches, total = search(entries, catalog.settings, category, keyword, limit)
    return reply(
        status="ok", total=total, results=[item.render() for item in matches],
        truncated=total > len(matches),
    )
