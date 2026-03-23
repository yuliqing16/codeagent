# Claude Code 适配指南

## 概述

本文档说明如何将 Claude Code 的系统提示词和工具定义适配到 CodeFlow 项目。

## 文件结构

```
reference/
├── README.md                    # 参考说明
├── ADAPTATION_GUIDE.md          # 本文件
└── claude-code/
    ├── Tools.json               # Claude Code 原始工具定义
    ├── Prompt.txt               # Claude Code 原始系统提示词
    ├── adapted_tools.json       # 适配后的工具定义
    └── adapted_prompt.md        # 适配后的系统提示词
```

## 主要适配点

### 1. 工具定义适配

#### 原始工具 vs 适配工具

| Claude Code 工具 | CodeFlow 工具 | 说明 |
|------------------|---------------|------|
| Task             | Task          | 保持一致，调整 agent 类型 |
| Bash             | Bash          | 保持一致，调整测试命令 |
| Glob             | Glob          | 完全一致 |
| Grep             | Grep          | 保持一致，添加 Python 常用模式 |
| LS               | LS            | 完全一致 |
| Read             | Read          | 完全一致 |
| Edit             | Edit          | 完全一致 |
| Write            | Write         | 完全一致 |
| WebFetch         | WebFetch      | 保持一致，添加 format 参数 |
| WebSearch        | WebSearch     | 保持一致，添加 numResults 参数 |
| ExitPlanMode     | -             | CodeFlow 暂不需要 |
| MultiEdit        | -             | CodeFlow 暂不需要 |
| NotebookEdit     | -             | CodeFlow 暂不需要 |
| TodoWrite        | -             | CodeFlow 使用 todowrite 工具 |
| BashOutput       | -             | CodeFlow 暂不需要 |
| KillBash         | -             | CodeFlow 暂不需要 |

#### 工具描述优化

1. **简化描述**：移除 Claude Code 特有的功能描述
2. **Python 优化**：添加 Python 常用的搜索模式
3. **测试命令**：调整为 pytest 命令
4. **Git 操作**：保持 Git 相关操作说明

### 2. 系统提示词适配

#### 移除的内容

- Claude Code 特定的功能说明
- Anthropic 特定的 URL 和文档
- 不适用于 CodeFlow 的示例

#### 保留的内容

- 通用的代码代理行为规范
- 工具使用策略
- 代码风格要求
- 安全最佳实践

#### 修改的内容

- 将 "Claude Code" 替换为 "CodeFlow"
- 将 "npm run lint, npm run typecheck" 替换为 Python 工具
- 将 "package.json" 替换为 "pyproject.toml"
- 调整平台信息（从 darwin 到 linux）

### 3. 关键适配点

#### 测试命令

```bash
# Claude Code
npm run lint
npm run typecheck

# CodeFlow
pytest tests/ -v
ruff check .
mypy codeflow/
```

#### 配置文件

```bash
# Claude Code
package.json

# CodeFlow
pyproject.toml
```

#### 平台信息

```bash
# Claude Code
Platform: darwin
OS Version: Darwin 24.6.0

# CodeFlow
Platform: linux
```

## 使用建议

### 1. 在 CodeFlow 中使用适配后的工具

```python
# codeflow/tools/base.py
# 参考 adapted_tools.json 中的工具定义
```

### 2. 在 Agent 中使用适配后的提示词

```python
# codeflow/agent/core.py
# 参考 adapted_prompt.md 中的系统提示词
```

### 3. 自定义扩展

根据 CodeFlow 的需求，可以：

1. **添加新工具**：参考 Claude Code 的工具格式
2. **修改工具描述**：根据 Python 项目特点优化
3. **调整提示词**：根据 TUI 界面特点定制

## 最佳实践

1. **保持简洁**：工具描述要简洁明了
2. **Python 优先**：针对 Python 项目优化
3. **安全第一**：遵循安全最佳实践
4. **用户友好**：提供清晰的错误提示

## 参考资源

- Claude Code 官方文档：https://docs.anthropic.com/en/docs/claude-code
- GitHub 仓库：https://github.com/x1xhlol/system-prompts-and-models-of-ai-tools
- CodeFlow 项目文档：./README.md