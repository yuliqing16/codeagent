# CodeFlow 项目上下文

## 项目概述

CodeFlow 是一个基于 Python 和 Textual 的终端用户界面（TUI）代码代理工具。它支持 OpenAI 兼容 API、工具调用、Skill 插件系统、SubAgent 并行执行等功能。

**核心特性：**
- OpenAI 兼容 API 客户端（支持流式响应）
- 工具调用系统（文件操作、Shell 执行）
- 上下文管理（Token 计数、自动压缩）
- Skill 插件系统（YAML 驱动）
- SubAgent 并行调度
- 会话历史持久化
- Textual TUI 界面

## 架构

```
codeflow/
├── __init__.py          # 包入口，版本信息
├── __main__.py          # CLI 入口点
├── agent/               # Agent 核心模块
│   ├── core.py          # Agent 主类，协调 LLM/工具/上下文
│   ├── context.py       # 上下文管理器，Token 计数
│   ├── subagent.py      # SubAgent 并行执行系统
│   └── history.py       # 会话历史持久化
├── config/              # 配置管理
│   ├── settings.py      # YAML 配置 + 环境变量支持
│   └── paths.py         # 配置路径管理
├── model/               # 模型层
│   └── client.py        # OpenAI 兼容 API 客户端
├── skills/              # Skill 插件系统
│   ├── base.py          # Skill 基类和配置
│   ├── loader.py        # Skill 加载器
│   └── builtin/         # 内置 skills
├── tools/               # 工具层
│   ├── base.py          # 工具抽象基类
│   ├── registry.py      # 工具注册表
│   ├── file_ops.py      # 文件操作工具
│   └── shell.py         # Shell 执行工具
└── tui/                 # Textual TUI 界面
    ├── app.py           # 主应用
    ├── screens/         # 屏幕（模型选择等）
    └── widgets/         # UI 组件（聊天、输入、预览）
```

## 构建与运行

### 环境要求
- Python >= 3.11
- 依赖：textual, httpx, pyyaml, rich, pydantic, tiktoken

### 安装依赖
```bash
pip install -e .
# 或开发模式
pip install -e ".[dev]"
```

### 运行应用
```bash
# 设置 API Key
export OPENAI_API_KEY=your-api-key

# 运行
python -m codeflow
```

### 运行测试
```bash
pytest tests/ -v
```

## 配置

配置文件位置：
- 全局：`~/.codeflow/config.yaml`
- 项目级：`./.codeflow/config.yaml`

配置结构：
```yaml
model:
  base_url: https://api.openai.com/v1
  api_key: ${OPENAI_API_KEY}  # 支持环境变量
  current_model: ""

agent:
  max_context_tokens: 100000
  auto_compress: true

tools:
  shell:
    timeout: 30
    blocked_commands:
      - "rm -rf /"

subagent:
  max_concurrent: 3
  default_timeout: 300
```

## 技术栈

| 组件 | 技术 |
|------|------|
| TUI 框架 | Textual |
| HTTP 客户端 | httpx (异步) |
| 数据验证 | Pydantic |
| 配置解析 | PyYAML |
| Token 计数 | tiktoken |
| 测试框架 | pytest + pytest-asyncio |

## 开发约定

### 代码风格
- 使用 Python 3.11+ 特性（如 `asyncio.TaskGroup`）
- 异步优先：所有 I/O 操作使用 async/await
- 类型提示：函数参数和返回值使用类型注解
- 数据类：使用 `@dataclass` 和 Pydantic 模型

### 测试约定
- 测试文件位置：`tests/` 目录镜像 `codeflow/` 结构
- 测试命名：`test_<功能描述>.py`
- 异步测试：使用 `@pytest.mark.asyncio` 装饰器
- Mock：使用 `unittest.mock` 和 `pytest-httpx`

### 模块组织
- 每个模块有 `__init__.py` 导出公共 API
- 基类和接口放在 `base.py`
- 具体实现按功能拆分文件

## TUI 快捷键

| 快捷键 | 功能 |
|--------|------|
| `M` | 选择模型 |
| `S` | 查看 Skills |
| `C` | 清空上下文（保存当前会话） |
| `Q` | 退出 |

## 扩展开发

### 添加新工具
1. 继承 `BaseTool` 类
2. 定义 `name`, `description`, `parameters`
3. 实现 `async execute(**kwargs) -> str`
4. 在 `ToolRegistry` 中注册

### 添加新 Skill
1. 创建目录：`~/.codeflow/skills/<skill-name>/`
2. 创建 `skill.yaml` 配置文件
3. 创建 `prompt.md` 模板文件

## 关键类

### Agent (`codeflow/agent/core.py`)
主协调器，管理 LLM 调用、工具执行、上下文和 Skills。

### ContextManager (`codeflow/agent/context.py`)
管理对话历史和文件上下文，支持 Token 计数和压缩。

### OpenAIClient (`codeflow/model/client.py`)
OpenAI 兼容 API 客户端，支持流式响应和工具调用。

### SubAgentManager (`codeflow/agent/subagent.py`)
管理 SubAgent 并行执行，支持并发限制。

### SessionManager (`codeflow/agent/history.py`)
会话历史持久化，自动保存和恢复。
