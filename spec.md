# CodeFlow 软件规格说明文档

> **项目名称**: CodeFlow  
> **版本**: 0.1.0  
> **描述**: 基于 Python Textual TUI 框架的终端 AI 编码助手  
> **文档生成日期**: 2026-05-30

---

## 目录

1. [需求概述](#1-需求概述)
2. [需求分析](#2-需求分析)
3. [需求分解](#3-需求分解)
4. [软件整体架构设计](#4-软件整体架构设计)
5. [软件详细设计](#5-软件详细设计)
6. [部署视图](#6-部署视图)
7. [物理视图](#7-物理视图)
8. [附录：设计决策与权衡](#8-附录设计决策与权衡)

---

## 1. 需求概述

### 1.1 产品定位

CodeFlow 是一个**终端 AI 编码代理 (Terminal AI Code Agent)**，为用户提供交互式的 AI 辅助编码体验。它运行在终端中，通过 Textual 框架构建 TUI（终端用户界面），连接 OpenAI 兼容的 API 服务，并通过一系列工具（文件操作、Shell 执行、搜索等）来完成用户的编码任务。

### 1.2 目标用户

- **软件开发者**：需要在终端中完成编码、调试、重构等任务
- **DevOps 工程师**：需要通过 AI 辅助编写脚本、配置文件
- **技术管理者**：需要进行代码审查、架构分析

### 1.3 核心功能需求

| ID | 功能 | 描述 | 优先级 |
|----|------|------|--------|
| F1 | 会话交互 | 支持多轮对话，用户输入 → AI 响应（流式） | P0 |
| F2 | 工具调用 | AI 模型可调用文件读写、Shell、搜索等工具 | P0 |
| F3 | 文件操作 | 文件的读、写、编辑、diff、revert | P0 |
| F4 | Shell 执行 | 在终端执行命令，支持超时和后台运行 | P0 |
| F5 | 代码搜索 | Glob 文件名匹配和 Grep 内容搜索 | P0 |
| F6 | 上下文管理 | 自动压缩、Token 预算管理、KV-cache 优化 | P0 |
| F7 | TUI 界面 | Textual 构建的完整终端 UI | P0 |
| F8 | 会话持久化 | 保存/恢复聊天历史 | P1 |
| F9 | 多端点支持 | 多个 OpenAI 兼容 API 端点同时配置 | P1 |
| F10 | 子代理系统 | 可嵌套的独立子代理执行任务 | P1 |
| F11 | 技能系统 | SKILL.md 驱动的插件系统 | P1 |
| F12 | 协作模式 | Build（执行）和 Plan（规划）两种模式 | P1 |
| F13 | Web 工具 | 网页抓取和搜索（DuckDuckGo/Bing/Google） | P2 |
| F14 | 统计报告 | 会话结束后显示 Token 使用和性能统计 | P2 |
| F15 | 后台任务 | 长时间运行的 Shell 任务的监控和管理 | P2 |
| F16 | 评估系统 | 自动化评估（eval）任务执行 | P3 |

### 1.4 非功能需求

| ID | 需求 | 描述 |
|----|------|------|
| NF1 | KV-cache 优化 | 系统提示词前缀必须字节一致，最大化缓存命中率 |
| NF2 | 响应式 UI | 流式请求在后台任务中运行，不阻塞 UI |
| NF3 | 安全性 | 禁止危险命令、工作区隔离、密钥脱敏 |
| NF4 | 可扩展性 | 插件化工具、动态命令、可自定义子代理角色 |
| NF5 | 低 Token 消耗 | micro-compact + fork-compact 三级压缩策略 |
| NF6 | 确定性排序 | 所有上下文内容按稳定键排序，避免缓存失效 |

### 1.5 用例图 (Use Case Diagram)

```
┌─────────────────────────────────────────────────────────┐
│                    CodeFlow 系统                         │
│                                                         │
│  ┌──────────────┐    ┌─────────────────┐               │
│  │   开发者      │    │    DevOps 工程师  │               │
│  └──────┬───────┘    └────────┬────────┘               │
│         │                     │                         │
│         ▼                     ▼                         │
│  ┌──────────────────────────────────────────────────┐   │
│  │              (系统边界)                             │   │
│  │                                                    │   │
│  │  ┌──────────────────────────────────────────────┐  │   │
│  │  │              核心功能                          │  │   │
│  │  │  ┌─────┐ ┌──────┐ ┌──────┐ ┌──────┐         │  │   │
│  │  │  │ 对话 │ │ 工具  │ │ 文件  │ │ Shell│         │  │   │
│  │  │  │ 交互 │ │ 调用  │ │ 操作  │ │ 执行 │         │  │   │
│  │  │  └──┬──┘ └──┬───┘ └──┬───┘ └──┬───┘         │  │   │
│  │  │     └────────┼────────┼────────┘              │  │   │
│  │  │              ▼        ▼                       │  │   │
│  │  │  ┌──────────────────────────────┐             │  │   │
│  │  │  │      上下文管理                │             │  │   │
│  │  │  └──────────────────────────────┘             │  │   │
│  │  └──────────────────────────────────────────────┘  │   │
│  │                                                    │   │
│  │  ┌──────────────────────────────────────────────┐  │   │
│  │  │              扩展功能                          │  │   │
│  │  │  ┌───────┐ ┌────────┐ ┌──────┐ ┌─────────┐  │  │   │
│  │  │  │子代理  │ │ 技能   │ │ 会话  │ │ Web     │  │  │   │
│  │  │  │系统    │ │ 系统   │ │持久化 │ │ 工具    │  │  │   │
│  │  │  └───────┘ └────────┘ └──────┘ └─────────┘  │  │   │
│  │  └──────────────────────────────────────────────┘  │   │
│  │                                                    │   │
│  │  ┌──────────────────────────────────────────────┐  │   │
│  │  │              运行时支撑                         │  │   │
│  │  │  ┌──────┐ ┌───────┐ ┌──────┐ ┌─────────┐    │  │   │
│  │  │  │ TUI  │ │ REPL  │ │Head- │ │命令系统  │    │  │   │
│  │  │  │界面  │ │交互模式│ │less  │ │         │    │  │   │
│  │  │  └──────┘ └───────┘ └──────┘ └─────────┘    │  │   │
│  │  └──────────────────────────────────────────────┘  │   │
│  └──────────────────────────────────────────────────┘   │
│                                                         │
│  ┌───────────────────┐  ┌──────────────────┐           │
│  │  OpenAI API 服务   │  │ 搜索引擎 API      │           │
│  └───────────────────┘  └──────────────────┘           │
└─────────────────────────────────────────────────────────┘
```

---

## 2. 需求分析

### 2.1 系统交互流程 (Sequence Diagram)

#### 2.1.1 核心交互流程

```
用户             TUI界面            Agent              模型API          工具系统
 │                 │                 │                   │                 │
 │── 输入消息 ────→│                 │                   │                 │
 │                 │── process() ───→│                   │                 │
 │                 │                 │── build_messages  │                 │
 │                 │                 │── stream() ──────→│                 │
 │                 │                 │                   │                 │
 │                 │                 │←── 流式响应 ──────│                 │
 │                 │←── 流式内容 ────│                   │                 │
 │                 │ (on_stream)     │                   │                 │
 │                 │                 │                   │                 │
 │                 │                 │── 检测 tool_calls │                 │
 │                 │                 │── execute() ────────────────────→│
 │                 │                 │                   │                 │
 │                 │←── tool 事件 ───│                   │                 │
 │                 │ (on_tool_start) │                   │                 │
 │                 │                 │                   │                 │
 │                 │                 │←── 工具结果 ────────────────│
 │                 │                 │                   │                 │
 │                 │                 │── add_message     │                 │
 │                 │                 │    (tool result)  │                 │
 │                 │                 │                   │                 │
 │                 │                 │── 下一轮循环 ────→│                 │
 │                 │                 │    (若返回 tool)  │                 │
 │                 │                 │                   │                 │
 │                 │←── 最终响应 ────│                   │                 │
 │←── 展示结果 ────│                   │                   │                 │
 │                 │                 │                   │                 │
```

#### 2.1.2 上下文压缩流程

```
Agent                   ContextManager           模型API
  │                         │                       │
  │── should_compress() ───→│                       │
  │←── true/128000 ─────────│                       │
  │                         │                       │
  │── auto_compress() ─────→│                       │
  │                         │── 构建压缩消息 ──────→│
  │                         │←── summary ──────────│
  │                         │                       │
  │                         │── set_summary()       │
  │                         │── prune_older_msgs()  │
  │                         │── 添加 continue 提示   │
  │←── summary ────────────│                       │
```

#### 2.1.3 子代理执行流程

```
主Agent               SubAgentSystem          SubAgentThread        子模型API
  │                        │                       │                   │
  │── spawn() ────────────→│                       │                   │
  │                        │── reserve task_id     │                   │
  │                        │── create context      │                   │
  │                        │── create tools        │                   │
  │                        │── register thread     │                   │
  │                        │── create_task() ─────→│                   │
  │                        │                       │                   │
  │                        │                       │── run()           │
  │                        │                       │── stream() ─────→│
  │                        │                       │←── 响应 ─────────│
  │                        │                       │                   │
  │                        │                       │── execute tools   │
  │                        │                       │── 循环直到完成    │
  │                        │                       │                   │
  │←── SubAgentTaskHandle ─│                       │                   │
  │                        │                       │                   │
  │── wait_completion() ──→│                       │                   │
  │                        │── wait_until_terminal │                   │
  │                        │── build_bridge_summary│                   │
  │←── SubAgentResult ────│                       │                   │
```

### 2.2 协作模式状态图 (State Diagram)

```
                      ┌───────────┐
                      │  Build    │
                      │  模式     │
                      └─────┬─────┘
                            │
            ┌───────────────┼───────────────┐
            │               │               │
            ▼               ▼               ▼
    ┌───────────────┐ ┌───────────┐ ┌───────────────┐
    │ 全工具可用    │ │ Shift+Tab │ │ ExitPlanMode  │
    │ Read/Write/   │ │  /plan    │ │ 工具(带plan)  │
    │ Bash/Grep/... │ │  切换     │ │  退出         │
    └───────┬───────┘ └─────┬─────┘ └───────┬───────┘
            │               │               │
            │               ▼               │
            │       ┌───────────────┐       │
            │       │    Plan       │       │
            └───────│    模式       │───────┘
                    │ 只读工具     │
                    │ Read/Grep/   │
                    │ Glob/Web/    │
                    │ TodoWrite    │
                    └──────────────┘
                          │
                    EnterPlanMode
                    工具切换
```

### 2.3 子代理生命周期 (Lifecycle State Diagram)

```
  ┌──────────┐
  │ PENDING  │
  └────┬─────┘
       │ reserve()
       ▼
  ┌──────────────┐
  │ INITIALIZING │
  └──────┬───────┘
         │
    ┌────┴────┐
    ▼         ▼
┌────────┐ ┌──────────┐
│ RUNNING│ │ ERRORED  │←──────┐
└───┬────┘ └──────────┘       │
    │           ▲              │
    ├───────┐   │              │
    ▼       │   │              │
┌────────┐ │   │              │
│WAITING │ ┘   │              │
└───┬────┘     │              │
    │          │              │
    ├───────┐  │              │
    ▼       │  │              │
┌────────┐  │  │              │
│COMPLETED│  │  │              │
└────────┘  │  │              │
    ▲       │  │              │
    │  ┌────────┐  ┌──────────┐ │
    │  │TIMED_OUT│  │CANCELLED│ │
    │  └────────┘  └──────────┘ │
    │                           │
    └─── 终端状态 (TERMINAL) ───┘
```

---

## 3. 需求分解

### 3.1 功能模块分解

| 层次 | 模块 | 子模块 | 说明 |
|------|------|--------|------|
| **模型层** | `codeflow.model` | `client.py` | OpenAI-compatible API 客户端，支持 Chat Completions 和 Responses 协议 |
| **代理层** | `codeflow.agent` | `core.py` | 核心 Agent 编排逻辑，消息循环、工具调用 |
| | | `context.py` | 上下文管理：系统/项目/对话三层，压缩策略 |
| | | `prompt_builder.py` | 系统提示词构建器，可组合的 PromptSection |
| | | `tool_execution.py` | 工具调用聚合、参数解析、执行 |
| | | `history.py` | 会话历史序列化/反序列化 |
| | `codeflow.agent.subagent` | `manager.py` | 子代理系统顶层门面 |
| | | `thread.py` | 子代理独立运行循环 |
| | | `role.py` | 内置+TOML自定义角色定义 |
| | | `lifecycle.py` | 状态转换规则 |
| | | `channel.py` | 异步消息队列 |
| **工具层** | `codeflow.tools` | `file_ops.py` | Read/Write/Edit/MultiEdit/LS/Diff/Revert/PatchApply |
| | | `shell.py` | Bash 执行（前台/后台） |
| | | `search.py` | Glob 和 Grep |
| | | `web.py` | WebFetch 和 WebSearch |
| | | `todo.py` | TodoWrite 任务跟踪 |
| | | `verify.py` | Verify 测试执行 |
| | | `monitor.py` | 后台任务监控 |
| | | `registry.py` | 工具注册表 |
| | | `agent_tool.py` | 子代理启动工具 |
| | | `plan_mode.py` | 模式切换工具 |
| | | `question.py` | 用户提问工具 |
| | | `skills.py` | 技能激活工具 |
| **命令层** | `codeflow.commands` | `builtin.py` | 30+ 内置斜杠命令 |
| | | `dynamic.py` | Markdown 动态命令 |
| | | `registry.py` | 命令注册表 |
| | | `service.py` | 命令执行服务 |
| | | `setup.py` | 命令注册表构建 |
| **配置层** | `codeflow.config` | `settings.py` | Pydantic 设置管理，YAML/TOML |
| | | `paths.py` | 配置路径管理 |
| | | `ssl_config.py` | SSL/TLS 环境变量配置 |
| **UI 层** | `codeflow.tui` | `app.py` | Textual App 主应用 |
| | | `screens/` | 各个屏幕组件 |
| | | `widgets/` | UI 小部件 |
| | `codeflow.repl` | `repl.py` | 终端 REPL 模式 |
| | `codeflow.headless` | `headless.py` | 非交互式模式 |
| **技能层** | `codeflow.skills` | `base.py` | 技能基类和加载器 |
| | | `loader.py` | 多路径技能加载 |
| **支撑层** | `codeflow` | `bootstrap.py` | 运行时组件装配 |
| | | `collaboration.py` | 协作模式定义 |
| | | `stats.py` | 统计收集 |
| | | `debug.py` | 调试日志 |
| | | `project_context.py` | 项目上下文加载 |

### 3.2 工具分类矩阵

```mermaid
graph TB
    subgraph "读工具 (Read-Only)"
        R[Read]
        RB[ReadBatch]
        LS[LS]
        G[Glob]
        GR[Grep]
        RM[RepoMap]
        WF[WebFetch]
        WS[WebSearch]
        D[Diff]
        MT[Monitor]
        TW[TodoWrite]
    end
    
    subgraph "写工具 (Write/Mutate)"
        W[Write]
        E[Edit]
        ME[MultiEdit]
        PA[PatchApply]
        RV[RevertOwnChanges]
        F[Format]
    end
    
    subgraph "进程工具 (Process)"
        B[Bash]
        V[Verify]
    end
    
    subgraph "控制工具 (Control)"
        AT[AgentTool]
        AQ[AskUserQuestion]
        EP[EnterPlanMode]
        XP[ExitPlanMode]
        SK[Skill]
    end
```

---

## 4. 软件整体架构设计

### 4.1 架构风格：分层微内核架构

CodeFlow 采用**分层微内核架构 (Layered Microkernel Architecture)**：

- **微内核**：Agent 核心编排 + 上下文管理器
- **插件**：工具系统（可注册的工具）
- **分层**：模型层、代理层、工具层、UI 层

### 4.2 整体架构组件图 (Component Diagram)

```
┌─────────────────────────────────────────────────────────────────────┐
│                        UI 表现层                                    │
│  ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌──────────────────┐   │
│  │  TUI App │  │  REPL    │  │ Headless │  │  Stats Report    │   │
│  │ (Textual)│  │ 交互式T  │  │ 非交互式  │  │ 会话结束统计     │   │
│  └────┬─────┘  └────┬─────┘  └────┬─────┘  └──────────────────┘   │
│       └──────────────┼─────────────┘                               │
│                      │                                             │
└──────────────────────┼─────────────────────────────────────────────┘
                       │
┌──────────────────────┼─────────────────────────────────────────────┐
│              命令层 (Command Layer)                                 │
│  ┌──────────────────┼────────────────────────────────────────┐     │
│  │           CommandService                                  │     │
│  │  ┌─────────┐ ┌──────────┐ ┌──────────┐ ┌──────────┐     │     │
│  │  │Builtin  │ │ Dynamic  │ │ Skill    │ │ Agent    │     │     │
│  │  │Commands │ │Commands  │ │ Commands │ │ Commands │     │     │
│  │  └─────────┘ └──────────┘ └──────────┘ └──────────┘     │     │
│  └──────────────────────────────────────────────────────────┘     │
└──────────────────────┬─────────────────────────────────────────────┘
                       │
┌──────────────────────┼─────────────────────────────────────────────┐
│             代理层 (Agent Layer)                                    │
│  ┌──────────────────┼────────────────────────────────────────┐     │
│  │              Agent (core.py)                              │     │
│  │  ┌──────────────────────────────────────────────────┐    │     │
│  │  │         ContextManager (context.py)              │    │     │
│  │  │  ┌──────────┐ ┌──────────┐ ┌───────────────┐   │    │     │
│  │  │  │ System   │ │ Project  │ │ Conversation  │   │    │     │
│  │  │  │ Layer    │ │ Layer    │ │ Layer         │   │    │     │
│  │  │  └──────────┘ └──────────┘ └───────────────┘   │    │     │
│  │  └──────────────────────────────────────────────────┘    │     │
│  │                                                          │     │
│  │  ┌─────────────┐  ┌──────────────┐  ┌──────────────┐   │     │
│  │  │ SubAgent    │  │ ToolExec     │  │ SessionMgr   │   │     │
│  │  │ System      │  │ 工具执行     │  │ 会话持久化    │   │     │
│  │  └─────────────┘  └──────────────┘  └──────────────┘   │     │
│  └──────────────────────────────────────────────────────────┘     │
└──────────────────────┬─────────────────────────────────────────────┘
                       │
┌──────────────────────┼─────────────────────────────────────────────┐
│             工具层 (Tool Layer)                                     │
│  ┌──────────────────┼────────────────────────────────────────┐     │
│  │           ToolRegistry                                    │     │
│  │  ┌──────┐ ┌──────┐ ┌──────┐ ┌──────┐ ┌─────┐ ┌──────┐  │     │
│  │  │File  │ │Shell │ │Search│ │Web   │ │Todo │ │Agent │  │     │
│  │  │Ops   │ │Bash  │ │Grep/ │ │Fetch/│ │Write│ │Tool  │  │     │
│  │  │      │ │      │ │Glob  │ │Search│ │     │ │      │  │     │
│  │  └──────┘ └──────┘ └──────┘ └──────┘ └─────┘ └──────┘  │     │
│  │  ┌──────┐ ┌──────┐ ┌──────┐ ┌──────┐ ┌─────┐          │     │
│  │  │Verify│ │Monitor│ │Plan  │ │Quest │ │Skill│          │     │
│  │  │      │ │BG任务 │ │Mode  │ │_User │ │Acti-│          │     │
│  │  │      │ │       │ │Tools │ │      │ │vate │          │     │
│  │  └──────┘ └──────┘ └──────┘ └──────┘ └─────┘          │     │
│  └──────────────────────────────────────────────────────────┘     │
└──────────────────────┬─────────────────────────────────────────────┘
                       │
┌──────────────────────┼─────────────────────────────────────────────┐
│             模型层 (Model Layer)                                    │
│  ┌──────────────────┼────────────────────────────────────────┐     │
│  │           OpenAIClient                                    │     │
│  │  ┌─────────────┐ ┌──────────────┐ ┌────────────────┐     │     │
│  │  │ Chat        │ │ Responses    │ │ 多端点管理      │     │     │
│  │  │ Completions │ │ Protocol     │ │ + 重试策略     │     │     │
│  │  └─────────────┘ └──────────────┘ └────────────────┘     │     │
│  └──────────────────────────────────────────────────────────┘     │
│                        │                                          │
│                        ▼                                          │
│                ┌──────────────┐                                    │
│                │  OpenAI API  │                                    │
│                │ (HTTP/HTTPS) │                                    │
│                └──────────────┘                                    │
└─────────────────────────────────────────────────────────────────────┘
```

### 4.3 上下文架构图 (Context Architecture)

```
消息构建策略 (KV-cache 优化)
═══════════════════════════════

┌─────────────────────────────────────────────────────────────┐
│ [STABLE PREFIX] — 一个 system 消息 (字节级稳定)              │
│                                                             │
│  1. 主系统提示词 (整个会话不变)                              │
│  2. 项目文档 (AGENTS.md / CLAUDE.md — 会话开始加载)          │
│  3. 系统覆盖层 (skill 注入 — 按 tag 排序)                    │
│  4. 环境变量 (仅日期/目录变化时更新)                          │
│                                                             │
│  ← 这部分内容一旦生成，在后续请求中保持字节一致 →              │
│  ← API 层的 KV-cache / 前缀缓存可最大程度命中 →               │
└─────────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────────┐
│ [VOLATILE SYSTEM] — 另一个 system 消息 (频繁变化)            │
│  ★ 始终发送，即使为空 (保持前缀结构稳定)                      │
│                                                             │
│  5. 会话事实 (每次工具调用可能增长)                           │
│  6. 加载的文件 (按路径排序，可增删)                           │
│  7. 活动计划 (TodoWrite 状态)                                │
│                                                             │
│  ← 放在稳定前缀之后，变化不会影响缓存命中 →                    │
└─────────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────────┐
│ [PER-REQUEST] — 可选 system 消息 (每次请求不同)              │
│                                                             │
│  8. 协作模式提示词 (Build/Plan)                              │
│  9. 自定义系统提示词                                          │
│                                                             │
│  ← 放在最后，不影响前面所有的缓存 →                            │
└─────────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────────┐
│ [GROWING] — 对话历史 (每轮增长)                              │
│                                                             │
│  10. 旧对话摘要 (从后往前渲染，满足 Token 预算)               │
│  11. 最近的对话消息                                          │
│                                                             │
│  ← 每次请求后追加新消息 →                                     │
└─────────────────────────────────────────────────────────────┘
```

### 4.4 三级压缩策略

```
三级压缩 (受 Claude Code 启发)
═══════════════════════════════

Layer 1: Micro-Compact (静默，每轮)
┌─────────────────────────────────────────────┐
│ 工具结果超过 MICRO_COMPACT_AGE_TURNS(3)      │
│ 轮后 → 替换为占位符:                          │
│ "[Previous tool output compacted]"           │
│                                              │
│ 消息计数保护: 同批消息只压缩一次                │
│ 避免重复修改已发送给 API 的消息                 │
└─────────────────────────────────────────────┘

Layer 2: Fork-Compact (LLM 摘要)
┌─────────────────────────────────────────────┐
│ 上下文超过 compress_threshold(85%) 时触发     │
│ 保留稳定前缀不变 → 仅替换对话尾部为摘要        │
│ → preserved KV-cache prefix                 │
│                                              │
│ 重试: 最多 3 次，指数退避                      │
│ 压缩后追加 "Continue" 提示                    │
└─────────────────────────────────────────────┘

Layer 3: Prune (更粗粒度的裁剪)
┌─────────────────────────────────────────────┐
│ 保护最近的 protect_tokens(40K)               │
│ 之前的工具输出 → 替换为 "[Tool output        │
│ pruned to save context]"                    │
│                                              │
│ 只有当至少 min_prune_tokens(20K)               │
│ 可释放时才执行                                │
└─────────────────────────────────────────────┘
```

---

## 5. 软件详细设计

### 5.1 类图 (Class Diagram)

#### 5.1.1 核心类图

```
┌────────────────────────────┐
│        <<abstract>>        │
│         BaseTool           │
├────────────────────────────┤
│ + name: str                │
│ + description: str         │
│ + parameters: dict         │
│ + read_only: bool          │
│ + mutates_files: bool      │
│ + runs_process: bool       │
├────────────────────────────┤
│ + execute(**kwargs): str   │
│ + to_openai_spec(): dict   │
│ + is_parallel_safe(): bool │
└────────────┬───────────────┘
             │
     ┌───────┼───────────┬──────────────────┐
     │       │           │                  │
     ▼       ▼           ▼                  ▼
┌────────┐ ┌──────┐ ┌────────┐     ┌──────────────┐
│ReadTool│ │Bash  │ │GrepTool│     │AgentTool     │
│ ∼900行 │ │Tool  │ │∼277行 │     │(SubAgent)    │
├────────┤ │∼239行│ ├────────┤     ├──────────────┤
│+ token │ │+block│ │+regex  │     │+ subagent    │
│ budget │ │check │ │+ context│    │  system      │
│truncat │ │+bg   │ │+output │     └──────────────┘
└────────┘ │mode  │ │ modes  │
          └──────┘ └────────┘

┌────────────────────────────┐      ┌────────────────────────────┐
│       ToolRegistry         │      │       ContextManager       │
├────────────────────────────┤      ├────────────────────────────┤
│ - _tools: dict[str, BaseTool]     │ + system_layer: SystemLayer│
├────────────────────────────┤      │ + project_layer: ProjLayer │
│ + register(tool)           │      │ + conversation: ConvLayer  │
│ + get(name): BaseTool      │      │ + session_facts: dict      │
│ + list_names(): list[str]  │      ├────────────────────────────┤
│ + to_openai_tools(): list  │      │ + build_messages(): list   │
└────────────────────────────┘      │ + auto_compress(): str     │
                                    │ + micro_compact(): int     │
                                    │ + prune_tool_outputs(): int│
                                    │ + should_compress(): bool  │
                                    └────────────────────────────┘

┌────────────────────────────┐      ┌────────────────────────────┐
│        Agent                │      │      OpenAIClient          │
├────────────────────────────┤      ├────────────────────────────┤
│ + model_client: OpenAIClient│      │ + base_url: str            │
│ + context: ContextManager   │      │ + api_key: str             │
│ + tools: ToolRegistry       │      │ + endpoints: list          │
│ + skills: SkillLoader       │      │ + current_model: str       │
│ + subagent_system           │      ├────────────────────────────┤
├────────────────────────────┤      │ + stream(): AsyncIterator  │
│ + process(user_input)       │      │ + complete(): str          │
│ + run_task(): str           │      │ + list_models(): list      │
│ + execute_skill(): str      │      │ + configure_endpoints()    │
│ + run_command_subagent()    │      └────────────────────────────┘
└────────────┬───────────────┘
             │
             │  ┌──────────────────────────────┐
             │  │      SubAgentSystem           │
             ├─→│──────────────────────────────│
                │ + model_client: OpenAIClient  │
                │ + role_loader: AgentRoleLoader│
                │ + _registry: AgentRegistry    │
                │ + _channel: MessageChannel    │
                ├──────────────────────────────┤
                │ + spawn(): SubAgentTaskHandle │
                │ + wait_completion(): Result   │
                │ + send_message()              │
                │ + cancel_all()                │
                └──────────────────────────────┘

┌────────────────────────────┐      ┌────────────────────────────┐
│      SubAgentThread         │      │      BaseCommand           │
├────────────────────────────┤      ├────────────────────────────┤
│ + task_id: str              │      │ + name: str                │
│ + config: AgentRoleConfig   │      │ + description: str         │
│ + status: AgentStatus       │      │ + aliases: tuple           │
│ + context: ContextManager   │      ├────────────────────────────┤
├────────────────────────────┤      │ + execute(ctx): CommandRes │
│ + run(input): SubAgentResult│      │ + spec(): CommandSpec      │
│ + cancel()                  │      └─────────┬──────────────────┘
│ + build_bridge_summary():str│                │
└────────────────────────────┘          30+ 子类
                                        (HelpCommand,
┌────────────────────────────┐          ClearCommand,
│      AgentRoleConfig        │          ModelCommand,
├────────────────────────────┤          AuthCommand...)
│ + name: str                 │
│ + instructions: str         │
│ + tools: list[str] | None   │
│ + max_turns: int            │
│ + timeout: float            │
│ + allow_writes: bool        │
│ + fork_turns: int | None    │
│ + nickname: str | None      │
└────────────────────────────┘
```

#### 5.1.2 上下文层类图

```
┌────────────────────────────┐
│    <<abstract>>            │
│    ContextLayer            │
├────────────────────────────┤
│ # _encoder: Encoding       │
├────────────────────────────┤
│ # encode(text): list[int]  │
│ + count_tokens(): int      │
│ + render(budget): list     │
└────────────┬───────────────┘
             │
     ┌───────┼───────────┐
     ▼       ▼           ▼
┌────────┐ ┌────────┐ ┌────────────┐
│System  │ │Project │ │Conversation│
│Layer   │ │Layer   │ │Layer      │
├────────┤ ├────────┤ ├───────────┤
│+ prompt│ │+ files │ │+ messages │
│+ dynvar│ │: dict  │ │: list     │
├────────┤ ├────────┤ ├───────────┤
│render()│ │render()│ │+ summary  │
│        │ │sort_by_│ │+ detailed │
│        │ │ path() │ │  _summary │
└────────┘ └────────┘ └───────────┘
                       │
                       ▼
              ┌────────────────┐
              │ ProjectDocs    │
              │ Layer          │
              ├────────────────┤
              │ + docs: dict   │
              │ (AGENTS.md)    │
              └────────────────┘
```

#### 5.1.3 子代理系统类图

```
┌────────────────────────────┐
│  SubAgentSystem            │
├────────────────────────────┤
│ - _registry: AgentRegistry │
│ - _channel: MessageChannel │
│ - _watcher: Completion...  │
├────────────────────────────┤
│ + spawn(): TaskHandle      │
│ + wait_completion(): Result│
│ + cancel_all()             │
└────────────┬───────────────┘
             │ 使用
             ▼
┌────────────────────────────┐     ┌────────────────────────┐
│  AgentRegistry              │     │  AgentRoleLoader       │
├────────────────────────────┤     ├────────────────────────┤
│ - _slots: dict[str, Thread]│     │ - builtin_roles: dict  │
│ - _tree: SpawnTree         │     │ - custom_dirs: list    │
│ - _max_threads: int        │     ├────────────────────────┤
│ - _max_depth: int          │     │ + resolve(): Config    │
├────────────────────────────┤     │ + list_names(): list   │
│ + reserve(): str           │     └────────────────────────┘
│ + register(task, thread)   │
│ + unregister(task)         │     ┌────────────────────────┐
│ + cancel_subtree()         │     │  ForkContext           │
│ + list_active(): list      │     ├────────────────────────┤
└────────────────────────────┘     │ + from_parent_msgs()   │
                                   └────────────────────────┘
         │
         ▼
┌────────────────────────────┐     ┌────────────────────────┐
│  SpawnTree                  │     │  MessageChannel        │
├────────────────────────────┤     ├────────────────────────┤
│ - _edges: dict[str, set]   │     │ - _queues: dict        │
│ - _parents: dict[str|None] │     ├────────────────────────┤
├────────────────────────────┤     │ + send(msg)            │
│ + add_edge(parent, child)  │     │ + receive(): Msg       │
│ + remove_node(id)          │     │ + drain(): list[Msg]   │
│ + depth(): int             │     │ + cleanup(id)          │
│ + all_descendants(): set   │     └────────────────────────┘
└────────────────────────────┘
```

### 5.2 配置体系设计

```
配置加载优先级 (从低到高)
═══════════════════════════

  1. 默认值 (Settings Pydantic 模型)
      ↓
  2. ~/.codeflow/config.yaml (全局配置)
      ↓
  3. ~/.codflow/config.yaml (旧版兼容)
      ↓
  4. ./.codeflow/config.yaml (项目配置)
      ↓
  5. 命令行显式指定路径 (--config)
      ↓
  6. 环境变量 ($OPENAI_API_KEY 等)
      ↓
  → Pydantic Settings 实例

配置格式支持: YAML (.yaml/.yml) 和 TOML (.toml)
```

### 5.3 安全模型

```
安全级别: "simple" (默认) / "strict"
══════════════════════════════════════

Simple 模式:
  ┌───────────────────────────────────────────┐
  │ - 写文件不要求先 Read                        │
  │ - 不检查 mtime 变化                          │
  │ - Shell 命令基本拦截 (rm -rf / 等)           │
  └───────────────────────────────────────────┘

Strict 模式:
  ┌───────────────────────────────────────────┐
  │ - 写已有文件必须先 Read                      │
  │ - 写入前检查文件 mtime 是否外部修改            │
  │ - Shell 命令完整检测                         │
  └───────────────────────────────────────────┘

工作区限制:
  allow_workspace_escape: false (默认)
  ┌───────────────────────────────────────────┐
  │ - 文件写入只能在工作区内                     │
  │ - 文件读取可在工作区外 (搜索类工具)           │
  │ - allowed_extra_paths 可扩展 (技能目录)     │
  └───────────────────────────────────────────┘
```

### 5.4 工具并行策略

```
工具并行执行策略
══════════════════

同一轮 Model tool_calls 中的执行顺序:

┌──────────────────────────────────────────────┐
│ 对于每个 tool_call:                            │
│                                               │
│  如果 tool.is_parallel_safe(args) 为 true:     │
│    → 加入并行组                                 │
│  否则:                                         │
│    → 先 flush 并行组 (asyncio.gather)           │
│    → 串行执行当前 tool_call                      │
│                                               │
│  最后: flush 剩余并行组                          │
└──────────────────────────────────────────────┘

并行安全判定:
  - read_only=True 的默认可并行
  - AgentTool: allow_writes=False 时可并行
  - 写工具 (Write/Edit/MultiEdit) 始终串行
```

---

## 6. 部署视图

### 6.1 物理部署图 (Deployment Diagram)

```
┌─────────────────────────────────────────────────────────────┐
│                    开发者工作站                               │
│                                                             │
│  ┌─────────────────────────────────────────────────────┐    │
│  │                  进程: codeflow                       │    │
│  │                                                     │    │
│  │  ┌──────────────┐  ┌──────────────────────────────┐ │    │
│  │  │  Python 3.11+  │  │  Textual TUI ( 终端渲染)    │ │    │
│  │  │  解释器        │  │  → Rich / Windows / Linux   │ │    │
│  │  └──────────────┘  └──────────────────────────────┘ │    │
│  │                                                     │    │
│  │  ┌──────────────────────────────────────────────┐   │    │
│  │  │  依赖: httpx / aiohttp / html2text           │   │    │
│  │  │  / pyyaml / pydantic / tiktoken / textual    │   │    │
│  │  └──────────────────────────────────────────────┘   │    │
│  └─────────────────────────────────────────────────────┘    │
│                                                             │
│  外部 API 连接:                                             │
│  ┌─────────────────┐  ┌──────────────────┐                  │
│  │ OpenAI Chat API  │  │ Google/Bing/DDG  │                 │
│  │ HTTPS :443       │  │ HTTPS :443       │                 │
│  └─────────────────┘  └──────────────────┘                  │
│                                                             │
│  本地文件系统:                                               │
│  ┌──────────────────────────────────────────────────────┐   │
│  │ ~/.codeflow/config.yaml   (全局配置)                   │   │
│  │ ~/.codeflow/history/*.json (会话历史)                   │   │
│  │ ~/.codeflow/skills/*/     (全局技能)                    │   │
│  │ ~/.codeflow/commands/*.md (全局命令)                    │   │
│  │ ~/.codeflow/agents/*.toml (子代理角色)                   │   │
│  │ ./.codeflow/config.yaml   (项目配置)                     │   │
│  │ ./.codeflow/skills/*/     (项目技能)                     │   │
│  │ ./.codeflow/commands/*.md (项目命令)                     │   │
│  │ .codeflow/debug.txt       (调试日志)                     │   │
│  └──────────────────────────────────────────────────────┘   │
│                                                             │
│  运行模式切换:                                               │
│  ┌──────────────────────────────────────────────────────┐   │
│  │ $ codeflow                   # TUI (默认)              │   │
│  │ $ codeflow -t                # REPL 交互模式            │   │
│  │ $ codeflow -m "write hello"  # Headless 非交互模式      │   │
│  │ $ codeflow --debug           # 调试日志到 debug.txt     │   │
│  │ $ codeflow -c                # 恢复上次会话              │   │
│  │ $ python3 -m codeflow        # 等价于 codeflow          │   │
│  └──────────────────────────────────────────────────────┘   │
│                                                             │
└─────────────────────────────────────────────────────────────┘
```

### 6.2 网络架构图

```
┌──────────┐          HTTPS :443          ┌──────────────┐
│ 工作站    │ ───────────────────────────→ │  OpenAI API  │
│ CodeFlow  │                              │  /v1/chat/   │
│ 进程      │                              │  completions │
│           │                              └──────────────┘
│           │          HTTPS :443          ┌──────────────┐
│           │ ───────────────────────────→ │  备用 API    │
│           │                              │  (可选端点)   │
│           │                              └──────────────┘
│           │                              ┌──────────────┐
│           │          HTTPS :443          │  搜索引擎    │
│           │ ───────────────────────────→ │ Google/DDG/  │
│           │                              │ Bing         │
│           │                              └──────────────┘
│           │                              ┌──────────────┐
│           │          HTTP/HTTPS          │ Web 页面     │
│           │ ───────────────────────────→ │ (WebFetch)   │
└──────────┘                              └──────────────┘
```

### 6.3 文件系统布局

```
项目代码目录:
codeflow/
├── __init__.py          # 版本声明
├── __main__.py          # CLI 入口点 (argparse)
├── bootstrap.py         # 运行时装配工厂
├── collaboration.py     # Build/Plan 协作模式
├── debug.py             # 调试日志 (Singleton)
├── headless.py          # 非交互模式
├── repl.py              # 交互式 REPL
├── stats.py             # 全局统计收集器
├── model/
│   ├── client.py        # OpenAI API 客户端 (~500行)
├── agent/
│   ├── core.py          # Agent 主编排 (~350行)
│   ├── context.py       # 三层上下文管理 (~550行)
│   ├── tool_execution.py# 工具调用执行器 (~80行)
│   ├── history.py       # 会话序列化 (~200行)
│   ├── prompt_builder.py# 可组合提示词构建 (~100行)
│   └── subagent/        # 子代理子系统
│       ├── types.py     # 核心数据类型
│       ├── manager.py   # 子系统门面
│       ├── thread.py    # 独立运行循环
│       ├── role.py      # 角色定义 (内置+TOML)
│       ├── lifecycle.py # 状态机
│       ├── channel.py   # 消息队列
│       ├── spawn_tree.py# 父子关系树
│       ├── context.py   # Fork 上下文
│       ├── registry.py  # 线程注册表
│       ├── watcher.py   # 完成监听器
│       └── tools.py     # 子代理工具 schema
├── tools/
│   ├── base.py          # BaseTool 抽象基类
│   ├── registry.py      # 工具注册表
│   ├── file_ops.py      # 文件操作工具 (~900行)
│   ├── shell.py         # Bash 工具 (~240行)
│   ├── search.py        # Glob/Grep (~280行)
│   ├── web.py           # WebFetch/Search (~500行)
│   ├── todo.py          # TodoWrite (~120行)
│   ├── verify.py        # Verify 工具 (~190行)
│   ├── monitor.py       # 后台任务监控 (~180行)
│   ├── agent_tool.py    # 子代理工具 (~100行)
│   ├── plan_mode.py     # 模式切换 (~70行)
│   ├── question.py      # 用户提问 (~110行)
│   ├── skills.py        # 技能激活 (~90行)
│   ├── repo_map.py      # 仓库符号图 (~90行)
│   └── format.py        # 代码格式化 (~90行)
├── commands/
│   ├── base.py          # 命令基类
│   ├── registry.py      # 命令注册表
│   ├── service.py       # 命令执行服务
│   ├── builtin.py       # 30+ 内置命令
│   ├── setup.py         # 注册表构建
│   └── dynamic.py       # Markdown 动态命令
├── config/
│   ├── settings.py      # Pydantic 配置模型 (~500行)
│   ├── paths.py         # 路径管理
│   └── ssl_config.py    # SSL 环境变量
├── skills/
│   ├── base.py          # 技能基类
│   └── loader.py        # 技能加载器
├── tui/
│   ├── app.py           # Textual App 主应用
│   ├── screens/         # 屏幕组件
│   └── widgets/         # UI 小部件
├── utils/
│   └── truncation.py    # Token 预算截断
└── eval/
    └── runner.py        # Eval 运行器
```

---

## 7. 物理视图

### 7.1 进程视图

```
进程: codeflow (单进程，asyncio 事件循环)

┌──────────────────────────────────────────────────────┐
│  Event Loop (asyncio)                                │
│                                                      │
│  ┌──────────────┐  ┌──────────────┐                  │
│  │ TUI Task      │  │ Agent Task   │                  │
│  │ (Textual app) │  │ (process())  │                  │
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

### 7.2 数据流图 (Data Flow)

```
用户输入
   │
   ▼
┌───────────┐     ┌─────────────────┐     ┌──────────────┐
│ 命令检测  │────→│  CommandService  │────→│ CommandResult │
│ /开头?    │  Y  │  解析+执行       │     │  +Actions    │
└─────┬─────┘     └─────────────────┘     └──────┬───────┘
      │N                                          │
      ▼                                           ▼
┌─────────────────────┐                ┌───────────────────┐
│ Agent.process()     │                │ 执行 Action:      │
│ 1. add_message()    │                │ - start_agent_turn│
│ 2. build_messages() │                │ - set_mode        │
│ 3. stream() → API   │                │ - append_message  │
│ 4. 处理 tool_calls  │                └───────────────────┘
│ 5. 循环直到完成      │
└─────────────────────┘

数据路径:
  用户输入 → ContextManager.build_messages()
      ↓
  OpenAIClient.stream() → httpx POST → SSE 流
      ↓
  StreamChunk (content / tool_calls / reasoning)
      ↓
  工具调用 → ToolRegistry.get(name).execute()
      ↓
  结果 → ContextManager.add_message(role="tool")
      ↓
  继续循环或输出最终响应
```

### 7.3 Token 预算分配图

```
Token 预算分配 (每轮请求)
══════════════════════════

max_tokens (例如 128,000)
├── OUTPUT_RESERVE (自适应: min(max(2K, p95*1.2), 8K))
│   ← 为模型输出预留的空间
│
└── available_input (max_tokens - OUTPUT_RESERVE)
    ├── system_tokens (优先分配)
    │   ├── 主系统提示词
    │   ├── 项目文档
    │   ├── 系统覆盖层
    │   ├── 环境变量
    │   └── 会话事实
    │
    ├── project_budget (剩余 30%)
    │   ← 加载的文件
    │
    └── conversation_budget (剩余 70%)
        ← 从最新的消息倒序渲染
        ← 旧消息自动舍去
```

---

## 8. 附录：设计决策与权衡

### 8.1 关键设计决策

| 决策 | 方案 | 替代方案 | 理由 |
|------|------|---------|------|
| TUI 框架 | Textual | Rich/Curses | 异步、响应式、Widget 丰富 |
| API 协议 | OpenAI 兼容 | 自定义 | 生态成熟、多供应商兼容 |
| 序列化格式 | Pydantic | Dataclasses | 验证、合并、配置管理 |
| 配置格式 | YAML + TOML | 仅 YAML | TOML 在中文社区更流行 |
| 上下文策略 | 三层 + 前缀缓存 | 简单截断 | KV-cache 优化降低 Token 成本 |
| 子代理通信 | asyncio Queue | RPC/Message Bus | 单进程内零开销 |
| 安全模型 | 多级 (simple/strict) | 全严格 | 灵活适应不同用户 |
| 会话持久化 | JSON 文件 | SQLite | 简单、可读、易于调试 |
| 工具 Schema | OpenAI Function Calling | 自定义 | 原生流式支持 |
| 字体编码 | cl100k_base (tiktoken) | 字符计数 | OpenAI 官方 Token 预估 |

### 8.2 已知局限与未来方向

- **单进程架构**：所有操作在单进程 asyncio 中执行，需关注长时间运行的任务阻塞
- **无持久化数据库**：会话存储为 JSON 文件，大型项目可能影响启动性能
- **Python-only RepoMap**：RepoMap 仅支持 Python AST 解析
- **无用户认证**：API Key 存储在配置文件中，缺乏加密存储
- **有限的语言服务**：格式化仅支持 Python 轻量格式化器

---

*文档结束*