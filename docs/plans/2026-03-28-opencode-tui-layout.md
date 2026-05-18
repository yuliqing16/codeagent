# Opencode-Style TUI Layout Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** 将 CodeFlow 的 TUI 重构为 opencode 风格的聊天主列布局，使用深色低对比主题、右侧窄预览栏，并在窄屏下自动隐藏右栏。

**Architecture:** 保留现有 Textual widget 分层和 agent 数据流，只调整 `CodeFlowApp` 的布局与各 widget 的视觉结构。先用快照和组件测试锁住桌面双栏、窄屏单栏和输入托盘行为，再按最小改动顺序重构 app、chat、input、preview 和辅助状态组件。

**Tech Stack:** Python, Textual, Rich, pytest, pytest-textual-snapshot

---

### Task 1: 为新布局补快照和响应式测试

**Files:**
- Modify: `tests/tui/test_snapshots.py`
- Modify: `tests/tui/test_app_integration.py`
- Update: `tests/tui/__snapshots__/test_snapshots/*.raw`

**Step 1: Write the failing tests**

```python
def test_desktop_layout_shows_preview_panel(app):
    app.size = Size(100, 30)
    app._update_layout_for_screen_size()
    preview = app.query_one("#preview-panel")
    assert not preview.has_class("side-panel-hidden")


def test_narrow_layout_hides_preview_panel(app):
    app.size = Size(60, 30)
    app._update_layout_for_screen_size()
    preview = app.query_one("#preview-panel")
    assert preview.has_class("side-panel-hidden")
```

在快照测试里补充：

- 宽屏下双栏布局和托盘式输入区
- 窄屏下右栏隐藏
- 预览栏有内容时的视觉状态

**Step 2: Run tests to verify they fail**

Run: `pytest tests/tui/test_app_integration.py tests/tui/test_snapshots.py -v`

Expected: 旧布局和快照不匹配，或缺少新的断言支持。

**Step 3: Write minimal implementation**

- 先只改布局类名和测试前置状态，使测试能定位目标组件。
- 不在这一小步里改消息样式。

**Step 4: Run tests to verify they pass**

Run: `pytest tests/tui/test_app_integration.py tests/tui/test_snapshots.py -v`

Expected: 新增断言通过，快照仍可能待更新。

**Step 5: Commit**

```bash
git add tests/tui/test_app_integration.py tests/tui/test_snapshots.py tests/tui/__snapshots__/test_snapshots
git commit -m "test: add opencode-style layout coverage"
```

### Task 2: 重构 app 布局为聊天主列 + 右侧预览栏

**Files:**
- Modify: `codeflow/tui/app.py`
- Test: `tests/tui/test_app_integration.py`

**Step 1: Write the failing test**

```python
def test_preview_state_survives_narrow_layout_toggle(app):
    app.show_file_preview("demo.py", "print('x')")
    app.size = Size(60, 30)
    app._update_layout_for_screen_size()
    app.size = Size(100, 30)
    app._update_layout_for_screen_size()
    preview = app.query_one("#preview-panel")
    assert preview.current_file == "demo.py"
```

**Step 2: Run test to verify it fails**

Run: `pytest tests/tui/test_app_integration.py::test_preview_state_survives_narrow_layout_toggle -v`

Expected: FAIL if layout切换导致状态或类管理不正确。

**Step 3: Write minimal implementation**

```python
def _update_layout_for_screen_size(self):
    narrow_mode = self.size.width < self.NARROW_SCREEN_THRESHOLD
    preview = self.query_one("#preview-panel")
    if narrow_mode:
        preview.add_class("side-panel-hidden")
    else:
        preview.remove_class("side-panel-hidden")
```

然后扩展 `CSS`：

- 删除统一 `.panel` 粗边框
- 调整主容器为 `3fr / 1fr`
- 给聊天主列、右栏、托盘定义独立视觉层级

**Step 4: Run test to verify it passes**

Run: `pytest tests/tui/test_app_integration.py::test_preview_state_survives_narrow_layout_toggle -v`

Expected: PASS

**Step 5: Commit**

```bash
git add codeflow/tui/app.py tests/tui/test_app_integration.py
git commit -m "feat: restructure tui into chat-first layout"
```

### Task 3: 重做聊天消息和工具事件视觉层级

**Files:**
- Modify: `codeflow/tui/widgets/chat.py`
- Modify: `codeflow/tui/widgets/tool_call.py`
- Test: `tests/tui/test_chat.py`
- Test: `tests/tui/test_tool_call.py`

**Step 1: Write the failing tests**

```python
async def test_message_widget_uses_role_classes():
    widget = MessageWidget("assistant", "hi")
    async with widget.run_test() as pilot:
        assert widget.has_class("assistant-message")


async def test_tool_call_widget_keeps_compact_event_style():
    widget = ToolCallWidget("1", "Read", {"file_path": "a.py"})
    async with widget.run_test() as pilot:
        assert "event" in " ".join(widget.classes)
```

**Step 2: Run tests to verify they fail**

Run: `pytest tests/tui/test_chat.py tests/tui/test_tool_call.py -v`

Expected: FAIL because current widgets do not expose the new style classes or structure.

**Step 3: Write minimal implementation**

- 给不同角色消息挂接明确类名。
- 调整 `DEFAULT_CSS` 为低对比块状消息。
- 弱化 `tool` / `system` 卡片，保留结果可读性。
- 将 thinking 区块样式改为次级内容层。

**Step 4: Run tests to verify they pass**

Run: `pytest tests/tui/test_chat.py tests/tui/test_tool_call.py -v`

Expected: PASS

**Step 5: Commit**

```bash
git add codeflow/tui/widgets/chat.py codeflow/tui/widgets/tool_call.py tests/tui/test_chat.py tests/tui/test_tool_call.py
git commit -m "feat: restyle chat messages and tool events"
```

### Task 4: 将输入区改为托盘式底栏并统一状态视觉

**Files:**
- Modify: `codeflow/tui/widgets/input.py`
- Modify: `codeflow/tui/widgets/status_bar.py`
- Test: `tests/tui/test_input_mode.py`
- Test: `tests/tui/test_status_bar.py`

**Step 1: Write the failing tests**

```python
async def test_input_container_renders_tray_classes():
    async with InputContainer(registry).run_test() as pilot:
        container = pilot.app.query_one(InputContainer)
        assert container.has_class("input-tray")


def test_status_bar_uses_compact_labels():
    display = ContextUsageDisplay()
    display.set_context(1000, 8000)
    assert "Ctx" in str(display.renderable)
```

**Step 2: Run tests to verify they fail**

Run: `pytest tests/tui/test_input_mode.py tests/tui/test_status_bar.py -v`

Expected: FAIL because current input area is still line-based and status labels are old style.

**Step 3: Write minimal implementation**

- 输入区改为托盘式容器。
- 命令补全下拉样式与托盘统一。
- 上下文和进度显示改为更轻的顶部信息带。
- 窄屏下压缩文案和边距。

**Step 4: Run tests to verify they pass**

Run: `pytest tests/tui/test_input_mode.py tests/tui/test_status_bar.py -v`

Expected: PASS

**Step 5: Commit**

```bash
git add codeflow/tui/widgets/input.py codeflow/tui/widgets/status_bar.py tests/tui/test_input_mode.py tests/tui/test_status_bar.py
git commit -m "feat: convert input area into bottom tray"
```

### Task 5: 强化右侧预览栏的空状态和内容层级

**Files:**
- Modify: `codeflow/tui/widgets/preview.py`
- Test: `tests/tui/test_preview.py`
- Update: `tests/tui/__snapshots__/test_snapshots/*.raw`

**Step 1: Write the failing tests**

```python
def test_preview_widget_shows_empty_state_by_default():
    widget = PreviewWidget()
    assert widget.current_file == ""


async def test_preview_widget_shows_file_meta():
    async with PreviewWidget().run_test() as pilot:
        widget = pilot.app.query_one(PreviewWidget)
        widget.show_file("app.py", "print('x')")
        assert widget.current_file == "app.py"
```

**Step 2: Run tests to verify they fail**

Run: `pytest tests/tui/test_preview.py -v`

Expected: FAIL if new header / empty state structure is not present.

**Step 3: Write minimal implementation**

- 默认渲染空状态。
- `show_file()` 增加路径标题和简要元信息。
- 让预览区在视觉上更像稳定信息栏，而不是普通滚动框。

**Step 4: Run tests to verify they pass**

Run: `pytest tests/tui/test_preview.py -v`

Expected: PASS

**Step 5: Commit**

```bash
git add codeflow/tui/widgets/preview.py tests/tui/test_preview.py tests/tui/__snapshots__/test_snapshots
git commit -m "feat: improve preview sidebar states"
```

### Task 6: 全量验证并更新文档

**Files:**
- Modify: `README.md`
- Modify: `AGENTS.md`
- Update: `tests/tui/__snapshots__/test_snapshots/*.raw`

**Step 1: Write or update docs assertions**

- 在 `README.md` 补一段新的 TUI 布局描述。
- 如果有 UI 相关说明变化，更新 `AGENTS.md` 中对应条目。

**Step 2: Run verification**

Run: `pytest tests/ -v`

Expected: PASS

**Step 3: Verify app startup**

Run: `python3 -m codeflow`

Expected: App starts successfully and shows the new layout.

**Step 4: Commit**

```bash
git add README.md AGENTS.md tests/tui/__snapshots__/test_snapshots
git commit -m "docs: update tui layout documentation"
```
