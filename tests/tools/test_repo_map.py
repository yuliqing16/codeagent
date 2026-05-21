from pathlib import Path

import pytest

from codeflow.tools.repo_map import RepoMapTool


@pytest.mark.asyncio
async def test_repo_map_lists_python_symbols(tmp_path: Path):
    module = tmp_path / "pkg" / "service.py"
    module.parent.mkdir()
    module.write_text(
        "class Service:\n"
        "    def run(self):\n"
        "        pass\n"
        "\n"
        "def helper():\n"
        "    return 1\n",
        encoding="utf-8",
    )

    result = await RepoMapTool(workspace_root=tmp_path).execute(path=str(tmp_path))

    assert "pkg/service.py:1 class Service" in result
    assert "pkg/service.py:2 method Service.run" in result
    assert "pkg/service.py:5 function helper" in result


@pytest.mark.asyncio
async def test_repo_map_filters_by_query(tmp_path: Path):
    module = tmp_path / "app.py"
    module.write_text("def alpha():\n    pass\n\ndef beta():\n    pass\n", encoding="utf-8")

    result = await RepoMapTool(workspace_root=tmp_path).execute(path=str(tmp_path), query="beta")

    assert "beta" in result
    assert "alpha" not in result
