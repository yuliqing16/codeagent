import importlib.util
from pathlib import Path


SCRIPT_PATH = Path(__file__).resolve().parents[1] / "third_cli" / "exa_search.py"


def load_script():
    spec = importlib.util.spec_from_file_location("exa_search_cli", SCRIPT_PATH)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_parse_mcp_response_supports_sse():
    script = load_script()
    body = (
        "event: message\n"
        'data: {"result":{"content":[{"type":"text","text":"search results"}]}}\n\n'
    )

    assert script.parse_mcp_response(body) == "search results"


def test_parse_mcp_response_supports_plain_json():
    script = load_script()
    body = '{"result":{"content":[{"type":"text","text":"plain results"}]}}'

    assert script.parse_mcp_response(body) == "plain results"


def test_cli_prints_search_results(capsys):
    script = load_script()

    def fake_search(query, *, num_results, context_max_characters, livecrawl, search_type, api_key):
        assert query == "Match法案是什么"
        assert num_results == 8
        assert context_max_characters == 20000
        assert livecrawl == "fallback"
        assert search_type == "auto"
        assert api_key is None
        return "Title: MATCH Act\nURL: https://example.com\nHighlights:\ncontent"

    assert script.main(["Match法案是什么"], search_func=fake_search) == 0
    captured = capsys.readouterr()
    assert "MATCH Act" in captured.out
    assert captured.err == ""
