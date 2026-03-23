#!/bin/bash
set -e

echo "Installing CodeFlow..."

# Check Python version
python3 --version >/dev/null 2>&1 || { echo "Error: python3 not found"; exit 1; }

# Install dependencies
pip install -e . "$@"

echo "Installation complete!"
echo "Run: ./run.sh"
