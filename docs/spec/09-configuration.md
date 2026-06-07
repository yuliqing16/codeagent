# 第 9 章：配置系统 (Configuration)

> 本文档为 CodeFlow 跨语言迁移规格说明的第 9 章，定义配置加载优先级、环境变量展开、配置结构、模型上下文窗口映射和配置持久化。

---

## 9.1 配置加载优先级

1. **默认值**（代码内 Pydantic 模型字段默认值）
2. **全局配置**：`~/.codeflow/config.yaml` / `.yml` / `.toml`
3. **项目配置**：`./.codeflow/config.yaml` / `.yml` / `.toml`
4. **显式指定路径**（`--config` 命令行参数）

后加载的覆盖先加载的（deep merge）。

**路径管理**：

| 函数 | 返回 |
|------|------|
| `get_global_config_dir()` | `~/.codeflow/` |
| `get_global_config_path()` | `~/.codeflow/config.yaml` |
| `get_project_config_dir()` | `./.codeflow/` |
| `get_project_config_path()` | `./.codeflow/config.yaml` |

---

## 9.2 环境变量展开

配置值中 `${VAR_NAME}` 会被替换为环境变量值。未设置的变量替换为空字符串并发出警告。

---

## 9.3 配置结构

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

**子结构详解**：

### 9.3.1 ModelEndpointSettings

| 字段 | 类型 | 说明 |
|------|------|------|
| id | string | 端点唯一标识 |
| name | string | 端点显示名 |
| base_url | string | API 基础 URL |
| api_key | string | API 密钥 |
| protocol | string | `chat` 或 `responses` |
| default_model | string | 默认模型 |
| enabled | bool | 是否启用 |
| request_params | dict | 附加请求参数 |
| selected_models | list | 已选模型列表 |

### 9.3.2 AgentRoleEntry

| 字段 | 类型 | 说明 |
|------|------|------|
| name | string | 角色名 |
| description | string | 角色描述 |
| instructions | string | 角色指令 |
| model | string | 使用的模型 |
| tools | list | 可用工具列表 |
| allow_writes | bool | 是否允许写操作 |
| max_turns | int | 最大轮次 |
| timeout | float | 超时时间（秒） |
| fork_turns | int | 继承父代理的对话轮数 |
| nickname | string | 角色昵称 |

---

## 9.4 模型上下文窗口映射

内置 150+ 模型的上下文窗口限制，覆盖 OpenAI、Anthropic、DeepSeek、Google Gemini、Qwen、Moonshot、GLM、Stepfun 等主流模型。

**匹配策略**：

1. 精确匹配
2. 提取 `provider/model-id` 中的模型名再匹配
3. 前缀匹配（支持带日期版本的模型名如 `gpt-4o-2024-08-06`）
4. 兜底默认值 200000

**关键方法**：`Settings.get_max_context_tokens()` — 根据当前模型名返回上下文窗口大小。

---

## 9.5 配置持久化

- 保存时自动掩盖 API key（替换为 `${OPENAI_API_KEY}`）
- 支持 YAML 和 TOML 格式写入
- 默认写入路径：已存在的全局配置文件，或新建 `.toml`

---

## 9.6 SSL 配置

详见 [03-model-layer.md](03-model-layer.md) 第 3.6 节。配置层负责在启动时应用 SSL 环境变量到 HTTP 客户端和 tokenizer。

---

*上一章：[08-commands.md](08-commands.md) — 命令系统*
*下一章：[10-session.md](10-session.md) — 会话管理*
