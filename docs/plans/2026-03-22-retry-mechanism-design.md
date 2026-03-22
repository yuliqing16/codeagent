# LLM API 重试机制设计

## 概述

为 OpenAIClient 添加重试机制，处理 LLM API 调用中的临时性错误（超时、过载、网络错误等）。

## 需求

- 默认重试 10 次，支持配置
- 重试策略：指数退避 + 抖动
- 触发重试的异常类型：
  - 超时（httpx.TimeoutException）
  - 429 过载（HTTP 429）
  - 5xx 服务端错误（HTTP 500/502/503/504）
  - 网络错误（连接失败、DNS 解析失败等）
- 流式请求全程重试（包括中途失败）
- 全局配置

## 技术方案

使用 tenacity 库实现重试机制。

### 依赖

```
tenacity>=8.0.0
```

## 设计细节

### 1. 配置结构

在 `codeflow/config/settings.py` 中新增：

```python
class RetrySettings(BaseModel):
    max_attempts: int = 10          # 最大重试次数
    initial_wait: float = 1.0       # 初始等待时间（秒）
    max_wait: float = 60.0          # 最大等待时间（秒）
    jitter: float = 5.0             # 抖动范围（秒）
    retry_on_timeout: bool = True   # 超时重试
    retry_on_429: bool = True       # 429 重试
    retry_on_5xx: bool = True       # 5xx 重试
    retry_on_network: bool = True   # 网络错误重试
```

更新 `Settings` 类添加 `retry: RetrySettings` 字段。

### 2. 重试逻辑

在 `codeflow/model/client.py` 中实现：

**异常判断函数：**

```python
def _should_retry(exception: Exception, settings: RetrySettings) -> bool:
    """判断异常是否应该重试"""
    if settings.retry_on_timeout and isinstance(exception, httpx.TimeoutException):
        return True
    if settings.retry_on_network and isinstance(exception, (httpx.ConnectError, httpx.ReadError, httpx.WriteError)):
        return True
    if isinstance(exception, httpx.HTTPStatusError):
        status = exception.response.status_code
        if settings.retry_on_429 and status == 429:
            return True
        if settings.retry_on_5xx and 500 <= status < 600:
            return True
    return False
```

**退避计算：**

```python
def _calculate_backoff(attempt: int, settings: RetrySettings) -> float:
    """计算指数退避 + 抖动时间"""
    import random
    # 指数退避: initial_wait * 2^(attempt-1)
    wait = settings.initial_wait * (2 ** (attempt - 1))
    wait = min(wait, settings.max_wait)
    # 添加随机抖动
    jitter = random.uniform(0, settings.jitter)
    return wait + jitter
```

**流式请求重试：**

```python
async def stream(self, messages, tools=None, model=None) -> AsyncIterator[StreamChunk]:
    """带重试的流式请求"""
    attempts = 0
    last_exception = None
    
    while attempts < self.retry_settings.max_attempts:
        try:
            async for chunk in self._stream_internal(messages, tools, model):
                yield chunk
            return
        except Exception as e:
            if not _should_retry(e, self.retry_settings):
                raise
            last_exception = e
            attempts += 1
            wait_time = _calculate_backoff(attempts, self.retry_settings)
            await asyncio.sleep(wait_time)
    
    raise last_exception
```

### 3. 测试策略

在 `tests/model/test_client.py` 中添加：

- 超时重试成功
- 429 过载重试成功
- 5xx 错误重试成功
- 网络错误重试成功
- 达到最大重试次数后抛出异常
- 非可重试异常直接抛出
- 流式请求中途失败重试
- 指数退避时间计算正确

## 文件变更

| 文件 | 变更 |
|------|------|
| `pyproject.toml` | 添加 tenacity 依赖 |
| `codeflow/config/settings.py` | 新增 RetrySettings 类 |
| `codeflow/model/client.py` | 添加重试逻辑 |
| `tests/model/test_client.py` | 添加重试测试用例 |

## 配置示例

```yaml
# ~/.codeflow/config.yaml
retry:
  max_attempts: 10
  initial_wait: 1.0
  max_wait: 60.0
  jitter: 5.0
  retry_on_timeout: true
  retry_on_429: true
  retry_on_5xx: true
  retry_on_network: true
```
