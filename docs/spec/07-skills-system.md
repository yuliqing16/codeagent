# 第 7 章：技能插件系统 (Skills)

> 本文档为 CodeFlow 跨语言迁移规格说明的第 7 章，定义技能发现路径、SKILL.md 格式、触发类型、激活方式和执行模式。

---

## 7.1 技能发现

搜索路径（按优先级）：

1. `~/.codeflow/skills/` — 全局技能
2. `~/.agent/skills/` — 全局技能（兼容路径）
3. `./.codeflow/skills/` — 项目技能

每个技能是一个目录，包含 `SKILL.md` 文件。

**SkillLoader** 在启动时扫描上述路径，加载所有 `SKILL.md` 文件，解析 YAML frontmatter 和正文模板。

---

## 7.2 SKILL.md 格式

```markdown
---
name: skill-name
description: What this skill does
version: 1.0.0
author: Author Name
trigger:
  type: manual | keyword | auto
  keywords: [kw1, kw2]
allowed_tools: [Read, Glob, Grep, Bash]
as_subagent: false
max_turns: 10
timeout: 300
---

Skill prompt template content.
Available variables: {input}, {skill_path}
```

**Frontmatter 字段说明**：

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| name | string | 是 | 技能唯一标识符 |
| description | string | 是 | 技能描述（用于 Skill 工具的 describe） |
| version | string | 否 | 版本号 |
| author | string | 否 | 作者 |
| trigger.type | string | 是 | 触发类型：manual / keyword / auto |
| trigger.keywords | list | 否 | keyword 触发的关键词列表 |
| allowed_tools | list | 否 | 限制可用工具列表 |
| as_subagent | bool | 否 | 是否以子代理模式执行 |
| max_turns | int | 否 | 子代理模式的最大轮次 |
| timeout | int | 否 | 子代理模式的超时时间（秒） |

**模板变量**：

- `{input}` → 用户输入文本
- `{skill_path}` → 技能目录路径

---

## 7.3 触发类型

| 类型 | 行为 |
|------|------|
| manual | 仅通过 Skill 工具或 /skill 命令手动激活 |
| keyword | 用户输入包含关键词时自动匹配 |
| auto | 始终匹配（由 Agent 决定是否使用） |

**关键词匹配逻辑**：

- 在 Agent 处理用户输入前，SkillLoader 检查输入是否包含任何已注册技能的 keywords
- 匹配到关键词时，将技能信息添加到 Agent 的可用技能列表
- Agent 通过 Skill 工具自主决定是否激活

---

## 7.4 激活方式

1. **Skill 工具**（渐进式）：
   - 先 `describe` 查看技能摘要
   - 再 `activate` 激活技能，将技能 prompt 注入上下文
2. **Slash 命令**：
   - `/skill <name>` — 显式激活指定技能
   - `/<skill-name>` — 如果技能名不与内置命令冲突，可直接作为 slash 命令
3. **自动触发**：Agent 在处理用户输入前检查关键词匹配

---

## 7.5 执行模式

### 7.5.1 内联模式（`as_subagent: false`）

将技能 prompt 注入为 system overlay：

- 创建带标签的 overlay（标签格式：`skill:skill_name`）
- 注入到 ContextManager 的 system_overlays 中
- Agent 在当前上下文中执行技能指令

### 7.5.2 子代理模式（`as_subagent: true`）

在独立 SubAgent 中执行：

- 创建新的 SubAgentThread
- 技能目录自动注册为 allowed_extra_path
- Bash/Verify 默认 workdir 设为技能目录
- 技能的 allowed_tools 限制子代理的可用工具集
- max_turns 和 timeout 限制子代理的执行

---

## 7.6 SkillConfig 数据结构

```
SkillConfig:
  name: str
  description: str
  version: str
  author: str
  trigger_type: str           # "manual" | "keyword" | "auto"
  keywords: list[str]
  allowed_tools: list[str]
  as_subagent: bool
  max_turns: int
  timeout: int
  prompt_template: str        # SKILL.md 正文
  skill_path: str             # 技能目录路径
```

---

*上一章：[06-tools-layer.md](06-tools-layer.md) — 工具层*
*下一章：[08-commands.md](08-commands.md) — 命令系统*
