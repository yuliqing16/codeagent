# 第 14 章：支撑系统

> 本文档为 CodeFlow 跨语言迁移规格说明的第 14 章，定义调试日志、统计系统、输入历史、剪贴板工具、评估系统和运行时装配（Bootstrap）。

---

## 14.1 调试日志 (DebugLogger)

**设计模式**：单例 (Singleton)

**启用方式**：`codeflow -d` 或 `--debug` 命令行参数

**输出文件**：工作目录下 `debug.txt`

### 14.1.1 功能

- 密钥自动脱敏
- 日志类型覆盖完整的请求生命周期
- 工具结果截断（2000 字符上限）

### 14.1.2 密钥脱敏规则

| 模式 | 正则 | 替换 |
|------|------|------|
| OpenAI Key | `sk-[a-zA-Z0-9]{20,}` | `[REDACTED]` |
| Bearer Token | `Bearer\s+[a-zA-Z0-9._-]{20,}` | `Bearer [REDACTED]` |
| 通用 Key-Value | `(api_key|access_token)[:=]\s*["']?[^\s]{8,}` | `\1[REDACTED]` |

### 14.1.3 日志类型

| 类型 | 标识 | 说明 |
|------|------|------|
| 用户输入 | 📥 | `log_user_input(prompt)` |
| 模型请求 | 🤖 | `log_model_request(messages, model, tools, metadata, token_estimate)` |
| 模型响应 | 📤 | `log_model_response(content, reasoning, finish_reason, tool_calls, elapsed_ms)` |
| 工具调用 | 🔧 | `log_tool_call(name, args, call_id)` |
| 工具结果 | ✅ | `log_tool_result(name, result, elapsed_ms, call_id)` |
| 错误 | ❌ | `log_error(error, message)` |
| 重试 | 🔁 | `log_retry(error, attempt, max_attempts, wait_seconds, retry_after)` |
| 模型用量 | 📊 | `log_model_usage(usage)` |
| API 请求/响应 | 🌐 | `log_api_request/response(metadata)` |
| 通用信息 | ℹ️ | `log_info(message)` |

### 14.1.4 日志格式

```
[HH:MM:SS.mmm] 📥 USER INPUT:
----------------------------------------
{sanitized prompt}
----------------------------------------

[HH:MM:SS.mmm] 🤖 MODEL REQUEST (model: gpt-4o):
----------------------------------------
Messages (5):
  [0] SYSTEM (1234 chars): ...
  [1] USER (567 chars): ...
  [2] ASSISTANT (890 chars, 2 tool_calls): ...
  [3] TOOL (id: call_abc) (234 chars): ...
Tools available (10): [Read, Glob, ...]
----------------------------------------
```

---

## 14.2 统计系统 (SessionStats)

**全局单例**：`get_stats()` 获取

### 14.2.1 收集指标

| 指标 | 说明 |
|------|------|
| API 请求计数 | 每模型的请求数 |
| 输入/输出 Token 数 | 每模型的 token 使用量 |
| 缓存输入 Token 命中数 | 缓存命中 token 数 |
| Warmup Token 数 | 缓存预热消耗的 token |
| API 耗时 | 每模型的 API 调用时间（毫秒） |
| 工具调用统计 | 调用数、成功/失败数、耗时 |
| 会话总时长 / 活跃时长 | 总时间和活跃时间（API+工具） |

### 14.2.2 数据结构

```
ToolCallStats:
  name: str
  call_id: str
  elapsed_ms: float
  is_error: bool
  args: dict
  result: str
  target: str              # 从 args 提取的目标（file_path/path/command/...）

ModelUsage:
  model_name: str
  request_count: int
  input_tokens: int
  output_tokens: int
  cached_input_tokens: int
  warmup_input_tokens: int
  api_time_ms: float
```

### 14.2.3 退出报告格式

中文框线格式，包含：

- 交互摘要（工具调用数、成功率）
- 性能分析（总耗时、API/工具时间占比）
- 模型使用情况表格（模型名、请求数、输入/输出 Token、缓存命中）

---

## 14.3 输入历史 (InputHistoryStore)

**设计**：线程安全，内存 + 持久化 JSON 文件

**全局单例**：`InputHistoryStore.get_store()`

### 14.3.1 特性

- 三种模式独立历史：`prompt`、`command`、`shell`
- 每模式最多 10,000 条（`MAX_HISTORY_ENTRIES`）
- 持久化到 `~/.codeflow/history/input_{mode}.json`
- 去重：连续相同条目自动合并
- 延迟写入（dirty 标记 + flush）

### 14.3.2 接口

```
InputHistoryStore:
  load_all()                    # 启动时加载所有模式历史
  get(mode) → list[str]         # 获取指定模式的历史
  record(mode, text)            # 记录新条目（自动去重）
  flush()                       # 写入 dirty 的历史到磁盘
  flush_all()                   # 写入所有历史到磁盘
```

---

## 14.4 剪贴板工具

**函数**：`copy_to_clipboard(text) → bool`

**优先级**：pbcopy (macOS) → wl-copy (Wayland) → xclip (X11) → xsel (X11)

**超时**：每个命令 2 秒超时

**降级**：所有剪贴板命令均失败时，返回 False，调用方负责降级处理（如打印到 stdout）。

---

## 14.5 评估系统 (Eval)

### 14.5.1 数据结构

```
EvalTask:
  id: str
  prompt: str
  workdir: str
  verify_command: str = ""

EvalResult:
  id: str
  success: bool
  response: str
  verification_status: str
  verification_output: str
```

### 14.5.2 运行流程

1. 从 JSON/JSONL 文件加载任务列表
2. 对每个任务创建 Agent 并执行 `agent.run_task(task.prompt)`
3. 运行 `VerifyTool` 验证结果
4. 生成报告（通过/失败统计）

### 14.5.3 任务文件格式

- JSON：`{"tasks": [{id, prompt, workdir, verify_command}, ...]}`
- JSONL：每行一个 `{id, prompt, workdir, verify_command}` 对象

---

## 14.6 运行时装配 (Bootstrap)

**`build_runtime()` 工厂函数**负责：

1. 创建 `OpenAIClient`（注入 SSL 配置、端点配置）
2. 创建 `ToolRegistry`（注册所有工具）
3. 创建 `SkillLoader`（加载技能）
4. 创建 `Agent`（注入所有依赖）
5. 注入回调函数（on_stream, on_tool_start, on_tool_end, on_subagent_event, on_user_question）

**回调接口**：

| 回调 | 签名 | 说明 |
|------|------|------|
| on_stream | `(content: str) → None` | 流式内容输出 |
| on_tool_start | `(name: str, args: dict, call_id: str) → None` | 工具调用开始 |
| on_tool_end | `(name: str, result: str, elapsed_ms: float, call_id: str) → None` | 工具调用结束 |
| on_subagent_event | `(event: SubAgentEvent) → None` | 子代理事件 |
| on_user_question | `(questions: list[dict]) → list[dict]` | 用户提问 |

---

*上一章：[13-headless-repl.md](13-headless-repl.md) — Headless 与 REPL 模式*
*下一章：[15-security.md](15-security.md) — 安全模型*
