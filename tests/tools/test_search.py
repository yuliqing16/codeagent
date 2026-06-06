from pathlib import Path
import os

import pytest

from codeflow.tools.search import GlobTool, GrepTool


@pytest.mark.asyncio
async def test_glob_allows_read_only_search_outside_workspace(tmp_path: Path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.py").write_text("print('x')")

    tool = GlobTool(workspace_root=workspace)
    result = await tool.execute(pattern="**/*.py", path=str(outside))

    assert "secret.py" in result


@pytest.mark.asyncio
async def test_glob_returns_paths_sorted_by_mtime(tmp_path: Path):
    older = tmp_path / "older.py"
    newer = tmp_path / "newer.py"
    older.write_text("old")
    newer.write_text("new")
    os.utime(older, (1, 1))
    os.utime(newer, (2, 2))

    tool = GlobTool(workspace_root=tmp_path)
    result = await tool.execute(pattern="*.py", path=str(tmp_path))

    assert result.splitlines() == [str(newer), str(older)]


@pytest.mark.asyncio
async def test_glob_accepts_relative_path_inside_workspace(tmp_path: Path):
    src = tmp_path / "src"
    src.mkdir()
    match = src / "app.py"
    match.write_text("print('x')\n")

    tool = GlobTool(workspace_root=tmp_path)
    result = await tool.execute(pattern="*.py", path="src")

    assert result.splitlines() == [str(match.resolve())]


@pytest.mark.asyncio
async def test_grep_allows_read_only_search_outside_workspace(tmp_path: Path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.txt").write_text("token")

    tool = GrepTool(workspace_root=workspace)
    result = await tool.execute(pattern="token", path=str(outside))

    assert "secret.txt" in result


@pytest.mark.asyncio
async def test_grep_content_mode_includes_absolute_path_and_line_numbers(tmp_path: Path):
    file_path = tmp_path / "notes.txt"
    file_path.write_text("alpha\nbeta token\ngamma\n")

    tool = GrepTool(workspace_root=tmp_path)
    result = await tool.execute(
        pattern="token",
        path=str(tmp_path),
        output_mode="content",
        line_numbers=True,
    )

    assert result.splitlines() == [f"{file_path}:2:beta token"]


@pytest.mark.asyncio
async def test_grep_count_mode_reports_match_counts(tmp_path: Path):
    file_path = tmp_path / "notes.txt"
    file_path.write_text("token\nnope\ntoken\n")

    tool = GrepTool(workspace_root=tmp_path)
    result = await tool.execute(pattern="token", path=str(tmp_path), output_mode="count")

    assert result.splitlines() == [f"{file_path}:2"]


@pytest.mark.asyncio
async def test_grep_accepts_relative_path_inside_workspace(tmp_path: Path):
    src = tmp_path / "src"
    src.mkdir()
    file_path = src / "notes.txt"
    file_path.write_text("token\n")

    tool = GrepTool(workspace_root=tmp_path)
    result = await tool.execute(pattern="token", path="src")

    assert result.splitlines() == [str(file_path.resolve())]


# ──────────────────────────────────────────────────────────
# WebFetchTool cache + WebSearchTool domain filtering
# ──────────────────────────────────────────────────────────

import pytest as _pytest


@_pytest.mark.asyncio
async def test_web_fetch_cache_returns_cached_on_second_call():
    from codeflow.tools.web import WebFetchTool
    import unittest.mock as _mock

    call_count = {"n": 0}

    class _Resp:
        status = 200
        async def text(self): return "<html><body>hello world</body></html>"
        async def __aenter__(self): return self
        async def __aexit__(self, *a): pass

    class _Session:
        def get(self, *a, **kw):
            call_count["n"] += 1
            return _Resp()
        async def __aenter__(self): return self
        async def __aexit__(self, *a): pass

    tool = WebFetchTool(cache_ttl_seconds=60)
    fake_aiohttp = _mock.MagicMock()
    fake_aiohttp.ClientSession.return_value = _Session()
    fake_aiohttp.ClientTimeout = type("T", (), {"__init__": lambda s, **kw: None})
    with _mock.patch("codeflow.tools.web._aiohttp", fake_aiohttp), \
         _mock.patch("codeflow.tools.web._WEB_DEPS_AVAILABLE", True), \
         _mock.patch("codeflow.tools.web._html2text", lambda c: c):
        r1 = await tool.execute(url="https://example.com/page")
        r2 = await tool.execute(url="https://example.com/page")

    assert "hello world" in r1
    assert r1 == r2
    assert call_count["n"] == 1


@_pytest.mark.asyncio
async def test_web_fetch_cache_expired_refetches():
    from codeflow.tools.web import WebFetchTool
    import unittest.mock as _mock
    import time

    call_count = {"n": 0}

    class _Resp:
        status = 200
        async def text(self): return "<p>content</p>"
        async def __aenter__(self): return self
        async def __aexit__(self, *a): pass

    class _Session:
        def get(self, *a, **kw):
            call_count["n"] += 1
            return _Resp()
        async def __aenter__(self): return self
        async def __aexit__(self, *a): pass

    tool = WebFetchTool(cache_ttl_seconds=0)
    fake_aiohttp = _mock.MagicMock()
    fake_aiohttp.ClientSession.return_value = _Session()
    fake_aiohttp.ClientTimeout = type("T", (), {"__init__": lambda s, **kw: None})
    with _mock.patch("codeflow.tools.web._aiohttp", fake_aiohttp), \
         _mock.patch("codeflow.tools.web._WEB_DEPS_AVAILABLE", True), \
         _mock.patch("codeflow.tools.web._html2text", lambda c: c):
        await tool.execute(url="https://example.com/p2")
        time.sleep(0.01)
        await tool.execute(url="https://example.com/p2")

    assert call_count["n"] == 2


@_pytest.mark.asyncio
async def test_web_search_filters_allowed_domains():
    from codeflow.tools.web import WebSearchTool
    import os

    os.environ["GOOGLE_SEARCH_API_KEY"] = "fake"
    os.environ["GOOGLE_SEARCH_ENGINE_ID"] = "fake"

    import aiohttp

    class MockResponse:
        status = 200
        async def json(self):
            return {
                "items": [
                    {"title": "Good", "link": "https://allowed.com/a", "snippet": "ok"},
                    {"title": "Bad",  "link": "https://other.com/b",   "snippet": "no"},
                ]
            }
        async def __aenter__(self): return self
        async def __aexit__(self, *a): pass

    class MockSession:
        def get(self, *a, **kw): return MockResponse()
        async def __aenter__(self): return self
        async def __aexit__(self, *a): pass

    import unittest.mock as _mock
    tool = WebSearchTool()
    fake_aiohttp = _mock.MagicMock()
    fake_aiohttp.ClientSession.return_value = MockSession()
    fake_aiohttp.ClientTimeout = type("T", (), {"__init__": lambda s, **kw: None})
    with _mock.patch("codeflow.tools.web._aiohttp", fake_aiohttp), \
         _mock.patch("codeflow.tools.web._WEB_DEPS_AVAILABLE", True):
        result = await tool.execute(query="test", allowed_domains=["allowed.com"])

    assert "allowed.com" in result
    assert "other.com" not in result

    del os.environ["GOOGLE_SEARCH_API_KEY"]
    del os.environ["GOOGLE_SEARCH_ENGINE_ID"]


@_pytest.mark.asyncio
async def test_web_search_filters_blocked_domains():
    from codeflow.tools.web import WebSearchTool
    import os

    os.environ["GOOGLE_SEARCH_API_KEY"] = "fake"
    os.environ["GOOGLE_SEARCH_ENGINE_ID"] = "fake"

    import unittest.mock as _mock

    class MockResponse:
        status = 200
        async def json(self):
            return {
                "items": [
                    {"title": "A", "link": "https://good.com/x", "snippet": "fine"},
                    {"title": "B", "link": "https://bad.com/y",  "snippet": "nope"},
                ]
            }
        async def __aenter__(self): return self
        async def __aexit__(self, *a): pass

    class MockSession:
        def get(self, *a, **kw): return MockResponse()
        async def __aenter__(self): return self
        async def __aexit__(self, *a): pass

    tool = WebSearchTool()
    fake_aiohttp = _mock.MagicMock()
    fake_aiohttp.ClientSession.return_value = MockSession()
    fake_aiohttp.ClientTimeout = type("T", (), {"__init__": lambda s, **kw: None})
    with _mock.patch("codeflow.tools.web._aiohttp", fake_aiohttp), \
         _mock.patch("codeflow.tools.web._WEB_DEPS_AVAILABLE", True):
        result = await tool.execute(query="test", blocked_domains=["bad.com"])

    assert "good.com" in result
    assert "bad.com" not in result


@_pytest.mark.asyncio
async def test_web_fetch_accepts_202_status():
    from codeflow.tools.web import WebFetchTool
    import unittest.mock as _mock

    class _Resp:
        status = 202
        async def text(self): return "<html><body>accepted</body></html>"
        async def __aenter__(self): return self
        async def __aexit__(self, *a): pass

    class _Session:
        def get(self, *a, **kw): return _Resp()
        async def __aenter__(self): return self
        async def __aexit__(self, *a): pass

    tool = WebFetchTool(cache_ttl_seconds=60)
    fake_aiohttp = _mock.MagicMock()
    fake_aiohttp.ClientSession.return_value = _Session()
    fake_aiohttp.ClientTimeout = type("T", (), {"__init__": lambda s, **kw: None})
    with _mock.patch("codeflow.tools.web._aiohttp", fake_aiohttp), \
         _mock.patch("codeflow.tools.web._WEB_DEPS_AVAILABLE", True), \
         _mock.patch("codeflow.tools.web._html2text", lambda c: c):
        result = await tool.execute(url="https://example.com/async-job")

    assert "accepted" in result
    assert "Error" not in result


@_pytest.mark.asyncio
async def test_web_search_google_accepts_202_status():
    from codeflow.tools.web import WebSearchTool
    import os

    os.environ["GOOGLE_SEARCH_API_KEY"] = "fake"
    os.environ["GOOGLE_SEARCH_ENGINE_ID"] = "fake"

    import unittest.mock as _mock

    class MockResponse:
        status = 202
        async def json(self):
            return {
                "items": [
                    {"title": "Result", "link": "https://example.com/r", "snippet": "ok"},
                ]
            }
        async def __aenter__(self): return self
        async def __aexit__(self, *a): pass

    class MockSession:
        def get(self, *a, **kw): return MockResponse()
        async def __aenter__(self): return self
        async def __aexit__(self, *a): pass

    tool = WebSearchTool()
    fake_aiohttp = _mock.MagicMock()
    fake_aiohttp.ClientSession.return_value = MockSession()
    fake_aiohttp.ClientTimeout = type("T", (), {"__init__": lambda s, **kw: None})
    with _mock.patch("codeflow.tools.web._aiohttp", fake_aiohttp), \
         _mock.patch("codeflow.tools.web._WEB_DEPS_AVAILABLE", True):
        result = await tool.execute(query="test")

    assert "example.com" in result
    assert "Error" not in result

    del os.environ["GOOGLE_SEARCH_API_KEY"]
    del os.environ["GOOGLE_SEARCH_ENGINE_ID"]


@_pytest.mark.asyncio
async def test_web_search_uses_exa_mcp_before_google():
    from codeflow.tools.web import WebSearchTool
    import os
    import unittest.mock as _mock

    os.environ["GOOGLE_SEARCH_API_KEY"] = "fake"
    os.environ["GOOGLE_SEARCH_ENGINE_ID"] = "fake"

    exa_payload = (
        'event: message\n'
        'data: {"result":{"content":[{"type":"text","text":"Title: MATCH Act DUV\\n'
        'URL: https://semisource.example/match-act\\n'
        'Highlights:\\nDUV lithography export controls"}]}}\n\n'
    )

    class MockExaResponse:
        status = 200
        async def text(self): return exa_payload
        async def __aenter__(self): return self
        async def __aexit__(self, *a): pass

    class MockGoogleResponse:
        status = 200
        async def json(self):
            return {
                "items": [
                    {
                        "title": "Google fallback",
                        "link": "https://google.example/r",
                        "snippet": "fallback",
                    },
                ]
            }
        async def __aenter__(self): return self
        async def __aexit__(self, *a): pass

    class MockSession:
        def post(self, *a, **kw): return MockExaResponse()
        def get(self, *a, **kw): return MockGoogleResponse()
        async def __aenter__(self): return self
        async def __aexit__(self, *a): pass

    tool = WebSearchTool()
    fake_aiohttp = _mock.MagicMock()
    fake_aiohttp.ClientSession.return_value = MockSession()
    fake_aiohttp.ClientTimeout = type("T", (), {"__init__": lambda s, **kw: None})

    try:
        with _mock.patch("codeflow.tools.web._aiohttp", fake_aiohttp), \
             _mock.patch("codeflow.tools.web._WEB_DEPS_AVAILABLE", True):
            result = await tool.execute(query="MATCH法案 光刻机")
    finally:
        del os.environ["GOOGLE_SEARCH_API_KEY"]
        del os.environ["GOOGLE_SEARCH_ENGINE_ID"]

    assert "MATCH Act DUV" in result
    assert "google.example" not in result


def test_parse_exa_mcp_sse_response():
    from codeflow.tools.web import _parse_exa_mcp_response

    body = (
        "event: message\n"
        'data: {"result":{"content":[{"type":"text","text":"search results"}]}}\n\n'
    )

    assert _parse_exa_mcp_response(body) == "search results"



# Minimal DDG HTML fixture matching the regex in _search_duckduckgo
_DDG_HTML = """
<a rel="nofollow" class="result__a" href="https://good.com/page1">Good Result</a>
<td class="result__snippet">A snippet from good.com</td>
<a rel="nofollow" class="result__a" href="https://bad.com/page1">Bad Result</a>
<td class="result__snippet">A snippet from bad.com</td>
<a rel="nofollow" class="result__a" href="https://also-good.com/page1">Also Good</a>
<td class="result__snippet">A snippet from also-good.com</td>
"""

_DDG_CHALLENGE_HTML = """
<html>
  <body>
    <form id="challenge-form" action="//duckduckgo.com/anomaly.js" method="POST">
      <input name="q" value="上海浦东天气" />
    </form>
  </body>
</html>
"""

_BING_RSS = """<?xml version="1.0" encoding="utf-8" ?>
<rss version="2.0">
  <channel>
    <item>
      <title>浦东新区天气预报</title>
      <link>https://www.weather.com.cn/weather/101020600.shtml</link>
      <description>浦东新区天气预报，及时准确发布中央气象台天气信息。</description>
    </item>
    <item>
      <title>Unrelated Result</title>
      <link>https://example.com/result</link>
      <description>This should be filtered out by allowed_domains.</description>
    </item>
  </channel>
</rss>
"""

@_pytest.mark.asyncio
async def test_web_search_duckduckgo_accepts_202_status():
    from codeflow.tools.web import WebSearchTool
    import unittest.mock as _mock

    class MockResponse:
        status = 202
        async def text(self): return _DDG_HTML
        async def __aenter__(self): return self
        async def __aexit__(self, *a): pass

    class MockSession:
        def post(self, *a, **kw): return MockResponse()
        async def __aenter__(self): return self
        async def __aexit__(self, *a): pass

    tool = WebSearchTool()
    fake_aiohttp = _mock.MagicMock()
    fake_aiohttp.ClientSession.return_value = MockSession()
    fake_aiohttp.ClientTimeout = type("T", (), {"__init__": lambda s, **kw: None})

    env = {k: os.environ.pop(k, None) for k in ("GOOGLE_SEARCH_API_KEY", "GOOGLE_SEARCH_ENGINE_ID")}
    try:
        with _mock.patch("codeflow.tools.web._aiohttp", fake_aiohttp), \
             _mock.patch("codeflow.tools.web._WEB_DEPS_AVAILABLE", True):
            result = await tool.execute(query="test query")
    finally:
        for k, v in env.items():
            if v is not None:
                os.environ[k] = v

    assert "good.com" in result
    assert "Error" not in result


@_pytest.mark.asyncio
async def test_web_search_duckduckgo_filters_blocked_domains():
    from codeflow.tools.web import WebSearchTool
    import unittest.mock as _mock

    class MockResponse:
        status = 200
        async def text(self): return _DDG_HTML
        async def __aenter__(self): return self
        async def __aexit__(self, *a): pass

    class MockSession:
        def post(self, *a, **kw): return MockResponse()
        async def __aenter__(self): return self
        async def __aexit__(self, *a): pass

    tool = WebSearchTool()
    fake_aiohttp = _mock.MagicMock()
    fake_aiohttp.ClientSession.return_value = MockSession()
    fake_aiohttp.ClientTimeout = type("T", (), {"__init__": lambda s, **kw: None})

    env = {k: os.environ.pop(k, None) for k in ("GOOGLE_SEARCH_API_KEY", "GOOGLE_SEARCH_ENGINE_ID")}
    try:
        with _mock.patch("codeflow.tools.web._aiohttp", fake_aiohttp), \
             _mock.patch("codeflow.tools.web._WEB_DEPS_AVAILABLE", True):
            result = await tool.execute(query="test", blocked_domains=["bad.com"])
    finally:
        for k, v in env.items():
            if v is not None:
                os.environ[k] = v

    assert "good.com" in result
    assert "bad.com" not in result


@_pytest.mark.asyncio
async def test_web_search_falls_back_to_bing_rss_when_duckduckgo_challenges():
    from codeflow.tools.web import WebSearchTool
    import unittest.mock as _mock

    class MockDuckDuckGoResponse:
        status = 202
        async def text(self): return _DDG_CHALLENGE_HTML
        async def __aenter__(self): return self
        async def __aexit__(self, *a): pass

    class MockBingResponse:
        status = 200
        async def text(self): return _BING_RSS
        async def __aenter__(self): return self
        async def __aexit__(self, *a): pass

    class MockSession:
        def post(self, *a, **kw): return MockDuckDuckGoResponse()
        def get(self, *a, **kw): return MockBingResponse()
        async def __aenter__(self): return self
        async def __aexit__(self, *a): pass

    tool = WebSearchTool()
    fake_aiohttp = _mock.MagicMock()
    fake_aiohttp.ClientSession.return_value = MockSession()
    fake_aiohttp.ClientTimeout = type("T", (), {"__init__": lambda s, **kw: None})

    env = {k: os.environ.pop(k, None) for k in ("GOOGLE_SEARCH_API_KEY", "GOOGLE_SEARCH_ENGINE_ID")}
    try:
        with _mock.patch("codeflow.tools.web._aiohttp", fake_aiohttp), \
             _mock.patch("codeflow.tools.web._WEB_DEPS_AVAILABLE", True):
            result = await tool.execute(
                query="上海浦东天气",
                allowed_domains=["weather.com.cn"],
            )
    finally:
        for k, v in env.items():
            if v is not None:
                os.environ[k] = v

    assert "浦东新区天气预报" in result
    assert "weather.com.cn" in result
    assert "example.com" not in result
