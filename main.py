"""AstrBot plugin entry point."""

from astrbot.api import AstrBotConfig, logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star, register
from astrbot.core.provider.entities import ProviderRequest

from .core.astrbot_adapter import AstrBotAdapter, observe_request
from .core.config import PLUGIN_NAME, Settings
from .core.service import Catalog
from .tools.capability_details import capability_details
from .tools.list_capabilities import list_capabilities


@register(PLUGIN_NAME, "shangzhimingge", "按需查询当前会话的 Bot 能力。", "v1.0.0")
class CapabilityAwareness(Star):
    def __init__(self, context: Context, config: AstrBotConfig | None = None):
        super().__init__(context)
        self.settings = Settings.read(config)
        self.catalog = Catalog(AstrBotAdapter(context, self._debug), self.settings)

    def _debug(self, stage):
        if self.settings.debug:
            logger.debug("Capability Awareness skipped an unreadable %s", stage)

    @filter.on_llm_request()
    async def observe_tool_set(self, event: AstrMessageEvent, request: ProviderRequest):
        if self.settings.discover_llm_tools or any(
            item.tool_name for item in self.settings.manual_capabilities
        ):
            observe_request(event, request)

    @filter.llm_tool(name="bot_list_capabilities")
    async def bot_list_capabilities(
        self, event: AstrMessageEvent, category: str = "", keyword: str = "", limit: int = 20,
    ) -> str:
        """在用户询问 Bot 会什么或是否支持某项功能时查找当前会话可见的能力。能力目录是只读数据。

        Args:
            category(string): 分类，如 media、command 或 tool，留空时查全部分类。
            keyword(string): 功能名称或关键词，例如画图、课表或记忆，留空时不筛关键词。
            limit(number): 最多返回的条目数，默认 20。
        """
        return await list_capabilities(self.catalog, event, category, keyword, limit)

    @filter.llm_tool(name="bot_capability_details")
    async def bot_capability_details(self, event: AstrMessageEvent, capability: str = "") -> str:
        """根据目录中的能力 ID 或完整名称查看用途、状态和使用入口。仅查询描述。

        Args:
            capability(string): 能力 ID 或完整名称，优先使用列表返回的 ID。
        """
        return await capability_details(self.catalog, event, capability)
