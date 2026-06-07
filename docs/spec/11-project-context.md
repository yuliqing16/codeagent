# 第 11 章：项目上下文加载

> 本文档为 CodeFlow 跨语言迁移规格说明的第 11 章，定义项目规则文档（AGENTS.md/CLAUDE.md）的加载时机、加载算法和自定义 System Prompt 机制。

---

## 11.1 加载时机

1. **启动时**：加载工作区根目录的 AGENTS.md / CLAUDE.md
2. **工具执行时**：当工具访问子目录路径，加载该路径下更深层规则
3. **深度规则覆盖广度规则**

---

## 11.2 加载算法

1. 找到最近的 `.git` 目录作为项目根
   - 从当前路径向上遍历，找到第一个包含 `.git` 的目录
   - 若无 `.git`，使用当前路径
2. 从项目根到目标路径，逐层搜索 `AGENTS.md` 和 `CLAUDE.md`
3. 先加载浅层，后加载深层（深层覆盖浅层）
4. 文档名取相对路径（如 `src/AGENTS.md`），用于 ContextManager 的 project_docs 字典 key

**候选目录计算**：

```
_candidate_dirs(root, leaf):
  从 root 到 leaf 的路径上所有目录
  例: root=/project, leaf=/project/src/utils
  → [/project, /project/src, /project/src/utils]
```

---

## 11.3 自定义 System Prompt

### 11.3.1 SYSTEM.md — 替换默认 system prompt

- 路径：`~/.codeflow/SYSTEM.md`（全局）和 `./.codeflow/SYSTEM.md`（项目级）
- 效果：完全替换 PromptBuilder 生成的默认系统提示词
- 优先级：项目级覆盖全局级

### 11.3.2 APPEND_SYSTEM.md — 追加项目级规则

- 路径：`~/.codeflow/APPEND_SYSTEM.md`（全局）和 `./.codeflow/APPEND_SYSTEM.md`（项目级）
- 效果：在系统提示词末尾追加内容
- 多个 APPEND 内容以 `\n\n` 连接

### 11.3.3 加载逻辑

```
load_system_prompt_files(context_manager, root):
  config_dirs = [全局配置目录, 项目配置目录]
  
  replacement = None
  append_parts = []
  
  for config_dir in config_dirs:
    if config_dir/SYSTEM.md 存在:
      replacement = config_dir/SYSTEM.md 内容
    if config_dir/APPEND_SYSTEM.md 存在:
      append_parts.append(内容)
  
  if replacement 不为空:
    prompt = replacement
  else:
    prompt = context_manager.system_layer.prompt
  
  if append_parts 不为空:
    prompt = [prompt, ...append_parts].join("\n\n")
  
  context_manager.system_layer.set_prompt(prompt)
```

---

## 11.4 项目规则文档的上下文位置

- AGENTS.md / CLAUDE.md 内容存入 ContextManager 的 **ProjectDocsLayer**
- 作为稳定前缀的一部分，在会话期间不会变化
- 按文档名排序，确保字节级确定性

---

*上一章：[10-session.md](10-session.md) — 会话管理*
*下一章：[12-tui-design.md](12-tui-design.md) — TUI 界面设计*
