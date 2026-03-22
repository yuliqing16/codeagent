"""CLI entry point"""

import argparse
import sys
import os
from codeflow.tui.app import CodeFlowApp


def parse_args():
    """Parse command line arguments"""
    parser = argparse.ArgumentParser(
        prog="codeflow",
        description="CodeFlow - Terminal AI Agent"
    )
    parser.add_argument(
        "-d", "--debug",
        action="store_true",
        help="Enable debug logging to debug.txt"
    )
    return parser.parse_args()


def main():
    args = parse_args()
    
    # Enable debug logging if requested
    debug_enabled = args.debug
    if debug_enabled:
        from codeflow.debug import enable_debug
        work_dir = os.getcwd()
        enable_debug(work_dir)
        print(f"Debug logging enabled: {os.path.join(work_dir, 'debug.txt')}")
    
    app = CodeFlowApp(debug=debug_enabled)
    app.run()


if __name__ == "__main__":
    main()