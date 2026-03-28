# Compact Input Tray Design

## Goal

把当前偏“托盘卡片 + 徽标前缀 + 独立活动框”的底部输入区，收紧成更接近 Codex 的紧凑输入条：保留现有功能，但减少垂直占用，统一状态条视觉，并将模式前缀改成 `>`、`/`、`!`。

## Confirmed Requirements

- 输入区保留，但整体更紧凑。
- 底部 `Footer` 仍然保留。
- 左侧前缀不再使用文字标签和单独小框。
- 前缀符号改为：
  - 普通提问：`>`
  - Slash 命令：`/`
  - Shell 命令：`!`
- 活动提示不再使用单独边框，要和上下文进度显示保持同一套轻量风格。

## Current Problems

- `InputContainer` 的 `.input-row` 使用较大的 `padding`，并配合独立前缀框，导致输入区高度偏大。
- `StatusBarWidget` 下面还有完整输入框和 `Footer`，整体垂直密度偏低。
- `ProgressDisplay` 单独带背景和圆角边框，在同一行中比 `ContextUsageDisplay` 更抢视觉注意力。
- 当前前缀文案为 `Ask`、`Cmd`、`Sh`，与用户期望的终端式提示符不一致。

## Chosen Approach

采用“单层紧凑输入条”方案：

- 保留输入区外层边界，但压缩 padding 和外边距。
- 前缀保留为一个轻量字符区域，但移除单独边框和标签感。
- slash / shell 模式下，将模式字符从输入值中剥离，由前缀区域负责显示，避免 `//help`、`!!ls` 这类重复视觉。
- 状态条继续保持一行结构：左侧 `Context`，右侧活动提示；活动提示改为无边框纯文本样式。
- `Footer` 保留，但不再依赖输入区的额外 padding 来撑开高度。

## Interaction Design

### Prompt Prefix

- 默认模式显示 `>`。
- 键入 `/` 时切换到命令模式，但输入值不保留这个 `/`。
- 键入 `!` 时切换到 shell 模式，但输入值不保留这个 `!`。
- 命令模式和 shell 模式下提交时，仍然向上层发送带语义的命令事件，不影响现有命令和 shell 处理流程。
- `ESC` 继续清空输入并回到默认模式。

### Command Completion

- 命令补全仍然保留。
- 因为 slash 不再留在输入值里，补全请求改为基于“去掉前缀后的命令文本”。
- 应用补全时，输入框只填充命令名和参数空间，不再插入额外 `/`。

## Visual Design

### Input Row

- 外层输入框保留轻量圆角边界。
- 压缩 `padding`，避免上下留白过大。
- 前缀区域固定窄宽度，直接显示单字符提示符。
- 输入框背景保持透明，让边框承担边界识别。

### Status Row

- `Context` 样式不大改。
- 活动提示去掉圆角边框、背景块和“胶囊”感。
- 活动提示使用与 `Context` 一致的轻量文本风格，只靠颜色和动画字符区分状态。

## Files Affected

- `codeflow/tui/widgets/input.py`
- `codeflow/tui/widgets/status_bar.py`
- `codeflow/tui/app.py`
- `tests/tui/test_input_mode.py`
- `tests/tui/test_status_bar.py`
- `tests/tui/test_app_integration.py`
- `tests/tui/test_snapshots.py`
- `tests/tui/__snapshots__/...`（如快照更新）

## Testing Strategy

- 先写失败测试，锁定：
  - 新前缀字符
  - slash / shell 模式不再把首字符保留在输入值里
  - 命令补全应用后不再写入 `/`
  - 活动提示组件不再携带边框式样
- 再更新相关实现与快照。

## Out Of Scope

- 不改聊天消息样式。
- 不改右侧预览栏布局。
- 不改工具执行事件流本身。
