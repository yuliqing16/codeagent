"""CLI entry point"""

import argparse
import asyncio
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
    parser.add_argument(
        "-m", "--message",
        type=str,
        default=None,
        help="Run in headless mode with the given message (non-interactive)"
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
    
    # Headless mode: run non-interactively
    if args.message is not None:
        from codeflow.headless import run_headless
        result = asyncio.run(run_headless(args.message, debug=debug_enabled))
        if result:
            sys.exit(0)
        else:
            sys.exit(1)
    
    # Interactive TUI mode
    # Allow Ctrl+C to send SIGINT signal (Textual disables this by default)
    os.environ["TEXTUAL_ALLOW_SIGNALS"] = "1"
    app = CodeFlowApp(debug=debug_enabled)
    app.run()


if __name__ == "__main__":
    main()