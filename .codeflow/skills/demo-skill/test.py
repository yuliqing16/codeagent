#!/usr/bin/env python3
"""Demo skill script - verifies it runs from the correct working directory."""

import os
import sys

def main():
    cwd = os.getcwd()
    script_dir = os.path.dirname(os.path.abspath(__file__))

    print(f"=== Demo Skill Script ===")
    print(f"Current working directory (cwd): {cwd}")
    print(f"Script directory (__file__):     {script_dir}")

    if cwd == script_dir:
        print(f"✅ SUCCESS: cwd matches script directory!")
    else:
        print(f"❌ FAIL: cwd ({cwd}) != script_dir ({script_dir})")

    # Try to read a co-located resource file
    data_file = os.path.join(script_dir, "data.txt")
    if os.path.exists(data_file):
        with open(data_file) as f:
            content = f.read().strip()
        print(f"✅ Successfully read data.txt: {content}")
    else:
        print(f"❌ FAIL: Could not find data.txt at {data_file}")

if __name__ == "__main__":
    main()
