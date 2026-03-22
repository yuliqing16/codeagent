# 工具调用可视化设计

## 概述

为 CodeFlow TUI 添加工具调用可视化功能，解决当前工具调用完全黑盒的问题。

## 需求

- **显示位置**：Chat 消息流 + ProgressPanel 两者结合
- **显示内容**：工具名 + 参数 + 执行状态 + 结果 + 耗时
- **长结果处理**：截断显示 + 可展开查看完整内容

## 架构

```
┌─────────────────────────────────────────────────────────────────────┐
│  Agent (core.py)                                                    │
│  ┌─────────────────────────────────────────────────────────────────┐│
│  │ _execute_tool()                                                  ││
│  │   ├── on_tool_start(name, args, call_id)  ──────────────────────┼┼──→ App
│  │   ├── await tool.execute(**args)                                ││
│  │   └── on_tool_end(name, result, elapsed_ms, call_id) ───────────┼┼──→ App
│  └─────────────────────────────────────────────────────────────────┘│
└─────────────────────────────────────────────────────────────────────┘
                                    ↓
┌─────────────────────────────────────────────────────────────────────┐
│  CodeFlowApp (app.py)                                               │
│  ┌─────────────────────────────────────────────────────────────────┐│
│  │ _on_tool_start()                                                 ││
│  │   ├── ChatWidget.mount(ToolCallWidget)  ← 消息流中显示           ││
│  │   └── ProgressPanel.add_running()       ← 右侧面板显示当前执行   ││
│  │                                                                  ││
│  │ _on_tool_end()                                                   ││
│  │   ├── ToolCallWidget.set_result()       ← 更新状态和结果         ││
│  │   └── ProgressPanel.mark_done()                                 ││
│  └─────────────────────────────────────────────────────────────────┘│
└─────────────────────────────────────────────────────────────────────┘
```

## 组件设计

### 1. ToolCallWidget

**文件位置**：`codeflow/tui/widgets/tool_call.py`

**视觉效果**：
```
┌──────────────────────────────────────────────────────┐
│ 🔧 read_file                          ⏳ Running... │
├──────────────────────────────────────────────────────┤
│ Parameters:                                          │
│   absolute_path: "/src/app.py"                       │
│   limit: 100                                         │
├──────────────────────────────────────────────────────┤
│ Result: (320.5ms) ✓                                  │
│ ┌──────────────────────────────────────────────────┐ │
│ │ 1  | """Main module...                            │ │
│ │ 2  | import sys                                   │ │
│ │ ...  (显示前 10 行，点击展开/查看完整)            │ │
│ └──────────────────────────────────────────────────┘ │
│                                   [展开] [Preview]   │
└──────────────────────────────────────────────────────┘
```

**状态流转**：
```
running → success / error
    ↓           ↓
  ⏳ 灰色    ✓ 绿色 / ✗ 红色
```

**关键属性**：
- `call_id`: 唯一标识（用于关联 start/end）
- `tool_name`: 工具名称
- `args`: 参数字典
- `status`: `"running"` | `"success"` | `"error"`
- `result`: 执行结果
- `elapsed_ms`: 执行耗时
- `truncated`: 结果是否被截断

**交互**：
- 点击 `[展开]`：在消息流中显示完整结果
- 点击 `[Preview]`：跳转到 Preview 面板显示（复用现有 PreviewWidget）

### 2. ProgressPanel

**文件位置**：`codeflow/tui/widgets/progress.py`

**视觉效果**：
```
┌─ Progress ──────────────────────────┐
│                                     │
│ Running:                            │
│   ⏳ read_file (0.3s)               │
│                                     │
│ Recent:                             │
│   ✓ write_file (120ms)              │
│   ✓ shell_exec (2.1s)               │
│   ✗ read_file (error: file not found)│
│                                     │
└─────────────────────────────────────┘
```

**功能**：
- **Running 区域**：显示当前正在执行的工具（带实时计时）
- **Recent 区域**：显示最近完成的工具调用（最多保留 5 条）

**关键属性**：
- `_running`: 当前执行的 `{call_id: (name, start_time)}`
- `_recent: list` 最近完成的记录

**与 ToolCallWidget 的关系**：
- ProgressPanel 是"监控视图"，显示摘要
- ToolCallWidget 是"详情视图"，显示完整参数和结果

## Agent 回调改动

**文件**：`codeflow/agent/core.py`

**新增回调**：

| 回调 | 参数 | 说明 |
|------|------|------|
| `on_tool_start` | `(name, args, call_id)` | 工具开始执行 |
| `on_tool_end` | `(name, result, elapsed_ms, call_id)` | 工具执行完成 |
| `on_tool_call` | `(name, args)` | 保留兼容，已弃用 |

**`_execute_tool` 改动**：
```python
async def _execute_tool(self, tool_call: dict) -> str:
    name = tool_call.get("name")
    args_str = tool_call.get("arguments", "{}")
    call_id = tool_call.get("id", f"{name}-{time.time()}")
    
    try:
        args = json.loads(args_str) if args_str else {}
    except json.JSONDecodeError:
        return f"Error: Invalid JSON arguments: {args_str}"
    
    # 回调：工具开始
    if self.on_tool_start:
        self.on_tool_start(name, args, call_id)
    
    # 兼容旧回调
    if self.on_tool_call:
        self.on_tool_call(name, args)
    
    import time
    start_time = time.perf_counter()
    
    tool = self.tools.get(name)
    if not tool:
        result = f"Error: Unknown tool: {name}"
    else:
        result = await tool.execute(**args)
    
    elapsed_ms = (time.perf_counter() - start_time) * 1000
    
    # 回调：工具结束
    if self.on_tool_end:
        self.on_tool_end(name, result, elapsed_ms, call_id)
    
    return result
```

## App 层集成

**文件**：`codeflow/tui/app.py`

**改动点**：
1. 新增 `_tool_call_widgets: dict[str, ToolCallWidget]` 存储 call_id -> widget 映射
2. 实现 `_on_tool_start()` 回调
3. 实现 `_on_tool_end()` 回调
4. `compose()` 中将静态 Container 替换为 ProgressPanel

## 文件清单

| 文件 | 改动类型 | 说明 |
|------|----------|------|
| `codeflow/agent/core.py` | 修改 | 新增 `on_tool_start` / `on_tool_end` 回调 |
| `codeflow/tui/widgets/tool_call.py` | 新建 | ToolCallWidget 组件 |
| `codeflow/tui/widgets/progress.py` | 新建 | ProgressPanel 组件 |
| `codeflow/tui/widgets/__init__.py` | 修改 | 导出新组件 |
| `codeflow/tui/app.py` | 修改 | 集成回调、替换 progress-panel |
| `codeflow/tui/widgets/chat.py` | 修改 | 添加 mount ToolCallWidget 支持 |

## 数据流

```
Agent._execute_tool()
    ↓ on_tool_start
App._on_tool_start()
    → ChatWidget.mount(ToolCallWidget)
    → ProgressPanel.add_running()
    ↓ await tool.execute()
App._on_tool_end()
    → ToolCallWidget.set_result()
    → ProgressPanel.mark_done()
```
