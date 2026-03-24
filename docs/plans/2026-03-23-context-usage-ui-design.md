# 上下文使用情况 UI 设计

## 概述

在 TUI 界面中显示上下文 token 使用情况，帮助用户了解当前对话的上下文消耗程度。

## 需求

- **位置**：输入框上方
- **显示内容**：百分比 + 进度条
- **颜色**：分段渐变（0-70% 绿色，70-90% 黄色，90%+ 红色）
- **更新时机**：每次对话后

## 设计方案

### 整体布局

将现有的 `ProgressBarWidget` 与新的上下文使用情况合并为统一的 `StatusBarWidget`：

```
┌──────────────────────────────────────────────────────────────────┐
│ Context: 45% ████████░░░░░░░░░░░░░░ │ [████░░░░] 思考中... (2.3s) │
└──────────────────────────────────────────────────────────────────┘
  ↑ 左侧：始终显示                      ↑ 右侧：对话时显示
```

### 状态

| 状态 | 左侧（上下文） | 右侧（进度） |
|------|----------------|--------------|
| 空闲 | 显示百分比和进度条 | 隐藏 |
| 思考中 | 显示 | 显示动画 + "思考中..." |
| 回复中 | 显示 | 显示动画 + "回复中..." |
| 工具调用 | 显示 | 显示动画 + "调用工具: xxx" |

### 颜色分段

| 范围 | 颜色 | CSS 变量 |
|------|------|----------|
| 0-70% | 绿色 | `$success` |
| 70-90% | 黄色 | `$warning` |
| 90%+ | 红色 | `$error` |

## 文件变更

| 文件 | 变更 |
|------|------|
| `tui/widgets/status_bar.py` | 新建 - StatusBarWidget 组件 |
| `tui/widgets/input.py` | 修改 InputContainer，添加 StatusBarWidget |
| `tui/widgets/chat.py` | 移除 ProgressBarWidget 相关代码 |
| `tui/app.py` | 修改进度条引用，对话结束后更新上下文 |
| `tui/widgets/progress_bar.py` | 删除（功能合并到 StatusBarWidget） |

## 数据流

```
用户发送消息
    ↓
app.py: on_user_input_message_submitted()
    ↓
status_bar.start("thinking", "思考中...")  ← 开始进度动画
    ↓
agent.process() 流式返回
    ↓
status_bar.update_status("streaming")      ← 更新状态
status_bar.update_operation("回复中...")
    ↓
对话结束
    ↓
status_bar.stop()                          ← 停止动画
status_bar.update_context()                ← 更新上下文百分比
```

## 测试覆盖

- `test_status_bar.py`：组件单元测试
  - 测试上下文百分比显示
  - 测试颜色分段逻辑
  - 测试进度条动画启停
- 更新 `test_chat.py`：移除 ProgressBarWidget 相关测试
- 更新 `test_app_integration.py`：集成测试
