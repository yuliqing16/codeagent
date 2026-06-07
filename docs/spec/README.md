# CodeFlow 跨语言迁移规格说明

> **项目**: CodeFlow v0.1.0  
> **描述**: 终端 AI 编码助手  
> **目的**: 定义将 CodeFlow Python 实现完整迁移到另一编程语言所需遵循的架构、功能、算法和交互设计规范

---

## 文档目录

| 章节 | 文件 | 内容 |
|------|------|------|
| 第 1 章 | [01-overview.md](01-overview.md) | 需求概述：产品定位、功能需求、非功能需求、运行模式 |
| 第 2 章 | [02-architecture.md](02-architecture.md) | 架构总览：分层微内核架构、数据流、模块分解 |
| 第 3 章 | [03-model-layer.md](03-model-layer.md) | 模型层：OpenAI 兼容客户端、流式解析、重试、缓存、SSL |
| 第 4 章 | [04-agent-layer.md](04-agent-layer.md) | 代理层：核心循环、协作模式、上下文管理概要、Prompt Builder |
| 第 4B 章 | [04b-context-management.md](04b-context-management.md) | 上下文管理：分层架构、消息组装、KV-cache 优化、三级压缩、工具放置 |
| 第 5 章 | [05-subagent-system.md](05-subagent-system.md) | 子代理系统：架构、生命周期、上下文隔离、执行模式 |
| 第 6 章 | [06-tools-layer.md](06-tools-layer.md) | 工具层：工具基类、全部工具详细设计、Web MCP 策略、Token 截断、执行框架 |
| 第 7 章 | [07-skills-system.md](07-skills-system.md) | 技能插件系统：SKILL.md 格式、触发类型、执行模式 |
| 第 8 章 | [08-commands.md](08-commands.md) | 命令系统：内置命令、Markdown 自定义命令、UI 适配器 |
| 第 9 章 | [09-configuration.md](09-configuration.md) | 配置系统：加载优先级、环境变量展开、配置结构、模型映射 |
| 第 10 章 | [10-session.md](10-session.md) | 会话管理：数据结构、持久化、恢复 |
| 第 11 章 | [11-project-context.md](11-project-context.md) | 项目上下文加载：AGENTS.md/CLAUDE.md、自定义 System Prompt |
| 第 12 章 | [12-tui-design.md](12-tui-design.md) | TUI 界面设计：布局、组件、交互绑定 |
| 第 13 章 | [13-headless-repl.md](13-headless-repl.md) | Headless 与 REPL 模式：行为差异、输出格式 |
| 第 14 章 | [14-infrastructure.md](14-infrastructure.md) | 支撑系统：调试日志、统计、输入历史、剪贴板、Eval、Bootstrap |
| 第 15 章 | [15-security.md](15-security.md) | 安全模型：安全级别、工作区限制、命令安全、SSRF 防护 |
| 第 16 章 | [16-deployment.md](16-deployment.md) | 部署与运行时视图：进程模型、文件布局、网络架构 |
| 第 17 章 | [17-migration-checklist.md](17-migration-checklist.md) | 依赖映射与迁移检查清单 |

---

## 阅读建议

1. **首先阅读**：第 1-2 章，了解整体需求和架构
2. **核心重点**：第 3-4 章（模型层和代理层）、第 4B 章（上下文管理）、第 6 章（工具层），这是系统最复杂的部分
3. **按需阅读**：根据迁移优先级选择其他章节
4. **最后检查**：第 17 章的迁移检查清单，确保无遗漏
