"""Web tools for fetching and searching web content"""

import asyncio
import urllib.parse as _urllib_parse
from typing import Optional
from codeflow.tools.base import BaseTool

try:
    import aiohttp as _aiohttp
    from html2text import html2text as _html2text
    _WEB_DEPS_AVAILABLE = True
except ImportError:
    _aiohttp = None  # type: ignore[assignment]
    _html2text = None  # type: ignore[assignment]
    _WEB_DEPS_AVAILABLE = False


def _get_aiohttp_connector() -> "_aiohttp.TCPConnector | None":
    """Create a TCPConnector with SSL settings from environment variables."""
    if _aiohttp is None:
        return None
    from codeflow.config.ssl_config import get_aiohttp_ssl
    ssl_param = get_aiohttp_ssl()
    if ssl_param is None:
        return None  # Use default
    return _aiohttp.TCPConnector(ssl=ssl_param)


_DEFAULT_CACHE_TTL = 15 * 60  # 15 minutes, as advertised in the description


class _FetchCache:
    """Simple in-memory TTL cache for WebFetchTool."""

    def __init__(self, ttl_seconds: float = _DEFAULT_CACHE_TTL):
        self.ttl = ttl_seconds
        self._store: dict[str, tuple[float, str]] = {}

    def get(self, key: str) -> Optional[str]:
        import time
        entry = self._store.get(key)
        if entry is None:
            return None
        stored_at, value = entry
        if self.ttl <= 0 or time.time() - stored_at > self.ttl:
            del self._store[key]
            return None
        return value

    def set(self, key: str, value: str) -> None:
        import time
        self._store[key] = (time.time(), value)

    def clear(self) -> None:
        self._store.clear()


class WebFetchTool(BaseTool):
    """Fetches content from a specified URL"""

    name = "WebFetch"
    read_only = True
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
        parsed = _urllib_parse.urlparse(url)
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

    def __init__(self, cache_ttl_seconds: float = _DEFAULT_CACHE_TTL):
        self._cache = _FetchCache(ttl_seconds=cache_ttl_seconds)

    async def execute(self, url: str, format: str = "markdown") -> str:
        try:
            if not _WEB_DEPS_AVAILABLE:
                return "Error: Required packages not installed. Please install aiohttp and html2text."

            if url.startswith("http://"):
                url = url.replace("http://", "https://", 1)

            url, validation_error = self._validate_url(url)
            if validation_error:
                return validation_error

            cache_key = f"{format}:{url}"
            cached = self._cache.get(cache_key)
            if cached is not None:
                return cached

            connector = _get_aiohttp_connector()
            async with _aiohttp.ClientSession(connector=connector) as session:
                async with session.get(url, timeout=_aiohttp.ClientTimeout(total=30)) as response:
                    if not (200 <= response.status < 300):
                        return f"Error: Failed to fetch URL. Status code: {response.status}"

                    content = await response.text()

                    if format == "html":
                        result = content
                    elif format == "text":
                        import re
                        text = re.sub(r'<[^>]+>', '', content)
                        text = re.sub(r'\s+', ' ', text)
                        result = text.strip()
                    else:
                        result = _html2text(content)

            self._cache.set(cache_key, result)
            return result

        except asyncio.TimeoutError:
            return "Error: Request timed out after 30 seconds"
        except Exception as e:
            return f"Error fetching URL: {str(e)}"


class WebSearchTool(BaseTool):
    """Search the web for information"""

    name = "WebSearch"
    read_only = True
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
            import os

            if not _WEB_DEPS_AVAILABLE:
                return "Error: Required packages not installed. Please install aiohttp."

            num_results = numResults or 8

            google_api_key = os.environ.get("GOOGLE_SEARCH_API_KEY")
            google_engine_id = os.environ.get("GOOGLE_SEARCH_ENGINE_ID")
            provider_errors = []

            try:
                exa_result = await _search_exa_mcp(
                    query,
                    num_results,
                    allowed_domains,
                    blocked_domains,
                )
                if exa_result:
                    return exa_result
            except Exception as exc:
                provider_errors.append(f"Exa MCP search failed: {exc}")

            if google_api_key and google_engine_id:
                encoded_query = _urllib_parse.quote_plus(query)
                url = f"https://www.googleapis.com/customsearch/v1?key={google_api_key}&cx={google_engine_id}&q={encoded_query}&num={num_results}"

                connector = _get_aiohttp_connector()
                async with _aiohttp.ClientSession(connector=connector) as session:
                    async with session.get(url, timeout=_aiohttp.ClientTimeout(total=15)) as response:
                        if not (200 <= response.status < 300):
                            return f"Error: Google Search API failed with status {response.status}"

                        data = await response.json()

                        raw_results = [
                            {
                                "title": item.get("title", ""),
                                "url": item.get("link", ""),
                                "snippet": item.get("snippet", ""),
                            }
                            for item in data.get("items", [])
                        ]

                        # Apply domain filters
                        results = []
                        for item in raw_results:
                            item_url = item["url"]
                            if allowed_domains and not any(
                                _url_matches_domain(item_url, d)
                                for d in allowed_domains
                            ):
                                continue
                            if blocked_domains and any(
                                _url_matches_domain(item_url, d)
                                for d in blocked_domains
                            ):
                                continue
                            results.append(item)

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
                try:
                    results = await _search_duckduckgo(
                        query, num_results, allowed_domains, blocked_domains
                    )
                except RuntimeError as exc:
                    provider_errors.append(str(exc))
                    results = []

                if not results:
                    try:
                        results = await _search_bing_rss(
                            query, num_results, allowed_domains, blocked_domains
                        )
                    except RuntimeError as exc:
                        provider_errors.append(str(exc))

                if not results:
                    if provider_errors:
                        return "Error performing web search: " + "; ".join(provider_errors)
                    return f"No search results found for: {query}"

                output = []
                for i, result in enumerate(results, 1):
                    output.append(f"{i}. {result['title']}")
                    output.append(f" URL: {result['url']}")
                    output.append(f" {result['snippet']}")
                    output.append("")

                return "\n".join(output)

        except Exception as e:
            return f"Error performing web search: {str(e)}"


async def _search_exa_mcp(
    query: str,
    num_results: int = 8,
    allowed_domains: Optional[list[str]] = None,
    blocked_domains: Optional[list[str]] = None,
) -> str:
    """Search via Exa's hosted MCP endpoint and return its model-ready text."""
    import os

    if not _WEB_DEPS_AVAILABLE:
        raise RuntimeError("aiohttp is required for Exa MCP search")

    url = "https://mcp.exa.ai/mcp"
    exa_api_key = os.environ.get("EXA_API_KEY")
    if exa_api_key:
        url = f"{url}?exaApiKey={_urllib_parse.quote(exa_api_key)}"

    payload = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {
            "name": "web_search_exa",
            "arguments": {
                "query": query,
                "type": "auto",
                "numResults": num_results,
                "livecrawl": "fallback",
                "contextMaxCharacters": 10000,
            },
        },
    }
    headers = {"Accept": "application/json, text/event-stream"}

    connector = _get_aiohttp_connector()
    async with _aiohttp.ClientSession(connector=connector) as session:
        async with session.post(
            url,
            json=payload,
            headers=headers,
            timeout=_aiohttp.ClientTimeout(total=25),
        ) as response:
            if not (200 <= response.status < 300):
                raise RuntimeError(f"Exa MCP returned status {response.status}")
            content = await response.text()

    result = _parse_exa_mcp_response(content)
    if not result:
        return ""
    return _filter_exa_mcp_text(result, allowed_domains, blocked_domains)


def _parse_exa_mcp_response(body: str) -> str:
    """Extract the first text content item from Exa MCP JSON or SSE responses."""
    import json

    def parse_payload(payload: str) -> str:
        payload = payload.strip()
        if not payload.startswith("{"):
            return ""
        try:
            data = json.loads(payload)
        except json.JSONDecodeError:
            return ""
        result = data.get("result")
        if not isinstance(result, dict):
            return ""
        content = result.get("content")
        if not isinstance(content, list):
            return ""
        for item in content:
            if not isinstance(item, dict):
                continue
            text = item.get("text")
            if isinstance(text, str) and text.strip():
                return text
        return ""

    direct = parse_payload(body)
    if direct:
        return direct
    for line in body.splitlines():
        if not line.startswith("data: "):
            continue
        parsed = parse_payload(line[6:])
        if parsed:
            return parsed
    return ""


def _filter_exa_mcp_text(
    text: str,
    allowed_domains: Optional[list[str]] = None,
    blocked_domains: Optional[list[str]] = None,
) -> str:
    """Apply domain filters to Exa's text blocks when URLs are present."""
    import re

    if not allowed_domains and not blocked_domains:
        return text

    blocks = [block.strip() for block in re.split(r"\n\s*---\s*\n", text) if block.strip()]
    filtered: list[str] = []
    for block in blocks:
        urls = re.findall(r"https?://[^\s)>\]]+", block)
        if allowed_domains:
            if not urls or not any(
                _url_matches_domain(url, domain)
                for url in urls
                for domain in allowed_domains
            ):
                continue
        if blocked_domains and any(
            _url_matches_domain(url, domain)
            for url in urls
            for domain in blocked_domains
        ):
            continue
        filtered.append(block)
    return "\n\n---\n\n".join(filtered)


async def _search_duckduckgo(
    query: str,
    num_results: int = 8,
    allowed_domains: Optional[list[str]] = None,
    blocked_domains: Optional[list[str]] = None,
) -> list[dict[str, str]]:
    """Search DuckDuckGo HTML endpoint and return parsed organic results."""
    import re

    if not _WEB_DEPS_AVAILABLE:
        raise RuntimeError("aiohttp is required for DuckDuckGo search")

    encoded_query = _urllib_parse.quote_plus(query)

    connector = _get_aiohttp_connector()
    async with _aiohttp.ClientSession(connector=connector) as session:
        async with session.post(
            "https://html.duckduckgo.com/html/",
            data=f"q={encoded_query}",
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            timeout=_aiohttp.ClientTimeout(total=15),
        ) as response:
            if not (200 <= response.status < 300):
                raise RuntimeError(f"DuckDuckGo returned status {response.status}")
            content = await response.text()

    if _is_duckduckgo_challenge_page(content):
        raise RuntimeError("DuckDuckGo returned a challenge page")

    # Parse organic results (skip ads which point to duckduckgo.com/y.js)
    links = re.findall(
        r'<a[^>]+class="[^"]*\bresult__a\b[^"]*"[^>]+href="([^"]+)"[^>]*>(.*?)</a>',
        content,
        re.DOTALL,
    )
    snippets = re.findall(
        r'class="result__snippet"[^>]*>(.*?)</(?:a|td|div|span)',
        content,
        re.DOTALL,
    )

    results: list[dict[str, str]] = []
    for index, (raw_url, raw_title) in enumerate(links):
        url = _normalize_search_url(raw_url, "https://duckduckgo.com")
        if not url or _url_matches_domain(url, "duckduckgo.com"):
            continue

        raw_snippet = snippets[index] if index < len(snippets) else ""
        title = _clean_search_text(raw_title)
        snippet = _clean_search_text(raw_snippet)

        if allowed_domains and not any(
            _url_matches_domain(url, d) for d in allowed_domains
        ):
            continue
        if blocked_domains and any(
            _url_matches_domain(url, d) for d in blocked_domains
        ):
            continue

        results.append({"title": title, "url": url, "snippet": snippet})
        if len(results) >= num_results:
            break

    return results


async def _search_bing_rss(
    query: str,
    num_results: int = 8,
    allowed_domains: Optional[list[str]] = None,
    blocked_domains: Optional[list[str]] = None,
) -> list[dict[str, str]]:
    """Search Bing's RSS endpoint and return parsed organic results."""
    import xml.etree.ElementTree as _element_tree

    if not _WEB_DEPS_AVAILABLE:
        raise RuntimeError("aiohttp is required for Bing search")

    is_cjk_query = _contains_cjk(query)
    params = {
        "q": query,
        "format": "rss",
        "setlang": "zh-CN" if is_cjk_query else "en-US",
        "cc": "cn" if is_cjk_query else "us",
    }
    headers = {
        "Accept": "application/rss+xml, application/xml;q=0.9, text/xml;q=0.8",
        "Accept-Language": (
            "zh-CN,zh;q=0.9,en;q=0.8"
            if is_cjk_query
            else "en-US,en;q=0.9"
        ),
        "User-Agent": (
            "Mozilla/5.0 (X11; Linux x86_64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/120.0 Safari/537.36"
        ),
    }

    connector = _get_aiohttp_connector()
    async with _aiohttp.ClientSession(headers=headers, connector=connector) as session:
        async with session.get(
            "https://www.bing.com/search",
            params=params,
            timeout=_aiohttp.ClientTimeout(total=15),
        ) as response:
            if not (200 <= response.status < 300):
                raise RuntimeError(f"Bing returned status {response.status}")
            content = await response.text()

    try:
        root = _element_tree.fromstring(content)
    except _element_tree.ParseError as exc:
        raise RuntimeError("Bing returned invalid RSS") from exc

    results: list[dict[str, str]] = []
    for item in root.findall(".//item"):
        title = _clean_search_text(item.findtext("title") or "")
        url = _normalize_search_url(item.findtext("link") or "", "https://www.bing.com")
        snippet = _clean_search_text(item.findtext("description") or "")

        if not title or not url:
            continue
        if allowed_domains and not any(
            _url_matches_domain(url, d) for d in allowed_domains
        ):
            continue
        if blocked_domains and any(
            _url_matches_domain(url, d) for d in blocked_domains
        ):
            continue

        results.append({"title": title, "url": url, "snippet": snippet})
        if len(results) >= num_results:
            break

    return results


def _clean_search_text(value: str) -> str:
    """Strip markup and decode entities from search result text."""
    import html as _html
    import re

    without_comments = re.sub(r"<!--.*?-->", "", value, flags=re.DOTALL)
    without_tags = re.sub(r"<[^>]+>", "", without_comments)
    return " ".join(_html.unescape(without_tags).split())


def _contains_cjk(value: str) -> bool:
    return any(
        "\u4e00" <= char <= "\u9fff"
        or "\u3040" <= char <= "\u30ff"
        or "\uac00" <= char <= "\ud7af"
        for char in value
    )


def _is_duckduckgo_challenge_page(content: str) -> bool:
    lowered = content.lower()
    return (
        "anomaly.js" in lowered
        or 'id="challenge-form"' in lowered
        or "duckduckgo.com/anomaly" in lowered
    )


def _normalize_search_url(raw_url: str, base_url: str) -> str:
    """Decode search-provider redirect URLs and return an absolute URL."""
    import html as _html

    url = _html.unescape(raw_url.strip())
    if not url:
        return ""
    url = _urllib_parse.urljoin(base_url, url)
    parsed = _urllib_parse.urlparse(url)

    if _url_matches_domain(url, "duckduckgo.com") and parsed.path.startswith("/l/"):
        params = _urllib_parse.parse_qs(parsed.query)
        redirected = params.get("uddg", [""])[0]
        if redirected:
            return _urllib_parse.unquote(redirected)

    return url


def _url_matches_domain(url: str, domain: str) -> bool:
    """Return True if the URL's hostname is or is a subdomain of `domain`."""
    try:
        hostname = _urllib_parse.urlparse(url).hostname or ""
    except Exception:
        return False
    domain = domain.lower().lstrip("*").lstrip(".")
    hostname = hostname.lower()
    return hostname == domain or hostname.endswith(f".{domain}")
