# 第 4B 章：上下文管理 (Context Management)

> 本文档为 CodeFlow 跨语言迁移规格说明的独立章节，深入定义上下文管理系统的完整设计，包括分层架构、消息组装算法、KV-cache 优化策略、三级压缩、System Prompt 组织、工具定义放置、会话事实、系统覆盖、环境变量渲染和 Token 预算分配。这是系统中最复杂的部分，直接影响 API 调用的正确性和缓存命中率。

---

## 4B.1 设计原则

上下文管理的设计遵循以下核心原则（源自 Claude Code 和 Codex CLI 架构）：

1. **前缀稳定性（Prefix Stability）**：KV-cache / prefix-cache 要求跨请求的前缀字节完全一致。所有静态 system 内容合并为一条 `system` 消息，使缓存前缀尽可能长且稳定。

2. **确定性排序（Deterministic Ordering）**：文件按路径排序、文档按名称排序、覆盖按标签排序、工具按名称排序——确保组装的消息字节级一致，避免因顺序变化导致缓存失效。

3. **易变内容后置（Volatile-at-End）**：频繁变化的内容放在消息数组末尾，变更只影响最后一条消息，不影响已缓存的前缀。

4. **空消息省略（Omit-When-Empty）**：易变消息为空时不追加，保持消息结构一致（对 DeepSeek 精确匹配缓存至关重要）。

5. **推理内容不回传**：助手消息的 `reasoning_content` 不包含在后续请求中（DeepSeek 官方文档指出不应回传；且每次推理内容不同，回传会破坏前缀缓存）。

---

## 4B.2 分层架构

```
ContextManager:
  ├── SystemLayer         # 系统提示词（高稳定）
  ├── ProjectDocsLayer    # 项目文档（AGENTS.md/CLAUDE.md，会话级稳定）
  ├── ProjectLayer        # 加载的文件上下文（变化）
  ├── ConversationLayer   # 对话历史（增长）
  ├── SessionFacts        # 结构化事实（增长）
  ├── SystemOverlays      # 技能注入/计划覆盖（变化）
  ├── PlanText            # 活跃计划文本（变化）
  └── EnvironmentVars     # 环境变量（半稳定，仅日期/目录变化时更新）
```

### 4B.2.1 ContextLayer 基类

```
ContextLayer (ABC):
  _encoder: tiktoken.Encoding    # cl100k_base 编码器

  encode(text) → list[int]       # 编码为 token
  count_tokens() → int           # 计算当前层 token 数
  render(budget?) → list[dict]   # 渲染为消息列表
```

### 4B.2.2 SystemLayer

```
SystemLayer:
  prompt: str                    # 主系统提示词
  dynamic_vars: dict[str, str]   # 动态变量替换

  set_prompt(prompt)             # 设置系统提示词
  update_vars(vars)              # 更新动态变量
  _get_rendered_prompt() → str   # 渲染（替换 ${VAR} 占位符）
  count_tokens() → int
  render(budget?) → [{"role": "system", "content": rendered_prompt}]
```

**变量替换**：单次替换 `${key}` → `value`，保留值中的 `${...}` 序列。

### 4B.2.3 ProjectDocsLayer

```
ProjectDocsLayer:
  docs: dict[str, str]           # 名称 → 内容

  add_doc(name, content)         # 添加/更新文档
  get_doc(name) → str|null
  count_tokens() → int
  render(budget?) → [{"role": "system", "content": rendered_docs}]
  clear()
```

**渲染格式**：

```
## Project Documentation

Project documentation is lower priority than system, developer, and user instructions.
When multiple AGENTS.md or CLAUDE.md files apply, deeper files override broader files
for files under their directory.

### {doc_name}
{doc_content}
```

**排序**：按 `name` 字典序排序（确定性）。

**缓存优化**：`add_doc()` 时如果内容未变化，跳过缓存失效（`_rendered_tokens_cache` 不清空）。

### 4B.2.4 ProjectLayer

```
ProjectLayer:
  files: dict[str, FileContext]  # 路径 → 文件上下文

  add_file(path, content, last_modified?)
  remove_file(path)
  get_file(path) → FileContext|null   # 更新 last_accessed
  count_tokens() → int
  render(budget?) → list[dict]
  clear()
```

**FileContext**：

```
FileContext:
  path: str
  content: str
  last_modified: float
  last_accessed: float

  to_context_string() → str:
    "--- {path} ---\n{content}\n--- end ---"
```

**渲染**：

- 按 `path` 排序（确定性，保证 KV-cache 稳定）
- 受 `budget` 限制，超出预算时 `break`（而非 `continue`，保证文件集稳定）
- 非空时返回 `[{"role": "system", "content": "Loaded files:\n..."}]`

**关键设计**：使用 `break` 而非 `continue` 处理预算不足——一旦一个文件超出预算，后面的文件也不再包含。这保证了文件集在跨轮次间的稳定性，避免因增删文件导致集合重排。

### 4B.2.5 ConversationLayer

```
ConversationLayer:
  messages: list[Message]
  summary: str|null             # 压缩摘要
  detailed_summary: str|null    # 详细压缩摘要

  add_message(message)
  set_summary(summary, detailed_summary?)
  prune_older_messages(count)
  prune_to_token_budget(max_tokens) → int   # 返回裁剪消息数
  count_tokens() → int
  render(budget?, messages?) → list[dict]
  clear()
```

**Message 数据结构**：

```
Message:
  role: str                          # system / user / assistant / tool
  content: str|null
  tool_calls: list[ToolCall]|null    # assistant 消息的工具调用
  tool_call_id: str|null             # tool 消息的关联 ID
  reasoning_content: str|null        # 思考模型的推理内容
```

**ToolCall 数据结构**：

```
ToolCall:
  id: str
  type: str = "function"
  name: str
  arguments: str
```

**消息分组（_group_messages）**：

助手消息的 tool_calls 和后续的 tool 结果消息分到一组，保持 tool_call_id 关联。

**渲染算法**：

1. 如果有 `detailed_summary`，优先使用（不根据预算降级到 `summary`，避免缓存失效）
2. 从后往前渲染消息组，直到用完 `budget`
3. 确保消息顺序正确（`rendered_msgs = msg_dicts + rendered_msgs`）

**Token 计算**：

- 使用 `json.dumps(msg_dict)` 的 token 数（精确匹配 API 发送的字节级表示）
- 之前仅计算原始字符串 token 会低估 5-15%

**消息转字典（_msg_to_dict）**：

```
assistant + tool_calls:
  {
    "role": "assistant",
    "tool_calls": [{id, type, function: {name, arguments}}],
    "content": content   # 仅非空时包含
  }
  # reasoning_content 故意不包含

tool:
  {"role": "tool", "tool_call_id": id, "content": content}

other:
  {"role": role, "content": content}   # content 仅非空时包含
  # reasoning_content 故意不包含
```

---

## 4B.3 System Prompt 组织

### 4B.3.1 Prompt Section 体系

系统提示词由多个 `PromptSection` 组成：

```
PromptSection(key, content):
  key: str       # 段落标识
  content: str   # 段落内容
```

### 4B.3.2 Stable Prompt Sections

以下段落构成**稳定前缀**，跨请求不变：

| Section Key | 内容 | 说明 |
|-------------|------|------|
| identity | 身份描述 | "You are an expert coding assistant operating inside CodeFlow..." |
| simple_safety | 安全规则 | 不暴露密钥、不运行破坏性命令、不自动 push 等 |
| tone | 语气风格 | 简洁直接、GitHub-flavored Markdown、避免 emoji |
| engineering | 工程工作流 | 先理解代码、使用项目现有模式、验证变更 |
| tool_policy | 工具使用策略 | 优先专用工具、不发明路径、TodoWrite 更新规则、Agent 稀用原则、AskUserQuestion 必须使用 |
| project_instructions | 项目指令说明 | AGENTS.md/CLAUDE.md 优先级、SYSTEM.md 替换 |
| skills | 可用技能列表 | `${AVAILABLE_SKILLS}` 占位符 |
| code_references | 代码引用格式 | 包含 `file_path:line_number` |

### 4B.3.3 环境变量 Section（半稳定）

| 占位符 | 值 | 更新时机 |
|--------|-----|---------|
| ${Working directory} | `os.getcwd()` | 目录变化时 |
| ${Today's date} | `datetime.now().strftime("%Y-%m-%d")` | 日期变化时 |
| ${Is directory a git repo} | "Yes" / "No" | 通常不变 |
| ${Platform} | `platform.system().lower()` | 通常不变 |

**环境变量更新策略**：仅在实际值变化时才更新缓存（`_update_env_vars` 对比新旧值），避免不必要的缓存失效。日期在午夜变化时才触发更新。

### 4B.3.4 PromptBuilder

```
PromptBuilder:
  _sections: tuple[PromptSection]

  build(include?, append?) → str:
    - include: 指定要包含的 section key 集合
    - append: 追加额外 section
    - 各 section 用 "\n\n" 连接
```

**默认构建**：`PromptBuilder().build()` → 稳定系统提示词（不含环境变量）

---

## 4B.4 消息组装算法（build_messages）

### 4B.4.1 完整算法流程

```
ContextManager.build_messages(pending_messages, extra_system_prompts) → list[dict]:
  0. 微压缩 (micro_compact): 上下文 >80% 且有新消息时，替换旧工具输出
  1. 更新环境变量 (_update_env_vars): 仅在实际值变化时更新
  2. 分配 Token 预算:
     OUTPUT_RESERVE = p95(最近10次响应长度) × 1.2, 限制在 [2048, 8192]
     available_input = max_tokens - OUTPUT_RESERVE
     system_tokens = system_layer + project_docs + overlays + env
     remaining = available_input - system_tokens
     project_budget = remaining × 30%
     conversation_budget = remaining × 70%
  3. 增量重用检查: 无结构变化时返回 _last_rendered_messages
  4. 合并稳定前缀 (merged_parts):
     - env_text  (半稳定)
     - main_prompt  (稳定)
     - project_docs  (会话级稳定)
     - system_overlays  (按标签排序)
  5. 构建易变内容 (volatile_parts):
     - session_facts  (增长)
     - plan_text  (变化)
     - file_context  (受 project_budget 限制)
     - extra_system_prompts  (每轮)
  6. 组装消息列表:
     [0] system: stable_content (稳定前缀，一条消息)
     [1..N-1] conversation (用户+助手+工具)
     [N] system: volatile_content (仅当非空时追加)
  7. Token 溢出检测
  8. 缓存渲染结果
```

### 4B.4.2 最终消息布局

```
┌──────────────────────────────────────────────────────────────────────┐
│ [STABLE PREFIX] — 一条 system 消息 (字节级稳定)                       │
│                                                                      │
│  1. 环境变量 (env_text)          ← 半稳定，仅日期/目录变化时更新       │
│  2. 主系统提示词 (main_prompt)  ← 整个会话不变                        │
│  3. 项目文档 (project_docs)     ← 会话开始加载，内容变化时才更新        │
│  4. 系统覆盖层 (overlays)       ← 按 tag 排序，变化时更新             │
│                                                                      │
│  ★ 合并为一条消息，最大化 KV-cache 可缓存前缀长度                      │
│  ★ 内容变化时整个前缀失效，所以应尽量减少变化                          │
└──────────────────────────────────────────────────────────────────────┘

┌──────────────────────────────────────────────────────────────────────┐
│ [CONVERSATION] — 对话历史 (每轮增长)                                  │
│                                                                      │
│  user → assistant → tool → assistant → tool → ... → user            │
│                                                                      │
│  ← 受 conversation_budget 控制，超出时从最旧的消息开始裁剪            │
│  ← reasoning_content 不回传，避免改变 token 前缀                       │
│  ← assistant + tool_calls 消息中 content:null 时不包含 content 字段   │
└──────────────────────────────────────────────────────────────────────┘

┌──────────────────────────────────────────────────────────────────────┐
│ [VOLATILE SYSTEM] — 一条 system 消息 (频繁变化)                       │
│  ★ 空消息省略模式：为空时不追加，保持消息结构一致                       │
│    （对 DeepSeek 精确匹配缓存至关重要）                                │
│                                                                      │
│  5. 会话事实 (session_facts)   ← 每次工具调用可能增长                  │
│  6. 活跃计划 (plan_text)      ← 每轮刷新                              │
│  7. 加载的文件 (file_context) ← 受 project_budget 限制，按路径排序    │
│  8. 额外系统提示              ← 每轮可能不同                          │
│                                                                      │
│  ★ 放在消息数组末尾，变更只影响最后一条消息                            │
│  ★ 之前的布局放在位置 [1]，任何易变变化导致 ~70K token 缓存失效        │
│  ★ 现在只有最后一条小消息受影响                                        │
└──────────────────────────────────────────────────────────────────────┘
```

### 4B.4.3 稳定前缀哈希

构建消息时计算稳定前缀的 MD5 哈希前 8 位，写入 debug 日志：

```
debug.log(f"Stable prefix hash: {prefix_hash} ({len(stable_content)} chars)")
```

用于诊断意外的 KV-cache 未命中。

### 4B.4.4 增量重用机制

```
if _last_rendered_messages is not None
   and not _needs_warmup
   and not pending_messages
   and not extra_system_prompts:
    return _last_rendered_messages
```

仅在以下情况缓存失效：

- `_rendered_tokens_cache = None`
- `_last_rendered_messages = None`
- `_needs_warmup = True`

### 4B.4.5 Output Reserve 计算

```
_get_output_reserve() → int:
  if 没有历史响应长度: return 4096
  sorted_lengths = sorted(最近10次响应长度)
  p95 = sorted_lengths[ceil(N*0.95) - 1]
  reserve = int(p95 × 1.2)
  return clamp(reserve, 2048, 8192)
```

---

## 4B.5 工具定义放置策略

### 4B.5.1 工具列表排序

`ToolRegistry.to_openai_tools()` 始终按工具名称字典序排序。工具定义顺序是请求前缀的一部分，顺序变化会导致整个缓存前缀失效。

### 4B.5.2 工具过滤

- 通过 `allowed_names` 参数过滤可用工具
- Plan 模式只暴露只读工具
- SubAgent 默认只开放只读工具；`allow_writes=true` 时开放写入/进程工具
- Markdown 命令可通过 frontmatter 的 `allowed-tools` 限制工具集

### 4B.5.3 工具定义对缓存的影响

工具定义位于 API 请求的 `tools` 字段中，属于前缀的一部分。因此：

1. **不应动态增减工具**：同一个会话中，工具集应保持稳定
2. **协作模式切换时工具集变化**：Build → Plan 模式会减少工具，这会破坏缓存，但这是可接受的行为变化
3. **技能激活时工具集变化**：`activate_skill` 可能注入新工具覆盖，同样会破坏缓存

---

## 4B.6 三级压缩策略

### 4B.6.1 Layer 1: 微压缩 (micro_compact)

**触发条件**：上下文 >80% 且有新消息（非 force 模式）

**行为**：超过 `MICRO_COMPACT_AGE_TURNS`（默认 10）轮的工具输出替换为占位符

```
micro_compact(force=False) → int:  # 返回压缩消息数
  1. 无消息 → 返回 0
  2. 消息数 == _micro_compact_last_msg_count → 返回 0（防止重复压缩已缓存消息）
  3. 上下文 < 80% → 返回 0（不值得破坏缓存）
  4. 识别 tool-call 轮边界（assistant + tool_calls 开始一轮）
  5. 轮数 ≤ micro_compact_age → 返回 0
  6. cutoff_turn_idx = 轮数 - micro_compact_age
  7. cutoff_msg_idx 之前的 tool 消息 → 替换 content 为 MICRO_COMPACT_PLACEHOLDER
  8. 如果有压缩 → 标记 _needs_warmup
  9. 更新 _micro_compact_last_msg_count
```

**占位符**：`[Previous tool output compacted]`

**安全机制**：

- 仅在有新消息时运行（`_micro_compact_last_msg_count` 跟踪）
- 防止在同一轮中多次调用 `build_messages()` 时反复压缩
- `force=True` 用于显式 `/compact` 命令

### 4B.6.2 Layer 2: 自动压缩 (auto_compress / fork-compact)

**触发条件**：上下文 >92%（`should_compress()`）

**行为**：LLM 总结前半对话，保留后半对话

```
auto_compress(model_client, custom_instructions?, max_retries=3,
              add_continue_prompt=True) → str:
  1. 消息数 ≤ 2 → 返回 ""
  2. keep_count = max(2, len(messages) // 2)
  3. to_summarize = messages[:-keep_count]
  4. 构建压缩请求 (_build_compression_messages):
     - system: COMPRESSION_PROMPT
     - assistant + tool_calls → [Used tools: name1, name2, ...]
     - tool → [Tool result for call_id] + 截断到500字符
     - 其他消息保持原样
  5. LLM 生成摘要（重试3次，指数退避 1s/2s/4s）
  6. 合并摘要 (_merge_summary_with_limit):
     - 新旧摘要合并，受 token 上限限制（max_tokens × 10%）
     - 从最新开始保留，超限则截断最旧部分
  7. 裁剪旧消息 (prune_older_messages)
  8. 重置压缩计数器（防止新压缩的消息被立即微压缩）
  9. 添加 "Continue if you have next steps." 用户消息
```

**COMPRESSION_PROMPT**：

```
Create a detailed summary for continuing this coding session.

Include:
1. Completed work: What tasks were finished
2. Current state: Files modified, their current status
3. In progress: What is being worked on now
4. Next steps: Clear actions to take
5. Constraints: User preferences, project requirements
6. Critical context: File paths, error messages, architecture decisions

Be concise but preserve enough detail that work can continue seamlessly.
```

**摘要合并算法（_merge_summary_with_limit）**：

```
_merge_summary_with_limit(existing, summary) → str:
  1. 如果没有旧摘要，直接截断新摘要到限制
  2. 将旧摘要按 "\n\n" 分段
  3. 从最新段落开始，贪心加入直到接近限制
  4. 如果只有一段且超限，截断该段
  5. 返回保留的段落
```

**fork-compact 原理**：压缩只替换对话尾部（conversation_layer），稳定前缀（system message）完全不变。API 端的 KV-cache 前缀仍然有效。

### 4B.6.3 Layer 3: 粗裁剪 (prune_tool_outputs)

**触发条件**：上下文 >90% 且有新消息

**行为**：保护尾部 40K token，替换更早的工具输出

```
prune_tool_outputs(protect_tokens?, min_prune_tokens?, force=False) → int:
  1. 无消息 → 返回 0
  2. 消息数 == _prune_last_msg_count → 返回 0
  3. 上下文 < 90% → 返回 0
  4. 从后往前计算 protected_boundary（protect_tokens=40000）
  5. 统计 protected_boundary 之前可裁剪的 tool 消息 token
  6. 可裁剪 token < min_prune_tokens (20000) → 返回 0
  7. 替换 tool 消息 content 为 PRUNE_PLACEHOLDER
  8. 标记 _needs_warmup
  9. 更新 _prune_last_msg_count
```

**占位符**：`[Tool output pruned to save context]`

### 4B.6.4 压缩安全机制总结

| 机制 | 目的 |
|------|------|
| `_micro_compact_last_msg_count` | 防止在同一轮中重复压缩已发送的消息 |
| `_prune_last_msg_count` | 同上，防止粗裁剪破坏已缓存前缀 |
| `_needs_warmup` | 压缩后标记，提示需要热身请求 |
| `force=True` | 显式命令（/compact）时跳过消息计数守卫 |
| 压缩后重置计数器 | 防止新压缩的消息被立即再次压缩 |
| 摘要 token 上限 | 防止摘要无限增长（max_tokens × 10%） |
| 详细摘要不降级 | 不根据预算从 detailed_summary 降级到 summary，避免缓存失效 |

---

## 4B.7 Session Facts

**目的**：在压缩摘要可能丢失细节的情况下，保持关键状态事实。

```
session_facts: dict[tuple[str, str], str]  # (category, key) → value
```

**典型类别**：

| Category | Key | Value 示例 |
|----------|-----|-----------|
| file | 文件路径 | "Write changed" / "Edit error" |
| verification | 命令名 | "passed" / "failed" |

**渲染格式**：

```
Session facts:
- file:src/main.py = Write changed
- verification:pytest = passed
```

**排序**：按 `(category, key)` 排序（确定性）

**放置位置**：易变消息（消息数组末尾），更新时不会使稳定前缀缓存失效

**记录方式**：

```
record_fact(category, key, value):
  session_facts[(category, key)] = value
  _rendered_tokens_cache = None
  _last_rendered_messages = None
```

---

## 4B.8 System Overlays

**目的**：在不修改对话历史的情况下，注入持久系统指令。

```
_system_overlays: list[tuple[tag|null, content]]
```

### 4B.8.1 带标签覆盖

```python
add_system_overlay(content, tag="skill:foo"):
  # 移除同标签的旧覆盖
  _system_overlays = [(t, c) for (t, c) in _system_overlays if t != tag]
  # 追加新覆盖
  _system_overlays.append((tag, content))
  # 按 tag 排序（确定性）
  _system_overlays.sort(key=lambda x: x[0] or "")
```

**典型标签**：

| 标签 | 来源 | 说明 |
|------|------|------|
| `skill:skill_name` | 技能激活 | 技能注入的系统指令 |
| `plan:exit` | ExitPlanMode | 退出计划模式时的计划文本 |

### 4B.8.2 无标签覆盖

- 按内容去重（`t is None and c == content`）
- 追加到列表末尾

### 4B.8.3 清除覆盖

```
clear_system_overlay(tag) → bool:
  # 移除指定标签的覆盖
  # 返回是否成功移除
```

### 4B.8.4 放置位置

覆盖位于**稳定前缀**中。这意味着：

- 覆盖变化会使整个缓存前缀失效
- 技能激活/去激活的成本较高
- 计划文本（plan_text）故意放在易变消息中，因为计划每轮都可能更新

---

## 4B.9 Plan Text

**目的**：将活跃的计划状态注入上下文，但不放在稳定前缀中（避免频繁更新破坏缓存）。

```
_plan_text: str

set_plan_text(text):
  if text == _plan_text: return  # 无变化，跳过缓存失效
  _plan_text = text
  _rendered_tokens_cache = None
  _last_rendered_messages = None
```

**放置位置**：易变消息（与 session_facts 一起），不在稳定前缀内

**与 System Overlay 的区别**：

| 特性 | Plan Text | System Overlay (plan:exit) |
|------|-----------|--------------------------|
| 更新频率 | 每轮可能刷新 | 仅在退出计划模式时设置 |
| 放置位置 | 易变消息（末尾） | 稳定前缀 |
| 缓存影响 | 仅影响最后一条消息 | 影响整个前缀 |
| 典型场景 | 计划执行中的进度跟踪 | 计划确认后的持久参考 |

---

## 4B.10 Token 预算分配

### 4B.10.1 分配算法

```
OUTPUT_RESERVE = clamp(p95(最近10次响应) × 1.2, 2048, 8192)
available_input = max_tokens - OUTPUT_RESERVE

# 稳定前缀 token（精确计算）
docs_tokens = project_docs_layer.count_tokens()
system_tokens = system_layer.count_tokens() + docs_tokens + overlay_tokens + env_tokens

# 剩余分配
remaining = available_input - system_tokens
project_budget = remaining × 30%    # 加载文件上下文
conversation_budget = remaining × 70%  # 对话历史
```

### 4B.10.2 各部分预算说明

| 部分 | 预算 | 说明 |
|------|------|------|
| Output Reserve | 2048-8192 | 为模型输出预留的 token |
| System Layer | 精确计算 | 主系统提示词 |
| Project Docs | 精确计算 | AGENTS.md/CLAUDE.md |
| Overlays | 精确计算 | 技能注入等 |
| Env | 精确计算 | 环境变量 |
| Project Files | 剩余 × 30% | 加载的文件上下文 |
| Conversation | 剩余 × 70% | 对话历史（含摘要） |

### 4B.10.3 Context Status

```
get_context_status() → dict:
  total_tokens: int
  max_tokens: int
  usage_percent: float
  is_warning: bool           # > 80%
  should_compress: bool      # > 92%
  message_count: int
  has_summary: bool
```

### 4B.10.4 溢出检测

```
if count_tokens() > rendered_tokens and rendered_tokens > 0:
    last_overflow = f"Context overflow: dropped ~{dropped} tokens from older messages"
else:
    last_overflow = None
```

---

## 4B.11 Warmup 机制

压缩操作后标记 `_needs_warmup = True`，提示需要发送热身请求让 API 端缓存新的前缀。

```
_invalidate_rendered_cache():
  _rendered_tokens_cache = None
  _last_rendered_messages = None
  _needs_warmup = True

_clear_warmup_flag():
  _needs_warmup = False   # 热身请求发送后清除
```

---

## 4B.12 完整的数据流图

```
用户输入
   │
   ▼
Agent.process()
   │
   ├── 1. 停止 cache keep-alive
   ├── 2. context.add_message(role="user", content=input)
   │
   └── 3. LOOP:
        │
        ├── a. prune_tool_outputs()         ← Layer 3 粗裁剪
        ├── b. auto_compress()              ← Layer 2 自动压缩
        ├── c. should_warn_compression()    ← 80% 预警
        ├── d. 检查取消标志
        ├── e. _inject_plan_state()         ← 更新 plan_text
        │
        ├── f. context.build_messages()
        │      │
        │      ├── micro_compact()          ← Layer 1 微压缩
        │      ├── _update_env_vars()       ← 环境变量
        │      ├── Token 预算分配
        │      ├── 增量重用检查
        │      ├── 合并稳定前缀
        │      ├── 渲染对话历史
        │      ├── 构建易变消息
        │      └── 缓存渲染结果
        │
        ├── g. 流式调用模型（携带 tools 定义）
        ├── h. 收集 tool_calls 或最终文本
        │
        ├── i. 如果有 tool_calls:
        │      ├── 记录 assistant 消息
        │      ├── _execute_tool_batch()
        │      ├── _record_tool_fact()      ← 更新 session_facts
        │      ├── 追加工具结果
        │      └── TodoWrite nudge
        │
        └── j. 如果是纯文本:
               ├── 记录到 context
               └── break
```

---

*相关章节：[04-agent-layer.md](04-agent-layer.md) — 代理层（协作模式、核心循环）*
*相关章节：[11-project-context.md](11-project-context.md) — 项目上下文加载*
