from pathlib import Path

import pytest

from codeflow.tools.format import FormatTool


@pytest.mark.asyncio
async def test_format_tool_formats_python_file(tmp_path: Path):
    file_path = tmp_path / "messy.py"
    file_path.write_text("x=1\n", encoding="utf-8")

    result = await FormatTool(workspace_root=tmp_path).execute(file_path=str(file_path))

    assert "Formatted" in result
    assert file_path.read_text(encoding="utf-8") == "x = 1\n"


@pytest.mark.asyncio
async def test_format_tool_rejects_outside_workspace(tmp_path: Path):
    outside = tmp_path.parent / "outside.py"
    outside.write_text("x=1\n", encoding="utf-8")

    result = await FormatTool(workspace_root=tmp_path).execute(file_path=str(outside))

    assert "outside the workspace" in result
