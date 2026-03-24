#!/bin/bash
set -e

echo "Installing CodeFlow..."

# Check Python version
python3 --version >/dev/null 2>&1 || { echo "Error: python3 not found"; exit 1; }

# 检测是否需要 --break-system-packages 参数
NEED_BREAK_FLAG=""
if pip install --help 2>/dev/null | grep -q "break-system-packages"; then
    # 检查是否是外部管理环境（externally-managed）
    if python3 -m pip install --dry-run setuptools 2>&1 | grep -q "externally-managed-environment"; then
        echo "检测到外部管理环境，使用 --break-system-packages 参数..."
        NEED_BREAK_FLAG="--break-system-packages"
    fi
fi

# Install dependencies
pip install -e . $NEED_BREAK_FLAG "$@"

echo "Installation complete!"
echo "Run: ./run.sh"
