# 第 13 章：Headless 与 REPL 模式

> 本文档为 CodeFlow 跨语言迁移规格说明的第 13 章，定义 Headless 非交互模式和 REPL 交互式终端模式的行为差异、输出格式和用户交互方式。

---

## 13.1 Headless 模式

### 13.1.1 核心接口

```
HeadlessRunner:
  run(message) → HeadlessResult
  
HeadlessResult:
  success: bool
  content: str
  error: str
  exit_code: int
```

### 13.1.2 行为差异

| 特性 | TUI | Headless |
|------|-----|----------|
| 工具调用显示 | 可折叠小组件 | 彩色文本（▸ 工具名 / ✓ Done / ✗ Error） |
| 用户提问 | 决策卡片 | 非交互，报告问题后返回空 |
| 模型选择 | 图形选择器 | `/model <model_id>` |
| 端点管理 | 图形管理器 | `/auth` 或编辑配置文件 |
| 结果输出 | 流式渲染到 Chat Panel | print() 到 stdout |
| 统计报告 | 可选 | 退出时输出到 stderr |

### 13.1.3 命令处理

1. 识别 `/` 开头的 slash 命令
2. 通过 CommandService 执行
3. CommandAction 渲染为文本输出
4. `start_agent_turn` → 调用 `_run_agent_message`
5. `auth`/`model`/`endpoints` 命令后保存设置

### 13.1.4 AskUserQuestion 行为

- 非交互环境，无法等待用户输入
- 返回空答案列表
- 在工具结果中报告 "Non-interactive environment: unable to answer question"

---

## 13.2 REPL 模式

### 13.2.1 概述

- 交互式终端，无 TUI 框架
- 使用 readline 进行输入处理
- 输入历史独立于 TUI（持久化到 `~/.codeflow/history.txt`，最多 1000 条）
- 工具调用以彩色文本显示
- 用户提问从 stdin 读取（支持选项编号选择）
- 退出时显示统计报告到 stderr

### 13.2.2 启动横幅

```
  ━━━ CodeFlow v0.1.0 ━━━  Model: gpt-4o ━━━

  Type your message or /help for commands. Ctrl+D to exit.
```

### 13.2.3 多行输入

- 行尾 `\` 表示续行
- 续行提示符为双空格（无 `>` 前缀）
- Ctrl+C 取消当前输入
- Ctrl+D (EOF) 退出

### 13.2.4 彩色输出方案

| 元素 | 颜色 | ANSI 码 |
|------|------|---------|
| 输入提示 | 青色 | 36 |
| 助手标题 | 品红 | 35 |
| 工具调用 | 黄色 | 33 |
| 成功 | 绿色 | 32 |
| 错误 | 红色 | 31 |
| 思考内容 | 灰色 | 90 |
| 子代理事件 | 品红/绿/红 | 35/32/31 |

### 13.2.5 流式输出

- 模型响应内容直接流式写入 stdout
- reasoning/thinking 内容以灰色缩进格式显示：
  ```
  ╲ Thinking:
  │ 推理内容行1
  │ 推理内容行2
  ```
- "Thinking..." 占位符在首个内容到达时清除

### 13.2.6 工具调用显示

```
  ▸ Tool Call: Read
  Args: {"file_path": "/path/to/file"}
  ✓ Done (120ms)
  Result:
  文件内容（截断到800字符）...
  (12345 chars total)
```

### 13.2.7 子代理事件显示

| 事件 | 显示 |
|------|------|
| started | `🤖 SubAgent [desc]: started` |
| tool_start | `  ▸ ToolName target` |
| completed | `✓ SubAgent [desc]: completed` |
| error/timeout | `✗ SubAgent [desc]: error` |

### 13.2.8 用户提问处理 (AskUserQuestion)

```
  ? Question Header: 问题文本
    1. 选项1 - 描述
    2. 选项2 - 描述
  Answer: _
```

- 从 stdin 读取回答
- 数字输入自动映射到选项索引（1-based）
- 非数字输入作为自由文本

### 13.2.9 命令处理

- Slash 命令通过 CommandService 执行
- `_pending_command` 状态：当命令 `require_input` 时保存命令引用，下次非 `/` 输入作为命令的继续输入
- `auth`/`model`/`endpoints` 命令后保存设置

### 13.2.10 模型临时切换

- 命令或 Markdown 命令可指定 `model` 参数
- 临时切换模型后，请求完成时自动恢复原模型
- 同时恢复原 settings 中的 current_model 和 current_endpoint

---

*上一章：[12-tui-design.md](12-tui-design.md) — TUI 界面设计*
*下一章：[14-infrastructure.md](14-infrastructure.md) — 支撑系统*
