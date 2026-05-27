# Headless & REPL 模式总结报告设计文档

## 概述

为无头模式（`-m`）和REPL模式（`-t`）添加会话总结报告功能，使用与TUI模式相同的 `SessionStats` 格式。

## 需求

1. **无头模式**：运行 `./run.sh -m "hi"` 后，在执行完成后显示总结报告
2. **REPL模式**：运行 `./run.sh -t` 后，在退出时显示总结报告
3. **报告格式**：与TUI模式相同，包含工具调用统计、性能数据、模型使用情况
4. **触发时机**：总是显示报告，无论成功或失败

## 设计方案

### 方案选择：直接集成（方案A）

在各模式中直接集成 `SessionStats`，复用现有代码，改动最小。

### 修改文件

#### 1. `codeflow/headless.py`

**新增导入**：
```python
from codeflow.stats import SessionStats
```

**修改 `HeadlessRunner.__init__`**：
```python
def __init__(self, debug: bool = False):
    # 现有代码...
    self.stats = SessionStats()
```

**修改 `_print_tool_end` 方法**：
```python
def _print_tool_end(self, name: str, result: str, elapsed_ms: float, call_id: str):
    # 现有打印逻辑...
    
    # 新增：记录统计
    is_error = result.startswith("Error:")
    self.stats.record_tool_call(
        name=name,
        call_id=call_id,
        elapsed_ms=elapsed_ms,
        is_error=is_error,
    )
```

**修改 `run` 方法**：
```python
async def run(self, message: str) -> HeadlessResult:
    try:
        if message.strip().startswith("/"):
            return await self._run_command(message)
        return await self._run_agent_message(message)
    finally:
        # 新增：输出总结报告
        self.stats.finish()
        report = self.stats.format_report()
        print(report, file=sys.stderr)
```

#### 2. `codeflow/repl.py`

**新增导入**：
```python
from codeflow.stats import SessionStats
```

**修改 `ReplRunner.__init__`**：
```python
def __init__(self, debug: bool = False):
    # 现有代码...
    self.stats = SessionStats()
```

**修改 `_on_tool_end` 方法**：
```python
def _on_tool_end(self, name: str, result: str, elapsed_ms: float, call_id: str):
    # 现有打印逻辑...
    
    # 新增：记录统计
    is_error = result.startswith("Error:")
    self.stats.record_tool_call(
        name=name,
        call_id=call_id,
        elapsed_ms=elapsed_ms,
        is_error=is_error,
    )
```

**修改 `run` 方法**：
```python
async def run(self):
    """Run the REPL loop."""
    self.running = True
    self._print_banner()

    try:
        # 现有主循环...
    finally:
        self.running = False
        self._save_history()
        await self.close()
        
        # 新增：输出总结报告
        self.stats.finish()
        report = self.stats.format_report()
        print(report, file=sys.stderr)
```

#### 3. `codeflow/__main__.py`

**修改 `main` 函数**：
```python
def main():
    args = parse_args()

    # Enable debug logging if requested
    debug_enabled = args.debug
    if debug_enabled:
        from codeflow.debug import enable_debug
        work_dir = os.getcwd()
        enable_debug(work_dir)
        print(f"Debug logging enabled: {os.path.join(work_dir, 'debug.txt')}")

    # Headless REPL mode: interactive terminal without TUI
    if args.tty:
        from codeflow.repl import run_repl
        asyncio.run(run_repl(debug=debug_enabled))
        sys.exit(0)

    # Headless mode: run non-interactively
    if args.message is not None:
        from codeflow.headless import run_headless
        result = asyncio.run(run_headless(args.message, debug=debug_enabled))
        sys.exit(result.exit_code)

    # Interactive TUI mode
    # Allow Ctrl+C to send SIGINT signal (Textual disables this by default)
    os.environ["TEXTUAL_ALLOW_SIGNALS"] = "1"

    # Register exit report handler - ensures report is printed on any exit
    # 注意：只在TUI模式下注册，因为无头模式和REPL模式有自己的报告输出机制
    atexit.register(print_exit_report)

    # Register signal handlers for Ctrl+C and kill
    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)

    app = CodeFlowApp(debug=debug_enabled)
    app.run()
```

**说明**：无头模式和REPL模式现在有自己的 `stats` 实例和报告输出机制，不需要使用全局的 `print_exit_report` 函数。`print_exit_report` 只在TUI模式下使用。

### 测试方式

```bash
# 测试无头模式报告
./run.sh -m "hello"

# 测试REPL模式报告（需要手动退出）
./run.sh -t
```

## 验证标准

1. 无头模式执行完成后显示总结报告
2. REPL模式退出时显示总结报告
3. 报告格式与TUI模式相同
4. 信号中断时也能正常显示报告
5. 不影响现有功能
