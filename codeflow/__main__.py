"""CLI entry point"""

import argparse
import asyncio
import sys
import os
import signal
import atexit
from codeflow.tui.app import CodeFlowApp
from codeflow.stats import get_stats


def print_exit_report():
    """Print exit report - registered with atexit"""
    try:
        stats = get_stats()
        stats.finish()
        report = stats.format_report()
        # Write to stderr to avoid stdout buffering issues
        sys.stderr.write(report)
        sys.stderr.flush()
    except Exception:
        pass  # Don't fail if stats can't be printed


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
    parser.add_argument(
        "-c", "--continue-last",
        action="store_true",
        help="Continue the last conversation in the current directory (TUI mode)"
    )
    parser.add_argument(
        "-t", "--tty",
        action="store_true",
        help="Run in interactive headless REPL mode (no TUI)"
    )
    return parser.parse_args()


def signal_handler(signum, frame):
    """Handle Ctrl+C (SIGINT) and kill (SIGTERM) to show summary report"""
    print_exit_report()
    sys.exit(0)


def main():
    args = parse_args()

    # Enable debug logging if requested
    debug_enabled = args.debug
    if debug_enabled:
        from codeflow.debug import enable_debug
        work_dir = os.getcwd()
        enable_debug(work_dir)
        print(f"Debug logging enabled: {os.path.join(work_dir, 'debug.txt')}")

    # Headless REPL mode: interactive terminal without TUI
    if args.tty:
        from codeflow.repl import run_repl
        asyncio.run(run_repl(debug=debug_enabled))
        sys.exit(0)

    # Headless mode: run non-interactively
    if args.message is not None:
        from codeflow.headless import run_headless
        result = asyncio.run(run_headless(args.message, debug=debug_enabled))
        sys.exit(result.exit_code)

    # Interactive TUI mode
    # Allow Ctrl+C to send SIGINT signal (Textual disables this by default)
    os.environ["TEXTUAL_ALLOW_SIGNALS"] = "1"

    # Register exit report handler - ensures report is printed on any exit
    atexit.register(print_exit_report)

    # Register signal handlers for Ctrl+C and kill
    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)

    app = CodeFlowApp(debug=debug_enabled, continue_last=args.continue_last)
    app.run()


if __name__ == "__main__":
    main()
