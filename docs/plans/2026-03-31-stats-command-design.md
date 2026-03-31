# /stats 命令设计文档

## 概述

`/stats` 命令用于显示上下文占用情况的完整诊断信息，包括基础统计、分层详情、预算分配、文件上下文列表和历史消息摘要。

## 需求

### 功能需求

1. **基础统计**
   - 总 token 数 / 最大上下文限制
   - 已用百分比和进度条
   - 压缩状态（是否需要压缩）
   - 当前模型名称

2. **分层详情**
   - System Layer: token 占用、条目数
   - Project Docs Layer: token 占用、文档数量
   - Project Layer: token 占用、文件数量
   - Conversation Layer: token 占用、消息数量

3. **预算分配**
   - 各层的预算比例和实际使用情况

4. **文件上下文列表**
   - 已加载的文件路径和大小

5. **历史消息摘要**
   - 用户消息、助手消息、工具调用的数量

### 非功能需求

- 使用 Modal Screen 弹窗显示
- 按 `Esc` 或 `q` 关闭弹窗
- 按 `r` 刷新数据

## 实现方案

### 文件结构

```
codeflow/
├── commands/
│   └── builtin.py          # 添加 StatsCommand 类
├── tui/
│   └── screens/
│       └── stats.py        # 新增 StatsScreen 类
```

### 关键组件

#### 1. StatsCommand 类

位置：`codeflow/commands/builtin.py`

```python
class StatsCommand(BaseCommand):
    name = "stats"
    description = "Show context statistics"
    
    async def execute(self, ctx: CommandContext) -> CommandResult:
        # 收集统计信息
        stats_data = self._collect_stats(ctx.app)
        # 推送到 StatsScreen
        ctx.app.push_screen(StatsScreen(stats_data))
        return CommandResult(success=True, message="Opening stats...")
    
    def _collect_stats(self, app):
        # 从 ContextManager 收集数据
        context = app.agent.context
        settings = app.settings
        
        return {
            "basic": {
                "total_tokens": context.count_rendered_tokens(),
                "max_tokens": settings.get_max_context_tokens(),
                "model": app.agent.model_client.current_model,
                "needs_compress": context.should_compress(),
            },
            "layers": {
                "system": self._get_layer_stats(context.system_layer),
                "project_docs": self._get_layer_stats(context.project_docs_layer),
                "project": self._get_layer_stats(context.project_layer),
                "conversation": self._get_layer_stats(context.conversation_layer),
            },
            "files": context.project_layer.get_file_list(),
            "messages": context.conversation_layer.get_message_summary(),
        }
```

#### 2. StatsScreen 类

位置：`codeflow/tui/screens/stats.py`

```python
from textual.screen import Screen
from textual.widgets import Static, DataTable, Button
from textual.containers import Container, Vertical

class StatsScreen(Screen):
    """Screen for displaying context statistics"""
    
    CSS = """
    StatsScreen {
        align: center middle;
    }
    
    #stats-dialog {
        width: 80;
        height: 30;
        border: thick green;
        padding: 1;
        background: $surface;
    }
    
    .section-title {
        text-style: bold;
        margin-top: 1;
        margin-bottom: 1;
    }
    
    DataTable {
        height: auto;
        margin-bottom: 1;
    }
    """
    
    def __init__(self, stats_data, **kwargs):
        super().__init__(**kwargs)
        self.stats_data = stats_data
    
    def compose(self):
        with Container(id="stats-dialog"):
            yield Static("Context Statistics", classes="section-title")
            yield Static(self._format_basic_stats(), id="basic-stats")
            yield Static("Layer Details", classes="section-title")
            yield DataTable(id="layer-table")
            yield Static("File Context", classes="section-title")
            yield DataTable(id="file-table")
            yield Static("Message Summary", classes="section-title")
            yield DataTable(id="message-table")
            yield Button("Close (Esc)", variant="primary", id="close")
    
    def on_mount(self):
        """Populate tables on mount"""
        self._populate_layer_table()
        self._populate_file_table()
        self._populate_message_table()
    
    def on_key(self, event):
        """Handle key events"""
        if event.key in ("escape", "q"):
            self.dismiss()
        elif event.key == "r":
            self.refresh_stats()
    
    def on_button_pressed(self, event):
        if event.button.id == "close":
            self.dismiss()
```

### 数据流

1. 用户输入 `/stats`
2. `CommandRegistry` 解析命令
3. `StatsCommand.execute()` 被调用
4. 从 `ContextManager` 收集统计数据
5. 创建 `StatsScreen` 并传入数据
6. 推送到屏幕栈显示弹窗
7. 用户按 `Esc` 或 `q` 关闭弹窗

### 依赖关系

- `context.py`: ContextManager, 各 Layer 类
- `settings.py`: get_max_context_tokens()
- `model/client.py`: current_model
- `builtin.py`: 现有命令系统
- `app.py`: push_screen 方法

## 测试策略

### 单元测试

1. `StatsCommand` 测试
   - 测试 `_collect_stats()` 方法
   - 测试数据收集完整性

2. `StatsScreen` 测试
   - 测试 UI 组成
   - 测试键盘事件处理

### 集成测试

1. 完整流程测试
   - 模拟 `/stats` 命令执行
   - 验证弹窗显示
   - 验证关闭功能

## 风险与缓解

| 风险 | 影响 | 缓解措施 |
|------|------|----------|
| ContextManager 方法不存在 | 实现受阻 | 先检查现有 API，必要时添加辅助方法 |
| Token 计算不准确 | 数据偏差 | 使用现有 count_rendered_tokens() 方法 |
| UI 布局问题 | 用户体验差 | 参考 ModelSelectScreen 的 CSS 实现 |

## 时间估算

- 实现 StatsCommand: 30 分钟
- 实现 StatsScreen: 1 小时
- 测试与调试: 30 分钟
- 总计: 2 小时
