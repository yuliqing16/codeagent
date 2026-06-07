# 第 3 章：模型层 (Model Layer)

> 本文档为 CodeFlow 跨语言迁移规格说明的第 3 章，定义 OpenAI 兼容客户端、流式解析、重试机制、缓存策略和 SSL 配置。

---

## 3.1 OpenAI 兼容客户端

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

---

## 3.2 流式解析

### 3.2.1 Chat Completions SSE 解析

1. 读取 `data: ` 前缀的 SSE 行
2. `[DONE]` 标记完成
3. 解析 `choices[0].delta` 中的 `content`、`reasoning_content`（也兼容 `thinking`/`thought`）、`tool_calls`
4. `tool_calls` 按 `index` 聚合，增量拼接 `arguments`
5. `finish_reason: "tool_calls"` 标记工具调用轮次
6. `stream_options.include_usage: true` 确保最终返回 usage 信息
7. 解析 usage 中的缓存 token（兼容 `cached_tokens`/`cached_input_tokens`/`cache_read_tokens` 等多种字段名）

### 3.2.2 Responses 协议解析

1. 处理 `response.output_text.delta` → 文本内容
2. 处理 `response.reasoning_text.delta` → 思考内容
3. 处理 `response.output_item.added`（type=function_call）→ 新工具调用
4. 处理 `response.function_call_arguments.delta` → 工具参数增量
5. 处理 `response.function_call_arguments.done` → 工具参数完成
6. 处理 `response.output_item.done` → 工具调用完成
7. 处理 `response.completed` → 最终完成 + usage

### 3.2.3 工具调用流式聚合算法

```
输入: chunk_tool_calls_collected: list of partial tool call chunks
输出: ordered_tool_calls: list of {id, name, arguments}

算法:
1. 以 index 为 key 聚合到 dict
2. 每个 chunk 的 id/name/arguments 追加到对应 index
3. 最终按 index 排序输出
4. 过滤掉缺少 id 或 name 的条目
```

---

## 3.3 重试机制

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

---

## 3.4 缓存 Keep-Alive

**目的**：防止 API 提供商的 prefix-cache TTL 过期（如 DeepSeek 60-300s）。

**算法**：

- 主请求完成后启动后台定时任务
- 每 30 秒发送一次 warmup 请求（system 消息 + tools，max_tokens=1）
- 下次用户请求时停止 keep-alive
- keep-alive 失败是非致命的

---

## 3.5 Prefix Cache Warmup

**触发条件**：上下文压缩或裁剪后标记 `_needs_warmup`

**算法**：

- 发送 messages 前 3 条 + tools 的 warmup 请求（max_tokens=1, timeout=10s）
- 成功后清除 warmup 标记
- 失败非致命

---

## 3.6 SSL/TLS 配置

通过环境变量控制 SSL 行为：

| 环境变量 | 说明 |
|---------|------|
| `CODEFLOW_SSL_VERIFY` | 设为 `false` 禁用 SSL 证书验证（适用于企业代理 SSL 检查） |
| `CODEFLOW_SSL_CERT` | 自定义 CA bundle 文件路径（PEM 格式） |

禁用 SSL 时，需同时处理三类客户端：

1. **HTTP 客户端（httpx）**：`verify=False`
2. **异步 HTTP 客户端（aiohttp）**：`ssl=False` 或自定义 SSLContext
3. **Tokenizer 库（tiktoken/requests）**：设置 `REQUESTS_CA_BUNDLE`/`CURL_CA_BUNDLE`/`SSL_CERT_FILE` 环境变量；禁用时设 `PYTHONHTTPSVERIFY=0` 并移除上述 CA 环境变量

---

*上一章：[02-architecture.md](02-architecture.md) — 架构总览*
*下一章：[04-agent-layer.md](04-agent-layer.md) — 代理层*
