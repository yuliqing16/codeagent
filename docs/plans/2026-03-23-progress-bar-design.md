# 聊天面板底部进度条设计文档

## 概述

在聊天面板底部添加动态进度条，显示消息处理过程中的实时状态，包括"思考中"、"回复中"、"调用工具"等状态，以及当前操作名称和已用时间。

## 设计目标

1. 在用户发送消息后立即显示进度提示
2. 进度条在三种状态间转换：thinking → streaming → tool_call
3. 显示当前操作名称（如"思考中..."、"调用工具: read_file"）
4. 显示已用时间
5. 完成后自动隐藏

## 技术方案

### 新建组件

创建 `codeflow/tui/widgets/progress_bar.py`，包含 `ProgressBarWidget` 类。

### 动画效果

```
[██████████░░░░░░░░░░] 思考中... (2.3s)
[██████████░░░░░░░░░░] 回复中... (3.1s)
[██████████░░░░░░░░░░] 调用工具: read_file (0.5s)
```

- 每 100ms 更新一次
- 进度条位置从 0 → 80 → 0 往返
- 进度条宽度 = pos * container_width / 100
- 颜色随状态变化（thinking=蓝色, streaming=绿色, tool_call=黄色）

### 状态机

```
idle → thinking → streaming → idle
              ↘ tool_call ↗
```

### API 设计

```python
class ProgressBarWidget(Static):
    def start(self, status: str, operation: str = ""):
        """启动进度动画"""
    
    def update_operation(self, operation: str):
        """更新操作名称"""
    
    def update_status(self, status: str):
        """更新状态"""
    
    def stop(self, hide: bool = True):
        """停止并隐藏"""
```

## 集成点

### app.py

1. **compose()** - 在 chat-panel 下方添加 progress-bar
2. **CSS** - 添加进度条样式
3. **on_user_input_message_submitted()** - 管理进度条生命周期

### 集成流程

```python
# 用户发送消息
progress.start("thinking", "思考中...")

# 收到 reasoning_content → 保持 thinking 状态

# 收到 content
progress.update_status("streaming")
progress.update_operation("回复中...")

# 收到 tool_call
progress.update_status("tool_call")
progress.update_operation(f"调用工具: {tool_name}")

# finish_reason="stop"
progress.stop()
```

## 测试策略

### 单元测试

- `test_set_status` - 测试状态转换
- `test_animation_frame` - 测试动画位置计算
- `test_elapsed_time` - 测试时间显示
- `test_show_hide` - 测试显示/隐藏

### 集成测试

- `test_progress_during_streaming` - 测试流式消息期间进度显示
- `test_progress_during_tool_call` - 测试工具调用期间进度显示

## 风险与缓解

| 风险 | 影响 | 缓解措施 |
|------|------|----------|
| 动画卡顿 | 用户体验差 | 使用 Textual 原生动画框架，确保帧率稳定 |
| 进度条位置不当 | 影响消息阅读 | 固定在底部，使用 dock 属性 |
| 状态机混乱 | 状态显示错误 | 严格的事件驱动状态管理 |
