# 第 4 章：代理层 (Agent Layer)

> 本文档为 CodeFlow 跨语言迁移规格说明的第 4 章，定义 Agent 核心循环、协作模式、上下文管理（分层结构、消息组装、压缩策略）、Prompt Builder、工具执行策略和 TodoWrite Nudge 机制。

---

## 4.1 Agent 核心循环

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

---

## 4.2 协作模式 (Collaboration Mode)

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

**协作模式状态图**：

```
                ┌───────────┐
                │  Build    │
                │  模式     │
                └─────┬─────┘
                      │
        ┌─────────────┼─────────────┐
        │             │             │
        ▼             ▼             ▼
┌───────────────┐ ┌───────────┐ ┌───────────────┐
│ 全工具可用    │ │ Shift+Tab │ │ ExitPlanMode  │
│ Read/Write/   │ │  /plan    │ │ 工具(带plan)  │
│ Bash/Grep/... │ │  切换     │ │  退出         │
└───────┬───────┘ └─────┬─────┘ └───────┬───────┘
        │               │               │
        │               ▼               │
        │       ┌───────────────┐       │
        └───────│    Plan       │───────┘
                │    模式       │
                │ 只读工具     │
                │ Read/Grep/   │
                │ Glob/Web/    │
                │ TodoWrite    │
                └──────────────┘
```

---

## 4.3 上下文管理 (Context Management)

> 上下文管理是整个系统最复杂的部分，直接影响 API 调用的正确性和缓存命中率。完整设计详见 **[04b-context-management.md](04b-context-management.md)**。

### 4.3.1 概要

**分层结构**：

| 层 | 类 | 稳定性 | 说明 |
|----|-----|--------|------|
| SystemLayer | SystemLayer | 高稳定 | 系统提示词，跨请求不变 |
| ProjectDocsLayer | ProjectDocsLayer | 会话级稳定 | AGENTS.md/CLAUDE.md 等 |
| ProjectLayer | ProjectLayer | 变化 | 加载的文件上下文 |
| ConversationLayer | ConversationLayer | 增长 | 对话历史 |
| SessionFacts | ContextManager 内 dict | 增长 | 结构化事实（文件变更、验证状态） |
| SystemOverlays | ContextManager 内 list | 变化 | 技能注入、计划覆盖等 |
| PlanText | ContextManager 内 str | 变化 | 活跃计划文本 |

**消息布局**：

```
[0] system: 稳定前缀 (env + prompt + docs + overlays)
[1..N-1] conversation: 对话历史
[N] system: 易变内容 (facts + plan + files + extras) ← 仅当非空时追加
```

**三级压缩**：

| 级别 | 名称 | 触发条件 | 行为 |
|------|------|---------|------|
| Layer 1 | 微压缩 (micro_compact) | >80% 且有新消息 | 超过 10 轮的工具输出替换为占位符 |
| Layer 2 | 自动压缩 (auto_compress) | >92% | LLM 总结前半对话（fork-compact） |
| Layer 3 | 粗裁剪 (prune_tool_outputs) | >90% | 保护尾部 40K token，替换更早工具输出 |

**关键设计原则**：前缀稳定性、确定性排序、易变内容后置、空消息省略、推理内容不回传、增量重用缓存。

→ 详细设计见 [04b-context-management.md](04b-context-management.md)

---

## 4.4 Prompt Builder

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

---

## 4.5 工具执行策略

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

---

## 4.6 TodoWrite Nudge 机制

- 追踪自上次 TodoWrite 后的工具调用轮次
- 当轮次 ≥3 且计划未完成时，注入 `<system-reminder>` 提示模型更新计划
- 防止模型忘记更新进度跟踪

---

*上一章：[03-model-layer.md](03-model-layer.md) — 模型层*
*下一章：[05-subagent-system.md](05-subagent-system.md) — 子代理系统*
