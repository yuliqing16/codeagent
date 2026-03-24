#!/bin/bash
# CodeFlow 全量测试脚本
# 运行所有测试用例（含 Snapshot）并将结果保存到上下文文件

set -e

# 颜色定义
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# 时间戳
TIMESTAMP=$(date '+%Y-%m-%d %H:%M:%S')
GIT_COMMIT=$(git rev-parse --short HEAD 2>/dev/null || echo "unknown")
GIT_BRANCH=$(git rev-parse --abbrev-ref HEAD 2>/dev/null || echo "unknown")

# 测试输出文件
TEST_OUTPUT_DIR="tests/reports"
TEST_OUTPUT_FILE="$TEST_OUTPUT_DIR/test_report_$(date '+%Y%m%d_%H%M%S').txt"
LATEST_REPORT_LINK="$TEST_OUTPUT_DIR/latest_report.txt"
CONTEXT_FILE="CONTEXT.md"

echo "=========================================="
echo "CodeFlow 全量测试"
echo "=========================================="
echo "时间: $TIMESTAMP"
echo "分支: $GIT_BRANCH"
echo "提交: $GIT_COMMIT"
echo "=========================================="
echo ""

# 检查并安装依赖
echo "检查并安装依赖..."
echo "=========================================="

# 检测是否需要 --break-system-packages 参数
NEED_BREAK_FLAG=""
if pip install --help 2>/dev/null | grep -q "break-system-packages"; then
    if python3 -m pip install --dry-run setuptools 2>&1 | grep -q "externally-managed-environment"; then
        echo "检测到外部管理环境，使用 --break-system-packages 参数..."
        NEED_BREAK_FLAG="--break-system-packages"
    fi
fi

# 安装/更新项目及 dev 依赖
echo "正在安装依赖（包括 pytest-textual-snapshot）..."
pip install -e ".[dev]" $NEED_BREAK_FLAG -q

echo "依赖安装完成"
echo ""

# 创建报告目录
mkdir -p "$TEST_OUTPUT_DIR"

# 运行测试并捕获输出
echo "正在运行全量测试（含 Snapshot 测试）..."
echo "=========================================="
echo ""

# 运行 pytest 并将输出同时显示在终端和保存到文件
# 使用 --timeout=60 限制每个测试60秒
pytest tests/ -v --tb=short --timeout=60 2>&1 | tee "$TEST_OUTPUT_FILE" || true

# 获取测试结果
TEST_EXIT_CODE=${PIPESTATUS[0]}

# 创建上下文报告
echo ""
echo "=========================================="
echo "生成测试报告..."
echo "=========================================="

# 统计测试结果
PASSED=$(grep -c "PASSED" "$TEST_OUTPUT_FILE" 2>/dev/null | tr -d '\n' || echo "0")
FAILED=$(grep -c "FAILED" "$TEST_OUTPUT_FILE" 2>/dev/null | tr -d '\n' || echo "0")
ERROR=$(grep -c "ERROR" "$TEST_OUTPUT_FILE" 2>/dev/null | tr -d '\n' || echo "0")
SKIPPED=$(grep -c "SKIPPED" "$TEST_OUTPUT_FILE" 2>/dev/null | tr -d '\n' || echo "0")
TOTAL=$((PASSED + FAILED + ERROR + SKIPPED))

# 创建上下文文件
cat > "$CONTEXT_FILE" << EOF
# CodeFlow 测试上下文报告

## 测试执行信息
- **执行时间**: $TIMESTAMP
- **Git 分支**: $GIT_BRANCH
- **Git 提交**: $GIT_COMMIT
- **测试报告**: $TEST_OUTPUT_FILE

## 测试结果统计
| 类型 | 数量 |
|------|------|
| ✅ 通过 (Passed) | $PASSED |
| ❌ 失败 (Failed) | $FAILED |
| ⚠️  错误 (Error) | $ERROR |
| ⏭️  跳过 (Skipped) | $SKIPPED |
| **总计** | **$TOTAL** |

## 详细结果
\`\`\`
$(tail -50 "$TEST_OUTPUT_FILE")
\`\`\`

## 测试文件列表
$(find tests/ -name "test_*.py" -type f | sort | sed 's/^/- /')

## 测试命令
\`\`\`bash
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
\`\`\`

---
*此报告由 test.sh 自动生成*
EOF

# 更新最新报告链接
ln -sf "$(basename "$TEST_OUTPUT_FILE")" "$LATEST_REPORT_LINK"

# 输出结果摘要
echo ""
echo "=========================================="
echo "测试完成"
echo "=========================================="
if [ $TEST_EXIT_CODE -eq 0 ]; then
    echo -e "${GREEN}✅ 所有测试通过${NC}"
else
    echo -e "${RED}❌ 测试失败${NC}"
fi
echo ""
echo "统计:"
echo "  - 通过: $PASSED"
echo "  - 失败: $FAILED"
echo "  - 错误: $ERROR"
echo "  - 跳过: $SKIPPED"
echo "  - 总计: $TOTAL"
echo ""
echo "报告文件:"
echo "  - 详细报告: $TEST_OUTPUT_FILE"
echo "  - 上下文文件: $CONTEXT_FILE"
echo "  - 最新报告链接: $LATEST_REPORT_LINK"
echo "=========================================="

exit $TEST_EXIT_CODE
