# Input History Navigation Design

## Goal

为底部输入框增加类似 Codex 的上下键历史导航，让用户可以回翻最近提交过的输入，同时不破坏现有的三种输入模式和 slash 命令补全。

## Confirmed Requirements

- 允许用上/下方向键回翻历史输入。
- 历史按输入模式拆分：
  - 普通提问
  - Slash 命令
  - Shell 命令
- `/` 命令模式下，命令补全可见并接管上下键时，优先保持补全导航行为。
- 当用户从历史里回翻后继续按下方向键到“最新位置”时，应恢复进入历史前的未提交草稿。

## Current Behavior

- `UserInput` 只在命令补全激活时拦截上下键，向 `CommandCompleter` 发送导航事件。
- 已提交输入不会缓存在输入组件内，因此普通提问、命令和 shell 都无法用上下键回翻。
- 输入框当前已经把 `/`、`!` 前缀从可见文本中剥离，因此历史恢复也必须使用“可见文本”而不是带前缀的原始字符串。

## Chosen Approach

在 `UserInput` 内部维护“按模式分组的输入历史”和“当前导航状态”。

- 每种 `InputMode` 持有独立历史列表。
- 提交非空输入时，保存当前可见文本到对应模式历史。
- 首次进入历史导航时，保存当前草稿。
- 向上键从最新一条开始回翻，继续向上进入更旧记录。
- 向下键向较新的记录移动；超过最新历史后恢复草稿并退出历史导航。

## Interaction Design

### Prompt Mode

- 在普通提问模式按上/下方向键，回翻普通消息历史。
- 恢复历史后仍保持 `>` 前缀。

### Command Mode

- 如果命令补全列表可见且当前仍在输入命令名，上/下方向键继续用于补全项导航。
- 其他情况下，上/下方向键改为回翻命令历史。
- 恢复的命令内容不带 `/`，前缀仍由模式状态显示。

### Shell Mode

- 上/下方向键回翻 shell 历史。
- 恢复的命令内容不带 `!`。

## Data Model

- `dict[InputMode, list[str]]` 保存每个模式的历史文本。
- 记录当前历史导航模式、索引和进入导航前的草稿文本。
- 模式切换或提交后重置导航状态，避免跨模式串线。

## Files Affected

- `codeflow/tui/widgets/input.py`
- `tests/tui/test_input_mode.py`
- `tests/tui/test_app_integration.py`
- `README.md`
- `AGENTS.md`

## Testing Strategy

- 先写失败测试，覆盖：
  - 提交后可用上下键回翻普通提问历史
  - 命令模式与 shell 模式拥有独立历史
  - 下方向键可恢复未提交草稿
  - 命令补全激活时，上下键仍优先导航补全
- 再补最小实现，最后跑 TUI 定向测试、全量测试和启动 smoke check。

## Out Of Scope

- 不做磁盘级输入历史持久化。
- 不增加历史搜索或模糊匹配。
- 不修改聊天记录持久化格式。
