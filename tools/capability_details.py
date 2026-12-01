"""Read-only lookup by visible catalog ID or exact display name."""

from ..core.service import reply, unavailable


async def capability_details(catalog, event, capability):
    entries = await catalog.visible_entries(event, "bot_capability_details", detail=True)
    if entries is None:
        return unavailable()
    if type(capability) is not str or len(capability) > 210:
        capability = ""
    key = capability.strip().casefold()
    for item in entries:
        if item.id.casefold() == key:
            return reply(status="ok", capability=item.render(detail=True))
    matches = sorted(
        (item for item in entries if item.name.casefold() == key), key=lambda item: item.id,
    )
    if len(matches) == 1:
        return reply(status="ok", capability=matches[0].render(detail=True))
    if matches:
        return reply(
            status="ambiguous", message="有多项同名能力，请使用能力 ID。",
            results=[item.render() for item in matches[:catalog.settings.max_capabilities]],
        )
    return reply(status="not_found", message="当前会话的目录中没有这项能力。")
