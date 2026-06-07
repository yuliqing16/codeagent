# 第 6 章：工具层 (Tools Layer)

> 本文档为 CodeFlow 跨语言迁移规格说明的第 6 章，定义工具基类接口、全部工具清单与详细设计、Token 预算截断算法、路径解析安全、BaselineTracker、后台任务管理、Web 工具 MCP 策略、工具执行框架和并发策略。

---

## 6.1 工具基类接口

```
BaseTool (ABC):
  name: str                    # 工具名称（全局唯一）
  description: str             # 工具描述（发送给模型的说明文字）
  parameters: dict             # JSON Schema 参数定义
  read_only: bool = false      # 是否只读
  mutates_files: bool = false  # 是否修改文件
  runs_process: bool = false   # 是否执行进程
  default_timeout_ms: int|null # 工具级超时覆盖（毫秒）

  is_parallel_safe(args) → bool  # 是否可并行执行（默认 read_only=true 时可并行）
  execute(**kwargs) → str        # 执行工具，返回字符串结果
  to_openai_spec() → dict        # 转换为 OpenAI function calling 规格
```

**`to_openai_spec()` 输出格式**：

```json
{
  "type": "function",
  "function": {
    "name": "Read",
    "description": "...",
    "parameters": { "type": "object", "properties": {...}, "required": [...] }
  }
}
```

**ToolRegistry**：

```
ToolRegistry:
  register(tool: BaseTool)                # 注册工具（按名称覆盖）
  get(name: str) → BaseTool|null          # 获取工具
  list_names() → list[str]               # 按名称排序列出（确定性排序）
  to_openai_tools(allowed_names?) → list  # 转换为 OpenAI 格式
```

**确定性排序**：`to_openai_tools()` 始终按工具名排序，确保 KV-cache/prefix-cache 命中率。工具定义顺序变化会导致整个缓存前缀失效。

---

## 6.2 工具完整清单

### 6.2.1 文件操作工具

| 工具名 | 类型 | 说明 | 关键特性 |
|--------|------|------|---------|
| Read | 只读 | 读取文件 | Token 预算截断（默认 10K）、中间省略保留头尾、二进制检测、行号输出、元数据头、项目上下文触发 |
| ReadBatch | 只读 | 批量读取 | 共享 token 预算、等分给各文件、复用 ReadTool 实例 |
| Write | 文件修改 | 写入文件 | 简单模式直接写、严格模式需先读 + mtime 检查、写后更新 read_mtimes |
| Edit | 文件修改 | 字符串替换 | old_string 必须唯一（除非 replace_all）、严格模式 mtime 守卫、重复检测 |
| MultiEdit | 文件修改 | 原子多编辑 | 顺序应用、任一失败则全部回滚（不写入文件） |
| LS | 只读 | 列出目录 | 支持 ignore glob、后缀 `/` 标记目录 |
| Diff | 只读 | 显示变更 | 与 BaselineTracker 快照对比、统一 diff 格式、无参数时显示所有已跟踪变更 |
| RevertOwnChanges | 文件修改 | 恢复快照 | 删除新创建的文件、恢复已修改的文件、对未跟踪文件报错 |
| PatchApply | 文件修改 | 应用补丁 | 解析统一 diff、多文件多 hunk、上下文行验证 |
| Format | 文件修改 | 格式化 | 当前仅 Python 空白规范化、AST 验证 |

### 6.2.2 搜索工具

| 工具名 | 类型 | 说明 | 关键特性 |
|--------|------|------|---------|
| Glob | 只读 | 文件名模式匹配 | 按 mtime 降序排序、递归模式、项目上下文触发 |
| Grep | 只读 | 内容搜索 | 正则表达式、glob 过滤、三种输出模式（content/files_with_matches/count）、上下文行、行号、大小写、head_limit |
| RepoMap | 只读 | Python AST 符号图 | 类/方法/函数/导入+行号、query 过滤、limit 限制、跳过 .git/__pycache__/.venv |

### 6.2.3 进程工具

| 工具名 | 类型 | 说明 | 关键特性 |
|--------|------|------|---------|
| Bash | 进程 | Shell 命令执行 | 超时控制（默认30s，上限600s）、后台任务（run_in_background）、命令安全检查、workdir 支持、description 字段、进程组管理（killpg） |
| Verify | 进程 | 验证命令执行 | 自动发现测试命令、状态追踪（VerificationStatus）、超时（默认300s，上限1800s）、workdir 支持 |
| Monitor | 只读 | 后台任务控制 | read/stop/list 三种操作、read 读取最近 N 行 |

### 6.2.4 Web 工具

| 工具名 | 类型 | 说明 | 关键特性 |
|--------|------|------|---------|
| WebFetch | 只读 | URL 内容获取 | HTML→Markdown/text/html、15分钟 TTL 缓存、SSRF 防护（私有IP/localhost过滤）、HTTP→HTTPS 升级、SSL 配置 |
| WebSearch | 只读 | Web 搜索 | 多后端策略（Exa MCP → Google → DuckDuckGo → Bing RSS）、域名过滤（allowed/blocked_domains） |

### 6.2.5 交互工具

| 工具名 | 类型 | 说明 | 关键特性 |
|--------|------|------|---------|
| AskUserQuestion | 只读 | 多选项用户提问 | 多问题批量、header/title、多选支持、超时控制（默认300s）、回调机制 |
| TodoWrite | 只读 | 任务计划管理 | Codex 风格渲染（✔/□）、状态（pending/in_progress/completed）、ID 去重、完整替换 |
| EnterPlanMode | 只读 | 切换到 Plan 模式 | 无参数、下一轮生效 |
| ExitPlanMode | 只读 | 退出 Plan 模式 | 必须提交 plan 内容、plan 注入为 system overlay |

### 6.2.6 子代理工具

| 工具名 | 类型 | 说明 | 关键特性 |
|--------|------|------|---------|
| Agent | 子代理（同步） | 同步子代理，等待结果 | subagent_type（explore/plan/general-purpose）、allow_writes 控制、model/tools 覆盖、is_parallel_safe 取决于 allow_writes |
| spawn_agent | 子代理（异步） | 异步启动后台子代理 | fork_turns 控制上下文继承、返回 task_id + path + status |
| wait_agents | 只读 | 等待子代理完成 | 可指定 targets 或等待全部、timeout 控制 |
| send_message | 子代理 | 发消息给运行中的子代理 | 不触发下一轮 |
| followup_task | 子代理 | 发消息并触发下一轮 | 与 send_message 的区别：trigger_turn=true |
| close_agent | 子代理 | 关闭子代理 | 释放资源 |
| list_agents | 只读 | 列出活跃子代理 | 显示 task_id、status、path |

### 6.2.7 技能工具

| 工具名 | 类型 | 说明 | 关键特性 |
|--------|------|------|---------|
| Skill | 只读 | 渐进式技能披露 | action=describe 先看摘要、action=activate 激活运行、继承 ActivateSkillTool |
| activate_skill | 只读 | 激活技能（旧接口） | 直接激活、返回激活结果 |

---

## 6.3 Web 工具详细设计

### 6.3.1 WebFetch 设计

**架构决策**：WebFetch 采用自行实现的 HTTP 客户端 + HTML 转换策略，不使用 MCP。

**请求流程**：

```
WebFetch.execute(url, format="markdown"):
  1. 依赖检查（aiohttp, html2text 可选依赖）
  2. HTTP→HTTPS 升级
  3. URL 验证（_validate_url）
     - 仅允许 http/https 协议
     - 拒绝私有 IP（ipaddress.ip_address 检查）
     - 拒绝 localhost / 127.0.0.1 / ::1 / 0.0.0.0
     - 拒绝 .internal / .local 域名
  4. 缓存查找（_FetchCache）
     - key = "{format}:{url}"
     - TTL = 15 分钟
  5. HTTP 请求
     - aiohttp.ClientSession + SSL 配置
     - 超时 30s
     - 仅接受 2xx 状态码
  6. 格式转换
     - markdown: html2text(content)
     - text: 正则去标签 + 空白压缩
     - html: 原始内容
  7. 写入缓存
  8. 返回结果
```

**SSRF 防护细节**：

- 使用 `ipaddress.ip_address()` 检查 hostname 是否为私有/回环/链路本地/保留地址
- 域名检查：localhost、127.0.0.1、::1、0.0.0.0、*.internal、*.local
- HTTP 自动升级为 HTTPS

**SSL 配置**：

- 通过 `codeflow.config.ssl_config.get_aiohttp_ssl()` 获取 SSL 上下文
- 支持自定义 CA 证书等环境变量配置

**缓存实现（_FetchCache）**：

```
_FetchCache:
  ttl: float              # 缓存 TTL（秒），默认 900（15分钟）
  _store: dict[str, tuple[float, str]]  # key → (存储时间, 内容)

  get(key) → str|null     # 未过期返回内容，已过期删除并返回 null
  set(key, value)          # 存储内容，记录当前时间
  clear()                  # 清空所有缓存
```

### 6.3.2 WebSearch 设计（MCP 策略）

**架构决策**：WebSearch 采用多后端降级策略，首选 Exa MCP（OpenCode 的 MCP 设计），依次降级到 Google API、DuckDuckGo HTML、Bing RSS。

**搜索后端优先级**：

```
WebSearch.execute(query, numResults, allowed_domains, blocked_domains):
  1. [首选] Exa MCP → 如果成功直接返回
  2. [降级] Google Custom Search API → 需要环境变量 GOOGLE_SEARCH_API_KEY + GOOGLE_SEARCH_ENGINE_ID
  3. [降级] DuckDuckGo HTML 抓取 → 无需 API Key
  4. [降级] Bing RSS → 无需 API Key
  5. 如果全部失败，返回错误信息
```

**Exa MCP 详细设计**：

Exa MCP 是 WebSearch 的首选后端，采用 OpenCode 的 MCP（Model Context Protocol）设计模式。

```
_search_exa_mcp(query, num_results, allowed_domains, blocked_domains):
  1. 端点: https://mcp.exa.ai/mcp
  2. API Key: 环境变量 EXA_API_KEY
     - 如果设置了 key: url = "https://mcp.exa.ai/mcp?exaApiKey={encoded_key}"
     - 如果未设置 key: 直接使用基础 URL（可能有速率限制）
  3. JSON-RPC 2.0 请求:
     {
       "jsonrpc": "2.0",
       "id": 1,
       "method": "tools/call",
       "params": {
         "name": "web_search_exa",
         "arguments": {
           "query": query,
           "type": "auto",
           "numResults": num_results,
           "livecrawl": "fallback",
           "contextMaxCharacters": 10000
         }
       }
     }
  4. Accept header: "application/json, text/event-stream"
  5. 超时: 25s
  6. 响应解析:
     - 尝试直接 JSON 解析
     - 如果失败，尝试 SSE (Server-Sent Events) 格式解析
     - 提取 result.content[0].text
  7. 域名过滤:
     - Exa 返回的文本按 "---" 分隔成块
     - 对每个块提取 URL 并应用 allowed_domains / blocked_domains
```

**Exa MCP 响应解析（_parse_exa_mcp_response）**：

```
_parse_exa_mcp_response(body: str) → str:
  1. 尝试直接 JSON 解析:
     - 解析 json.loads(body)
     - 提取 data.result.content[0].text（第一个非空文本内容）
  2. 如果直接解析失败，尝试 SSE 格式:
     - 逐行扫描以 "data: " 开头的行
     - 对每行 JSON 解析，提取 text
     - 返回第一个非空结果
```

**Google Custom Search 后端**：

```
Google Custom Search:
  URL: https://www.googleapis.com/customsearch/v1
  参数: key, cx, q, num
  需要环境变量: GOOGLE_SEARCH_API_KEY, GOOGLE_SEARCH_ENGINE_ID
  域名过滤: 在客户端对结果应用 allowed_domains / blocked_domains
  输出格式: "1. Title\n URL: ...\n Snippet\n"
```

**DuckDuckGo HTML 后端**：

```
DuckDuckGo:
  URL: https://html.duckduckgo.com/html/
  方法: POST (application/x-www-form-urlencoded)
  超时: 15s
  解析: 正则匹配 result__a (链接+标题) 和 result__snippet
  安全: 检测 challenge page（anomaly.js / challenge-form）
  URL 处理: 解码重定向 URL (uddg 参数)
  过滤: 跳过指向 duckduckgo.com 的广告链接
```

**Bing RSS 后端**：

```
Bing RSS:
  URL: https://www.bing.com/search
  参数: q, format=rss, setlang, cc
  CJK 检测: 自动检测查询中的中日韩字符，设置 setlang=zh-CN, cc=cn
  User-Agent: Chrome 120 伪装
  解析: XML ElementTree 解析 RSS <item>
  超时: 15s
```

**域名过滤辅助函数**：

```
_url_matches_domain(url, domain) → bool:
  - 提取 URL hostname
  - hostname == domain 或 hostname 以 ".domain" 结尾
  - domain 支持通配符前缀 *. 或 .

_clean_search_text(value) → str:
  - 去除 HTML 注释
  - 去除 HTML 标签
  - HTML 实体解码
  - 空白压缩

_contains_cjk(value) → bool:
  - 检测是否包含 CJK 统一汉字、日文假名、韩文音节
```

### 6.3.3 可选依赖处理

Web 工具使用可选依赖，通过导入时检测处理：

```
try:
    import aiohttp
    from html2text import html2text
    _WEB_DEPS_AVAILABLE = True
except ImportError:
    _aiohttp = None
    _html2text = None
    _WEB_DEPS_AVAILABLE = False
```

- 未安装时，execute() 返回 `"Error: Required packages not installed..."`
- 不影响其他工具的正常运行

---

## 6.4 各工具详细设计

### 6.4.1 Read 工具

**参数**：

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| file_path | string | 是 | 文件路径（绝对或相对工作区） |
| offset | integer | 否 | 1-based 起始行号（禁用中间截断） |
| limit | integer | 否 | 读取行数（禁用中间截断） |
| token_budget | integer | 否 | Token 预算（默认10000，最大50000） |

**输出格式**：

```
# File: path/to/file | Lines: 1234 | Tokens: ~56,789 | [truncated]
1: import os
2: import sys
...
50: class MyClass:
... (1184 lines skipped, lines 51-1234, ~56789 total tokens in file) ...
1234:     pass
```

**元数据头**：`File: {rel_path} | Lines: {total} | Tokens: ~{count} | [truncated]`

**行为细节**：

1. 路径解析（`_resolve_workspace_path`）：相对路径基于 workspace_root
2. 项目上下文加载：`_load_project_context(loader, path)` 触发 AGENTS.md 等加载
3. 二进制检测：`_looks_binary()` 检测前 8192 字节是否包含 `\x00`
4. UTF-8 编码检测：`UnicodeDecodeError` 时返回错误
5. 自动捕获基线：`self.baseline.capture(resolved_path)`
6. 读取追踪：`read_tracker.add(resolved_str)` + `read_mtimes[resolved_str] = mtime`
7. 长行截断：超过 2000 字符的行截断并附加 `... (truncated)`

### 6.4.2 Write 工具

**安全模式对比**：

| 特性 | simple 模式 | strict 模式 |
|------|------------|------------|
| 覆盖已有文件 | 直接覆盖 | 必须先 Read（read_tracker 检查） |
| 外部修改检测 | 不检测 | mtime 守卫（外部修改后拒绝写入） |
| 新建文件 | 直接创建 | 直接创建 |

**mtime 守卫算法**：

```
if strict_security and file_exists and resolved_str in read_mtimes:
    current_mtime = stat(file).st_mtime
    if current_mtime > read_mtimes[resolved_str] + 1e-6:
        return Error: "File was modified externally since last Read. Re-read before writing."
```

**写后更新**：

- 写入成功后更新 `read_mtimes[resolved_str]` 为新 mtime
- 添加 `resolved_str` 到 `read_tracker`
- 自动创建父目录（`mkdir(parents=True, exist_ok=True)`）

### 6.4.3 Edit 工具

**参数**：

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| file_path | string | 是 | 文件路径 |
| old_string | string | 是 | 要替换的精确文本 |
| new_string | string | 是 | 替换文本（必须与 old_string 不同） |
| replace_all | boolean | 否 | 替换所有出现（默认 false） |

**验证规则**：

1. `old_string == new_string` → 报错（no-op）
2. `old_string` 出现 0 次 → 报错 "not found"
3. `old_string` 出现多次且 `replace_all=false` → 报错 "appears N times; provide longer snippet or replace_all=true"
4. strict 模式下必须先 Read

### 6.4.4 MultiEdit 工具

**原子性语义**：

- 依次对内存中的 `content` 字符串应用每条编辑
- 任一编辑失败（not found / 多次出现 / no-op）→ 不写入文件，返回错误
- 全部成功后才写入文件

**链式编辑**：每条编辑的 `old_string` 匹配的是上一条编辑后的内容，而非原始文件内容。

**验证**：

- `edits` 不能为空
- 每条 edit 必须有 `old_string` 和 `new_string`
- 最终内容与原始内容相同时报错

### 6.4.5 Bash 工具

**参数**：

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| command | string | 是 | 要执行的命令 |
| timeout | number | 否 | 超时毫秒（上限600000=10分钟） |
| description | string | 否 | 命令描述（5-10词） |
| workdir | string | 否 | 绝对工作目录 |
| run_in_background | boolean | 否 | 后台运行，返回 task_id |

**命令安全检查（_is_blocked）**：

正则匹配以下危险模式（忽略大小写和空白）：

- `rm /` / `rm -rf /` / `rm -rf *`
- `mkfs`
- `dd if=/dev/zero` / `dd of=/dev/zero`
- `chmod 000/777 /`
- `sudo rm -rf /`
- `bash -c ... rm -rf`
- 用户自定义 `blocked_commands` 列表

**进程管理**：

- 使用 `asyncio.create_subprocess_shell` + `start_new_session=True`（新进程组）
- 超时后 `os.killpg(pid, SIGKILL)` 杀进程组
- 输出格式：`stdout` + `--- stderr ---` + `--- exit code: N ---`

**Skill 系统集成**：

- `allowed_extra_paths`：额外允许的工作目录
- `default_workdir`：未指定 workdir 时的默认目录（用于技能脚本解析相对路径）

**后台任务**：

- `run_in_background=true` → 通过 `BackgroundTaskManager.start()` 启动
- 返回 `"Background task started: bg:N"`

### 6.4.6 Verify 工具

**自动发现测试命令（_discover_command）**：

| 检测文件 | 命令 |
|---------|------|
| pytest.ini / pyproject.toml + tests/ | `python -m pytest tests/ -q` |
| package.json | `npm test` |
| Cargo.toml | `cargo test` |
| go.mod | `go test ./...` |

**Python 命令规范化**：`python` → `sys.executable`（确保使用当前解释器）

**VerificationStatus 数据结构**：

```
VerificationStatus:
  last_status: str = "not_run"    # not_run / passed / failed / timeout / error
  last_command: str = ""          # 最近执行的命令
  last_output: str = ""           # 最近输出
  last_elapsed_ms: float = 0.0    # 耗时
  updated_at: float = 0.0         # 更新时间戳
```

### 6.4.7 Monitor 工具

**操作**：

| Action | 必填参数 | 说明 |
|--------|---------|------|
| read | task_id | 读取最近 N 行输出（默认50） |
| stop | task_id | 发送信号（默认 SIGTERM，5s 后 SIGKILL） |
| list | - | 列出所有后台任务（task_id, status, elapsed, command） |

### 6.4.8 AskUserQuestion 工具

**问题结构**：

```
{
  question: str,            # 问题文本
  header: str,              # 标题（最长30字符）
  options: [{               # 可选选项列表
    label: str,             # 选项标签
    description: str,       # 选项描述
  }],
  multiple: bool,           # 是否多选
}
```

**交互模式适配**：

- TUI：通过 `_on_user_question` 回调渲染 DecisionSelectorWidget
- REPL：等待终端输入
- Headless：返回格式化的文本问题

### 6.4.9 TodoWrite 工具

**渲染格式（Codex 风格）**：

```
Updated Plan
  └ ✔ 完成数据库迁移
    □ 添加单元测试
    □ 更新文档
```

**TodoItem 结构**：

```
TodoItem:
  id: str           # 唯一标识符
  content: str      # 任务内容
  status: str       # pending / in_progress / completed
```

**验证**：ID 去重检查、status 枚举检查、必填字段检查

### 6.4.10 Agent 工具（同步子代理）

**subagent_type 选项**：

| 类型 | 说明 | 默认工具集 |
|------|------|-----------|
| explore | 搜索与阅读 | Glob, Grep, Read, LS, Bash |
| plan | 架构分析 | Glob, Grep, Read, LS |
| general-purpose | 通用编码 | 默认只读；`allow_writes=true` 时包含写入/进程工具 |

**执行方式**：

1. `spawn()` → 启动子代理
2. `wait_completion()` → 等待完成（默认超时 1800s）
3. 返回 `result.content`（成功）或错误信息

**并行安全**：`allow_writes=false` 时可并行，`allow_writes=true` 时串行

### 6.4.11 Skill 工具

**渐进式披露**：

1. `action=describe`（默认）：返回技能名称、描述、"call with action='activate'"
2. `action=activate`：激活技能，注入系统提示或执行技能逻辑

### 6.4.12 Diff 工具

- 指定文件：显示该文件的变更 diff
- 无参数：显示所有已跟踪变更文件的 diff
- 使用 `difflib.unified_diff` 生成
- 输出标签：`baseline/rel_path` vs `current/rel_path`

### 6.4.13 RevertOwnChanges 工具

- 基线为 None：删除文件（文件是本次会话创建的）
- 基线有内容：恢复到基线内容
- 未跟踪文件：返回错误 "No CodeFlow snapshot recorded"

### 6.4.14 PatchApply 工具

**补丁解析（_parse_unified_patch）**：

1. 找到 `--- ` 开头的行
2. 下一行必须是 `+++ `
3. 清理路径前缀 `a/` / `b/`
4. 解析 `@@ ` hunk 头
5. 验证上下文行匹配

**Hunk 应用（_apply_hunks）**：

- 按行号定位，顺序应用
- 上下文行必须精确匹配
- 不支持重叠 hunk
- 保留尾部换行符

### 6.4.15 Format 工具

**当前支持**：仅 Python

**格式化操作（_format_python）**：

1. AST 验证（语法检查）
2. 行尾空白去除
3. 简单赋值语句格式化：`x=1` → `x = 1`
4. 跳过注释行
5. 保留原始缩进
6. 输出末尾换行

**写保护**：与 Write/Edit 相同的 `allowed_extra_paths` 机制

---

## 6.5 Token 预算截断算法 (Read 工具)

### 6.5.1 常量

| 常量 | 值 | 说明 |
|------|-----|------|
| DEFAULT_READ_TOKEN_BUDGET | 10,000 | 单次 Read 默认 token 预算 |
| MAX_READ_TOKEN_BUDGET | 50,000 | 最大可请求 token 预算 |
| MIN_HEAD_LINES | 50 | 最少保留头行数 |
| MIN_TAIL_LINES | 50 | 最少保留尾行数 |
| TRUNCATION_CONTEXT_LINES | 2 | 截断标记上下文行数 |
| MAX_LINE_LENGTH | 2000 | 单行最大字符数 |
| BINARY_SNIFF_BYTES | 8192 | 二进制检测字节数 |

### 6.5.2 中间截断算法

```
select_lines_with_token_budget(indexed_lines, token_budget, offset, limit):
  1. 空文件 → 空结果
  2. 有 offset/limit → 直接切片，无截断
  3. total_tokens ≤ budget → 返回全部
  4. 中间截断:
     a. head_budget = budget / 2, tail_budget = budget - head_budget
     b. 贪心取头行直到用完 head_budget
     c. 确保至少 MIN_HEAD_LINES
     d. 贪心取尾行直到用完 tail_budget
     e. 确保至少 MIN_TAIL_LINES
     f. 头尾重叠时，裁剪尾部使其从头结束行之后开始
     g. 判断是否真正截断：skipped_start ≤ skipped_end
```

**截断标记格式**：

```
... (N lines skipped, lines X-Y, ~Z total tokens in file) ...
```

**Tokenizer**：使用 cl100k_base (tiktoken)，延迟加载以避免影响启动时间。

### 6.5.3 TruncationResult 数据结构

```
TruncationResult:
  lines: list[(line_number, content)]   # 选中的行
  total_lines: int                       # 文件总行数
  total_tokens: int                      # 文件总 token 数
  truncated: bool                        # 是否被截断
  head_line_count: int                   # 头部保留行数
  tail_line_count: int                   # 尾部保留行数
  skipped_line_start: int                # 跳过起始行号 (1-based)，0 表示无截断
  skipped_line_end: int                  # 跳过结束行号 (1-based)，0 表示无截断
```

---

## 6.6 路径解析与安全

### 6.6.1 路径解析规则

```
_resolve_workspace_path(path_str, workspace_root, allow_workspace_escape,
                        restrict_write_outside_workspace, allowed_extra_paths):
  1. 相对路径 → 基于 workspace_root 解析为绝对路径
  2. allow_workspace_escape=true → 允许任意路径（向后兼容）
  3. restrict_write_outside_workspace=true（写操作默认）:
     - 检查是否在 workspace_root 内
     - 检查是否在 allowed_extra_paths 内
     - 都不在 → 拒绝写入
  4. 读操作不限制路径
```

### 6.6.2 各工具的路径策略

| 工具 | 读路径 | 写路径 | 特殊处理 |
|------|--------|--------|---------|
| Read | 不限制 | - | 项目上下文触发 |
| Write | - | workspace + extra_paths | strict 模式 mtime 守卫 |
| Edit | - | workspace + extra_paths | strict 模式 mtime 守卫 |
| MultiEdit | - | workspace + extra_paths | strict 模式 mtime 守卫 |
| LS | 不限制 | - | 项目上下文触发 |
| Glob | 不限制 | - | 项目上下文触发 |
| Grep | 不限制 | - | 项目上下文触发 |
| Bash | workdir 不限制 | - | 允许任何存在的目录 |
| Verify | workdir 不限制 | - | 允许任何存在的目录 |
| PatchApply | - | workspace + extra_paths | 补丁路径前缀清理 |
| RevertOwnChanges | - | workspace + extra_paths | - |
| Format | - | workspace + extra_paths | - |
| RepoMap | workspace 内 | - | 严格工作区限制 |

### 6.6.3 工作区路径短化

`_short_workspace_path(path, workspace_root)` → 返回相对于 workspace_root 的路径，用于输出显示。

---

## 6.7 BaselineTracker

**目的**：记录文件首次被 CodeFlow 观察时的内容，用于 Diff 和 Revert。

```
BaselineTracker:
  _contents: dict[str, str|null]  # 绝对路径 → 首次内容（二进制为 None）

  capture(path)            # 首次观察时自动捕获（已存在则跳过）
  get(key) → str|null      # 获取基线内容
  has(key) → bool          # 是否有基线
  keys() → list[str]       # 所有已跟踪路径
  clear()                   # 清空所有基线
```

**捕获规则**：

- 首次 Read/Write/Edit/PatchApply 时自动调用 `capture()`
- 已有基线的文件不会被重新捕获
- 二进制文件（含 `\x00`）记录为 `None`
- UTF-8 解码失败也记录为 `None`

**变更状态检测（get_file_change_status）**：

| 状态 | 条件 |
|------|------|
| untracked | 基线中没有该文件 |
| created | 基线为 None（二进制/新文件）且文件存在 |
| deleted | 文件不存在但基线有内容 |
| changed | 文件内容与基线不同 |
| unchanged | 文件内容与基线相同 |

---

## 6.8 后台任务管理

```
BackgroundTaskManager:
  - start(command, workdir) → task_id       # 启动后台进程
  - read(task_id, lines=50) → str           # 读取输出（最近 N 行）
  - stop(task_id, signal) → str             # 停止进程（5s 后 SIGKILL）
  - list() → str                            # 列出所有任务
  - cleanup()                               # 停止所有任务

BackgroundTask:
  task_id: str                              # "bg:N" 格式
  process: asyncio.subprocess.Process       # 子进程句柄
  command: str                              # 原始命令
  stdout_buffer: deque(maxlen=5000)         # 标准输出缓冲
  stderr_buffer: deque(maxlen=5000)         # 标准错误缓冲
  started_at: float                         # 启动时间
```

**进程组管理**：

- 使用 `start_new_session=True` 创建新进程组
- 停止时 `os.killpg(pid, signal)` 杀进程组
- 5 秒超时后升级为 SIGKILL

**异步 drain**：

- `asyncio.ensure_future(_drain(task))` 后台读取 stdout/stderr
- 逐行读取并存入缓冲区

---

## 6.9 工具执行框架

### 6.9.1 工具调用聚合（aggregate_tool_call_chunks）

流式响应中工具调用分块到达，需要聚合：

```
aggregate_tool_call_chunks(chunks) → list[{id, name, arguments}]:
  - 按 index 分组
  - id: 取最后出现的值
  - name: 取最后出现的值
  - arguments: 拼接所有片段
  - 过滤掉缺少 id 或 name 的条目
```

### 6.9.2 参数解析（parse_tool_arguments）

```
parse_tool_arguments(name, args_str) → (dict|null, error|null):
  1. args_str 为空 → 返回 {}
  2. json.loads(args_str)
  3. 非对象类型 → 报错 "must be a JSON object"
  4. JSON 解析失败 → 报错 "Invalid JSON arguments"
```

### 6.9.3 单工具执行（run_tool）

```
run_tool(tool_call, tool_registry, allowed_tools, on_tool_start, on_tool_end,
         on_tool_call, default_timeout_ms) → str:
  1. 提取 name, arguments, call_id
  2. allowed_tools 检查（白名单外工具拒绝）
  3. parse_tool_arguments
  4. tool_registry.get(name) → 找不到工具报错
  5. 回调 on_tool_start / on_tool_call
  6. await asyncio.sleep(0)  ← yield 控制权让 UI 渲染
  7. 超时控制:
     - 优先使用 tool.default_timeout_ms
     - 回退到 default_timeout_ms
     - asyncio.wait_for(tool.execute(**args), timeout)
  8. 异常处理:
     - TimeoutError → "Error: Tool 'X' timed out after Nms"
     - 其他异常 → "Error: {type}: {message}"
  9. 回调 on_tool_end(name, result, elapsed_ms, call_id)
```

### 6.9.4 批次执行与并发策略（run_tool_batch）

```
run_tool_batch(tool_calls, tool_registry, execute_tool) → list[str]:
  results = [""] × len(tool_calls)
  parallel_group = []

  for index, tc in tool_calls:
    if tool.is_parallel_safe(parsed_args):
      parallel_group.append((index, tc))
    else:
      flush_parallel_group()   # asyncio.gather 并行执行
      results[index] = execute_tool(tc)  # 串行执行

  flush_parallel_group()
  return results
```

**并行安全判断**：

| 条件 | 结果 |
|------|------|
| `read_only = true` | 并行安全 |
| Agent 工具 + `allow_writes = false` | 并行安全 |
| Agent 工具 + `allow_writes = true` | 串行 |
| `mutates_files = true` | 串行 |
| `runs_process = true` | 串行 |
| 工具未找到或参数解析失败 | 串行 |

---

## 6.10 项目上下文触发机制

多个工具在执行时会触发项目上下文加载（`_load_project_context`）：

```
_load_project_context(loader, path):
  if loader is None: return
  try: loader(path)
  except Exception: return  # 静默失败
```

**触发上下文加载的工具**：Read, ReadBatch, Write, Edit, MultiEdit, LS, Glob, Grep, Bash

**目的**：当工具访问子目录时，加载该目录下的 AGENTS.md / CLAUDE.md 等规则文件。

---

*上一章：[05-subagent-system.md](05-subagent-system.md) — 子代理系统*
*下一章：[07-skills-system.md](07-skills-system.md) — 技能插件系统*
