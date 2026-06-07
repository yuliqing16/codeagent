# 第 16 章：部署与运行时视图

> 本文档为 CodeFlow 跨语言迁移规格说明的第 16 章，定义进程视图、文件系统布局和网络架构。

---

## 16.1 进程视图

```
进程: codeflow (单进程，asyncio 事件循环)

┌──────────────────────────────────────────────────────┐
│  Event Loop (asyncio)                                │
│                                                      │
│  ┌──────────────┐  ┌──────────────┐                  │
│  │ TUI Task      │  │ Agent Task   │                  │
│  │ (App main)    │  │ (process())  │                  │
│  └──────────────┘  └──────┬───────┘                  │
│                           │                           │
│  ┌──────────────┐  ┌──────┴───────┐  ┌────────────┐  │
│  │ SubAgent     │  │ HTTP Stream  │  │ Shell      │  │
│  │ asyncio Task │  │ (httpx)      │  │ Subprocess │  │
│  │ (多个)       │  └──────────────┘  │ (多个)     │  │
│  └──────────────┘                    └────────────┘  │
│                                                      │
│  ┌──────────────┐  ┌──────────────┐                  │
│  │ Monitor      │  │ Background   │                  │
│  │ Tool Handler │  │ Shell Drains │                  │
│  └──────────────┘  └──────────────┘                  │
└──────────────────────────────────────────────────────┘
```

**关键特性**：

- 单进程架构，所有操作在 asyncio 事件循环中执行
- SubAgent 作为 asyncio Task 运行（非操作系统线程）
- Shell 子进程通过 asyncio.create_subprocess_exec 创建
- 后台 Shell 的 stdout/stderr 通过异步 drain 读取
- HTTP 请求使用 httpx 的异步流式接口

---

## 16.2 文件系统布局

### 16.2.1 全局配置目录

```
~/.codeflow/
├── config.yaml (或 .yml / .toml)    # 全局配置
├── SYSTEM.md                         # 全局 system prompt 替换
├── APPEND_SYSTEM.md                  # 全局 system prompt 追加
├── history/
│   ├── {session_id}.json             # 会话历史
│   ├── input_prompt.json             # 输入历史 (prompt 模式)
│   ├── input_command.json            # 输入历史 (command 模式)
│   └── input_shell.json              # 输入历史 (shell 模式)
├── history.txt                       # REPL readline 历史
├── skills/*/SKILL.md                 # 全局技能
├── commands/*.md                     # 全局命令
└── agents/*.toml                     # 子代理角色定义
```

### 16.2.2 项目配置目录

```
./.codeflow/
├── config.yaml (或 .yml / .toml)    # 项目配置
├── SYSTEM.md                         # 项目级 system prompt 替换
├── APPEND_SYSTEM.md                  # 项目级 system prompt 追加
├── skills/*/SKILL.md                 # 项目技能
└── commands/*.md                     # 项目命令
```

### 16.2.3 项目根目录

```
./
├── AGENTS.md                         # 项目规则文档
├── CLAUDE.md                         # 兼容规则文档
├── debug.txt                         # 调试日志 (启动时 -d)
└── .codeflow/                        # 项目配置目录
```

### 16.2.4 源码目录结构

```
codeflow/
├── __init__.py          # 版本声明
├── __main__.py          # CLI 入口点 (argparse)
├── bootstrap.py         # 运行时装配工厂
├── collaboration.py     # Build/Plan 协作模式
├── debug.py             # 调试日志 (Singleton)
├── headless.py          # 非交互模式
├── repl.py              # 交互式 REPL
├── stats.py             # 全局统计收集器
├── input_history.py     # 持久化输入历史
├── project_context.py   # 项目上下文加载
├── model/
│   └── client.py        # OpenAI API 客户端
├── agent/
│   ├── core.py          # Agent 主编排
│   ├── context.py       # 三层上下文管理
│   ├── tool_execution.py# 工具调用执行器
│   ├── history.py       # 会话序列化
│   ├── prompt_builder.py# 可组合提示词构建
│   └── subagent/        # 子代理子系统
├── tools/
│   ├── base.py          # BaseTool 抽象基类
│   ├── registry.py      # 工具注册表
│   ├── file_ops.py      # 文件操作工具
│   ├── shell.py         # Bash 工具
│   ├── search.py        # Glob/Grep/RepoMap
│   ├── web.py           # WebFetch/Search
│   ├── todo.py          # TodoWrite
│   ├── verify.py        # Verify
│   ├── monitor.py       # 后台任务监控
│   ├── agent_tool.py    # 子代理工具
│   ├── plan_mode.py     # 模式切换工具
│   ├── question.py      # 用户提问工具
│   ├── skills.py        # 技能激活工具
│   ├── repo_map.py      # 仓库符号图
│   └── format.py        # 代码格式化
├── commands/
│   ├── base.py          # 命令基类
│   ├── registry.py      # 命令注册表
│   ├── service.py       # 命令执行服务
│   ├── builtin.py       # 内置命令
│   ├── setup.py         # 注册表构建
│   └── dynamic.py       # Markdown 动态命令
├── config/
│   ├── settings.py      # 配置模型
│   ├── paths.py         # 路径管理
│   └── ssl_config.py    # SSL 环境变量
├── skills/
│   ├── base.py          # 技能基类
│   └── loader.py        # 技能加载器
├── tui/
│   ├── app.py           # TUI 主应用
│   ├── screens/         # 屏幕组件
│   └── widgets/         # UI 小部件
├── utils/
│   ├── truncation.py    # Token 预算截断
│   └── clipboard.py     # 剪贴板工具
└── eval/
    └── runner.py        # Eval 运行器
```

---

## 16.3 网络架构

```
┌──────────┐          HTTPS :443          ┌──────────────┐
│ 工作站    │ ───────────────────────────→ │  OpenAI API  │
│ CodeFlow  │                              │  /v1/chat/   │
│ 进程      │                              │  completions │
│           │                              └──────────────┘
│           │          HTTPS :443          ┌──────────────┐
│           │ ───────────────────────────→ │  备用 API    │
│           │                              │  (多端点)     │
│           │                              └──────────────┘
│           │          HTTPS :443          ┌──────────────┐
│           │ ───────────────────────────→ │  搜索引擎    │
│           │                              │ Google/DDG/  │
│           │                              │ Bing         │
│           │                              └──────────────┘
│           │          HTTP/HTTPS          ┌──────────────┐
│           │ ───────────────────────────→ │ Web 页面     │
└──────────┘                              └──────────────┘
```

---

## 16.4 优雅退出

- SIGTERM 信号处理：设置退出标志，等待当前操作完成
- Ctrl+C / Ctrl+D：触发退出流程
- 退出时清理：
  1. 停止所有后台任务
  2. 保存输入历史
  3. 保存会话（如启用）
  4. 关闭 HTTP 客户端连接
  5. 输出统计报告到 stderr

---

*上一章：[15-security.md](15-security.md) — 安全模型*
*下一章：[17-migration-checklist.md](17-migration-checklist.md) — 依赖映射与迁移检查清单*
