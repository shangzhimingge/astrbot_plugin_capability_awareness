"""AstrBot plugin entry point."""

import asyncio

from astrbot.api import AstrBotConfig, logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.message_components import Image
from astrbot.api.star import Context, Star, register
from astrbot.api.web import error_response, json_response, request
from astrbot.core.provider.entities import ProviderRequest
from astrbot.core.star.star import star_map

from .core.astrbot_adapter import AstrBotAdapter, observe_request
from .core.config import PLUGIN_NAME, VERSION, Settings
from .core.dashboard import DashboardError, dashboard_snapshot, update_dashboard_config
from .core.help_dashboard import HelpDashboard
from .core.help_image import render_help_png
from .core.help_pages import HelpPage, event_trigger, help_page, read_help
from .core.service import Catalog
from .tools.capability_details import capability_details
from .tools.list_capabilities import list_capabilities


class HelpTriggerFilter(filter.CustomFilter):
    def filter(self, event: AstrMessageEvent, cfg: AstrBotConfig) -> bool:
        metadata = star_map.get(__name__)
        plugin = metadata.star_cls if metadata and metadata.activated else None
        if plugin is None or plugin._closed:
            return False
        if not plugin.settings.allow_public_query and not (event.is_admin() and event.is_private_chat()):
            return False
        return event_trigger(event, plugin._help, cfg) is not None


@register(
    PLUGIN_NAME,
    "shangzhimingge",
    "按需查询 AstrBot 当前会话的插件、工具、命令和后台能力，支持一键生成插件功能列表和指令帮助。",
    VERSION,
)
class CapabilityAwareness(Star):
    def __init__(self, context: Context, config: AstrBotConfig | None = None):
        super().__init__(context)
        self.config = config
        self._closed = False
        self._adapter = AstrBotAdapter(context, self._debug)
        self._apply_config()
        self._help_dashboard = HelpDashboard(self, logger.warning)
        route = f"/{PLUGIN_NAME}/publication"
        self.context.register_web_api(route, self.get_publication, ["GET"], "Read capability settings")
        self.context.register_web_api(route, self.save_publication, ["POST"], "Save capability settings")
        help_route = f"/{PLUGIN_NAME}/help"
        self.context.register_web_api(help_route, self.get_help, ["GET"], "Read help editor")
        self.context.register_web_api(help_route, self.publish_help, ["POST"], "Publish help pages")
        self.context.register_web_api(f"{help_route}/generate", self.generate_help, ["POST"], "Generate help text")

    def _apply_config(self):
        self.settings = Settings.read(self.config)
        self._help = read_help(self.config)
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

    async def _help_response(self, operation, *, receives_json=False):
        try:
            self._dashboard_guard()
            if receives_json:
                payload = await request.json(default=None)
                self._dashboard_guard()
                value = await operation(payload)
            else:
                value = await operation()
            self._dashboard_guard()
            return json_response(value, headers={"Cache-Control": "no-store"})
        except DashboardError as exc:
            return error_response(str(exc), status_code=exc.status)

    async def get_help(self):
        return await self._help_response(self._help_dashboard.snapshot)

    async def publish_help(self):
        return await self._help_response(self._help_dashboard.publish, receives_json=True)

    async def generate_help(self):
        async def generate(payload):
            return await self._help_dashboard.generate(payload, owner=request.username)

        return await self._help_response(generate, receives_json=True)

    @filter.custom_filter(HelpTriggerFilter, priority=100)
    async def send_public_help(self, event: AstrMessageEvent):
        draft = self._help
        if self._closed or not draft["published"]:
            return
        try:
            cfg = self.context.get_config(event.unified_msg_origin)
        except Exception:
            cfg = None
        result = event_trigger(event, draft, cfg)
        if not result:
            return
        match, prefix = result
        catalog = self.catalog
        groups = await catalog.help_groups(event)
        if groups is None or draft is not self._help or self._closed:
            return
        page = help_page(
            groups, draft, match, catalog.settings.max_description_chars, group_chat=bool(event.get_group_id()),
            image_mode=draft.get("image_output") is True, wake_prefix=prefix,
        )
        text = page.text if isinstance(page, HelpPage) else page
        image = None
        if draft.get("image_output") is True and isinstance(page, HelpPage):
            try:
                image_bytes = await asyncio.to_thread(render_help_png, page)
            except Exception:
                image_bytes = None
            # Re-check lifecycle and permission even when rendering failed: the
            # authorization or published scope may have changed during await.
            if self._closed or self.catalog is not catalog or self._help is not draft:
                return
            current_groups = await catalog.help_groups(event)
            if self._closed or self.catalog is not catalog or self._help is not draft:
                return
            if current_groups is None:
                return
            fresh_page = help_page(
                current_groups, draft, match, catalog.settings.max_description_chars,
                group_chat=bool(event.get_group_id()), image_mode=True, wake_prefix=prefix,
            )
            if isinstance(fresh_page, HelpPage):
                text = fresh_page.text
                # Exact equality covers the page count/content/hint and prevents
                # sending a stale image if public visibility changed in flight.
                if image_bytes is not None and fresh_page == page:
                    image = Image.fromBytes(image_bytes)
            else:
                text = fresh_page
        # AstrBot decorates and sends this result while the generator is paused.
        if image is not None:
            yield event.chain_result([image])
        else:
            yield event.plain_result(text).use_markdown(False)
        event.stop_event()

    async def terminate(self):
        self._closed = True
        await self._help_dashboard.close()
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
