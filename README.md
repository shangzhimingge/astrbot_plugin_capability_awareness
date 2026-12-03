# Bot 能力认知

Bot 能力认知是一个 AstrBot 插件。用户问「你会什么」「可以画图吗」「能查课表吗」时，模型可以按关键词查询当前会话的能力目录，再根据状态和使用入口回答。目录由插件、LLM 工具、普通命令、命令组和人工维护的后台能力组成。

## 安装

适配 **AstrBot 4.29.x 和 4.30.x**（最低 4.29.0）、Python 3.12+，以及支持 Function Calling 的聊天模型。本插件使用 AstrBot 与 Python 标准库。

1. 打开 AstrBot WebUI 的插件页，点击右下角的「安装插件」。
2. 选择 URL 安装，填入项目仓库地址并启用「Bot 能力认知」。
3. 如果当前人格使用工具白名单，加入 `bot_list_capabilities` 和 `bot_capability_details`。如果 WebUI 中对这两个工具设置了管理员权限，相应查询仅在管理员私聊中可用。
4. 到插件配置中公开要介绍的条目，或添加人工能力。刚安装时，普通用户可以查询本插件自己的能力条目。已安装的其他插件可以在管理员私聊中核对 ID，确认适合公开后再添加。

安装入口见 [AstrBot WebUI 文档](https://docs.astrbot.app/use/webui.html)。仓库地址为 [astrbot_plugin_capability_awareness](https://github.com/shangzhimingge/astrbot_plugin_capability_awareness)。

## 能力公开管理页面

在 AstrBot WebUI 进入 **插件 → Bot 能力认知 → 能力公开管理**。页面从实例读取已安装插件，按名称或 ID 搜索，按启用状态或「不公开」分组筛选。每个插件可以分别勾选简介、工具和命令，简介、工具、命令三个表头的复选框可以分别全选当前筛选结果。管理类简介和本插件内置简介在列表中显示为固定状态。

- 页面打开时读取插件齿轮中的当前设置，已有单项和批量规则会反映在勾选状态上。工具或命令的半选表示只公开了部分条目。
- 保存写回同一份配置，在当前插件实例中立即生效。重新读取可以同步齿轮或其他管理页面的修改。页面发现配置版本冲突时会要求重新读取。
- 「自动公开已启用插件（含以后安装）」可单独选简介、工具或命令，也可用「全部」同时选择三项。关闭某类自动公开会清除该列的勾选和该类公开规则。仅取消表格中的某个插件时，其余插件的勾选会保留。
- 每行右侧的「不公开」会把该插件移到列表末尾，并覆盖自动公开、逐项规则和绑定到该插件的手动能力。取消「不公开」后，按当时的公开规则重新判断。管理员私聊仍可按权限查看。
- 「单次查询条数」和「单条说明最大字符数」默认留空，表示不限。以前保存的数值仍生效，清空并保存即可取消相应上限。说明仍需通过原有安全检查。
- 查询和发现设置可在页面下方维护。手动能力与已审阅说明仍在插件齿轮中维护，页面保存会保留其内容。
- 管理页面依赖 AstrBot Dashboard 的登录与插件权限。勾选改变能力目录的公开范围，实际查询继续遵守会话和工具权限。

### 功能列表与帮助

1. 在「公开范围」勾选希望普通用户查看的插件能力并保存。
2. 打开「功能列表与帮助」，选择 AstrBot 已配置的聊天模型，点击「一键生成」。模型按来源分组，可按来源筛选并搜索模型。也可以点击「仅用本地资料生成」，直接整理插件文档、源码说明和候选触发词。
3. 在「聊天预览」切换总表或单个插件。总表每项只显示简短功能名。可以编辑列表显示名、帮助说明、列表标题，以及功能列表和指令帮助的触发词。
4. 点击「保存并发布」后，在群聊或私聊输入触发词。所有说明由已发布草稿提供，触发时无需请求模型。

| 默认输入 | 结果 |
| --- | --- |
| `功能列表` | 当前会话可见的功能总表。 |
| `功能列表 2` | 总表第 2 页。 |
| `功能帮助 1` | 查看列表中编号为 1 的功能，也支持使用总表中的显示名。 |
| `功能帮助 1 2` | 指定插件帮助的第 2 页。 |
| `功能帮助` | 显示使用方式。 |

两组触发词可分别填写多项，每行一个，也可用中英文逗号或顿号分隔。每组最多 20 个，每个最多 48 字，填入时省略唤醒前缀。旧版保存的单个触发词会自动读取。

例如两组都填入「帮助」，就可以发送 `帮助` 查看总表，发送 `帮助 大学课表` 或 `帮助 2` 查看指定功能，发送 `帮助 第2页` 翻到总表第 2 页。插件帮助用 `帮助 2 3` 查看第 2 个功能的帮助第 3 页。如果多个触发词有相同前缀，优先匹配完整且较长的触发词。

总表优先使用已编辑的简称或插件的展示名。如果它们不可用，会从已安装插件的本地 README 起始部分提取标题和简介，优先选用中文 README。公开了插件简介时，所选模型也可参考 README 简介来拟定简称。旧版生成的「功能 2」「插件 3」等编号占位会自动替换。有些插件仍缺少可确认的名称，可以在「列表显示名」中补填。

生成帮助说明时，模型会参考已公开的注册信息、已审阅说明及本地插件文档。简介取自 README，命令用途来自 README 或本地的 USAGE、HELP、COMMANDS 等常见帮助文档中能与已公开命令对应的片段。生成时还会在本地静态解析已公开命令所处的 Python 模块，例如插件的 main.py。模型可获得注册处理函数的简短文档字符串和固定消息类型等线索。分析期间不运行插件源码，也不会向模型发送整份代码。生成分批进行，模型超时的批次会改用本地资料，之后缩小模型批次。小批次再次超时或模型调用失败时，剩余条目继续使用本地资料。「每批模型超时（秒）」默认为 50，可设为 5 至 300 的整数。修改后即可用于下一次生成，保存并发布会记住设置。页面通过短请求查询生成进度，因此长超时也无需单次页面请求一直等待。此过程保留已有的草稿说明，完成后可在页面预览和编辑。帮助页按聊天命令、模型工具和补充能力分段。缺少可靠说明的命令只显示注册名，旧版的登记提示和重复套话会自动省略。发送时会重新应用公开范围、排除规则和当前会话权限。预览使用全局公开范围，具体会话的结果可能更少。

公开简介的插件如果使用已注册的消息监听器，生成时也会尝试识别字面触发词，以及部分使用配置前缀和固定命令映射的触发词。编辑区会列出候选项，两个功能下拉列表会标出各插件的候选数量。核对后点击「加入用法」，可编辑触发词、说明以及群聊或私聊展示范围，再保存发布。候选词中标出的默认前缀仅作示例，实际以来源插件设置为准。补充用法只出现在公开帮助页，执行和权限由来源插件处理。自定义过滤和复杂分支可能无法静态确认。

聊天中的功能列表和指令帮助经由 AstrBot 的正常回复链发送，可由已启用的输出插件按各自规则转成图片。使用文转图片时，检查它是否处理普通插件回复，以及当前页的文字长度是否达到转换阈值。支持按回复类型筛选的输出插件中，应允许文转图步骤处理普通回复。

## 配置

| 配置 | 默认值 | 含义 |
| --- | --- | --- |
| `allow_public_query` | `true` | 允许在普通会话查询已经公开且当前可用的条目。 |
| `discover_plugins` | `true` | 发现 AstrBot 注册表中的插件。 |
| `discover_llm_tools` | `true` | 发现已注册的 Function Tools。 |
| `discover_commands` | `true` | 发现当前注册名下的命令、命令组和子命令。 |
| `hide_admin_only` | `true` | 管理员私聊也隐藏管理类条目。普通用户和群聊始终隐藏这些条目。 |
| `include_disabled_plugins` | `false` | 管理员私聊列表包含停用、受限和无法核实的条目。关闭时仍可按已知 ID 查这些条目的详情。 |
| `cache_ttl_seconds` | `300` | 已审阅说明的缓存时间，范围 0～3600 秒，0 关闭缓存。注册状态、权限与请求工具集每次查询重新核对。 |
| `max_capabilities` | 不限 | 管理页留空，插件配置中对应 `0`。填写 1～100 可限制单次返回条数。 |
| `max_description_chars` | 不限 | 管理页留空，插件配置中对应 `0`。填写 32～400 可限制说明的显示长度。 |
| `public_entries` | `[]` | 公开条目的完整 ID 或批量规则。支持 `plugin:*`、`tool:*:*`、`command:*:*` 以及指定插件的工具或命令规则。 |
| `reviewed_descriptions` | `[]` | 按条目 ID 录入审阅过的原始说明。第三方原文变化或含可疑内容时，恢复显示通用说明。 |
| `manual_capabilities` | `[]` | 在 WebUI 中按模板逐项添加人工能力。 |
| `debug` | `false` | 记录发生降级的环节，日志仅含固定类别。 |

公开课表功能时，可以只添加命令条目，例如 `command:astrbot_plugin_course:课表`。命令名称以当前实例登记值为准。若希望普通用户用「查课表」这类关键词搜到它，可另建人工条目，填写中文名称、说明和 `command_name`。手动绑定仍会核对来源、命令开关和当前会话权限。

### 批量公开

在「发现条目的公开范围」中按需添加规则，每条占一个输入框。

| 规则 | 公开范围 |
| --- | --- |
| `plugin:*` | 已启用且当前会话可用的插件简介。 |
| `tool:*:*` | 已启用插件在当前会话可用的 LLM 工具。 |
| `command:*:*` | 已启用插件在当前会话可用的聊天命令。 |
| `command:astrbot_plugin_course:*` | 课表插件中满足当前会话条件的普通命令和命令组。 |
| `tool:astrbot_plugin_omnidraw:*` | OmniDraw 在当前会话可用、并实际提供给模型的工具。 |
| `command:astrbot_plugin_course:课表` | 单独公开一项，原有完整 ID 继续有效。 |
| `exclude:astrbot_plugin_course` | 课表插件及其相关条目不向普通用户公开。 |

批量规则会匹配该范围内以后新安装或新注册的条目。工具和命令也可以按单个插件限定公开范围。管理类、禁用和无权访问的条目仍受原有过滤规则约束。

### 手动能力示例

在 WebUI 的「手动维护的能力」里添加记录。下面的绘图示例先展示来源插件启用情况，`tool_name` 或 `command_name` 填入真实注册名后，详情才会判断实际入口。

```yaml
id: drawing
name: 图片生成
description: 可以根据用户描述生成图片
category: media
source_plugin: astrbot_plugin_omnidraw
requires_enabled_plugin: true
public: true
invocable: true
permission: member
tool_name: ''
command_name: ''
platforms: []
```

- `permission` 支持 `member` 和 `admin`，省略时按 `admin` 处理。公开条目还要通过当前会话检查。
- `source_plugin` 填插件注册名。填写来源后始终检查来源是否存在并启用，包括会话级限制。`requires_enabled_plugin: false` 允许无来源的非调用型条目。
- `tool_name`、`command_name` 二选一。聊天命令填完整名称并省略唤醒前缀，例如 `课表 本周`。绑定成功后，自动发现开关仍可独立隐藏该来源条目。
- `invocable: false` 适合后台能力。`platforms` 可以限制平台适配器，空列表表示沿用来源插件的范围。

| 人工条目示例 | 来源插件注册名 | 入口填写方式 |
| --- | --- | --- |
| 表达与黑话学习 | `astrbot_plugin_self_learning` | 后台，`invocable: false` |
| 长期对话记忆 | `astrbot_plugin_livingmemory` | 后台，`invocable: false` |
| 群聊场景与多媒体理解 | `astrbot_plugin_context_aware` | 后台，`invocable: false` |
| 生活日程 | `astrbot_plugin_life_scheduler` | 依安装版本填写实际工具或命令 |
| 群聊回复决策 | `astrbot_plugin_group_chat_plus` | 后台，`invocable: false` |
| 图片生成 | `astrbot_plugin_omnidraw` | 依安装版本填写实际工具或命令 |
| QQ 空间能力 | `astrbot_plugin_qzone_ultra` | 逐项核对入口和权限，公开说明由管理员确认 |

## LLM 查询工具

| 工具 | 示例参数 | 用途 |
| --- | --- | --- |
| `bot_list_capabilities` | `{"category":"media","keyword":"图片","limit":5}` | 按分类、关键词、数量查能力。省略分类可跨分类搜索。 |
| `bot_capability_details` | `{"capability":"manual:drawing"}` | 按完整 ID 或名称查询用途、状态、权限和使用入口。 |

`status` 可为 `available`、`disabled`、`blocked` 或 `unknown`。`invocation` 可为 `llm_tool`、`chat_command`、`background`、`unverified` 或 `none`。插件条目的 `available` 表示来源在当前会话启用，是否有可调用入口以相应工具或人工能力详情为准。用户只想确认「能不能画图」时，模型可在查询后说明结果，绘图由原插件的独立入口负责。

## 权限与隐私

- 普通用户和群聊只能查看已明确公开、满足权限且当前可用的能力。隐藏条目与不存在的条目共用查询结果。管理员私聊可以查看非公开能力，并可显式开启管理类说明和不可用条目。
- 查询按本次会话读取插件范围、插件启停和框架的工具权限。LLM 工具还必须存在于实际请求的可调用工具集，且注册来源一致。命令检查基本的消息类型、平台、启停、权限和上级命令组。自定义过滤器及命令处理器保持原状。
- 第三方自由文本默认只显示通用说明。管理员审阅后可逐项允许展示，原始说明须仍与审阅文本相同。模型可见字段不包含配置值、工具参数默认值、公开目录之外的私聊数据、安装路径或凭据。
- 每轮请求的只读观察钩子仅在事件上保留当前请求的弱引用。用户真正发起查询时才读取工具清单、扫描目录并过滤权限，目录也不会自动加入提示词。

## 兼容性

本插件通过 AstrBot 注册查询工具。请求观察钩子独立于 ContextAware 的上下文构建、LivingMemory 的记忆、AstrNa 的工具、GCP 的回复决策，以及 Splitter、OutputPro 等输出处理。Self Learning、Congling、OmniDraw、QQ 空间 Ultra、Life Scheduler 和 Stealer 的现有入口继续由各插件处理。来源不存在或停用时，目录按当前状态降级。

### Group Chat Plus

- 普通群聊回复和实验性私聊回复在审查版本中通过 `event.request_llm(tool_set=...)` 进入 AstrBot 主 Agent。两条链从注册表构建工具集，GCP 的 `on_llm_request` 还会合并插件工具，因此支持本插件注册的两个查询工具。实际使用取决于聊天模型、工具启停和本次请求。
- GCP 的工具提醒开关和人格提醒过滤只影响提醒文本。GCP 普通回复钩子可以在 AstrBot 初步筛选后重新合并工具。本插件仍独立核对自身及被查询条目的会话范围和权限。
- GCP 的决策模型和独立主动对话生成有直接调用 `provider.text_chat` 且关闭工具的路径，这些路径无法调用本插件。若某个 GCP 版本的普通用户回复也走此路径，最小兼容改动是仅将该回复路径接入已有的 `event.request_llm(tool_set=...)` 与主 Agent 工具循环，沿用该会话和人格已有授权的工具集合。判断与主动生成路径可保留原逻辑。

源码核对基于 [AstrBot v4.30.2](https://github.com/AstrBotDevs/AstrBot/tree/v4.30.2)、[AstrBot v4.29.0](https://github.com/AstrBotDevs/AstrBot/tree/v4.29.0)、[AstrBot v4.29.4 主 Agent](https://github.com/AstrBotDevs/AstrBot/blob/v4.29.4/astrbot/core/astr_main_agent.py)、[GCP 群聊回复](https://github.com/Him666233/astrbot_plugin_group_chat_plus/blob/aa97e0e35a18733e73db753238dd2a3021446e42/utils/reply_handler.py)、[GCP 私聊回复](https://github.com/Him666233/astrbot_plugin_group_chat_plus/blob/aa97e0e35a18733e73db753238dd2a3021446e42/private_chat/private_chat_utils/private_chat_reply_handler.py)和 [GCP 主动生成](https://github.com/Him666233/astrbot_plugin_group_chat_plus/blob/aa97e0e35a18733e73db753238dd2a3021446e42/utils/proactive_chat_manager.py)。[Self Manager](https://github.com/advent259141/astrbot_plugin_self_manager)仅用于了解前例，项目代码独立实现。

## 已知限制

- 未登记的后台功能需要人工添加。插件启用也只能表明 AstrBot 已登记该能力，第三方服务的登录状态、额度、连通性和动态权限由来源插件在实际使用时验证。
- 外部 MCP 工具、自定义命令过滤器和缺少可信来源信息的工具会保守降级。会重写工具对象且抹去来源的执行器模式，可能显示为无法核实。
- 自动发现显示命令的规范路径。重名、别名路由与第三方权限判断仍以 AstrBot 的实际调度结果为准。

## 测试

在仓库根目录执行以下命令。测试依赖 Python 标准库，模拟 AstrBot 4.29/4.30 的插件注册表、事件、命令过滤器、工具集、会话禁用与资源权限接口。

```shell
python -m unittest discover -v
node --test tests/test_publication_rules.mjs
```

测试覆盖公开目录、管理员私聊隔离、会话插件限制、实际工具集替换、重载、命令组继承、停用转换、异常元数据、大量插件和缓存。GCP、AstrNa 与 ContextAware 的联机联调需要配置相应插件与聊天模型的独立部署。

## 后续计划

- 为 AstrBot 后续版本的只读能力接口补充兼容测试。
- 增加隔离环境下的公开条目预览与 GCP 端到端测试。

项目使用 [MIT License](LICENSE)。
