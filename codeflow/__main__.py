"""CLI entry point"""

import sys
from codeflow.tui.app import CodeFlowApp

def main():
    app = CodeFlowApp()
    app.run()

if __name__ == "__main__":
    main()
