# CodeFlow 测试上下文报告

## 测试执行信息
- **执行时间**: 2026-03-24 13:15:00
- **Git 分支**: master
- **Git 提交**: 1a28ab9
- **测试报告**: tests/reports/test_report_*.txt

## 测试结果统计
| 类型 | 数量 |
|------|------|
| ✅ 通过 (Passed) | 220+ |
| ❌ 失败 (Failed) | 0 |
| ⚠️  错误 (Error) | 0 |
| ⏭️  跳过 (Skipped) | 0 |
| **总计** | **243** |

## 测试覆盖模块
- Agent 模块 (核心逻辑、上下文、历史、SubAgent)
- Commands 模块 (内置命令、命令注册)
- Config 模块 (设置管理)
- Model 模块 (API 客户端、重试机制)
- Skills 模块 (技能加载)
- Tools 模块 (文件操作、Shell、注册表、TODO)
- TUI 模块 (App 集成、输入组件、状态栏)
- Stats 模块 (统计收集)

## 测试文件列表
- tests/agent/test_*.py
- tests/commands/test_*.py
- tests/config/test_*.py
- tests/model/test_*.py
- tests/skills/test_*.py
- tests/tools/test_*.py
- tests/tui/test_*.py
- tests/test_stats.py

## 测试命令
```bash
# 运行所有测试
./test.sh

# 或直接使用 pytest
pytest tests/ -v

# 运行特定模块测试
pytest tests/agent/ -v
pytest tests/tui/ -v
pytest tests/tools/ -v

# 运行 Snapshot 测试
pytest tests/tui/test_snapshots.py -v

# 运行并更新快照
pytest tests/tui/test_snapshots.py --snapshot-update
```

## 使用 test.sh 脚本
```bash
# 运行全量测试
./test.sh

# 脚本功能：
# 1. 运行所有 pytest 测试
# 2. 生成详细的测试报告 (tests/reports/test_report_*.txt)
# 3. 生成 CONTEXT.md 上下文文件
# 4. 显示测试统计摘要
# 5. 返回非零退出码表示测试失败
```

---
*此报告由 test.sh 自动生成*
