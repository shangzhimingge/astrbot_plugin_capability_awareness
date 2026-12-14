<div align="center">
  <img src="https://raw.githubusercontent.com/shangzhimingge/astrbot_plugin_capability_awareness/38fafe45a477186d76edc3b03026c196468a369a/logo.png" width="156" alt="Bot 能力认知 Logo，头戴金色光环、抱着能力手册的青发 Q 版小助手" />
  <h1>Bot 能力认知</h1>
  <p><strong>「你会什么？」让 AstrBot 按当前会话的可用能力回答。支持一键生成插件功能列表和指令帮助。</strong></p>
  <p>
    <a href="https://github.com/shangzhimingge/astrbot_plugin_capability_awareness"><img src="https://img.shields.io/badge/version-v1.15.0-blue.svg" alt="Version v1.15.0" /></a>
    <a href="./LICENSE"><img src="https://img.shields.io/badge/license-MIT-green.svg" alt="MIT License" /></a>
    <a href="https://github.com/AstrBotDevs/AstrBot"><img src="https://img.shields.io/badge/AstrBot-%3E%3D4.29.0-orange.svg" alt="AstrBot 4.29.0+" /></a>
    <a href="https://www.python.org/"><img src="https://img.shields.io/badge/python-3.12%2B-blue.svg" alt="Python 3.12+" /></a>
  </p>
  <p>
    <img src="https://count.samhou.moe/@shangzhimingge-cap-awareness?theme=booru-jaypee" alt="仓库访问计数器" />
  </p>
  <p>
    <a href="#快速安装">快速安装</a> ·
    <a href="#webui-使用">WebUI 使用</a> ·
    <a href="#llm-查询工具">LLM 查询工具</a> ·
    <a href="#配置">配置参考</a> ·
    <a href="#兼容性">兼容性</a> ·
    <a href="./CHANGELOG.md">更新日志</a>
  </p>
</div>

## 功能概览

| 场景 | 插件能做什么 |
| --- | --- |
| 用户问「能画图吗」「能查本周课表吗」 | 模型按需查询当前会话的能力目录，确认状态和实际入口后再回答。 |
| 管理员要制作功能菜单 | 一键生成插件功能列表和指令帮助，编辑说明、合并别名、拖拽排序后，可按文字或图片形式发布。 |
| 管理员要整理公开目录 | 在 WebUI 按插件控制简介、工具和命令的公开范围，也可手动补充后台能力。 |
| 用户想看完整菜单或某个指令的用法 | 在聊天中发送功能列表或指令帮助的触发词，查看已经审阅发布的内容。 |
| 插件未启用、权限不足或入口无法核实 | 目录按当前会话的可见性和权限返回结果，交由原插件的入口处理实际调用。 |

能力目录涵盖插件简介、LLM 工具、命令组、普通命令和人工维护的能力。插件只查询和展示目录，读取第三方信息时会过滤私有数据和敏感内容。

## 快速安装

适配 **AstrBot 4.29.x / 4.30.x**，最低 **4.29.0**，使用 **Python 3.12+**。图片帮助使用 AstrBot 已安装的 Pillow。要让模型在普通聊天中主动查询能力，所选聊天模型需支持 Function Calling。

1. 在 AstrBot WebUI 打开「插件 → 安装插件」，选择 URL 安装。
2. 粘贴仓库地址，安装并启用「Bot 能力认知」。

   ```text
   https://github.com/shangzhimingge/astrbot_plugin_capability_awareness
   ```

3. 如果当前人格使用工具白名单，加入 `bot_list_capabilities` 和 `bot_capability_details`。如果 WebUI 为这两个工具设置管理员权限，相应查询仅在管理员私聊可用。
4. 打开「插件 → Bot 能力认知 → 能力公开管理」，勾选要公开的能力并保存。默认公开本插件的简介，其他插件的公开范围由管理员设置。

安装入口参见 [AstrBot WebUI 文档](https://docs.astrbot.app/use/webui.html)。

## WebUI 使用

管理页采用 [Material Design 3](https://m3.material.io/) 风格的语义配色、圆角卡片与响应式布局，支持浅色和深色主题（优先沿用 AstrBot 传递的主题，否则跟随系统）；插件概览实时显示已安装、已启用、简介已选和不公开数量。鼠标或键盘均可切换页面标签。

### 设置公开范围

「公开范围」会读取当前安装的插件。可以按名称或 ID 搜索，按启用状态或「不公开」筛选。

| 操作 | 生效范围 |
| --- | --- |
| 勾选「简介」「工具」「命令」 | 分别公开该插件的能力类别。半选表示只有部分工具或命令公开。 |
| 勾选列标题 | 全选当前筛选结果中该列可编辑的项目。 |
| 开启自动公开 | 应用于当前和今后安装的已启用插件。可单独选一类，或用「全部」开启三类。 |
| 关闭某类自动公开 | 清除对应列的勾选和公开规则。仅取消表格中的某个插件时，保留其余插件的勾选。 |
| 将插件设为「不公开」 | 将该插件放到列表末尾并覆盖自动、逐项和绑定到该插件的人工公开规则。管理员私聊仍可按权限查询。 |

点击保存后，即时更新当前插件的配置。重新读取可同步齿轮页或其他管理页面的修改，出现版本冲突时页面会提示重新读取。描述字符上限和单次返回条数都可留空，表示不限。手动能力与审阅说明在插件齿轮页维护，公开范围页面保存时会保留这些记录。

### 生成功能列表与帮助

1. 先保存公开范围，再切到「功能列表与帮助」。
2. 按来源筛选或搜索聊天模型，点击「一键生成」。也可点击「仅用本地资料生成」，直接整理插件文档、源码说明和候选触发词。
3. 在「聊天预览」选择总表或插件，编辑简称、说明、触发词和候选用法。下拉列表分别标明已加入草稿的配置指令、别名和待核对候选的数量。
4. 点击「保存并发布」。群聊或私聊只读取已发布草稿，查看帮助时无需请求模型。

新增插件后，在「公开范围」保存该插件的公开项（已设为自动公开时可跳过），再切回「功能列表与帮助」。在「编辑帮助」中选中插件，点击「仅生成此插件」。页面会预览该插件的帮助，其他插件的功能名、说明和候选触发词会保留。已选可用模型时沿用该模型和每批超时设置，否则使用本地资料。确认后点「保存并发布」。

| 生成设置 | 用法 |
| --- | --- |
| 每批模型超时 | 默认 50 秒，可设为 5–300 的整数。修改值可直接生成，保存并发布会记住设置。 |
| 模型超时回退 | 当前批次转用本地资料，下一批缩小规模。小批次再次超时或模型调用失败后，余下条目用本地资料整理，已有草稿说明会保留。 |
| 候选触发词 | 核对后点「加入用法」，可编辑文字和群聊或私聊展示范围。识别到多种前缀时，可在候选行选择要展示的写法。 |
| 图片输出 | 默认开启。关闭后点击「保存并发布」，聊天中的功能总表与插件帮助恢复为文字发送。 |

**识别自定义指令**：在「公开范围」勾选来源插件的简介和需要展示的命令，保存后再点「一键生成」「仅用本地资料生成」或「仅生成此插件」。配置指令、触发词和命令别名直接进入「编辑帮助」和聊天预览，不再需要逐个点击「加入用法」。独立触发词要求公开插件简介；已关联的别名跟随公开的原命令，即使只公开命令也能显示。生成时只更新草稿，核对后再保存并发布。

- 支持常见的 `commands`、`custom_commands`、`trigger_words`、`trigger_keywords`、`*_command`、`command_aliases` 等字段、部分嵌套配置及模板列表，以及运行时注册的别名。按实际加载值读取，不把配置默认值当作用户输入。每插件最多加入 100 条，动态计算的路由或特殊字段可手动补充。
- 读取配置只用于本地整理帮助，不把整份配置或识别到的自定义词传给生成模型。仅在确认适合公开后发布。更改来源插件配置后，先确保来源插件已加载新设置，再重新生成。
- **功能列表排序**：在「编辑帮助」展开「功能列表排序」，拖动手柄或点击「置顶」「置底」「上移」「下移」。聊天预览和下拉选项会立即更新编号。保存并发布后，文字和图片总表、按编号查帮助、详情翻页都按同一顺序处理。仅对当前会话可见的功能连续编号；新增功能默认排在已排序功能之后。
- **编辑和排序**：在「编辑帮助」直接修改指令显示名和说明，清空显示名可恢复原名。按住左侧六点手柄拖拽排序，靠近列表上、下边缘时自动滚动，松开完成，按 Esc 取消。也可用「置顶」「置底」直接移到首尾，或用「上移」「下移」微调。主指令移动时携带全部别名，别名仅在同一主指令下排序。保存并发布后，重新生成仍保留相同原始指令的显示名、顺序和合并选择。
- **合并和拆分**：识别到明确映射的配置别名会自动并入原命令。未映射的触发词也能手动选择同插件的主指令。例如在 `mc` 旁选择「并入 motd」，帮助显示为「motd / mc — 查询默认服务器」。合并时沿用主指令说明，选择「独立显示」可恢复单独的说明。编辑展示不会重命名实际指令，也不会扩大别名的可见范围。
- **删除和恢复**：点击指令旁的「删除」，可从帮助中移除注册命令、命令组、配置指令或别名。删除主命令也隐藏其关联别名；在「已从帮助删除」里可以恢复。保存后重新生成仍保留同一条目的删除选择。补充用法可逐条删除或直接编辑。上述操作只影响帮助，不会停用来源插件的命令，也不修改能力查询工具的公开规则。

**多前缀示例**：对于 TRPG 骰子一类通过消息监听器分发命令的插件，会将 `command_prefixes` 等字段与 README 示例、随包默认帮助的公开用法结合。比如配置了 `.` 和 `骰子`，可在候选行选择 `.r` 或 `骰子 r`，也可选择 `.ra侦查50`、`.pc list` 等写法。前缀留空时不套用文档中的默认前缀。每个插件最多展示 60 条候选，可选入 20 条补充用法。候选只用于管理员审阅，加入用法后仍须保存并发布；修改来源插件配置后，请重新生成并核对已加入的用法。

部分插件使用自定义消息过滤器接收指令。生成帮助时，能够静态确认的入口及其 README 指令会显示在「候选触发词」中。逐条点「加入用法」后可在聊天预览中核对，再保存并发布。

模型会参考已公开的注册信息、审阅说明和本地文档，包括 README、USAGE、HELP 和 COMMANDS。源码分析只在本地读取相关 Python 模块的简短文档字符串、固定消息类型线索和已公开注册命令中可安全提取的会话交互提示。README 同一行的多个命令和命令章节下的公开操作设置也会分开识别。经检查的命令用法、回复格式及参数范围优先保留，避免 AI 概括时遗漏；绑定、输入或取消等会话内操作附在所属命令说明中，不会注册为新的命令。群消息监听器中的字面触发词、部分配置前缀和固定命令映射会作为待核对的候选。源码不会被执行，模型也不会收到整份代码。

功能名优先采用手动简称或插件展示名，也可从本地 README 的标题和简介中提取。帮助页按聊天命令、模型工具和补充能力分段，缺少可靠说明的命令只显示注册名。发送给聊天用户的内容仍会按公开范围和当前会话权限过滤。管理页预览使用全局范围，因此具体会话可能看到更少条目。

### 聊天触发示例

默认开启「群聊需要唤醒前缀」。以下示例使用 `/`，实际按当前会话的 AstrBot 唤醒前缀。群里也可 @ 机器人后直接发触发词，私聊可直接发送；群里裸发不响应。可在「功能列表与帮助 → 列表与触发词」关闭后保存并发布，或在插件齿轮页关闭。开关只影响本插件已发布的列表和帮助，不修改其他插件的路由。

| 群聊输入示例 | 结果 |
| --- | --- |
| `/功能列表` | 查看当前会话可见的功能总表。 |
| `/功能列表 2` | 查看总表第 2 页。 |
| `/功能帮助 1` 或 `/功能帮助 大学课表` | 按编号或功能名查看帮助。 |
| `/功能帮助 1 2` | 查看第 1 个功能的帮助第 2 页。 |
| `/功能帮助` | 查看使用方式。 |

两组触发词都支持多项。每行一个，也可用中英文逗号或顿号分隔。每组最多 20 个，每个最多 48 字，省略唤醒前缀。旧版保存的单个触发词会自动读取。多个触发词有相同前缀时，优先匹配完整且较长的触发词。

如果两组都设置为「帮助」，以私聊为例， `帮助` 显示总表，`帮助 2` 查看第 2 个功能，`帮助 第2页` 翻到总表第 2 页，`帮助 2 3` 查看第 2 个功能的帮助第 3 页。

功能列表和帮助走 AstrBot 的正常回复链。图片模式在本地用系统中文字体渲染卡片，高度随内容调整。超过单张图片的高度上限时，仍可通过原有指令翻页。缺少可用字体或渲染失败时会发送对应的文字页。AstrBot 官方 Docker 镜像包含 Noto CJK 字体。

文字模式可继续交给文转图片插件处理。转换取决于输出插件是否处理普通插件回复，以及当前页是否达到它的转换阈值。

## LLM 查询工具

| 工具 | 示例参数 | 用途 |
| --- | --- | --- |
| `bot_list_capabilities` | `{"category":"media","keyword":"图片","limit":5}` | 按分类、关键词、数量查能力。省略分类可跨分类搜索。 |
| `bot_capability_details` | `{"capability":"manual:drawing"}` | 按完整 ID 或名称查询用途、状态、权限和使用入口。 |

`status` 可为 `available`、`disabled`、`blocked` 或 `unknown`。`invocation` 可为 `llm_tool`、`chat_command`、`background`、`unverified` 或 `none`。插件条目的 `available` 表示来源在当前会话启用，是否有可调用入口以相应工具或人工能力详情为准。用户只想确认「能不能画图」时，模型可在查询后说明结果，绘图由原插件的独立入口负责。

## 配置

| 配置 | 默认值 | 含义 |
| --- | --- | --- |
| `require_wake_prefix` | `true` | 群聊列表和帮助要求前缀或 AstrBot 识别的 @ 等显式唤醒；私聊可直发。 |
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

## 权限与隐私

- 普通用户和群聊只能查看已明确公开、满足权限且当前可用的能力。隐藏条目与不存在的条目共用查询结果。管理员私聊可以查看非公开能力，并可显式开启管理类说明和不可用条目。
- 查询按本次会话读取插件范围、插件启停和框架的工具权限。LLM 工具还必须存在于实际请求的可调用工具集，且注册来源一致。命令检查基本的消息类型、平台、启停、权限和上级命令组。自定义过滤器及命令处理器保持原状。
- 第三方自由文本默认只显示通用说明。管理员审阅后可逐项允许展示，原始说明须仍与审阅文本相同。模型可见字段不包含配置值、工具参数默认值、公开目录之外的私聊数据、安装路径或凭据。
- 每轮请求的只读观察钩子仅在事件上保留当前请求的弱引用。用户真正发起查询时才读取工具清单、扫描目录并过滤权限，目录也不会自动加入提示词。

## 兼容性

本插件通过 AstrBot 注册查询工具。请求观察钩子独立于 ContextAware 的上下文构建、LivingMemory 的记忆、AstrNa 的工具、GCP 的回复决策，以及 Splitter、OutputPro 等输出处理。Self Learning、Congling、OmniDraw、QQ 空间 Ultra、Life Scheduler 和 Stealer 的现有入口继续由各插件处理。来源不存在或停用时，目录按当前状态降级。

<details>
<summary>Group Chat Plus 的兼容路径和参考源码</summary>

- 普通群聊回复和实验性私聊回复在审查版本中通过 `event.request_llm(tool_set=...)` 进入 AstrBot 主 Agent。两条链从注册表构建工具集，GCP 的 `on_llm_request` 还会合并插件工具，因此支持本插件注册的两个查询工具。实际使用取决于聊天模型、工具启停和本次请求。
- GCP 的工具提醒开关和人格提醒过滤只影响提醒文本。GCP 普通回复钩子可以在 AstrBot 初步筛选后重新合并工具。本插件仍独立核对自身及被查询条目的会话范围和权限。
- GCP 的决策模型和独立主动对话生成有直接调用 `provider.text_chat` 且关闭工具的路径，这些路径无法调用本插件。若某个 GCP 版本的普通用户回复也走此路径，最小兼容改动是仅将该回复路径接入已有的 `event.request_llm(tool_set=...)` 与主 Agent 工具循环，沿用该会话和人格已有授权的工具集合。判断与主动生成路径可保留原逻辑。

源码核对基于 [AstrBot v4.30.2](https://github.com/AstrBotDevs/AstrBot/tree/v4.30.2)、[AstrBot v4.29.0](https://github.com/AstrBotDevs/AstrBot/tree/v4.29.0)、[AstrBot v4.29.4 主 Agent](https://github.com/AstrBotDevs/AstrBot/blob/v4.29.4/astrbot/core/astr_main_agent.py)、[GCP 群聊回复](https://github.com/Him666233/astrbot_plugin_group_chat_plus/blob/aa97e0e35a18733e73db753238dd2a3021446e42/utils/reply_handler.py)、[GCP 私聊回复](https://github.com/Him666233/astrbot_plugin_group_chat_plus/blob/aa97e0e35a18733e73db753238dd2a3021446e42/private_chat/private_chat_utils/private_chat_reply_handler.py)和 [GCP 主动生成](https://github.com/Him666233/astrbot_plugin_group_chat_plus/blob/aa97e0e35a18733e73db753238dd2a3021446e42/utils/proactive_chat_manager.py)。[Self Manager](https://github.com/advent259141/astrbot_plugin_self_manager)仅用于了解前例，项目代码独立实现。

</details>

## 已知限制

- 未登记的后台功能需要人工添加。插件启用也只能表明 AstrBot 已登记该能力，第三方服务的登录状态、额度、连通性和动态权限由来源插件在实际使用时验证。
- 外部 MCP 工具及缺少可信来源信息的工具会保守降级。会重写工具对象且抹去来源的执行器模式，可能显示为无法核实。自定义过滤器的识别仅覆盖可静态验证的字面匹配。
- 自动发现显示命令的规范路径。重名、别名路由与第三方权限判断仍以 AstrBot 的实际调度结果为准。

## 测试

在仓库根目录执行以下命令。测试模拟 AstrBot 4.29/4.30 的插件注册表、事件、命令过滤器、工具集、会话禁用与资源权限接口。生成图片的测试使用 Pillow 与系统中文字体。

```shell
python -m unittest discover -v
node --test tests/test_publication_rules.mjs
```

测试覆盖公开目录、管理员私聊隔离、会话插件限制、实际工具集替换、重载、命令组继承、停用转换、异常元数据、大量插件和缓存。GCP、AstrNa 与 ContextAware 的联机联调需要配置相应插件与聊天模型的独立部署。

## 后续计划

- 为 AstrBot 后续版本的只读能力接口补充兼容测试。
- 增加隔离环境下的公开条目预览与 GCP 端到端测试。

项目使用 [MIT License](LICENSE)。

## 形象参考

本仓库的 Logo（`logo.png`）与功能列表、插件帮助卡片中的吉祥物，均参考了 AstrBot 的 seio 娘形象。参考项目注明表情包素材画师为 **@失效药片**。 [AstrBot seio娘表情包](https://github.com/AstrBotDevs/astrbot-seio-stickers)
