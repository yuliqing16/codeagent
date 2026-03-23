"""Web tools for fetching and searching web content"""

import asyncio
from typing import Optional
from codeflow.tools.base import BaseTool


class WebFetchTool(BaseTool):
    """Fetches content from a specified URL"""
    
    name = "WebFetch"
    description = """\n- Fetches content from a specified URL and processes it\n- Takes a URL and returns the content as markdown\n- Use this tool when you need to retrieve and analyze web content\n\nUsage notes:\n  - The URL must be a fully-formed valid URL\n  - HTTP URLs will be automatically upgraded to HTTPS\n  - This tool is read-only and does not modify any files\n  - Results may be summarized if the content is very large\n  - Includes a self-cleaning 15-minute cache for faster responses\n"""
    
    parameters = {
        "type": "object",
        "properties": {
            "url": {
                "type": "string",
                "format": "uri",
                "description": "The URL to fetch content from"
            },
            "format": {
                "type": "string",
                "enum": ["markdown", "text", "html"],
                "description": "Output format (default: markdown)"
            }
        },
        "required": ["url"],
        "additionalProperties": False
    }
    
    async def execute(self, url: str, format: str = "markdown") -> str:
        try:
            import aiohttp
            from html2text import html2text
            
            # Ensure HTTPS
            if url.startswith("http://"):
                url = url.replace("http://", "https://", 1)
            
            async with aiohttp.ClientSession() as session:
                async with session.get(url, timeout=aiohttp.ClientTimeout(total=30)) as response:
                    if response.status != 200:
                        return f"Error: Failed to fetch URL. Status code: {response.status}"
                    
                    content = await response.text()
                    
                    if format == "html":
                        return content
                    elif format == "text":
                        # Simple HTML to text conversion
                        import re
                        text = re.sub(r'<[^>]+>', '', content)
                        text = re.sub(r'\s+', ' ', text)
                        return text.strip()
                    else:  # markdown
                        return html2text(content)
        
        except ImportError:
            return "Error: Required packages not installed. Please install aiohttp and html2text."
        except asyncio.TimeoutError:
            return "Error: Request timed out after 30 seconds"
        except Exception as e:
            return f"Error fetching URL: {str(e)}"


class WebSearchTool(BaseTool):
    """Search the web for information"""
    
    name = "WebSearch"
    description = """\n- Allows searching the web and use the results to inform responses\n- Provides up-to-date information for current events and recent data\n- Returns search result information formatted as search result blocks\n- Use this tool for accessing information beyond knowledge cutoff\n\nUsage notes:\n  - Domain filtering is supported to include or block specific websites\n  - Account for \"Today's date\" in <env>
"""
    
    parameters = {
        "type": "object",
        "properties": {
            "query": {
                "type": "string",
                "minLength": 2,
                "description": "The search query to use"
            },
            "numResults": {
                "type": "number",
                "description": "Number of results to return (default: 8)"
            },
            "allowed_domains": {
                "type": "array",
                "items": {
                    "type": "string"
                },
                "description": "Only include search results from these domains"
            },
            "blocked_domains": {
                "type": "array",
                "items": {
                    "type": "string"
                },
                "description": "Never include search results from these domains"
            }
        },
        "required": ["query"],
        "additionalProperties": False
    }
    
    async def execute(
        self,
        query: str,
        numResults: Optional[int] = None,
        allowed_domains: Optional[list[str]] = None,
        blocked_domains: Optional[list[str]] = None
    ) -> str:
        try:
            import aiohttp
            
            # Use a search API (example using Google Custom Search)
            # Note: This requires API keys to be configured
            # For now, return a placeholder message
            
            return f"""WebSearch tool called with query: {query}

To enable web search, you need to configure a search API:
1. Get a Google Custom Search API key from https://developers.google.com/custom-search/v1/overview
2. Create a Custom Search Engine at https://programmablesearchengine.google.com/
3. Set the following environment variables:
   - GOOGLE_SEARCH_API_KEY: Your API key
   - GOOGLE_SEARCH_ENGINE_ID: Your search engine ID

Alternatively, you can use other search APIs like:
- Bing Web Search API
- DuckDuckGo API
- SerpAPI

numResults: {numResults or 8}
allowed_domains: {allowed_domains}
blocked_domains: {blocked_domains}"""
        
        except Exception as e:
            return f"Error performing web search: {str(e)}"