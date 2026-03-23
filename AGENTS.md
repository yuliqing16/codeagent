# CodeFlow 项目上下文

## 概述

基于 Python 和 Textual 的终端 TUI 代码代理工具，支持 OpenAI 兼容 API、工具调用、Skill 插件、SubAgent 并行执行。

## 开发规则

1. **TDD驱动**：修改代码前先补充测试用例
2. **测试覆盖强制**：每次代码改动后，必须运行 `pytest tests/ -v`，包括单元测试和系统测试。若现有测试无法覆盖改动，必须补充相应单元测试和系统测试后再提交
3. **验证启动**：必须 `python3 -m codeflow` 运行正常
4. **依赖管理**：缺少依赖修改 `pyproject.toml`，禁止单独安装
5. **推送权限**：未经用户允许不得推送上库
6. **文档同步**：用户界面功能新增或变更时，同步更新 AGENTS.md 和 README.md

## 核心教训

- **API解析需处理null值**：`dict.get(key, default)` 在 key 存在但值为 null 时返回 None，应使用 `dict.get(key) or ""`
- **测试需覆盖边界情况**：API 返回的 null、空数组、无效 JSON 等必须测试

## 架构

```
codeflow/
├── __main__.py          # CLI 入口 (-d/-m 参数)
├── debug.py             # 调试日志
├── headless.py          # 非交互式运行模式
├── agent/               # 核心模块
│   ├── core.py          # Agent 主类
│   ├── context.py       # 上下文管理
│   ├── subagent.py      # SubAgent 并行执行
│   └── history.py       # 会话持久化
├── commands/            # 斜杠命令系统
│   ├── base.py          # 命令基类
│   ├── registry.py      # 命令注册（含模糊匹配）
│   └── builtin.py       # 内置命令
├── config/              # 配置管理
├── model/               # API 客户端
├── skills/              # Skill 插件
├── tools/               # 工具层
└── tui/                 # Textual 界面
    ├── app.py           # 主应用
    ├── screens/         # 屏幕
    └── widgets/         # UI 组件
```

## 运行

```bash
pip install -e .
export OPENAI_API_KEY=your-key

python -m codeflow                    # TUI 交互模式
python -m codeflow -d                 # TUI 调试模式
python -m codeflow -m "消息"          # Headless 模式
python -m codeflow -d -m "消息"       # Headless 调试模式
pytest tests/ -v                      # 测试
```

## 配置

- 全局：`~/.codeflow/config.yaml`
- 项目：`./.codeflow/config.yaml`

```yaml
model:
  base_url: https://api.openai.com/v1
  api_key: ${OPENAI_API_KEY}
  current_model: ""

agent:
  max_context_tokens: 100000

tools:
  shell:
    timeout: 30
    blocked_commands: ["rm -rf /"]
```

## 快捷键

| 键 | 功能 |
|----|------|
| M | 选择模型 |
| S | 查看 Skills |
| C | 清空上下文 |
| Q | 退出 |
| / | 命令补全 |
| ↑↓ | 选择命令 |
| Tab | 补全命令 |

## 响应式布局

TUI 支持响应式布局，根据终端宽度自动调整：

- **宽屏模式（≥80列）**：显示完整布局，左侧聊天面板，右侧进度/预览面板
- **窄屏模式（<80列）**：隐藏右侧面板，聊天面板占满整个宽度

适用于手机 Termux 等窄屏终端环境。

## 内置命令

| 命令 | 功能 |
|------|------|
| /help | 帮助 |
| /model | 选择模型 |
| /auth | 设置 API Key |
| /tools | 列出工具 |
| /skills | 列出 Skills |
| /chat | 切换会话 |
| /export | 导出会话 |
| /compress | 压缩上下文 |
| /clear | 清屏 |
| /about | 关于 |
| /quit | 退出 |

## 扩展开发

### 添加工具
继承 `BaseTool`，定义 `name/description/parameters`，实现 `async execute()`，注册到 `ToolRegistry`。

### 添加 Skill
创建 `~/.codeflow/skills/<name>/skill.yaml` + `prompt.md`。

### 添加命令
继承 `BaseCommand`，定义 `name/description`，实现 `async execute()`，注册到 `CommandRegistry`。