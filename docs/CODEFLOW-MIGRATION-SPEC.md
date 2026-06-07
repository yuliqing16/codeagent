# CodeFlow 跨语言迁移规格说明

> 本文档定义了将 CodeFlow Python 实现完整迁移到另一编程语言所需遵循的架构、功能、算法和交互设计规范。所有细节均源自源码和文档分析，不涉及代码级实现。

---

## 1. 项目概览

**CodeFlow** 是一个终端 AI 编码助手，提供 TUI（终端用户界面）、REPL（交互式终端）和 Headless（非交互式）三种运行模式。核心能力包括：

- 通过 OpenAI 兼容 API 与大语言模型流式对话
- 工具调用（文件读写/编辑、Shell 执行、搜索、Web 获取、验证等）
- 上下文管理（分层消息组装、自动压缩、微压缩、工具输出裁剪）
- 协作模式（Build/Plan 双模式切换）
- 子代理系统（并行/后台 SubAgent）
- 技能插件系统（SKILL.md 驱动）
- Slash 命令系统（内置命令 + Markdown 自定义命令）
- 会话持久化与恢复

### 1.1 入口与运行模式

| 入口 | 启动方式 | 描述 |
|------|---------|------|
| TUI | `codeflow` 或 `python3 -m codeflow` | 全功能终端 UI |
| REPL | `codeflow -t` | 交互式终端，无 TUI |
| Headless | `codeflow -m "message"` | 非交互式，适合脚本和 CI |
| Debug | `codeflow -d` | 附加日志输出到 debug.txt |
| Continue | `codeflow -c` | 恢复上次 TUI 会话 |

---

## 2. 架构总览

### 2.1 分层架构

```
┌─────────────────────────────────────────────────────────┐
│                    表现层 (Presentation)                  │
│  ┌──────────┐  ┌──────────┐  ┌──────────┐              │
│  │   TUI    │  │   REPL   │  │ Headless │              │
│  └──────────┘  └──────────┘  └──────────┘              │
├─────────────────────────────────────────────────────────┤
│                    命令层 (Commands)                      │
│  CommandRegistry → CommandService → CommandAction       │
├─────────────────────────────────────────────────────────┤
│                    代理层 (Agent)                         │
│  ┌────────┐ ┌───────────┐ ┌──────────────┐ ┌─────────┐│
│  │ Core   │ │ Context   │ │ PromptBuilder│ │SubAgent ││
│  │ Agent  │ │ Manager   │ │              │ │ System  ││
│  └────────┘ └───────────┘ └──────────────┘ └─────────┘│
├─────────────────────────────────────────────────────────┤
│                    工具层 (Tools)                         │
│  ToolRegistry → BaseTool → [各具体工具]                  │
├─────────────────────────────────────────────────────────┤
│                    模型层 (Model)                         │
│  OpenAIClient → [Chat Completions / Responses 协议]     │
├─────────────────────────────────────────────────────────┤
│                    基础层 (Infrastructure)                │
│  Config / Settings / Stats / Debug / Session / Skills   │
└─────────────────────────────────────────────────────────┘
```

### 2.2 数据流

```
用户输入 → CommandService.execute()
              ↓ (若是 slash 命令)
           CommandAction 分发
              ↓ (若是普通消息)
           Agent.process()
              ↓
           ContextManager.build_messages() → 组装 API 请求
              ↓
           OpenAIClient.stream() → 流式获取 LLM 响应
              ↓
           解析 tool_calls → Agent._execute_tool_batch()
              ↓                        ↓
           run_tool_batch()    并行安全/串行策略
              ↓
           Tool.execute() → 各工具执行
              ↓
           结果追加到 Context → 继续循环直到无 tool_calls
              ↓
           最终文本响应返回给用户
```

---

## 3. 模型层 (Model Layer)

### 3.1 OpenAI 兼容客户端

**核心职责**：统一对接 OpenAI 兼容 API，支持 Chat Completions 和 Responses 两种协议。

**关键数据结构**：

| 结构体 | 字段 | 说明 |
|--------|------|------|
| `ModelInfo` | id, owned_by, endpoint_id, endpoint_name, raw_id, protocol | 模型列表信息 |
| `TokenUsage` | input_tokens, output_tokens, cached_input_tokens | Token 使用量 |
| `StreamChunk` | content, reasoning_content, tool_call, tool_calls, finish_reason, usage | 流式响应块 |
| `ModelEndpointSettings` | id, name, base_url, api_key, protocol, default_model, enabled, request_params, selected_models | 端点配置 |

**端点管理**：

- 支持多端点配置，每个端点有独立的 base_url、api_key、protocol
- `endpoint_id/model_id` 格式选择模型（如 `openai/gpt-4o`）
- 端点有启用/禁用状态，禁用端点不可选择（除非全部禁用）
- base_url 标准化：去除尾部 `/` 和 `/v1` 后缀
- `protocol: chat` → 请求 `/v1/chat/completions`
- `protocol: responses` → 请求 `/v1/responses`
- 活跃端点同步：当模型选择包含端点前缀时，自动切换活跃端点

### 3.2 流式解析

**Chat Completions SSE 解析**：

1. 读取 `data: ` 前缀的 SSE 行
2. `[DONE]` 标记完成
3. 解析 `choices[0].delta` 中的 `content`、`reasoning_content`（也兼容 `thinking`/`thought`）、`tool_calls`
4. `tool_calls` 按 `index` 聚合，增量拼接 `arguments`
5. `finish_reason: "tool_calls"` 标记工具调用轮次
6. `stream_options.include_usage: true` 确保最终返回 usage 信息
7. 解析 usage 中的缓存 token（兼容 `cached_tokens`/`cached_input_tokens`/`cache_read_tokens` 等）

**Responses 协议解析**：

1. 处理 `response.output_text.delta` → 文本内容
2. 处理 `response.reasoning_text.delta` → 思考内容
3. 处理 `response.output_item.added`（type=function_call）→ 新工具调用
4. 处理 `response.function_call_arguments.delta` → 工具参数增量
5. 处理 `response.function_call_arguments.done` → 工具参数完成
6. 处理 `response.output_item.done` → 工具调用完成
7. 处理 `response.completed` → 最终完成 + usage

**关键算法**：工具调用流式聚合

```
输入: chunk_tool_calls_collected: list of partial tool call chunks
输出: ordered_tool_calls: list of {id, name, arguments}

算法:
1. 以 index 为 key 聚合到 dict
2. 每个 chunk 的 id/name/arguments 追加到对应 index
3. 最终按 index 排序输出
4. 过滤掉缺少 id 或 name 的条目
```

### 3.3 重试机制

| 配置项 | 默认值 | 说明 |
|--------|--------|------|
| max_attempts | 5 | 最大重试次数 |
| initial_wait | 1.0s | 初始等待时间 |
| max_wait | 60.0s | 最大等待时间 |
| jitter | 5.0s | 随机抖动 |
| retry_on_timeout | true | 超时重试 |
| retry_on_429 | true | 429 重试 |
| retry_on_5xx | true | 5xx 重试 |
| retry_on_network | true | 网络错误重试 |

**退避算法**：

```
wait = initial_wait * 2^(attempt-1)
wait = min(wait, max_wait)
wait += random(0, jitter)
```

**关键规则**：
- 一旦流已开始发送数据（emitted=true），不再重试
- 超时异常在流已发送部分数据时，优雅结束流而非抛异常
- 支持 `Retry-After` 头解析（秒数或 HTTP 日期）
- 长等待（>30s）时中间发送 cache keep-alive ping

### 3.4 缓存 Keep-Alive

**目的**：防止 API 提供商的 prefix-cache TTL 过期（如 DeepSeek 60-300s）。

**算法**：
- 主请求完成后启动后台定时任务
- 每 30 秒发送一次 warmup 请求（system 消息 + tools，max_tokens=1）
- 下次用户请求时停止 keep-alive
- keep-alive 失败是非致命的

### 3.5 Prefix Cache Warmup

**触发条件**：上下文压缩或裁剪后标记 `_needs_warmup`

**算法**：
- 发送 messages 前 3 条 + tools 的 warmup 请求（max_tokens=1, timeout=10s）
- 成功后清除 warmup 标记
- 失败非致命

---

## 4. 代理层 (Agent Layer)

### 4.1 Agent 核心循环

```
Agent.process(user_input):
  1. 停止 cache keep-alive
  2. 添加 user 消息到 context
  3. LOOP:
     a. 自动裁剪旧工具输出 (prune_tool_outputs)
     b. 检查是否需要自动压缩 (auto_compress)
     c. 检查是否需要压缩预警
     d. 检查取消标志
     e. 注入计划状态 (_inject_plan_state)
     f. 构建消息 (context.build_messages)
     g. 流式调用模型
     h. 收集 tool_calls 或最终文本
     i. 如果有 tool_calls:
        - 记录 assistant 消息（含 tool_calls）
        - 执行工具批次 (_execute_tool_batch)
        - 记录工具事实 (_record_tool_fact)
        - 追加工具结果到 context
        - TodoWrite 轮次追踪与 nudge 注入
        - 继续循环
     j. 如果是纯文本响应:
        - 记录到 context
        - 跳出循环
  4. 启动 cache keep-alive
```

### 4.2 协作模式 (Collaboration Mode)

| 模式 | 说明 | 可用工具 |
|------|------|---------|
| Build | 默认执行模式 | 所有工具 |
| Plan | 计划模式，只读 | Read, LS, Glob, Grep, WebFetch, WebSearch, TodoWrite, AskUserQuestion, Monitor, ExitPlanMode |

**Plan 模式约束**：
- 不写文件、不执行 Shell、不应用 Patch
- 最终响应必须包含 `plan` 或 `decision` 围栏块
- decision 块格式：title + option 列表 + option_input

**模式切换**：
- `Shift+Tab` 快捷键（TUI）
- `EnterPlanMode` / `ExitPlanMode` 工具调用
- `/plan` 命令

### 4.3 上下文管理 (Context Management)

这是整个系统最复杂的部分，直接影响 API 调用的正确性和缓存命中率。

#### 4.3.1 分层结构

| 层 | 类 | 稳定性 | 说明 |
|----|-----|--------|------|
| SystemLayer | SystemLayer | 高稳定 | 系统提示词，跨请求不变 |
| ProjectDocsLayer | ProjectDocsLayer | 会话级稳定 | AGENTS.md/CLAUDE.md 等 |
| ProjectLayer | ProjectLayer | 变化 | 加载的文件上下文 |
| ConversationLayer | ConversationLayer | 增长 | 对话历史 |
| SessionFacts | ContextManager 内 dict | 增长 | 结构化事实（文件变更、验证状态） |
| SystemOverlays | ContextManager 内 list | 变化 | 技能注入、计划覆盖等 |
| PlanText | ContextManager 内 str | 变化 | 活跃计划文本 |

#### 4.3.2 消息组装策略（核心算法）

**目标**：最大化 KV-cache/prefix-cache 命中率。

**组装规则**：

```
最终消息列表:

[0] system: 稳定前缀
    = env_text + main_prompt + project_docs + system_overlays
    (按此顺序合并，每部分非空才加入)

[1..N-1] conversation: 用户 + 助手 + 工具消息
    (按时间顺序，受 conversation_budget 控制)

[N] system: 易变内容 (仅当非空时追加)
    = facts_text + plan_text + file_context + extra_system_prompts
```

**关键设计原则**：

1. **前缀稳定性**：所有 system 内容合并为一条消息，最大化可缓存前缀长度
2. **确定性排序**：文件按路径排序、文档按名称排序、覆盖按标签排序、工具按名称排序——确保字节级一致
3. **易变内容后置**：facts/plan/files 放在消息数组末尾，变更只影响最后一条消息
4. **空消息省略**：易变消息为空时不追加，保持消息结构一致（对 DeepSeek 精确匹配缓存至关重要）
5. **reasoning_content 不回传**：助手消息的思考内容不包含在后续请求中（避免改变 token 前缀破坏缓存）
6. **增量重用缓存**：无结构性变化时返回 `_last_rendered_messages`

**Token 预算分配**：

```
OUTPUT_RESERVE = p95(最近10次响应长度) × 1.2, 限制在 [2048, 8192]
available_input = max_tokens - OUTPUT_RESERVE
system_tokens = system_layer + project_docs + overlays + env
remaining = available_input - system_tokens
project_budget = remaining × 30%  (加载文件)
conversation_budget = remaining × 70%  (对话历史)
```

#### 4.3.3 三级压缩策略

| 级别 | 名称 | 触发条件 | 行为 |
|------|------|---------|------|
| Layer 1 | 微压缩 (micro_compact) | 上下文 >80% 且有新消息 | 超过 10 轮的工具输出替换为 `[Previous tool output compacted]` |
| Layer 2 | 自动压缩 (auto_compress) | 上下文 >92% | LLM 总结前半对话，保留后 50% 消息 |
| Layer 3 | 粗裁剪 (prune_tool_outputs) | 上下文 >90% | 保护尾部 40K token，替换更早的工具输出为 `[Tool output pruned to save context]` |

**微压缩安全机制**：
- 仅在有新消息时运行（防止修改已缓存消息）
- 通过 `_micro_compact_last_msg_count` 跟踪
- 压缩后标记 `_needs_warmup`

**自动压缩算法**：
1. 保留后半部分消息（至少 2 条）
2. 前 50% 消息构建压缩请求
3. LLM 生成摘要，带重试（3 次，指数退避）
4. 合并到 `conversation_layer.summary`（带 token 上限 10% max_tokens）
5. 裁剪旧消息，添加 "Continue if you have next steps." 提示
6. 重置微压缩/裁剪计数器

#### 4.3.4 Session Facts

**目的**：在压缩摘要可能丢失细节的情况下，保持关键状态事实。

| 类别 | Key | Value 示例 |
|------|-----|-----------|
| file | 文件路径 | "Write changed" / "Edit error" |
| verification | 命令名 | "passed" / "failed" |

Facts 放在易变消息中（不在稳定前缀内），更新时不会使整个缓存失效。

#### 4.3.5 System Overlays

- 带标签覆盖（tag）：同标签替换，按标签排序保持确定性
- 无标签覆盖：按内容去重
- 典型标签：`skill:skill_name`、`plan:exit`

### 4.4 Prompt Builder

**系统提示词组成**（按顺序）：

| Section Key | 内容 | 稳定性 |
|-------------|------|--------|
| identity | 身份描述 | 稳定 |
| simple_safety | 安全规则 | 稳定 |
| tone | 语气风格 | 稳定 |
| engineering | 工程工作流 | 稳定 |
| tool_policy | 工具使用策略 | 稳定 |
| project_instructions | 项目指令说明 | 稳定 |
| skills | 可用技能列表（`${AVAILABLE_SKILLS}` 占位符） | 稳定 |
| code_references | 代码引用格式 | 稳定 |
| environment | 环境变量（`${Working directory}` 等） | 半稳定（单独渲染） |

环境变量仅在实际值变化时才更新缓存。

### 4.5 工具执行策略

**并行安全判断**：
- `read_only = true` → 默认并行安全
- `Agent` 工具：`allow_writes = false` 时并行安全
- 其他 → 串行

**批次执行算法**：

```
run_tool_batch(tool_calls):
  results = [""] × len(tool_calls)
  parallel_group = []
  
  for index, tc in tool_calls:
    if tool.is_parallel_safe(parsed_args):
      parallel_group.append((index, tc))
      continue
    flush_parallel_group()  # 并行执行已积累的安全调用
    results[index] = execute_tool(tc)  # 串行执行
    
  flush_parallel_group()
  return results
```

**执行细节**：
- 解析参数 JSON
- 检查工具是否在允许列表内
- 应用工具级或默认超时
- 执行前 yield 控制权（让 UI 有机会渲染"运行中"状态）
- 异常捕获返回 `Error: ...` 字符串
- 按原始顺序返回结果

### 4.6 TodoWrite Nudge 机制

- 追踪自上次 TodoWrite 后的工具调用轮次
- 当轮次 ≥3 且计划未完成时，注入 `<system-reminder>` 提示模型更新计划
- 防止模型忘记更新进度跟踪

---

## 5. 子代理系统 (SubAgent System)

### 5.1 架构

```
SubAgentSystem
  ├── AgentRegistry (槽位管理, max_threads, max_depth)
  ├── MessageChannel (跨代理消息传递)
  ├── CompletionWatcher (完成事件监听)
  ├── AgentRoleLoader (角色配置加载)
  └── SubAgentThread (实际执行线程)
```

### 5.2 关键数据结构

| 结构 | 字段 | 说明 |
|------|------|------|
| `AgentRoleConfig` | name, description, instructions, model, tools, allow_writes, max_turns, timeout, fork_turns, nickname | 角色配置 |
| `SubAgentTaskHandle` | task_id, path, status, event | 任务句柄 |
| `SubAgentResult` | task_id, content, success, error, tool_calls_count, turns_used, files_read, files_changed | 执行结果 |
| `SubAgentEvent` | task_id, event_type, data, description, subagent_type | 事件通知 |
| `AgentStatus` | PENDING → INITIALIZING → RUNNING → COMPLETED/ERRORED/CANCELLED/TIMED_OUT | 状态机 |

### 5.3 工具限制

SubAgent 排除以下工具：Agent, spawn_agent, wait_agents, send_message, followup_task, close_agent, list_agents, AskUserQuestion, EnterPlanMode, ExitPlanMode, Skill, activate_skill, Monitor

默认只开放只读工具；`allow_writes=true` 时允许文件写入和进程执行。

### 5.4 上下文隔离

- SubAgent 获得与父代理相同的稳定前缀（system prompt + project docs + overlays + env vars）
- 不继承对话历史和加载文件（避免上下文膨胀）
- 可通过 `fork_turns` 参数选择性继承父代理最近 N 轮对话
- 工具注册表独立克隆，read_tracker 和 read_mtimes 独立

### 5.5 执行模式

| 模式 | 工具 | 说明 |
|------|------|------|
| 同步子代理 | Agent | 阻塞等待结果 |
| 后台子代理 | spawn_agent + wait_agents | 异步启动，稍后收集 |
| 消息传递 | send_message / followup_task | 向运行中的子代理发消息 |
| 关闭 | close_agent | 强制停止子代理 |
| 列举 | list_agents | 列出活跃子代理 |

### 5.6 配置

| 配置项 | 默认值 |
|--------|--------|
| max_threads | 6 |
| max_depth | 1 |
| default_max_turns | 50 |
| default_timeout | 1800s |

---

## 6. 工具层 (Tools Layer)

### 6.1 工具基类接口

```
BaseTool:
  name: str                    # 工具名称
  description: str             # 工具描述
  parameters: dict             # JSON Schema 参数定义
  read_only: bool = false      # 是否只读
  mutates_files: bool = false  # 是否修改文件
  runs_process: bool = false   # 是否执行进程
  default_timeout_ms: int|null # 工具级超时覆盖
  
  is_parallel_safe(args) → bool  # 是否可并行执行
  execute(**kwargs) → str        # 执行工具，返回字符串结果
  to_openai_spec() → dict        # 转换为 OpenAI 工具规格
```

### 6.2 工具清单

#### 文件操作工具

| 工具名 | 类型 | 说明 | 关键特性 |
|--------|------|------|---------|
| Read | 只读 | 读取文件 | Token 预算截断（默认 10K）、中间省略保留头尾、二进制检测、行号输出、元数据头 |
| ReadBatch | 只读 | 批量读取 | 共享 token 预算、等分给各文件 |
| Write | 文件修改 | 写入文件 | 简单模式直接写、严格模式需先读 + mtime 检查 |
| Edit | 文件修改 | 字符串替换 | old_string 必须唯一（除非 replace_all）、严格模式 mtime 守卫 |
| MultiEdit | 文件修改 | 原子多编辑 | 顺序应用、任一失败则全部回滚 |
| LS | 只读 | 列出目录 | 支持 ignore glob |
| Diff | 只读 | 显示变更 | 与 BaselineTracker 快照对比、统一 diff 格式 |
| RevertOwnChanges | 文件修改 | 恢复快照 | 删除新创建的文件、恢复已修改的文件 |
| PatchApply | 文件修改 | 应用补丁 | 解析统一 diff、多文件、多 hunk |
| Format | 文件修改 | 格式化 | 当前仅 Python 空白规范化 |

#### 搜索工具

| 工具名 | 类型 | 说明 |
|--------|------|------|
| Glob | 只读 | 文件名模式匹配，按修改时间排序 |
| Grep | 只读 | 内容搜索，支持正则、glob 过滤、多种输出模式 |
| RepoMap | 只读 | Python AST 符号图（类、方法、函数、导入） |

#### 进程工具

| 工具名 | 类型 | 说明 |
|--------|------|------|
| Bash | 进程 | Shell 命令执行，超时控制，后台任务，命令安全检查 |
| Verify | 进程 | 验证命令执行，自动发现测试命令，状态追踪 |
| Monitor | 只读 | 后台任务控制（read/stop/list） |

#### Web 工具

| 工具名 | 类型 | 说明 |
|--------|------|------|
| WebFetch | 只读 | URL 内容获取，HTML→Markdown，15 分钟缓存，私有 IP 过滤 |
| WebSearch | 只读 | Web 搜索（Exa MCP / Google / DuckDuckGo / Bing RSS），域名过滤 |

#### 交互工具

| 工具名 | 类型 | 说明 |
|--------|------|------|
| AskUserQuestion | 只读 | 多选项用户提问，超时控制 |
| TodoWrite | 只读 | 任务计划管理（pending/in_progress/completed） |
| EnterPlanMode | 只读 | 切换到 Plan 模式 |
| ExitPlanMode | 只读 | 退出 Plan 模式并提交计划 |

#### 子代理工具

| 工具名 | 类型 | 说明 |
|--------|------|------|
| Agent | 子代理 | 同步子代理，等待结果 |
| spawn_agent | 子代理 | 异步启动后台子代理 |
| wait_agents | 只读 | 等待子代理完成 |
| send_message | 子代理 | 发消息给运行中的子代理 |
| followup_task | 子代理 | 发消息并触发下一轮 |
| close_agent | 子代理 | 关闭子代理 |
| list_agents | 只读 | 列出活跃子代理 |

#### 技能工具

| 工具名 | 类型 | 说明 |
|--------|------|------|
| Skill | 只读 | 渐进式技能披露（describe/activate） |
| activate_skill | 只读 | 激活技能（Skill 的旧接口） |

### 6.3 路径解析与安全

**路径解析规则**：
1. 相对路径基于 workspace_root 解析
2. `allow_workspace_escape=true` 时允许任意路径
3. 写操作默认限制在 workspace 内 + allowed_extra_paths
4. 读操作不限制路径

**安全级别**：
- `simple`（默认）：直接写入，无 read-before-write 要求
- `strict`：写入前必须先 Read、检查 mtime 未被外部修改

**命令安全**（BashTool）：
- 正则匹配危险命令模式（rm -rf /、mkfs、dd /dev/zero 等）
- 可配置额外阻止命令

### 6.4 BaselineTracker

**目的**：记录文件首次被 CodeFlow 观察时的内容，用于 Diff 和 Revert。

- 首次 Read/Write/Edit 时自动捕获
- 二进制文件记录为 None
- 支持查询文件变更状态：unchanged/changed/created/deleted/untracked

### 6.5 后台任务管理

```
BackgroundTaskManager:
  - start(command, workdir) → task_id
  - read(task_id, lines=50) → 输出文本
  - stop(task_id, signal) → 停止结果
  - list() → 活跃任务列表
  - cleanup() → 清理所有任务
  
  后台任务:
  - stdout/stderr 缓冲区各 5000 行
  - 异步 drain stdout/stderr
  - 进程组管理（killpg）
```

---

## 7. 技能插件系统 (Skills)

### 7.1 技能发现

搜索路径（按优先级）：
1. `~/.codeflow/skills/` — 全局技能
2. `~/.agent/skills/` — 全局技能（兼容路径）
3. `./.codeflow/skills/` — 项目技能

每个技能是一个目录，包含 `SKILL.md` 文件。

### 7.2 SKILL.md 格式

```markdown
---
name: skill-name
description: What this skill does
version: 1.0.0
author: Author Name
trigger:
  type: manual | keyword | auto
  keywords: [kw1, kw2]
allowed_tools: [Read, Glob, Grep, Bash]
as_subagent: false
max_turns: 10
timeout: 300
---

Skill prompt template content.
Available variables: {input}, {skill_path}
```

### 7.3 触发类型

| 类型 | 行为 |
|------|------|
| manual | 仅通过 Skill 工具或 /skill 命令手动激活 |
| keyword | 用户输入包含关键词时自动匹配 |
| auto | 始终匹配（由 Agent 决定是否使用） |

### 7.4 激活方式

1. **Skill 工具**（渐进式）：先 `describe` 查看摘要，再 `activate` 激活
2. **Slash 命令**：`/skill <name>` 或 `/<skill-name>`
3. **自动触发**：Agent 在处理用户输入前检查关键词匹配

### 7.5 执行模式

- **内联模式**（`as_subagent: false`）：将技能 prompt 注入为 system overlay
- **子代理模式**（`as_subagent: true`）：在独立 SubAgent 中执行
  - 技能目录注册为 allowed_extra_path
  - Bash/Verify 默认 workdir 设为技能目录

---

## 8. 命令系统 (Commands)

### 8.1 架构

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
  └── 返回 CommandResult + CommandAction[]

CommandAction (UI 副作用)
  ├── append_message
  ├── set_mode
  ├── start_agent_turn
  ├── copy_to_clipboard
  ├── open_model_picker
  └── open_endpoint_manager
```

### 8.2 内置命令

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
| /review | | 只读审查 |
| /new | /clear | 新建对话 |
| /resume | /chat resume | 恢复会话 |
| /chat | save/list/resume/delete | 会话管理 |
| /copy | | 复制响应 |
| /compress | /compact | 压缩上下文 |
| /export | | 导出 Markdown |
| /mention | | 加载文件到上下文 |
| /stats | | 上下文统计 |
| /verify | | 运行验证 |
| /diff | | 显示变更 |
| /format | | 格式化文件 |
| /revert | | 恢复文件 |
| /monitor | /ps, /stop | 后台任务 |
| /eval | | 评估运行 |
| /init | | 初始化项目文档 |
| /quit | | 退出 |

### 8.3 Markdown 自定义命令

**加载路径**：
- 项目：`./.codeflow/commands/*.md`
- 用户：`~/.codeflow/commands/*.md`

**Frontmatter 支持**：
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

**模板替换**：
- `$ARGUMENTS` → 所有参数
- `$1`, `$2`, ... → 位置参数
- `@relative/path` → 内联文件内容
- `` !`shell` `` → 内联 Shell 输出

**行为**：`subagent: true` 时在独立 SubAgent 执行，结果作为桥接摘要返回。

### 8.4 UI 适配器接口

三种运行模式通过 UI Adapter 统一命令行为：

| Action | TUI | REPL | Headless |
|--------|-----|------|----------|
| append_message | 渲染到聊天 | 打印 | 打印 |
| set_mode | 更新模式提示 | 打印模式 | 设置 Agent 模式 |
| start_agent_turn | 启动异步请求 | 启动异步请求 | 运行并打印 |
| open_model_picker | 打开模型选择屏 | 提示输入 | 打印提示 |
| open_endpoint_manager | 打开端点管理屏 | 提示输入 | 打印提示 |

---

## 9. 配置系统 (Configuration)

### 9.1 配置加载优先级

1. **默认值**（代码内）
2. **全局配置**：`~/.codeflow/config.yaml` / `.yml` / `.toml`
3. **项目配置**：`./.codeflow/config.yaml` / `.yml` / `.toml`
4. **显式指定路径**

后加载的覆盖先加载的（deep merge）。

### 9.2 环境变量展开

配置值中 `${VAR_NAME}` 会被替换为环境变量值。未设置的变量替换为空字符串并发出警告。

### 9.3 配置结构

```
Settings:
  model:
    base_url, api_key, current_model, request_params
    current_endpoint
    endpoints: [ModelEndpointSettings...]
  agent:
    max_context_tokens, auto_compress, require_tool_confirm
    compress_threshold (0.92), warn_threshold (0.80)
    prune_protect_tokens (40000), prune_minimum_tokens (20000)
  tools:
    shell: { timeout (30s), blocked_commands }
    default_timeout_ms (300000)
    security_level: simple | strict
    allow_workspace_escape: bool
  ui:
    theme, show_preview
  subagent:
    max_threads (6), max_depth (1)
    default_timeout (1800), default_max_turns (50)
  retry:
    max_attempts (5), initial_wait (1.0), max_wait (60.0), jitter (5.0)
    retry_on_timeout, retry_on_429, retry_on_5xx, retry_on_network
  agents: [AgentRoleEntry...]
```

### 9.4 模型上下文窗口映射

内置 150+ 模型的上下文窗口限制，覆盖 OpenAI、Anthropic、DeepSeek、Google Gemini、Qwen、Moonshot、GLM、Stepfun 等主流模型。

**匹配策略**：
1. 精确匹配
2. 提取 `provider/model-id` 中的模型名再匹配
3. 前缀匹配（支持带日期版本的模型名如 `gpt-4o-2024-08-06`）
4. 兜底默认值 200000

### 9.5 配置持久化

- 保存时自动掩盖 API key（替换为 `${OPENAI_API_KEY}`）
- 支持 YAML 和 TOML 格式写入
- 默认写入路径：已存在的全局配置文件，或新建 `.toml`

---

## 10. TUI 界面设计

### 10.1 布局

```
┌───────────────────────────────────────────────────────────────┐
│ Header (1行, 深色背景)                                         │
├────────────────────────────────────┬──────────────────────────┤
│                                    │  Agent Sidebar           │
│  Chat Panel                        │  ┌──────────────────┐   │
│  (3fr 宽度)                        │  │ Overview │ Files │   │
│                                    │  │ Activity │       │   │
│  - 用户消息                        │  ├──────────────────┤   │
│  - 助手响应 (Markdown 渲染)         │  │ 上下文使用量       │   │
│  - 工具调用组 (可折叠)              │  │ 模型/API 状态     │   │
│  - 决策卡片                        │  │ 验证状态          │   │
│  - 计划卡片                        │  │ 技能列表          │   │
│  - 子代理卡片                      │  │ 文件变更状态      │   │
│                                    │  │ 文件预览          │   │
│                                    │  │ API 请求统计      │   │
│                                    │  └──────────────────┘   │
├────────────────────────────────────┴──────────────────────────┤
│ Input Area (紧凑型, 底部)                                      │
│ [模式提示 >] [输入框] [状态指示器]                               │
├───────────────────────────────────────────────────────────────┤
│ Footer (快捷键提示)                                             │
└───────────────────────────────────────────────────────────────┘
```

### 10.2 窄屏适配

- 阈值：80 列
- 窄屏时自动隐藏右侧边栏
- Chat Panel 占满宽度

### 10.3 关键组件

#### Chat Panel
- 消息按时间顺序显示
- Markdown 渲染（标题、段落、代码块、引用、列表、表格）
- 工具调用组：连续工具调用聚合为一个可折叠事件
  - 显示：工具数量、名称、运行/错误状态、耗时、结果大小
  - 展开：每工具一行，点击展开完整结果
  - 同步 Agent 调用标注 `Agent (sync subagent)`
  - TodoWrite 渲染为 `Updated Plan` 计划卡片

#### Input Area
- 模式前缀：`>`（Build）、`/`（命令）、`!`（Shell）
- 协作模式提示
- 命令自动补全（两阶段）
- 每模式独立的输入历史（上/下箭头导航）
- 默认焦点保持在输入框

#### Sidebar Tabs

| Tab | 内容 |
|-----|------|
| Overview | 上下文使用量（按层）、模型/API 状态、协作模式、验证状态、会话健康、压缩状态 |
| Files | 语法高亮预览（限制前 2000 行）、文件变更状态 |
| Activity | API 请求计数、输入/输出 Token 数、缓存命中数 |

#### 决策卡片 (Decision Card)
- Plan 模式下渲染 `decision` 块
- 支持 `↑`/`↓`/`Enter` 选择和自定义输入

#### 计划卡片 (Plan Card)
- 最新计划替换旧计划
- TodoWrite 输出渲染为 Codex 风格树（`✔`/`□`/`►`）

#### 子代理卡片 (SubAgent Card)
- 后台子代理显示为独立卡片
- 显示状态（running/completed/errored）

### 10.4 交互绑定

| 快捷键 | 动作 |
|--------|------|
| Escape | 取消当前操作 |
| Ctrl+D | 退出 |
| Shift+Tab | 切换 Build/Plan 模式 |

### 10.5 异步请求处理

- 用户请求作为可取消的后台任务运行
- 窗口缩放、滚动、按键处理保持响应
- Esc 取消活跃请求，保留已流式输出的内容

---

## 11. Headless 模式

### 11.1 核心接口

```
HeadlessRunner:
  run(message) → HeadlessResult
  
HeadlessResult:
  success: bool
  content: str
  error: str
  exit_code: int
```

### 11.2 行为差异

| 特性 | TUI | Headless |
|------|-----|----------|
| 工具调用显示 | 可折叠小组件 | 彩色文本（▸ 工具名 / ✓ Done / ✗ Error） |
| 用户提问 | 决策卡片 | 非交互，报告问题后返回空 |
| 模型选择 | 图形选择器 | `/model <model_id>` |
| 端点管理 | 图形管理器 | `/auth` 或编辑配置文件 |
| 结果输出 | 流式渲染到 Chat Panel | print() 到 stdout |
| 统计报告 | 可选 | 退出时输出到 stderr |

### 11.3 命令处理

1. 识别 `/` 开头的 slash 命令
2. 通过 CommandService 执行
3. CommandAction 渲染为文本输出
4. `start_agent_turn` → 调用 `_run_agent_message`
5. `auth`/`model`/`endpoints` 命令后保存设置

---

## 12. REPL 模式

- 交互式终端，无 TUI
- 输入历史独立于 TUI
- 工具调用以彩色文本显示
- 用户提问从 stdin 读取

---

## 13. 会话管理

### 13.1 数据结构

```
Session:
  id, created_at, updated_at
  messages: [SessionMessage...]
  files: [SessionFile...]
  model, title, summary, detailed_summary, cwd

SessionMessage:
  role, content, timestamp, kind, tool_calls, tool_call_id, reasoning_content

SessionFile:
  path, content, last_modified
```

### 13.2 持久化

- 存储路径：`~/.codeflow/history/`
- 文件名：`{session_id}.json`
- session_id 为 ISO 时间戳（替换冒号/点为连字符）
- 最大会话数：50（超出自动清理）
- 线程安全（文件写入加锁）

### 13.3 恢复

- 按工作目录查找最近会话（`find_last_session_for_cwd`）
- 恢复消息到 ContextManager（含 tool_calls 元数据）
- 恢复摘要状态
- 恢复文件上下文

---

## 14. 项目上下文加载

### 14.1 加载时机

1. **启动时**：加载工作区根目录的 AGENTS.md / CLAUDE.md
2. **工具执行时**：当工具访问子目录路径，加载该路径下更深层规则
3. **深度规则覆盖广度规则**

### 14.2 自定义 System Prompt

- `.codeflow/SYSTEM.md` → 替换默认 system prompt
- `.codeflow/APPEND_SYSTEM.md` → 追加项目级规则

---

## 15. 统计系统

```
Stats:
  - API 请求计数、输入/输出 token 数
  - 缓存输入 token 命中数
  - 工具调用计数、耗时、错误率
  - Warmup 请求统计
  - 退出时格式化报告
```

---

## 16. 依赖映射

| Python 依赖 | 用途 | 迁移替代方案 |
|-------------|------|-------------|
| textual ≥0.50 | TUI 框架 | 目标语言的 TUI 框架 |
| httpx ≥0.27 | 异步 HTTP 客户端 | 目标语言的 HTTP 客户端 |
| aiohttp ≥3.9 | Web 获取/搜索 | 同上或替代 |
| pyyaml ≥6.0 | YAML 配置解析 | YAML 解析库 |
| rich ≥13.0 | 终端格式化 | 终端格式化库 |
| pydantic ≥2.0 | 数据验证 | 数据验证/Schema 库 |
| tiktoken ≥0.5 | Token 计数 | 等效 tokenizer 或 BPE 实现 |
| html2text | HTML→Markdown | HTML→文本转换 |
| pyyaml (frontmatter) | SKILL.md 解析 | YAML + Markdown 解析 |

---

## 17. 迁移检查清单

### 17.1 必须完整实现的核心功能

- [ ] OpenAI 兼容客户端（Chat Completions + Responses 双协议）
- [ ] 流式 SSE 解析（含 tool_calls 增量聚合）
- [ ] 重试机制（指数退避 + Retry-After + 流中途失败处理）
- [ ] 缓存 Keep-Alive / Warmup
- [ ] 上下文管理（分层结构 + 消息组装 + Token 预算）
- [ ] 三级压缩（微压缩 + 自动压缩 + 粗裁剪）
- [ ] 前缀稳定性保证（确定性排序 + 易变内容后置 + 空消息省略）
- [ ] 工具注册表 + 工具执行（并行安全策略 + 超时 + 回调）
- [ ] 全部 20+ 工具
- [ ] 子代理系统（spawn/wait/message/close/list）
- [ ] 协作模式（Build/Plan + 工具限制 + 计划/决策块）
- [ ] 技能插件系统（SKILL.md + 触发 + 内联/子代理模式）
- [ ] 命令系统（内置命令 + Markdown 自定义命令 + 三模式适配）
- [ ] 配置管理（YAML/TOML + 环境变量展开 + deep merge）
- [ ] 会话持久化与恢复
- [ ] TUI / REPL / Headless 三模式入口

### 17.2 关键算法清单

- [ ] Token 预算分配（输出预留 + 分层预算）
- [ ] 消息组装（稳定前缀 + 对话 + 易变尾消息）
- [ ] 微压缩（轮次阈值 + 消息计数守卫 + 缓存安全）
- [ ] 自动压缩（LLM 摘要 + 重试 + 摘要 token 上限）
- [ ] 工具调用流式聚合（index 为 key + 增量拼接）
- [ ] 工具批次执行（并行安全判断 + 串行/并行混合）
- [ ] 指数退避重试（含 jitter + Retry-After + 流中途判断）
- [ ] 路径解析与安全检查
- [ ] 统一 diff 解析与应用（PatchApply）
- [ ] HTML→Markdown 转换（WebFetch）
- [ ] 多搜索引擎搜索（Exa MCP / Google / DuckDuckGo / Bing RSS）
- [ ] Python AST 符号提取（RepoMap）

### 17.3 行为一致性要点

- reasoning_content 不回传到后续请求
- 微压缩/裁剪仅在消息数变化后触发（保护缓存）
- 压缩后重置计数器（防止立即重新压缩）
- TodoWrite nudge 机制（3 轮阈值 + 系统提醒注入）
- 文件首次操作时 BaselineTracker 自动捕获
- 严格安全模式的 read-before-write + mtime 守卫
- SubAgent 工具排除列表和写入权限控制
- 技能目录自动注册为 allowed_extra_path 和默认 workdir
- Markdown 命令模板替换（$ARGUMENTS, $1, @file, !`shell`）
- 窄屏自动隐藏侧边栏
- 活跃请求可取消（Esc）
- SIGTERM 优雅退出 + 退出报告
