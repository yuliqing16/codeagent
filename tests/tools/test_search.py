from pathlib import Path
import os

import pytest

from codeflow.tools.search import GlobTool, GrepTool


@pytest.mark.asyncio
async def test_glob_requires_workspace_boundary(tmp_path: Path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.py").write_text("print('x')")

    tool = GlobTool(workspace_root=workspace)
    result = await tool.execute(pattern="**/*.py", path=str(outside))

    assert "outside the workspace" in result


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
async def test_grep_requires_workspace_boundary(tmp_path: Path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.txt").write_text("token")

    tool = GrepTool(workspace_root=workspace)
    result = await tool.execute(pattern="token", path=str(outside))

    assert "outside the workspace" in result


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
