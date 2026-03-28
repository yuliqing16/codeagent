# Context And UI Fixes Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** 修复上下文预算、会话管理、文件上下文同步和输入区状态相关的实现缺陷，使 UI 显示与实际模型请求保持一致。

**Architecture:** 统一将模型上下文上限视为单一状态源，由 app 在模型切换时同步到 settings、context manager 和状态栏。会话与文件上下文通过 app 的工具回调接线，历史裁剪将 tool call 对作为原子块处理，避免生成非法消息序列。

**Tech Stack:** Python, Textual, pytest

---

### Task 1: 为上下文预算同步和消息裁剪补回归测试

**Files:**
- Modify: `tests/agent/test_context.py`
- Modify: `tests/commands/test_builtin.py`
- Modify: `tests/tui/test_app_integration.py`

**Step 1: Write failing tests**

- 增加 `ConversationLayer.render()` 在 budget 收紧时不会留下孤立 `tool` 消息的测试
- 增加 `CodeFlowApp` 启动后 `agent.context.max_tokens` 跟随模型限制的测试
- 增加 `/model` 更新后同步 settings/context 上限的测试

**Step 2: Run tests to verify failure**

Run: `pytest tests/agent/test_context.py tests/commands/test_builtin.py tests/tui/test_app_integration.py -q`

**Step 3: Implement minimal production fixes**

- 调整 `ContextManager` 和 app/model command 的同步逻辑
- 调整 conversation budget 渲染逻辑

**Step 4: Re-run targeted tests**

Run: `pytest tests/agent/test_context.py tests/commands/test_builtin.py tests/tui/test_app_integration.py -q`

### Task 2: 为会话命令和文件上下文接线补测试

**Files:**
- Modify: `tests/commands/test_builtin.py`
- Modify: `tests/tui/test_app_integration.py`

**Step 1: Write failing tests**

- 增加 `/chat list` 使用真实 session metadata 结构的测试
- 增加 `/chat save` 不向 `save_session()` 传字符串对象的测试
- 增加读文件工具执行后 app 会同步更新 `agent.context` 与 `session_manager` 的测试

**Step 2: Run tests to verify failure**

Run: `pytest tests/commands/test_builtin.py tests/tui/test_app_integration.py -q`

**Step 3: Implement minimal production fixes**

- 修正 `ChatCommand`
- 在 app 的工具回调中同步文件上下文

**Step 4: Re-run targeted tests**

Run: `pytest tests/commands/test_builtin.py tests/tui/test_app_integration.py -q`

### Task 3: 为输入区和状态栏 UI 修复补测试

**Files:**
- Modify: `tests/tui/test_input_mode.py`
- Modify: `tests/tui/test_status_bar.py`
- Modify: `tests/tui/test_app_integration.py`

**Step 1: Write failing tests**

- 增加前缀指示器随模式切换的测试
- 增加 completer 不可见时方向键不应被拦截的测试
- 增加状态栏颜色样式真正随占用率变化的测试

**Step 2: Run tests to verify failure**

Run: `pytest tests/tui/test_input_mode.py tests/tui/test_status_bar.py tests/tui/test_app_integration.py -q`

**Step 3: Implement minimal production fixes**

- 修复 `UserInput.__init__` 重复定义
- 接线动态前缀显示
- 让状态栏真正使用颜色样式

**Step 4: Re-run targeted tests**

Run: `pytest tests/tui/test_input_mode.py tests/tui/test_status_bar.py tests/tui/test_app_integration.py -q`

### Task 4: 清理重复旧测试并更新快照

**Files:**
- Modify: `codeflow/tests/tools/test_file_ops.py`
- Modify: `codeflow/tests/tui/test_progress.py`
- Update: `tests/tui/__snapshots__/test_snapshots/*.raw`

**Step 1: Write or align tests**

- 将 `codeflow/tests` 下过期断言同步到当前 API
- 在 UI 行为稳定后更新 snapshot 基线

**Step 2: Run verification**

Run: `pytest -q`

**Step 3: Verify app startup**

Run: `python3 -m codeflow`

