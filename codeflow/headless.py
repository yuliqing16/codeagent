"""Headless mode for terminal direct invocation"""

import asyncio
import os
import sys
import time
from dataclasses import dataclass
from codeflow.config import load_settings
from codeflow import debug as debug_module
from codeflow.bootstrap import build_runtime


@dataclass(eq=True)
class HeadlessResult:
    success: bool
    content: str
    error: str
    exit_code: int


class HeadlessRunner:
    """Non-interactive runner for terminal direct invocation"""
    
    def __init__(self, debug: bool = False):
        self.debug = debug
        self.settings = load_settings()
        runtime = build_runtime(
            settings=self.settings,
            cwd=os.getcwd(),
            on_user_question=self._on_user_question,
        )
        self.model_client = runtime.model_client
        self.tools = runtime.tools
        self.agent = runtime.agent
    
    def _print_tool_start(self, name: str, args: dict, call_id: str):
        """Print tool call start"""
        print(f"\n\033[33m▸ Tool Call:\033[0m \033[1m{name}\033[0m")
        print(f"  \033[90mArgs:\033[0m {self._format_args(args)}")
        print(f"  \033[90mID:\033[0m {call_id}")
        sys.stdout.flush()
    
    def _print_tool_end(self, name: str, result: str, elapsed_ms: float, call_id: str):
        """Print tool call result"""
        is_error = result.startswith("Error:")
        status = "\033[31m✗ Error\033[0m" if is_error else "\033[32m✓ Done\033[0m"
        elapsed = f"{elapsed_ms:.0f}ms" if elapsed_ms < 1000 else f"{elapsed_ms/1000:.1f}s"
        
        print(f"\n  {status} ({elapsed})")
        # Print result (truncated if too long)
        if len(result) > 500:
            print(f"  \033[90mResult:\033[0m")
            print(f"  \033[37m{result[:500]}...\033[0m")
            print(f"  \033[90m({len(result)} chars total)\033[0m")
        else:
            print(f"  \033[90mResult:\033[0m")
            print(f"  \033[37m{result}\033[0m")
        sys.stdout.flush()
    
    def _format_args(self, args: dict) -> str:
        """Format args for display"""
        import json
        try:
            s = json.dumps(args, ensure_ascii=False)
            if len(s) > 100:
                return s[:100] + "..."
            return s
        except Exception:
            return str(args)

    async def _on_user_question(self, questions: list[dict]) -> list[dict]:
        """Report questions in non-interactive mode without blocking on stdin."""
        print("\n\033[33m? User input requested but headless mode is non-interactive.\033[0m")
        for question in questions:
            header = question.get("header", "Question")
            text = question.get("question", "")
            print(f"  [{header}] {text}")
        sys.stdout.flush()
        return []
    
    async def run(self, message: str) -> HeadlessResult:
        """Run a message and return the final response"""
        # Validate configuration
        if not self.model_client.api_key:
            print("\033[31mError: No API key configured.\033[0m", file=sys.stderr)
            print("Set OPENAI_API_KEY environment variable or configure in ~/.codeflow/config.yaml", file=sys.stderr)
            return HeadlessResult(success=False, content="", error="No API key configured.", exit_code=1)
        
        if not self.model_client.current_model:
            print("\033[31mError: No model selected.\033[0m", file=sys.stderr)
            print("Add 'current_model: your-model-name' to ~/.codeflow/config.yaml", file=sys.stderr)
            return HeadlessResult(success=False, content="", error="No model selected.", exit_code=1)
        
        # Set up callbacks
        self.agent.on_tool_start = self._print_tool_start
        self.agent.on_tool_end = self._print_tool_end
        
        print(f"\033[36m◆ User:\033[0m {message}")
        print()
        sys.stdout.flush()
        
        full_content = ""
        full_reasoning = ""
        
        try:
            async for chunk in self.agent.process(message):
                # Stream reasoning content
                if chunk.reasoning_content:
                    full_reasoning += chunk.reasoning_content
                
                # Stream main content
                if chunk.content:
                    full_content += chunk.content
                    print(chunk.content, end="", flush=True)
            
            # Final newline after content
            if full_content:
                print()  # Add final newline
            
            return HeadlessResult(success=True, content=full_content, error="", exit_code=0)
            
        except Exception as e:
            print(f"\n\033[31mError: {str(e)}\033[0m", file=sys.stderr)
            return HeadlessResult(success=False, content="", error=str(e), exit_code=1)
    
    async def close(self):
        """Clean up resources"""
        await self.model_client.close()


async def run_headless(message: str, debug: bool = False) -> HeadlessResult:
    """Run in headless mode with the given message"""
    runner = HeadlessRunner(debug=debug)
    try:
        return await runner.run(message)
    finally:
        await runner.close()
