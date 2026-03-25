# Project Initialization Skill 设计方案

## 概述

设计一个 `/init` 命令和 `project-initialization` skill，用于自动生成项目的 AGENTS.md 全局上下文文件。采用渐进式文档结构，保持根文件精简，将详细内容分离到单独文件。

## 参考调研

### 现有实现

1. **Claude Code /init**
   - 扫描项目结构，识别技术栈
   - 分析配置文件（package.json, pyproject.toml 等）
   - 生成 CLAUDE.md 文件
   - 支持智能更新

2. **AGENTS.md 开放标准**
   - 被 60k+ 开源项目使用
   - 支持 Codex、Amp、Jules、Cursor 等工具
   - 与 CLAUDE.md 可通过软链接互通

3. **Cursor Rules**
   - `.cursorrules` 或 `.cursor/rules/*.mdc`
   - 支持 glob 匹配和条件应用
   - 渐进式披露最佳实践

### 关键经验

- **指令预算**：LLM 能一致遵循的指令约 150-200 条，AGENTS.md 应精简
- **渐进式披露**：根文件只保留核心信息，详情通过链接分离
- **避免过时**：不要记录易变的文件路径，描述能力和架构模式
- **智能合并**：保留用户自定义内容，只更新自动生成的部分

## 设计决策

### 1. 文件命名

选择 **AGENTS.md** 作为默认文件名：
- 开放标准，兼容性好
- 支持多工具（Codex、Cursor 等）
- 社区认可度高

### 2. 实现方案：混合方案

采用 **Python 工具 + SubAgent** 混合方案：

```
/init 命令 → 激活 skill → 启动 SubAgent
                ↓
    SubAgent 使用工具收集信息
                ↓
    SubAgent 生成渐进式文档
```

**优势：**
- 工具收集精确信息（项目结构、配置文件）
- LLM 智能整合和生成内容
- 支持渐进式文档结构
- 可扩展性好

### 3. 渐进式文档结构

```
AGENTS.md              # 根文件：精简核心信息
docs/
├── COMMANDS.md        # 命令详情
├── ARCHITECTURE.md    # 架构说明
└── STYLE.md           # 代码规范
```

**根文件原则：**
- 一句话项目描述
- 核心命令（安装、构建、测试）
- 高层次架构概览
- 链接到详细文档

## Skill 结构

```
codeflow/skills/builtin/project-initialization/
├── skill.yaml          # Skill 配置
├── prompt.md           # SubAgent 主提示词
└── templates/
    ├── agents.md.j2    # AGENTS.md 模板
    └── docs/
        ├── commands.md
        ├── architecture.md
        └── style.md
```

## 工作流程

### 1. 信息收集阶段

SubAgent 使用以下工具收集信息：

| 工具 | 用途 |
|------|------|
| `list_directory` | 扫描项目结构 |
| `read_file` | 读取配置文件 |
| `search_file_content` | 检测代码风格配置 |
| `glob` | 查找特定类型文件 |

**收集内容：**
- 项目类型（Python、Node.js、Go、Rust 等）
- 包管理器和依赖
- 常用命令（从配置文件提取）
- 入口点和核心模块
- 代码风格配置（lint、format）
- 测试框架

### 2. 文档生成阶段

根据收集的信息生成文档：

**AGENTS.md**（必生成）
- 项目概述
- 快速开始
- 架构概览
- 链接到详细文档

**docs/COMMANDS.md**（条件生成）
- 完整命令列表
- 开发工作流
- 条件：检测到非标准命令或复杂脚本

**docs/ARCHITECTURE.md**（条件生成）
- 详细模块说明
- 数据流向
- 依赖关系
- 条件：项目复杂度中等以上

**docs/STYLE.md**（条件生成）
- 代码规范
- 命名约定
- Lint 规则
- 条件：检测到 lint/format 配置

### 3. 智能合并

如果 AGENTS.md 已存在：

1. **解析现有文件**
   - 识别自动生成的部分（标记为 `<!-- auto-generated -->`）
   - 提取用户自定义内容

2. **重新生成**
   - 更新自动生成的部分

3. **合并**
   - 保留用户自定义
   - 插入更新后的自动生成内容

4. **添加更新标记**
   - 记录最后更新时间

## 模板变量

AGENTS.md 模板支持以下变量：

```yaml
project:
  name: "项目名称"
  description: "一句话描述"
  type: "python|nodejs|go|rust|..."
  package_manager: "pip|pnpm|npm|yarn|..."

commands:
  install: "安装依赖命令"
  dev: "启动开发服务器"
  build: "构建命令"
  test: "测试命令"
  lint: "代码检查命令"

architecture:
  entry_points: ["主入口文件列表"]
  core_modules: ["核心模块列表"]
  data_flow: "数据流向描述"

style:
  formatter: "black|prettier|..."
  linter: "ruff|eslint|..."
  conventions: ["命名规范列表"]

docs:
  has_commands_doc: true/false
  has_architecture_doc: true/false
  has_style_doc: true/false
```

## 错误处理

| 场景 | 处理策略 |
|------|----------|
| 无法识别项目类型 | 生成通用模板，提示用户手动完善 |
| 配置文件解析失败 | 跳过该配置，继续其他分析 |
| 权限不足 | 报告具体路径，建议检查权限 |
| AGENTS.md 被版本控制 | 提示用户先提交或暂存现有更改 |

## 性能考虑

- **文件扫描深度**：限制为 2-3 层，避免大型项目扫描过慢
- **工具调用缓存**：相同路径的 read_file 结果缓存
- **超时控制**：SubAgent 设置 300 秒超时

## 成功标准

- [ ] 能够识别常见项目类型（Python、Node.js、Go、Rust）
- [ ] 生成的 AGENTS.md 包含项目概述、核心命令、架构概览
- [ ] 支持渐进式文档结构（docs/ 子目录）
- [ ] 智能合并保留用户自定义内容
- [ ] 支持增量更新
- [ ] 提供良好的错误提示

## 后续扩展

- 支持更多项目类型（Java、C++、Ruby 等）
- 集成 MCP 获取外部文档
- 支持从现有文档（README、Wiki）提取信息
- 可视化项目依赖图
