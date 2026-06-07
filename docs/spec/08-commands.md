# 第 8 章：命令系统 (Commands)

> 本文档为 CodeFlow 跨语言迁移规格说明的第 8 章，定义命令架构、内置命令、Markdown 自定义命令和 UI 适配器接口。

---

## 8.1 架构

```
CommandSpec (定义)
  ├── name, description, aliases, category, argument_hint
  └── allowed_tools, mode, model, subagent, allow_writes

CommandRegistry (注册)
  ├── register(spec, handler)
  ├── parse(input) → (name, args)
  └── list_commands()

CommandService (执行)
  ├── execute(input, ui_adapter) → CommandExecution
  ├── continue_command(command, ui_adapter, user_input) → CommandResult
  └── 返回 CommandResult + CommandAction[]

CommandAction (UI 副作用)
  ├── append_message
  ├── set_mode
  ├── start_agent_turn
  ├── copy_to_clipboard
  ├── open_model_picker
  └── open_endpoint_manager
```

**关键设计**：

- 命令的元数据和执行逻辑分离：`CommandSpec` 纯数据定义，`BaseCommand` 负责执行
- `CommandService` 是统一入口，TUI/REPL/Headless 均通过 `CommandService.execute()` 调用
- UI 副作用通过 `CommandAction` 返回，由各运行模式的 UI Adapter 负责渲染

---

## 8.2 内置命令

| 命令 | 别名 | 说明 |
|------|------|------|
| /help | | 列出可用命令 |
| /status | | 运行时状态 |
| /about | | 版本信息 |
| /auth, /endpoints | /endpoint | 端点管理 |
| /model | /models | 模型选择 |
| /tools | | 列出工具 |
| /skills | | 列出技能 |
| /skill | | 激活技能 |
| /plan | | Plan 模式 |
| /review | | 只读审查（使用只读工具集） |
| /new | /clear | 新建对话 |
| /resume | /chat resume | 恢复会话 |
| /chat | save/list/resume/delete | 会话管理子命令 |
| /copy | | 复制最近响应 |
| /compress | /compact | 压缩上下文 |
| /export | | 导出对话为 Markdown |
| /mention | | 加载文件到上下文 |
| /stats | | 上下文统计 |
| /verify | | 运行验证（自动发现测试命令） |
| /diff | | 显示文件变更 |
| /format | | 格式化文件 |
| /revert | | 恢复文件到快照 |
| /monitor | /ps, /stop | 后台任务管理 |
| /eval | | 评估运行 |
| /init | | 初始化项目文档 |
| /quit | | 退出 |

**命令构建**：`build_builtin_command_registry(cwd=..., agent=...)` 注册所有内置命令。

---

## 8.3 Markdown 自定义命令

### 8.3.1 加载路径

- 项目：`./.codeflow/commands/*.md`
- 用户：`~/.codeflow/commands/*.md`

### 8.3.2 Frontmatter 支持

```yaml
description: "Command description"
aliases: [alias1, alias2]
category: Workflow
argument-hint: "[target]"
allowed-tools: [Read, Glob, Grep]
mode: plan  # build | plan
model: gpt-4o
subagent: false
allow-writes: false
```

**Frontmatter 字段**：

| 字段 | 说明 |
|------|------|
| description | 命令描述（显示在命令列表中） |
| aliases | 命令别名列表 |
| category | 命令分类 |
| argument-hint | 参数提示 |
| allowed-tools | 限制 Agent 可用的工具列表 |
| mode | 指定协作模式（build/plan） |
| model | 指定模型 |
| subagent | 是否在 SubAgent 中执行 |
| allow-writes | SubAgent 是否允许写操作 |

### 8.3.3 模板替换

| 占位符 | 替换为 |
|--------|--------|
| `$ARGUMENTS` | 所有参数（作为一个字符串） |
| `$1`, `$2`, ... | 位置参数 |
| `@relative/path` | 内联文件内容 |
| `` !`shell` `` | 内联 Shell 输出 |

### 8.3.4 执行行为

- `subagent: true` 时在独立 SubAgent 执行，结果作为桥接摘要返回给主 Agent
- `subagent: false` 时将命令模板渲染后的内容作为用户消息，触发 Agent 处理
- `mode` 和 `model` 字段用于覆盖当前协作模式和模型选择

---

## 8.4 UI 适配器接口

三种运行模式通过 UI Adapter 统一命令行为：

| Action | TUI | REPL | Headless |
|--------|-----|------|----------|
| append_message | 渲染到聊天 | 打印 | 打印 |
| set_mode | 更新模式提示 | 打印模式 | 设置 Agent 模式 |
| start_agent_turn | 启动异步请求 | 启动异步请求 | 运行并打印 |
| open_model_picker | 打开模型选择屏 | 提示输入 | 打印提示 |
| open_endpoint_manager | 打开端点管理屏 | 提示输入 | 打印提示 |
| copy_to_clipboard | 复制到剪贴板 | 尝试剪贴板，失败则打印 | 打印文本 |

**接口定义**：

```
UIAdapter:
  settings: Settings
  model_client: OpenAIClient
  tools: ToolRegistry
  agent: Agent
  command_registry: CommandRegistry
  
  set_current_model(model_id)
  action_clear_context()
  exit()
```

---

*上一章：[07-skills-system.md](07-skills-system.md) — 技能插件系统*
*下一章：[09-configuration.md](09-configuration.md) — 配置系统*
