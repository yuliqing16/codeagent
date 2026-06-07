# 第 12 章：TUI 界面设计

> 本文档为 CodeFlow 跨语言迁移规格说明的第 12 章，定义 TUI 布局、关键组件、模态界面、交互绑定、异步请求处理和命令自动补全的完整设计。

---

## 12.1 主界面布局

```
┌───────────────────────────────────────────────────────────────┐
│ Header (1行, 深色背景 #0b0f14)                                 │
├────────────────────────────────────┬──────────────────────────┤
│                                    │  Agent Sidebar           │
│  Chat Panel                        │  ┌──────────────────┐   │
│  (3fr 宽度)                        │  │Overview│Files │   │
│                                    │  │Activity│Skills│   │
│  - 用户消息                        │  ├──────────────────┤   │
│  - 助手响应 (Markdown 渲染)         │  │ 上下文使用量       │   │
│  - 工具调用组 (可折叠)              │  │ 模型/API 状态     │   │
│  - 决策卡片                        │  │ 验证状态          │   │
│  - 计划卡片                        │  │ 文件变更状态      │   │
│  - 子代理卡片                      │  │ 文件预览/语法高亮  │   │
│                                    │  │ API 请求统计      │   │
│                                    │  │ 技能列表          │   │
│                                    │  └──────────────────┘   │
├────────────────────────────────────┴──────────────────────────┤
│ StatusBar (1行)                                                │
│ [Context: 45% ████░░░░░░ 45k/100k] [Verify: not_run]  [● ●]  │
├───────────────────────────────────────────────────────────────┤
│ CommandCompleter (可折叠下拉, 仅命令模式显示)                    │
├───────────────────────────────────────────────────────────────┤
│ InputContainer (底部紧凑型)                                    │
│ ┌──────────────────────────────────────────────────────────┐  │
│ │ [>] [输入框..............................................] │  │
│ └──────────────────────────────────────────────────────────┘  │
│ Build · Prompt · Shift+Tab mode · gpt-4o                      │
├───────────────────────────────────────────────────────────────┤
│ Footer (快捷键提示)                                             │
└───────────────────────────────────────────────────────────────┘
```

**宽度分配**：Chat Panel 3fr，Sidebar 1fr（宽屏时）。Sidebar 固定宽度 44 列（min 36, max 48）。

**颜色主题**：深色主题，主背景 `#0b0f14`，Sidebar 背景 `#111827`，输入框背景 `#101826`。

---

## 12.2 窄屏适配

- **阈值**：80 列（`NARROW_SCREEN_THRESHOLD = 80`）
- **行为**：窄屏时自动隐藏右侧边栏（添加 `side-panel-hidden` CSS 类）
- Chat Panel 占满宽度（1fr），padding 缩小
- `on_resize` 事件触发布局更新

---

## 12.3 主界面组件

### 12.3.1 Chat Panel (`ChatWidget`)

- 基于 `ScrollableContainer`，消息按时间顺序垂直排列
- **消息类型**：
  - **用户消息** (`user-message`)：蓝色左边框 `#4da6ff`，透明背景
  - **助手消息** (`assistant-message`)：深色背景 `#0d1117`，圆角边框 `#2d5f8a`
  - **系统/工具消息** (`system-message`/`tool-message`)：灰色居中文字
- Markdown 渲染：标题（H1/H2/H3 粗体）、段落、代码块（深色背景 `#0f1723`）、引用、列表、表格
- **思考过程面板**：助手消息含 `thinking` 内容时，显示 `思考过程` 折叠面板，灰色斜体
- **流式消息** (`StreamingMessageWidget`)：
  - 实时追加 `thinking` 和 `content` 内容
  - 缓冲机制：每 50ms (`STREAM_FLUSH_INTERVAL`) 合并一次 UI 更新
  - 流式结束后 `finalize()`：将内容替换为完整 Markdown 渲染
  - 流式时显示 `💭 Thinking...` 动画

### 12.3.2 工具调用组 (`ToolCallGroupWidget` + `ToolCallWidget`)

- **聚合逻辑**：连续的工具调用聚合为一个 `ToolCallGroupWidget`
- **组摘要行**：显示 `▸/▾ Tools {count} · {name1}, {name2} · {running} running · {elapsed}ms · {result_size}`
- **展开/折叠**：点击组摘要行切换展开状态
- **单工具摘要** (`ToolCallWidget`)：
  - 运行中：`● {tool_name} {target} running`
  - 成功：`✓ {tool_name} {target} {elapsed}ms · {lines}, {chars}`
  - 错误：`✗ {tool_name} {target} {elapsed}ms · {error_preview}`
  - `Agent` 工具名显示为 `Agent (sync subagent)`
- **结果展开**：点击已完成工具调用可展开查看完整结果（限制 10 行/500 字符显示）
- **Target 提取**：从参数中智能提取 `file_path`、`command`、`pattern`、`query`、`url`、`glob` 等关键参数

### 12.3.3 决策卡片 (`DecisionSelectorWidget`)

- Plan 模式下渲染 `decision` 围栏块
- **交互**：
  - `↑`/`↓`/`←`/`→` 导航选项
  - 数字键 `1-9` 直接选择
  - `Enter` 确认选择
  - `Space` 切换多选（`multiple` 模式）
  - `Escape` 取消/返回选项列表
- **选项渲染**：单选 `●/○`，多选 `▣/□`
- **高亮**：选中项 `bold white on #1f3050`
- **自定义输入**：选中 "Other..." 选项时显示 `Input` 框
- **描述**：选项支持 `label | description` 格式，选中时在选项下方显示描述

### 12.3.4 计划卡片 (`PlanCardWidget`)

- 最新计划替换旧计划（旧卡片 `remove()` 后新建）
- **渲染模式**：
  - 普通模式：Markdown 渲染
  - 树形模式 (`render_as_tree=true`)：Codex 风格树形（`✔`/`□`/`►`），用于 TodoWrite 输出
- 卡片样式：深色背景 `#0f1720`，圆角边框 `#2f5d87`

### 12.3.5 子代理卡片 (`SubAgentWidget`)

- 后台子代理（`spawn_agent`/`wait_agents`）显示为独立卡片
- **摘要行**：`{status_icon} {type_icon} {type_label}: {description}  turn {n}/{max}  {elapsed}s`
- **类型图标**：`🤖` general-purpose、`🔍` explore、`📋` plan
- **状态**：`pending ○`、`running ●`、`completed ✓`、`error ✗`、`timeout ⏱`、`cancelled ⊘`
- **详情面板**（展开后）：
  - Activity：流式内容 + 工具调用日志
  - Files Read：最近读取的文件（最多 5 个）
  - Files Changed：最近修改的文件（最多 5 个）
  - Result：结果预览
- 点击卡片切换展开/折叠
- 同步 Agent 调用不显示为独立卡片（已在工具调用组中标注）

### 12.3.6 Input Area (`InputContainer` + `UserInput`)

- **InputContainer** 组成：
  1. `StatusBarWidget`（状态条，见 12.3.7）
  2. `CommandCompleter`（命令补全下拉，见 12.7）
  3. **输入行**（3行高）：`[前缀] [输入框]`
  4. **模式提示行**：`Build · Prompt · Shift+Tab mode · {model_name}`
  5. `Footer`（快捷键提示）
- **模式前缀** (`UserInput`)：
  - `>` Prompt 模式（灰色 `#8fa8c7`）
  - `/` Command 模式（蓝色 `#79c7ff`）
  - `!` Shell 模式（黄色 `#f3c37a`）
- **模式切换**：
  - 空输入时输入 `/` 或 `!` 切换模式
  - `Backspace` 在空输入的非 Prompt 模式下回到 Prompt 模式
  - `Escape` 清空输入并回到 Prompt 模式
  - 提交后自动回到 Prompt 模式
- **输入历史**：
  - 每种模式独立维护历史列表
  - `↑`/`↓` 箭头导航历史
  - 通过 `InputHistoryStore` 持久化存储
- **多行粘贴**：换行符替换为 `⏎` 符号，保持单行显示
- **系统剪贴板**：`Ctrl+V` 优先读取 OS 剪贴板（pbpaste/wl-paste/xclip/xsel）
- 默认焦点保持在输入框（`AUTO_FOCUS = "UserInput"`）
- TUI 点击聊天/预览区域不会偷走输入框的键盘焦点

### 12.3.7 StatusBar (`StatusBarWidget`)

StatusBar 位于 InputContainer 顶部，水平排列三个区域：

```
[ContextUsageDisplay] [VerificationDisplay] [spacer 1fr] [ProgressDisplay]
```

- **ContextUsageDisplay**：
  - 格式：`Context: {percent}% [████░░░░░░] [{current}k/{max}k]`
  - 进度条宽度 10 格，`█` 填充 / `░` 空白
  - 颜色：<70% 绿色、70-90% 黄色、≥90% 红色
- **VerificationDisplay**：
  - 格式：`Verify: {status}`
  - 颜色：`passed` 绿、`failed`/`timeout`/`error` 红、`not_run` 灰
- **ProgressDisplay**（活动指示器）：
  - 状态类型：`thinking`（蓝 `#4a9eff`）、`streaming`（绿 `#5cb85c`）、`tool_call`（黄 `#f0ad4e`）、`subagent`（紫 `#9b59b6`）
  - 动画：旋转点 `● ◐ ◓ ◑ ◒`，100ms 刷新间隔
  - 格式：`{icon} {operation}  {elapsed}s`
  - SubAgent 追踪：显示 `SubAgent (n): {description}`

### 12.3.8 Sidebar Tabs (`AgentSidebarWidget`)

Sidebar 包含 4 个 Tab：Overview / Files / Activity / Skills

| Tab | 内容 |
|-----|------|
| **Overview** | 上下文使用量（百分比+进度条+按层 Token 数）、模型/API 状态、协作模式、会话统计（消息/文件/项目文档数/摘要状态）、健康状态（正常/警告/压缩）、验证状态、活跃子代理 |
| **Files** | 文件变更列表（可点击展开 diff）、语法高亮文件预览（PreviewWidget） |
| **Activity** | 运行中工具、最近工具调用（名称+耗时+状态+目标+结果预览）、统计汇总（工具调用数/失败数/成功率/API 调用数/Token 数/缓存命中） |
| **Skills** | 技能数量、每个技能（名称+触发类型+执行模式+允许工具数+描述） |

**Files Tab 详情**：
- **文件变更列表** (`FileEntryWidget`)：
  - 状态标识：`+` created（绿 `#8bd5a0`）、`~` changed（黄 `#f3c37a`）、`-` deleted（红 `#f87171`）
  - 点击展开/折叠 diff 视图（unified diff 语法着色）
  - 基于 `BaselineTracker` 计算变更
- **文件预览** (`PreviewWidget`)：
  - 语法高亮（Rich `Syntax`，monokai 主题，行号显示）
  - 限制前 2000 行（`MAX_PREVIEW_LINES`）
  - 支持显示 diff 视图、错误信息、加载中状态
  - 自动检测语言（从文件扩展名映射 30+ 种语言）
  - 空状态：显示 `暂无预览` 提示

**Overview Tab 渲染详情**：
```
Context
72%  72k / 100k
[############--------]
System      12k
Project docs 3k
Files       22k
Chat        35k

Model
Name        gpt-4o
Endpoint    api.openai.com
API key     configured

Session
Mode        Build
Messages    12
Files       5
Project docs 2
Summary     yes

Health      normal

Verification
Status      passed
Command     pytest tests/

SubAgents
Active      1
  ● explore codebase
```

**Activity Tab 渲染详情**：
```
Running
* Read
* Bash

Recent Tools
Read         150.3ms  ok
  src/main.py
  25 lines, 1200 chars
Bash         3200.1ms  ok
  pytest tests/
  3 lines, 85 chars

Totals
Tool calls  47
Failures    2
Success     96%
API calls   15
Verify      passed
Tokens      45k in / 8k out
Cache hit   12k in
```

---

## 12.4 模态界面 (Modal Screens)

### 12.4.1 模型选择界面 (`ModelSelectScreen`)

**入口**：`/model` 命令、`action_select_model()`、`open_model_picker` 命令动作

```
┌──────────────────────────────────────────────────┐
│            Select Model                          │
│                                                  │
│  [Search models...________________________]      │
│                                                  │
│  (No models selected yet. Use /auth first.)      │
│                                                  │
│  ┌──────────────────────────────────────────┐    │
│  │ gpt-4o                                   │    │
│  │ gpt-4o-mini                              │    │
│  │ endpoint-2/claude-3-opus                 │    │
│  └──────────────────────────────────────────┘    │
│                                                  │
│  [Cancel]                                        │
└──────────────────────────────────────────────────┘
```

- **尺寸**：宽 64，高 24
- **模型池**：从所有已启用 Endpoint 的 `selected_models` 聚合
  - 多 Endpoint 时显示 `endpoint-id/model-id` 格式
  - 单 Endpoint 时仅显示 `model-id`
- **搜索**：实时过滤（`Input.Changed` 事件，小写包含匹配）
- **选择**：`ListView` 选中项触发 `on_selected` 回调，同步更新 `settings.model.current_model`
- **快捷键**：`Escape` 关闭、键盘导航列表

### 12.4.2 端点管理界面 / Auth 界面 (`EndpointManagerScreen`)

**入口**：`/auth`、`/endpoints` 命令、`action_manage_endpoints()`

```
┌──────────────────────────────────────────────────────────────────────────────┐
│                            Model Endpoints                                   │
│                                                                              │
│  ┌────────────┐  ┌─────────────────────────────────────────────────────┐    │
│  │ > default   │  │ ID         [default____________]                   │    │
│  │   endpoint-2│  │ Name       [My OpenAI________]                     │    │
│  │             │  │ URL        [https://api.openai.com/v1_____]        │    │
│  │             │  │ Key        [sk-...____________]                     │    │
│  │             │  │ Proto      [Chat Completions ▾]                     │    │
│  │             │  │ ☑ Enabled                                            │    │
│  │             │  │ DefModel   [gpt-4o____________]                     │    │
│  │             │  │ Params     [{}________________]                     │    │
│  │             │  │                                                      │    │
│  │ [+New]      │  │ ┌─ Models ────────────────────────────────┐        │    │
│  │ [Delete]    │  │ │ [Discover] [Refresh]                    │        │    │
│  │             │  │ │ ☑ gpt-4o                               │        │    │
│  │             │  │ │ ☑ gpt-4o-mini                          │        │    │
│  │             │  │ │ ☐ gpt-4-turbo                          │        │    │
│  │             │  │ └────────────────────────────────────────┘        │    │
│  └────────────┘  └─────────────────────────────────────────────────────┘    │
│                                                                              │
│  [Save]  [Close]                                                             │
└──────────────────────────────────────────────────────────────────────────────┘
```

- **尺寸**：宽 86，高 34
- **左侧列表面板**（宽 16）：
  - 列出所有 Endpoint，当前激活的用 `>` 标记
  - 点击切换加载对应 Endpoint 表单
  - `[+New]`：创建新 Endpoint（自动生成 `endpoint-{n}` ID）
  - `[Delete]`：删除当前选中的 Endpoint（至少保留一个）
- **右侧表单**：
  - **ID**（`Input`）：端点唯一标识，必填
  - **Name**（`Input`）：显示名称
  - **URL**（`Input`）：Base URL，必填
  - **Key**（`Input`）：API Key
  - **Proto**（`Select`）：`Chat Completions` / `Responses`
  - **Enabled**（`Checkbox`）：是否启用
  - **DefModel**（`Input`）：默认模型
  - **Params**（`Input` + `TextArea`）：JSON 请求参数
    - 提交 `Input` 后展开 `TextArea`（格式化 JSON）
  - **Models 区域**：
    - `[Discover]`：异步调用 `/v1/models` API 发现可用模型
    - `[Refresh]`：重新获取模型列表
    - Checkbox 列表：勾选要添加到模型池的模型（`selected_models`）
    - 已选但未发现的模型也显示在列表中
- **保存逻辑**：
  - 校验 ID 和 URL 必填
  - 校验 Params JSON 格式
  - 首次打开时自动从旧配置同步（`base_url`/`api_key`/`current_model`）
  - 保存后同步更新 `model_client` 和 `settings`
  - 切换 Endpoint 时自动更新 `current_model` 引用
- **脏数据保护**：修改未保存时 `Escape`/`Close` 会警告，需再按一次才丢弃

### 12.4.3 设置界面 (`SettingScreen`)

**入口**：`open_settings_screen` 命令动作

```
┌───────────────────────────────────────────────────────────────────────────────────┐
│                                     Settings                                      │
│                                                                                    │
│  ┌──────────────┐  ┌──────────────────────────────────────────────────────────┐   │
│  │ Sections     │  │ Agent                                                    │   │
│  │              │  │                                                          │   │
│  │ > Agent      │  │ Max Context Tokens  [128000________]                     │   │
│  │   Tools      │  │ Max Turns           [50____________]                     │   │
│  │   UI         │  │ Auto Compress       ☑                                   │   │
│  │   SubAgent   │  │ ...                                                      │   │
│  │   Retry      │  │                                                          │   │
│  │   Agent Roles│  │                                                          │   │
│  └──────────────┘  └──────────────────────────────────────────────────────────┘   │
│                                                                                    │
│  [Save]  [Reset]  [+ Agent]  [- Agent]  [Close]                                   │
└───────────────────────────────────────────────────────────────────────────────────┘
```

- **尺寸**：宽 100，高 38
- **左侧导航**（宽 16）：
  - 按分组列出所有非 `model` 的设置项
  - 分组：Agent、Tools、UI、SubAgent、Retry、Agent Roles
  - 点击导航切换右侧表单内容
- **右侧表单**（`VerticalScroll`）：
  - 自动从 Pydantic Settings 模型反射生成字段
  - **字段类型映射**：
    - `bool` → `Checkbox`
    - `int`/`float` → `Input(type="number")`
    - `str` → `Input(type="text")`
    - `list` → `TextArea`（每行一项）
  - 每个字段显示 `label`（人类化名称）和可选 `description`（斜体灰色）
  - **Agent Roles 编辑器**：
    - 列出所有已配置的 Agent 角色
    - 每个角色：Name、Description（Input）、Tools（逗号分隔 Input）、Allow Writes（Checkbox）、Instructions（TextArea）
    - `[+ Agent]`：添加新角色（默认名 `new-agent`）
    - `[- Agent]`：删除最后一个角色
- **保存逻辑**：
  - 读取所有 Widget 值，写回 `Settings` 对象
  - 调用 `save_settings()` 持久化
  - 通知 App 调用 `sync_settings()`
- **Reset**：将当前分区重置为默认值（从新 `Settings()` 实例获取默认值）
- **脏数据保护**：同 EndpointManager，未保存修改时关闭会警告

### 12.4.4 统计界面 (`StatsScreen`)

**入口**：`/stats` 命令（非模态，独立 Screen）

```
┌──────────────────────────────────────────────────────────────────────┐
│                      Context Statistics                              │
│                                                                      │
│  Model: gpt-4o                                                      │
│  Status: OK                                                         │
│  Tokens: 72,000 / 100,000 (72.0%)                                   │
│                                                                      │
│  Context Usage                                                       │
│  [████████████████░░░░] 72.0% used                                   │
│                                                                      │
│  Layer Details                                                       │
│  ┌──────────┬────────────┬───────┬──────────┐                        │
│  │ Layer    │ Tokens     │ Items │ % of Total│                        │
│  ├──────────┼────────────┼───────┼──────────┤                        │
│  │ System   │ 12,000     │ 5     │ 16.7%    │                        │
│  │ Files    │ 22,000     │ 8     │ 30.6%    │                        │
│  │ Chat     │ 35,000     │ 24    │ 48.6%    │                        │
│  └──────────┴────────────┴───────┴──────────┘                        │
│                                                                      │
│  Budget Allocation                                                   │
│  • System: Priority (always included)                                │
│  • Project Docs: Included with System                                │
│  • Project Files: Up to 40% of remaining                             │
│  • Conversation: Up to 60% of remaining                              │
│                                                                      │
│  File Context                                                        │
│  ┌────────────────────────────────────┬────────────┐                  │
│  │ File                               │ Tokens     │                  │
│  ├────────────────────────────────────┼────────────┤                  │
│  │ src/main.py                        │ 8,500      │                  │
│  │ src/config.py                      │ 3,200      │                  │
│  └────────────────────────────────────┴────────────┘                  │
│                                                                      │
│  Message Summary                                                     │
│  ┌───────────────┬───────┐                                           │
│  │ Type          │ Count │                                           │
│  ├───────────────┼───────┤                                           │
│  │ User          │ 8     │                                           │
│  │ Assistant     │ 8     │                                           │
│  │ Tool Calls    │ 15    │                                           │
│  │ Total         │ 31    │                                           │
│  └───────────────┴───────┘                                           │
│                                                                      │
│  [Refresh (r)]  [Close (Esc)]                                        │
└──────────────────────────────────────────────────────────────────────┘
```

- **尺寸**：宽 90，max 高 40
- **基本统计**：模型名、状态（OK/WARNING/NEEDS COMPRESSION）、Token 使用量
- **上下文使用量**：`ProgressBar`（颜色随使用率变化）+ 百分比文字
- **Layer Details**：`DataTable`，按层显示 Token 数、项数、百分比，>50% 红色高亮
- **Budget Allocation**：Token 预算分配策略文字说明
- **File Context**：`DataTable`，按 Token 数降序排列文件，长路径截断
- **Message Summary**：`DataTable`，按角色统计消息数
- **操作**：`r` 刷新（异步）、`q`/`Escape` 关闭

---

## 12.5 交互绑定

### 12.5.1 全局快捷键

| 快捷键 | 动作 |
|--------|------|
| Escape | 取消当前操作（活跃请求时取消请求并保留已流式输出内容，否则无效果） |
| Ctrl+D | 退出应用 |
| Shift+Tab | 切换 Build/Plan 模式（priority binding） |

### 12.5.2 输入框快捷键

| 快捷键 | 动作 |
|--------|------|
| `/` | 空输入时切换到命令模式 |
| `!` | 空输入时切换到 Shell 模式 |
| Backspace | 空输入+非 Prompt 模式时回到 Prompt 模式 |
| Escape | 清空输入，回到 Prompt 模式 |
| ↑ / ↓ | 命令补全列表导航 / 输入历史导航 |
| Tab | 命令补全列表选中 |
| Ctrl+V | 系统剪贴板粘贴 |
| Enter | 提交输入 |

---

## 12.6 异步请求处理

- 用户请求通过 `_start_prompt_request()` 调度为 `asyncio.Task`
- `_is_running` 标志防止并发请求
- 窗口缩放、滚动、按键处理保持响应
- **Esc 取消**：取消 `_current_request_task`，调用 `agent.cancel()`，保留已流式输出的内容
- **UI 更新调度**：`_schedule_ui_update(callback, *args)` 使用 `call_later` 在 Textual 事件循环中执行
- 请求完成后自动聚焦回输入框（`call_after_refresh(self._focus_input)`）
- Shell 命令同样作为独立 `asyncio.Task` 执行
- 命令执行也作为独立 `asyncio.Task`，通过 `_command_tasks` 集合管理

---

## 12.7 命令自动补全

**两阶段补全** (`CommandCompleter`)：

1. **命令名补全**：输入 `/` 后显示所有匹配命令
   - 来源：`CommandRegistry.fuzzy_match()` 或 `list_commands()`
   - 显示：`{category}  /{name}{argument_hint}  {description}  {aliases}  {source}`
   - 分类排序，选中项高亮
   - 最大高度 15 行

2. **参数补全**：命令名确定后（空格后），根据命令类型补全参数：
   - `/model` → 已配置模型列表（多 Endpoint 时含 `endpoint/model` 引用）
   - `/skill` → 已加载技能列表
   - `/agent` → SubAgent 角色列表（含 nickname 和 description）
   - `/resume` → 会话列表（带 2 秒缓存 `SESSION_COMPLETION_CACHE_TTL`）
   - `/chat save/list/resume/delete` → 子命令 → 会话列表
   - `/monitor list/read/stop` → 子命令 → 后台任务列表
   - `/stop` → 后台任务列表
   - `/diff`, `/format`, `/revert`, `/review`, `/eval`, `/mention` → 文件路径（当前目录文件系统扫描，最多 80 项）
   - 显示：`{category}  {label}  {description}  {source}`

**导航**：`↑`/`↓` 选择、`Tab`/`Enter` 确认、`Escape` 取消

---

## 12.8 界面触发路径汇总

| 界面 | 触发方式 |
|------|----------|
| ModelSelectScreen | `/model` 命令、`open_model_picker` 动作 |
| EndpointManagerScreen | `/auth`、`/endpoints` 命令、`open_endpoint_manager` 动作 |
| SettingScreen | `open_settings_screen` 命令动作 |
| StatsScreen | `/stats` 命令 |
| Decision Card | Plan 模式下 Agent 返回 `decision` 围栏块、`AskUserQuestion` 工具 |
| Plan Card | TodoWrite 工具完成、Plan 模式下 Agent 返回 `plan` 围栏块 |
| SubAgent Card | `spawn_agent` / `wait_agents` 子代理启动 |
| File Preview | Read/Write 工具完成（自动切换到 Files Tab） |

---

## 12.9 会话恢复 UI 行为

- `/resume` 命令或 `-c`/`--continue-last` 启动参数触发
- 清空 Chat Panel、Context、工具调用和子代理缓存
- 从 `SessionManager` 恢复消息到 Chat Panel 和 Context
- 恢复模型选择（`set_current_model`）
- 更新 StatusBar 上下文使用量和 Sidebar 状态

---

## 12.10 退出和清理

- 退出时取消所有未完成的命令任务和 Shell 任务
- 清理后台任务管理器 (`Monitor._bg_manager.cleanup()`)
- 关闭 HTTP 客户端 (`model_client.close()`)
- 持久化输入历史 (`InputHistoryStore.flush_all()`)
- 可选打印会话统计报告 (`PRINT_EXIT_REPORT = True`)

---

*上一章：[11-project-context.md](11-project-context.md) — 项目上下文加载*
*下一章：[13-headless-repl.md](13-headless-repl.md) — Headless 与 REPL 模式*
