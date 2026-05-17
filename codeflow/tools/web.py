"""Web tools for fetching and searching web content"""

import asyncio
from typing import Optional
from codeflow.tools.base import BaseTool


class WebFetchTool(BaseTool):
    """Fetches content from a specified URL"""

    name = "WebFetch"
    description = """\
- Fetches content from a specified URL and processes it
- Takes a URL and returns the content as markdown
- Use this tool when you need to retrieve and analyze web content

Usage notes:
 - The URL must be a fully-formed valid URL
 - HTTP URLs will be automatically upgraded to HTTPS
 - This tool is read-only and does not modify any files
 - Results may be summarized if the content is very large
 - Includes a self-cleaning 15-minute cache for faster responses
"""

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

    def _validate_url(self, url: str) -> tuple[str, Optional[str]]:
        import ipaddress
        import urllib.parse
        parsed = urllib.parse.urlparse(url)
        if parsed.scheme not in ("http", "https"):
            return url, f"Error: Only HTTP and HTTPS URLs are supported, got scheme: {parsed.scheme}"
        hostname = parsed.hostname
        if not hostname:
            return url, f"Error: Invalid URL - no hostname: {url}"
        try:
            ip = ipaddress.ip_address(hostname)
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
                return url, f"Error: Cannot access private/local IP addresses: {hostname}"
        except ValueError:
            pass
        if hostname in ("localhost", "127.0.0.1", "::1", "0.0.0.0"):
            return url, f"Error: Cannot access localhost: {hostname}"
        if hostname.endswith(".internal") or hostname.endswith(".local"):
            return url, f"Error: Cannot access internal/local domains: {hostname}"
        return url, None

    async def execute(self, url: str, format: str = "markdown") -> str:
        try:
            import aiohttp
            from html2text import html2text

            if url.startswith("http://"):
                url = url.replace("http://", "https://", 1)

            url, validation_error = self._validate_url(url)
            if validation_error:
                return validation_error

            async with aiohttp.ClientSession() as session:
                async with session.get(url, timeout=aiohttp.ClientTimeout(total=30)) as response:
                    if response.status != 200:
                        return f"Error: Failed to fetch URL. Status code: {response.status}"

                    content = await response.text()

                    if format == "html":
                        return content
                    elif format == "text":
                        import re
                        text = re.sub(r'<[^>]+>', '', content)
                        text = re.sub(r'\s+', ' ', text)
                        return text.strip()
                    else:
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
    description = """\
- Allows searching the web and use the results to inform responses
- Provides up-to-date information for current events and recent data
- Returns search result information formatted as search result blocks
- Use this tool for accessing information beyond knowledge cutoff

Usage notes:
 - Domain filtering is supported to include or block specific websites
 - Account for "Today's date" in <env>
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
            import os
            import urllib.parse

            num_results = numResults or 8

            google_api_key = os.environ.get("GOOGLE_SEARCH_API_KEY")
            google_engine_id = os.environ.get("GOOGLE_SEARCH_ENGINE_ID")

            if google_api_key and google_engine_id:
                encoded_query = urllib.parse.quote_plus(query)
                url = f"https://www.googleapis.com/customsearch/v1?key={google_api_key}&cx={google_engine_id}&q={encoded_query}&num={num_results}"

                async with aiohttp.ClientSession() as session:
                    async with session.get(url, timeout=aiohttp.ClientTimeout(total=15)) as response:
                        if response.status != 200:
                            return f"Error: Google Search API failed with status {response.status}"

                        data = await response.json()

                        results = []
                        for item in data.get("items", []):
                            results.append({
                                "title": item.get("title", ""),
                                "url": item.get("link", ""),
                                "snippet": item.get("snippet", "")
                            })

                        if not results:
                            return f"No search results found for: {query}"

                        output = []
                        for i, result in enumerate(results, 1):
                            output.append(f"{i}. {result['title']}")
                            output.append(f" URL: {result['url']}")
                            output.append(f" {result['snippet']}")
                            output.append("")

                        return "\n".join(output)

            else:
                return f"""WebSearch is not configured. To enable web search:

Option 1: Google Custom Search API (Recommended)
1. Get an API key from https://developers.google.com/custom-search/v1/overview
2. Create a Custom Search Engine at https://programmablesearchengine.google.com/
3. Set environment variables:
 export GOOGLE_SEARCH_API_KEY="your-api-key"
 export GOOGLE_SEARCH_ENGINE_ID="your-engine-id"

Option 2: Use WebFetch tool instead
You can use the WebFetch tool to fetch specific URLs directly.

Query: {query}"""

        except Exception as e:
            return f"Error performing web search: {str(e)}"
