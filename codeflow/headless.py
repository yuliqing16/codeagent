"""Headless mode for terminal direct invocation"""

import asyncio
import sys
import time
from typing import Optional
from codeflow.config import load_settings
from codeflow.model.client import OpenAIClient
from codeflow.agent.core import Agent
from codeflow.tools.registry import ToolRegistry
from codeflow.tools.file_ops import ReadTool, WriteTool, LSTool
from codeflow.tools.shell import BashTool
from codeflow.tools.search import GlobTool, GrepTool
from codeflow.tools.web import WebFetchTool, WebSearchTool
from codeflow.tools.todo import TodoWriteTool
from codeflow.skills.loader import SkillLoader
from codeflow import debug as debug_module


class HeadlessRunner:
    """Non-interactive runner for terminal direct invocation"""
    
    def __init__(self, debug: bool = False):
        self.debug = debug
        self.settings = load_settings()
        self._init_model_client()
        self._init_tools()
        self._init_agent()
    
    def _init_model_client(self):
        """Initialize model client"""
        self.model_client = OpenAIClient(
            base_url=self.settings.model.base_url,
            api_key=self.settings.model.api_key
        )
        self.model_client.current_model = self.settings.model.current_model
    
    def _init_tools(self):
        """Initialize tool registry"""
        self.tools = ToolRegistry()
        
        # File operations
        self.tools.register(ReadTool())
        self.tools.register(WriteTool())
        self.tools.register(LSTool())
        
        # Shell execution
        self.tools.register(BashTool(
            timeout=self.settings.tools.shell.timeout,
            blocked_commands=self.settings.tools.shell.blocked_commands
        ))
        
        # Search tools
        self.tools.register(GlobTool())
        self.tools.register(GrepTool())
        
        # Web tools
        self.tools.register(WebFetchTool())
        self.tools.register(WebSearchTool())
        
        # Task management
        self.tools.register(TodoWriteTool())
    
    def _init_agent(self):
        """Initialize agent"""
        self.agent = Agent(
            model_client=self.model_client,
            tools=self.tools,
            skills=SkillLoader(),
        )
    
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
    
    async def run(self, message: str) -> str:
        """Run a message and return the final response"""
        # Validate configuration
        if not self.model_client.api_key:
            print("\033[31mError: No API key configured.\033[0m", file=sys.stderr)
            print("Set OPENAI_API_KEY environment variable or configure in ~/.codeflow/config.yaml", file=sys.stderr)
            return ""
        
        if not self.model_client.current_model:
            print("\033[31mError: No model selected.\033[0m", file=sys.stderr)
            print("Add 'current_model: your-model-name' to ~/.codeflow/config.yaml", file=sys.stderr)
            return ""
        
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
            
            return full_content
            
        except Exception as e:
            print(f"\n\033[31mError: {str(e)}\033[0m", file=sys.stderr)
            return ""
    
    async def close(self):
        """Clean up resources"""
        await self.model_client.close()


async def run_headless(message: str, debug: bool = False) -> str:
    """Run in headless mode with the given message"""
    runner = HeadlessRunner(debug=debug)
    try:
        return await runner.run(message)
    finally:
        await runner.close()
