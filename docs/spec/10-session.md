# 第 10 章：会话管理 (Session)

> 本文档为 CodeFlow 跨语言迁移规格说明的第 10 章，定义会话数据结构、持久化机制和恢复逻辑。

---

## 10.1 数据结构

```
Session:
  id: str                     # 会话 ID（ISO 时间戳格式）
  created_at: datetime        # 创建时间
  updated_at: datetime        # 更新时间
  messages: [SessionMessage]  # 消息列表
  files: [SessionFile]        # 文件上下文列表
  model: str                  # 使用的模型
  title: str                  # 会话标题
  summary: str                # 摘要
  detailed_summary: str       # 详细摘要
  cwd: str                    # 工作目录

SessionMessage:
  role: str                   # "user" | "assistant" | "system" | "tool"
  content: str                # 消息内容
  timestamp: datetime         # 时间戳
  kind: str                   # 消息类型标记
  tool_calls: list            # 工具调用元数据
  tool_call_id: str           # 工具调用 ID
  reasoning_content: str      # 思考内容

SessionFile:
  path: str                   # 文件路径
  content: str                # 文件内容
  last_modified: float        # 最后修改时间
```

---

## 10.2 持久化

**存储路径**：`~/.codeflow/history/`

**文件命名**：`{session_id}.json`
- session_id 为 ISO 时间戳格式
- 替换冒号 `:` 和点 `.` 为连字符 `-`（文件系统兼容）

**容量控制**：

- 最大会话数：50
- 超出自动清理（按时间排序，删除最旧的会话）

**线程安全**：

- 文件写入加锁，防止并发写入冲突

---

## 10.3 恢复

**查找逻辑**：

- `find_last_session_for_cwd(cwd)` — 按工作目录查找最近的会话
- 匹配条件：session.cwd == 当前工作目录

**恢复过程**：

1. 从 JSON 文件加载 Session 数据
2. 恢复消息到 ContextManager：
   - 含 tool_calls 元数据
   - 含 tool_call_id 关联
3. 恢复摘要状态（summary / detailed_summary）
4. 恢复文件上下文（SessionFile → ContextManager.files）

---

## 10.4 SessionManager 接口

```
SessionManager:
  save(session) → Session          # 保存/更新会话
  load(session_id) → Session       # 加载指定会话
  list_sessions() → [Session]      # 列出所有会话
  delete(session_id) → bool        # 删除会话
  find_last_session_for_cwd(cwd) → Session | None  # 按目录查找
  cleanup_old_sessions(max=50)     # 清理旧会话
```

---

*上一章：[09-configuration.md](09-configuration.md) — 配置系统*
*下一章：[11-project-context.md](11-project-context.md) — 项目上下文加载*
