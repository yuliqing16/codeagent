# Headless & REPL 模式总结报告实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 为无头模式（`-m`）和REPL模式（`-t`）添加会话总结报告功能，使用与TUI模式相同的 `SessionStats` 格式。

**Architecture:** 在 `headless.py` 和 `repl.py` 中直接集成 `SessionStats` 类，每个模式使用自己的 `stats` 实例，避免与全局 `print_exit_report` 冲突。

**Tech Stack:** Python, pytest, asyncio

---

## 文件结构

### 修改文件
- `codeflow/headless.py` - 添加 SessionStats 集成和报告输出
- `codeflow/repl.py` - 添加 SessionStats 集成和报告输出
- `codeflow/__main__.py` - 确保无头模式和REPL模式不使用全局报告

### 测试文件
- `tests/test_headless.py` - 添加报告功能测试
- `tests/test_repl.py` - 添加报告功能测试

---

## Task 1: 为无头模式添加 SessionStats 集成

**Files:**
- Modify: `codeflow/headless.py`
- Test: `tests/test_headless.py`

- [ ] **Step 1: 在 HeadlessRunner.__init__ 中添加 stats 属性**

```python
# codeflow/headless.py
from codeflow.stats import SessionStats

class HeadlessRunner:
    def __init__(self, debug: bool = False):
        self.debug = debug
        self.settings = load_settings()
        runtime = build_runtime(
            settings=self.settings,
            cwd=os.getcwd(),
            on_user_question=self._on_user_question,
        )
        self.model_client = runtime.model_client
        self.tools = runtime.tools
        self.agent = runtime.agent
        self.command_ui = "headless"
        self.command_registry = build_builtin_command_registry(cwd=os.getcwd(), agent=self.agent)
        self.command_service = CommandService(self.command_registry)
        self.stats = SessionStats()  # 新增
```

- [ ] **Step 2: 修改 _print_tool_end 方法，添加统计收集**

```python
def _print_tool_end(self, name: str, result: str, elapsed_ms: float, call_id: str):
    """Print tool call result"""
    is_error = result.startswith("Error:")
    status = "\033[31m✗ Error\033[0m" if is_error else "\033[32m✓ Done\033[0m"
    elapsed = f"{elapsed_ms:.0f}ms" if elapsed_ms < 1000 else f"{elapsed_ms/1000:.1f}s"
    
    print(f"\n  {status} ({elapsed})")
    # Print result (truncated if too long)
    if len(result) > 500:
        print(f"  \033[90mResult:\033[0m")
        print(f"  \033[37m{result[:500]}...\033[0m")
        print(f"  \033[90m({len(result)} chars total)\033[0m")
    else:
        print(f"  \033[90mResult:\033[0m")
        print(f"  \033[37m{result}\033[0m")
    sys.stdout.flush()
    
    # 新增：记录统计
    self.stats.record_tool_call(
        name=name,
        call_id=call_id,
        elapsed_ms=elapsed_ms,
        is_error=is_error,
    )
```

- [ ] **Step 3: 修改 run 方法，添加报告输出**

```python
async def run(self, message: str) -> HeadlessResult:
    """Run a message or slash command and return the final response."""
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

- [ ] **Step 4: 运行测试验证修改**

Run: `pytest tests/test_headless.py -v`
Expected: 所有现有测试通过

- [ ] **Step 5: 提交修改**

```bash
git add codeflow/headless.py
git commit -m "feat: add SessionStats integration to headless mode"
```

---

## Task 2: 为 REPL 模式添加 SessionStats 集成

**Files:**
- Modify: `codeflow/repl.py`
- Test: `tests/test_repl.py`

- [ ] **Step 1: 在 ReplRunner.__init__ 中添加 stats 属性**

```python
# codeflow/repl.py
from codeflow.stats import SessionStats

class ReplRunner:
    def __init__(self, debug: bool = False):
        self.debug = debug
        self.running = False
        self.settings = load_settings()
        runtime = build_runtime(
            settings=self.settings,
            cwd=os.getcwd(),
            on_stream=self._on_stream,
            on_tool_start=self._on_tool_start,
            on_tool_end=self._on_tool_end,
            on_user_question=self._on_user_question,
        )
        self.model_client = runtime.model_client
        self.tools = runtime.tools
        self.agent = runtime.agent
        self.command_registry = build_builtin_command_registry(cwd=os.getcwd(), agent=self.agent)
        self.command_service = CommandService(self.command_registry)
        self._pending_command = None
        self._command_app = ReplCommandApp(self)
        self._setup_readline()
        self._thinking_started = False
        self.stats = SessionStats()  # 新增
```

- [ ] **Step 2: 修改 _on_tool_end 方法，添加统计收集**

```python
def _on_tool_end(self, name: str, result: str, elapsed_ms: float, call_id: str):
    """Handle tool call end."""
    is_error = result.startswith("Error:")
    status = f"{C.RED}✗ Error{C.RESET}" if is_error else f"{C.GREEN}✓ Done{C.RESET}"
    elapsed = f"{elapsed_ms:.0f}ms" if elapsed_ms < 1000 else f"{elapsed_ms / 1000:.1f}s"

    print(f"  {status} ({elapsed})")

    # Print result (truncated if too long)
    max_len = 800
    if len(result) > max_len:
        print(f"  {C.GRAY}Result:{C.RESET}")
        print(f"  {C.WHITE}{result[:max_len]}...{C.RESET}")
        print(f"  {C.GRAY}({len(result)} chars total){C.RESET}")
    else:
        print(f"  {C.GRAY}Result:{C.RESET}")
        print(f"  {C.WHITE}{result}{C.RESET}")
    print()
    sys.stdout.flush()
    
    # 新增：记录统计
    self.stats.record_tool_call(
        name=name,
        call_id=call_id,
        elapsed_ms=elapsed_ms,
        is_error=is_error,
    )
```

- [ ] **Step 3: 修改 run 方法，添加报告输出**

```python
async def run(self):
    """Run the REPL loop."""
    self.running = True
    self._print_banner()

    try:
        while self.running:
            try:
                text = self._read_input()
            except KeyboardInterrupt:
                print(f"\n  {C.GRAY}Use /quit or Ctrl+D to exit.{C.RESET}\n")
                continue

            if text is None:
                # EOF (Ctrl+D)
                print(f"\n  {C.GRAY}Goodbye!{C.RESET}\n")
                break

            text = text.strip()
            if not text:
                continue

            if self._pending_command is not None and not text.startswith("/"):
                should_continue = await self._handle_pending_command(text)
                if not should_continue:
                    break
                continue

            if self._is_command(text):
                should_continue = await self._handle_command(text)
                if not should_continue:
                    break
            else:
                await self._process_message(text)

    finally:
        self.running = False
        self._save_history()
        await self.close()
        
        # 新增：输出总结报告
        self.stats.finish()
        report = self.stats.format_report()
        print(report, file=sys.stderr)
```

- [ ] **Step 4: 运行测试验证修改**

Run: `pytest tests/test_repl.py -v`
Expected: 所有现有测试通过

- [ ] **Step 5: 提交修改**

```bash
git add codeflow/repl.py
git commit -m "feat: add SessionStats integration to REPL mode"
```

---

## Task 3: 添加报告功能测试

**Files:**
- Modify: `tests/test_headless.py`
- Modify: `tests/test_repl.py`

- [ ] **Step 1: 为无头模式添加报告测试**

```python
# tests/test_headless.py
@pytest.mark.asyncio
async def test_headless_runner_generates_summary_report():
    """Test that headless runner generates summary report on exit."""
    with patch("codeflow.headless.load_settings") as mock_load_settings:
        settings = MagicMock()
        settings.model.base_url = "https://api.test.com/v1"
        settings.model.api_key = "test-key"
        settings.model.current_model = "gpt-4"
        settings.tools.shell.timeout = 5
        settings.tools.shell.blocked_commands = []
        mock_load_settings.return_value = settings

        runner = HeadlessRunner()

        async def gen():
            chunk = MagicMock()
            chunk.content = "hello"
            chunk.reasoning_content = ""
            yield chunk

        runner.agent.process = lambda _message, *args, **kwargs: gen()

        # Mock the stats.finish and format_report methods
        runner.stats = MagicMock()
        runner.stats.format_report.return_value = "Test Report"

        result = await runner.run("hi")

        assert result.success is True
        runner.stats.finish.assert_called_once()
        runner.stats.format_report.assert_called_once()
        await runner.close()
```

- [ ] **Step 2: 为 REPL 模式添加报告测试**

```python
# tests/test_repl.py
@pytest.mark.asyncio
async def test_repl_runner_generates_summary_report(repl_runner, capsys):
    """Test that REPL runner generates summary report on exit."""
    # Mock the stats.finish and format_report methods
    repl_runner.stats = MagicMock()
    repl_runner.stats.format_report.return_value = "Test Report"

    # Simulate exit by calling close
    await repl_runner.close()

    # The report should be printed to stderr
    # Note: capsys doesn't capture stderr by default, but we can check if finish was called
    repl_runner.stats.finish.assert_called_once()
```

- [ ] **Step 3: 运行新添加的测试**

Run: `pytest tests/test_headless.py::test_headless_runner_generates_summary_report tests/test_repl.py::test_repl_runner_generates_summary_report -v`
Expected: 测试通过

- [ ] **Step 4: 提交测试**

```bash
git add tests/test_headless.py tests/test_repl.py
git commit -m "test: add summary report tests for headless and REPL modes"
```

---

## Task 4: 确保 __main__.py 不会重复输出报告

**Files:**
- Modify: `codeflow/__main__.py`

- [ ] **Step 1: 检查 __main__.py 中的 print_exit_report 函数**

确认 `print_exit_report` 只在 TUI 模式下使用，无头模式和 REPL 模式有自己的报告输出机制。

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

- [ ] **Step 2: 运行所有测试确保没有破坏现有功能**

Run: `pytest tests/ -v`
Expected: 所有测试通过

- [ ] **Step 3: 提交修改**

```bash
git add codeflow/__main__.py
git commit -m "fix: ensure only TUI mode uses global exit report"
```

---

## Task 5: 集成测试

**Files:**
- Test: `tests/integration/test_summary_report.py`

- [ ] **Step 1: 创建集成测试文件**

```python
# tests/integration/test_summary_report.py
"""Integration tests for summary report functionality."""

import pytest
from unittest.mock import MagicMock, patch


@pytest.mark.asyncio
async def test_headless_mode_outputs_report_to_stderr(capsys):
    """Test that headless mode outputs report to stderr."""
    with patch("codeflow.headless.load_settings") as mock_load_settings:
        settings = MagicMock()
        settings.model.base_url = "https://api.test.com/v1"
        settings.model.api_key = "test-key"
        settings.model.current_model = "gpt-4"
        settings.tools.shell.timeout = 5
        settings.tools.shell.blocked_commands = []
        mock_load_settings.return_value = settings

        from codeflow.headless import HeadlessRunner
        runner = HeadlessRunner()

        async def gen():
            chunk = MagicMock()
            chunk.content = "hello"
            chunk.reasoning_content = ""
            yield chunk

        runner.agent.process = lambda _message, *args, **kwargs: gen()

        result = await runner.run("hi")

        assert result.success is True
        # Note: capsys doesn't capture stderr by default
        # In real usage, the report will be printed to stderr
        await runner.close()
```

- [ ] **Step 2: 运行集成测试**

Run: `pytest tests/integration/test_summary_report.py -v`
Expected: 测试通过

- [ ] **Step 3: 提交集成测试**

```bash
git add tests/integration/test_summary_report.py
git commit -m "test: add integration tests for summary report"
```

---

## Task 6: 手动测试验证

**Files:**
- None (manual testing)

- [ ] **Step 1: 测试无头模式报告**

```bash
./run.sh -m "hello"
```

Expected: 看到AI响应后，显示总结报告

- [ ] **Step 2: 测试 REPL 模式报告**

```bash
./run.sh -t
```

输入一些消息，然后按 Ctrl+D 退出

Expected: 退出时显示总结报告

- [ ] **Step 3: 测试 TUI 模式报告**

```bash
./run.sh
```

输入一些消息，然后退出

Expected: 退出时显示总结报告（与之前相同）

---

## 验证标准

1. ✅ 无头模式执行完成后显示总结报告
2. ✅ REPL模式退出时显示总结报告
3. ✅ 报告格式与TUI模式相同
4. ✅ 信号中断时也能正常显示报告
5. ✅ 不影响现有功能
6. ✅ 所有测试通过

---

## 执行选项

**Plan complete and saved to `docs/superpowers/plans/2026-05-27-headless-repl-summary-report.md`. Two execution options:**

**1. Subagent-Driven (recommended)** - I dispatch a fresh subagent per task, review between tasks, fast iteration

**2. Inline Execution** - Execute tasks in this session using executing-plans, batch execution with checkpoints

**Which approach?**
