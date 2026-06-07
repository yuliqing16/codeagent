# 第 17 章：依赖映射与迁移检查清单

> 本文档为 CodeFlow 跨语言迁移规格说明的第 17 章，定义 Python 依赖到目标语言的映射关系，以及完整的功能实现检查清单、关键算法清单和行为一致性要点。

---

## 17.1 依赖映射

| Python 依赖 | 用途 | 迁移替代方案 |
|-------------|------|-------------|
| textual ≥0.50 | TUI 框架 | 目标语言的 TUI 框架（如 Rust: ratatui, Go: bubbletea） |
| httpx ≥0.27 | 异步 HTTP 客户端（SSE 流式） | 目标语言的异步 HTTP 客户端（需支持 SSE 流式） |
| aiohttp ≥3.9 | Web 获取/搜索 | 同上或替代库 |
| pyyaml ≥6.0 | YAML 配置解析 + SKILL.md frontmatter | YAML 解析库 |
| rich ≥13.0 | 终端格式化（REPL/Headless 输出） | 终端格式化库 |
| pydantic ≥2.0 | 数据验证 + Settings 管理 | 数据验证/Schema 库 |
| tiktoken ≥0.5 | Token 计数 (cl100k_base) | 等效 tokenizer 或 BPE 实现（需兼容 cl100k_base） |
| html2text | HTML→Markdown 转换 | HTML→文本转换库 |
| readline (stdlib) | REPL 输入历史 | 目标语言等价库 |

**关键约束**：

- HTTP 客户端**必须**支持 SSE 流式读取
- Tokenizer **必须**兼容 cl100k_base 编码，确保 token 计数与 Python 版本一致
- YAML 解析需同时支持 frontmatter 解析（`---` 分隔的 YAML 头部）

---

## 17.2 必须完整实现的核心功能

- [ ] OpenAI 兼容客户端（Chat Completions + Responses 双协议）
- [ ] 流式 SSE 解析（含 tool_calls 增量聚合）
- [ ] 重试机制（指数退避 + Retry-After + 流中途失败处理）
- [ ] 缓存 Keep-Alive / Warmup
- [ ] SSL/TLS 环境变量配置
- [ ] 上下文管理（分层结构 + 消息组装 + Token 预算）
- [ ] 三级压缩（微压缩 + 自动压缩 + 粗裁剪）
- [ ] 前缀稳定性保证（确定性排序 + 易变内容后置 + 空消息省略）
- [ ] Token 预算截断（中间截断算法 + MIN_HEAD/TAIL 保障）
- [ ] 工具注册表 + 工具执行（并行安全策略 + 超时 + 回调）
- [ ] 全部 20+ 工具
- [ ] 子代理系统（spawn/wait/message/close/list + SpawnTree + MessageChannel）
- [ ] 协作模式（Build/Plan + 工具限制 + 计划/决策块）
- [ ] 技能插件系统（SKILL.md + 触发 + 内联/子代理模式）
- [ ] 命令系统（内置命令 + Markdown 自定义命令 + 三模式适配）
- [ ] 配置管理（YAML/TOML + 环境变量展开 + deep merge）
- [ ] 模型上下文窗口映射（150+ 模型）
- [ ] 会话持久化与恢复
- [ ] 调试日志（单例 + 密钥脱敏）
- [ ] 统计收集与报告
- [ ] 输入历史持久化（三模式独立 + 去重）
- [ ] TUI / REPL / Headless 三模式入口
- [ ] 项目上下文加载（AGENTS.md/CLAUDE.md + SYSTEM.md/APPEND_SYSTEM.md）
- [ ] 评估系统（Eval）

---

## 17.3 关键算法清单

- [ ] Token 预算分配（输出预留 + 分层预算）
- [ ] 消息组装（稳定前缀 + 对话 + 易变尾消息）
- [ ] 微压缩（轮次阈值 + 消息计数守卫 + 缓存安全）
- [ ] 自动压缩（LLM 摘要 + 重试 + 摘要 token 上限）
- [ ] 工具调用流式聚合（index 为 key + 增量拼接）
- [ ] 工具批次执行（并行安全判断 + 串行/并行混合）
- [ ] 指数退避重试（含 jitter + Retry-After + 流中途判断）
- [ ] Token 预算截断（中间截断 + 头尾保留 + 重叠处理）
- [ ] 路径解析与安全检查
- [ ] 统一 diff 解析与应用（PatchApply）
- [ ] HTML→Markdown 转换（WebFetch）
- [ ] 多搜索引擎搜索（Exa MCP / Google / DuckDuckGo / Bing RSS）
- [ ] Python AST 符号提取（RepoMap）
- [ ] 私有 IP 过滤（SSRF 防护）
- [ ] 模型名匹配（精确 → 提取 → 前缀 → 兜底）
- [ ] 配置 deep merge + 环境变量展开

---

## 17.4 行为一致性要点

### 17.4.1 缓存相关

- reasoning_content 不回传到后续请求
- 微压缩/裁剪仅在消息数变化后触发（保护缓存）
- 压缩后重置计数器（防止立即重新压缩）
- 空易变消息省略（DeepSeek 精确匹配缓存）
- 确定性排序：文件按路径、文档按名称、覆盖按标签、工具按名称

### 17.4.2 工具相关

- TodoWrite nudge 机制（3 轮阈值 + 系统提醒注入）
- 文件首次操作时 BaselineTracker 自动捕获
- 严格安全模式的 read-before-write + mtime 守卫
- SubAgent 工具排除列表和写入权限控制
- 技能目录自动注册为 allowed_extra_path 和默认 workdir
- 后台 Shell stdout/stderr 缓冲区各 5000 行
- 进程组管理（killpg）确保后台任务可清理

### 17.4.3 命令相关

- Markdown 命令模板替换（$ARGUMENTS, $1, @file, !`shell`）
- Slash 命令 parse 规则一致性
- 命令 `require_input` 时保存 pending_command

### 17.4.4 UI 相关

- 窄屏（≤80 列）自动隐藏侧边栏
- 活跃请求可取消（Esc）
- TUI 点击不偷输入框焦点
- 命令自动补全两阶段（命令名 → 参数）

### 17.4.5 运行时相关

- SIGTERM 优雅退出 + 退出报告
- 模型临时切换后自动恢复
- API Key 保存时脱敏（替换为环境变量引用）
- 调试日志密钥脱敏

---

*上一章：[16-deployment.md](16-deployment.md) — 部署与运行时视图*
*返回：[01-overview.md](01-overview.md) — 需求概述*
