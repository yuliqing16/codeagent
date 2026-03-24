# CodeFlow 测试上下文报告

## 测试执行信息
- **执行时间**: 2026-03-24 14:07:22
- **Git 分支**: master
- **Git 提交**: 363d3c0
- **测试报告**: tests/reports/test_report_20260324_140722.txt

## 测试结果统计
| 类型 | 数量 |
|------|------|
| ✅ 通过 (Passed) | 244 |
| ❌ 失败 (Failed) | 0
0 |
| ⚠️  错误 (Error) | 0
0 |
| ⏭️  跳过 (Skipped) | 0
0 |
| **总计** | **** |

## 详细结果
```
    @pytest.mark.snapshot

tests/tui/test_snapshots.py:50
  /root/code/rawagent/tests/tui/test_snapshots.py:50: PytestUnknownMarkWarning: Unknown pytest.mark.snapshot - is this a typo?  You can register custom marks to avoid this warning - for details, see https://docs.pytest.org/en/stable/how-to/mark.html
    @pytest.mark.snapshot

tests/tui/test_snapshots.py:59
  /root/code/rawagent/tests/tui/test_snapshots.py:59: PytestUnknownMarkWarning: Unknown pytest.mark.snapshot - is this a typo?  You can register custom marks to avoid this warning - for details, see https://docs.pytest.org/en/stable/how-to/mark.html
    @pytest.mark.snapshot

tests/tui/test_snapshots.py:79
  /root/code/rawagent/tests/tui/test_snapshots.py:79: PytestUnknownMarkWarning: Unknown pytest.mark.snapshot - is this a typo?  You can register custom marks to avoid this warning - for details, see https://docs.pytest.org/en/stable/how-to/mark.html
    @pytest.mark.snapshot

tests/tui/test_snapshots.py:100
  /root/code/rawagent/tests/tui/test_snapshots.py:100: PytestUnknownMarkWarning: Unknown pytest.mark.snapshot - is this a typo?  You can register custom marks to avoid this warning - for details, see https://docs.pytest.org/en/stable/how-to/mark.html
    @pytest.mark.snapshot

tests/tui/test_snapshots.py:122
  /root/code/rawagent/tests/tui/test_snapshots.py:122: PytestUnknownMarkWarning: Unknown pytest.mark.snapshot - is this a typo?  You can register custom marks to avoid this warning - for details, see https://docs.pytest.org/en/stable/how-to/mark.html
    @pytest.mark.snapshot

tests/tui/test_snapshots.py:143
  /root/code/rawagent/tests/tui/test_snapshots.py:143: PytestUnknownMarkWarning: Unknown pytest.mark.snapshot - is this a typo?  You can register custom marks to avoid this warning - for details, see https://docs.pytest.org/en/stable/how-to/mark.html
    @pytest.mark.snapshot

tests/tui/test_snapshots.py:163
  /root/code/rawagent/tests/tui/test_snapshots.py:163: PytestUnknownMarkWarning: Unknown pytest.mark.snapshot - is this a typo?  You can register custom marks to avoid this warning - for details, see https://docs.pytest.org/en/stable/how-to/mark.html
    @pytest.mark.snapshot

tests/tui/test_snapshots.py:172
  /root/code/rawagent/tests/tui/test_snapshots.py:172: PytestUnknownMarkWarning: Unknown pytest.mark.snapshot - is this a typo?  You can register custom marks to avoid this warning - for details, see https://docs.pytest.org/en/stable/how-to/mark.html
    @pytest.mark.snapshot

tests/tui/test_snapshots.py:181
  /root/code/rawagent/tests/tui/test_snapshots.py:181: PytestUnknownMarkWarning: Unknown pytest.mark.snapshot - is this a typo?  You can register custom marks to avoid this warning - for details, see https://docs.pytest.org/en/stable/how-to/mark.html
    @pytest.mark.snapshot

tests/tui/test_snapshots.py:202
  /root/code/rawagent/tests/tui/test_snapshots.py:202: PytestUnknownMarkWarning: Unknown pytest.mark.snapshot - is this a typo?  You can register custom marks to avoid this warning - for details, see https://docs.pytest.org/en/stable/how-to/mark.html
    @pytest.mark.snapshot

tests/tui/test_snapshots.py:220
  /root/code/rawagent/tests/tui/test_snapshots.py:220: PytestUnknownMarkWarning: Unknown pytest.mark.snapshot - is this a typo?  You can register custom marks to avoid this warning - for details, see https://docs.pytest.org/en/stable/how-to/mark.html
    @pytest.mark.snapshot

-- Docs: https://docs.pytest.org/en/stable/how-to/capture-warnings.html
--------------------------- snapshot report summary ----------------------------
13 snapshots passed.
====================== 244 passed, 13 warnings in 30.28s =======================
```

## 测试文件列表
- tests/agent/test_context.py
- tests/agent/test_core.py
- tests/agent/test_history.py
- tests/agent/test_subagent.py
- tests/commands/test_builtin.py
- tests/commands/test_registry.py
- tests/config/test_settings.py
- tests/model/test_client.py
- tests/skills/test_loader.py
- tests/test_stats.py
- tests/tools/test_file_ops.py
- tests/tools/test_registry.py
- tests/tools/test_shell.py
- tests/tools/test_todo.py
- tests/tui/test_app_integration.py
- tests/tui/test_chat.py
- tests/tui/test_input_mode.py
- tests/tui/test_preview.py
- tests/tui/test_progress.py
- tests/tui/test_snapshots.py
- tests/tui/test_status_bar.py
- tests/tui/test_tool_call.py

## 测试命令
```bash
# 运行所有测试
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

---
*此报告由 test.sh 自动生成*
