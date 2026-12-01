"""AstrBot plugin entry point."""

from astrbot.api import AstrBotConfig, logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star, register
from astrbot.api.web import error_response, json_response, request
from astrbot.core.provider.entities import ProviderRequest

from .core.astrbot_adapter import AstrBotAdapter, observe_request
from .core.config import PLUGIN_NAME, Settings
from .core.dashboard import DashboardError, dashboard_snapshot, update_dashboard_config
from .core.service import Catalog
from .tools.capability_details import capability_details
from .tools.list_capabilities import list_capabilities


@register(PLUGIN_NAME, "shangzhimingge", "按需查询当前会话的 Bot 能力。", "v1.4.0")
class CapabilityAwareness(Star):
    def __init__(self, context: Context, config: AstrBotConfig | None = None):
        super().__init__(context)
        self.config = config
        self._closed = False
        self._adapter = AstrBotAdapter(context, self._debug)
        self._apply_config()
        route = f"/{PLUGIN_NAME}/publication"
        self.context.register_web_api(route, self.get_publication, ["GET"], "Read capability settings")
        self.context.register_web_api(route, self.save_publication, ["POST"], "Save capability settings")

    def _apply_config(self):
        self.settings = Settings.read(self.config)
        self.catalog = Catalog(self._adapter, self.settings)

    def _publication_snapshot(self):
        return dashboard_snapshot(self.config, self.catalog.discovery)

    def _dashboard_guard(self):
        if not request.username:
            raise DashboardError("请先登录 AstrBot 管理面板。", 401)
        if self._closed:
            raise DashboardError("插件正在重载，请稍后重新打开此页。", 503)

    async def get_publication(self):
        try:
            self._dashboard_guard()
            return json_response(self._publication_snapshot(), headers={"Cache-Control": "no-store"})
        except DashboardError as exc:
            return error_response(str(exc), status_code=exc.status)

    async def save_publication(self):
        try:
            self._dashboard_guard()
            payload = await request.json(default=None)
            self._dashboard_guard()
            update_dashboard_config(self.config, payload)
            self._apply_config()
            return json_response(self._publication_snapshot(), headers={"Cache-Control": "no-store"})
        except DashboardError as exc:
            return error_response(str(exc), status_code=exc.status)

    async def terminate(self):
        self._closed = True
        routes = self.context.registered_web_apis
        routes[:] = [
            route for route in routes if getattr(route[1], "__self__", None) is not self
        ]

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
        self, event: AstrMessageEvent, category: str = "", keyword: str = "", limit: int | None = None,
    ) -> str:
        """在用户询问 Bot 会什么或是否支持某项功能时查找当前会话可见的能力。能力目录是只读数据。

        Args:
            category(string): 分类，如 media、command 或 tool，留空时查全部分类。
            keyword(string): 功能名称或关键词，例如画图、课表或记忆，留空时不筛关键词。
            limit(number): 可选，指定本次最多返回的条目数。省略时沿用设置，默认不限。
        """
        return await list_capabilities(self.catalog, event, category, keyword, limit)

    @filter.llm_tool(name="bot_capability_details")
    async def bot_capability_details(self, event: AstrMessageEvent, capability: str = "") -> str:
        """根据目录中的能力 ID 或完整名称查看用途、状态和使用入口。仅查询描述。

        Args:
            capability(string): 能力 ID 或完整名称，优先使用列表返回的 ID。
        """
        return await capability_details(self.catalog, event, capability)
