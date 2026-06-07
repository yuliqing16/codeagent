# 第 15 章：安全模型

> 本文档为 CodeFlow 跨语言迁移规格说明的第 15 章，定义安全级别、工作区限制、命令安全、日志脱敏、配置密钥保护和 WebFetch 安全。

---

## 15.1 安全级别

### 15.1.1 Simple 模式（默认）

- 写文件不要求先 Read
- 不检查 mtime 变化
- Shell 命令基本拦截（rm -rf / 等）

### 15.1.2 Strict 模式

- 写已有文件必须先 Read（通过 read_tracker 检查）
- 写入前检查文件 mtime 是否外部修改（mtime 守卫）
- Shell 命令完整检测

**配置**：`tools.security_level: "simple" | "strict"`

---

## 15.2 工作区限制

**配置**：`tools.allow_workspace_escape: bool`（默认 false）

### 15.2.1 默认行为（allow_workspace_escape: false）

- 文件写入只能在工作区内
- 文件读取可在工作区外（搜索类工具需要读取外部路径）
- `allowed_extra_paths` 可扩展写入范围（技能目录自动注册）

### 15.2.2 写入权限检查

```
_is_write_allowed(resolved_path):
  if resolved_path is under workspace_root:
    return True
  for extra_path in allowed_extra_paths:
    if resolved_path is under extra_path:
      return True
  return False
```

---

## 15.3 命令安全 (BashTool)

### 15.3.1 危险命令拦截

正则匹配危险命令模式：

| 模式 | 说明 |
|------|------|
| `rm\s+-rf\s+/` | 递归强制删除根目录 |
| `mkfs` | 格式化文件系统 |
| `dd\s+.*of=/dev/` | 直接写设备 |
| `:\(\)\{:\|:&\}` | Fork 炸弹 |
| ... | 可扩展 |

### 15.3.2 可配置阻止命令

`tools.shell.blocked_commands` 列表可添加额外的阻止命令模式。

---

## 15.4 调试日志脱敏

详见 [14-infrastructure.md](14-infrastructure.md) 第 14.1.2 节。

脱敏在写入 debug.txt 之前应用，确保日志文件中不包含敏感信息。

---

## 15.5 配置文件密钥保护

### 15.5.1 保存时脱敏

- 保存配置时 API Key 替换为环境变量引用格式
- 例：实际 key `sk-abc123...` → `${OPENAI_API_KEY}`
- 确保配置文件中不包含明文密钥

### 15.5.2 运行时加载

- 运行时从环境变量加载实际值（通过 `${VAR_NAME}` 展开机制）
- 环境变量未设置时替换为空字符串并发出警告

---

## 15.6 WebFetch 安全

### 15.6.1 私有 IP 过滤（SSRF 防护）

- 解析目标 URL 的 IP 地址
- 拒绝私有/保留 IP 段：
  - `10.0.0.0/8`
  - `172.16.0.0/12`
  - `192.168.0.0/16`
  - `127.0.0.0/8`
  - `169.254.0.0/16`
  - IPv6 等价地址

### 15.6.2 域名过滤

- 可配置域名黑名单
- URL 验证和规范化

---

## 15.7 SubAgent 安全

### 15.7.1 工具限制

SubAgent 默认排除危险工具（详见 [05-subagent-system.md](05-subagent-system.md) 第 5.4 节）。

### 15.7.2 写入控制

- 默认只开放只读工具
- `allow_writes=true` 时才允许文件写入和进程执行
- Markdown 命令需显式 `allow-writes: true`

---

*上一章：[14-infrastructure.md](14-infrastructure.md) — 支撑系统*
*下一章：[16-deployment.md](16-deployment.md) — 部署与运行时视图*
