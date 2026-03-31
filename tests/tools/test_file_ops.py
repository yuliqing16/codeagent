import pytest
import tempfile
from pathlib import Path
from codeflow.tools.file_ops import FileReadTool, FileWriteTool, LSTool


@pytest.mark.asyncio
async def test_file_read():
    with tempfile.NamedTemporaryFile(mode="w", delete=False, suffix=".txt") as f:
        f.write("hello world")
        f.flush()
        
        tool = FileReadTool(workspace_root=Path(f.name).parent)
        result = await tool.execute(file_path=f.name)
        # Result includes line numbers in cat -n format
        assert "hello world" in result


@pytest.mark.asyncio
async def test_file_read_not_found():
    tool = FileReadTool()
    result = await tool.execute(file_path="/nonexistent/path.txt")
    assert "Error" in result


@pytest.mark.asyncio
async def test_file_write():
    with tempfile.TemporaryDirectory() as tmpdir:
        filepath = Path(tmpdir) / "test.txt"
        
        tool = FileWriteTool(workspace_root=Path(tmpdir))
        result = await tool.execute(
            file_path=str(filepath),
            content="test content"
        )
        assert "Success" in result
        assert filepath.read_text() == "test content"


@pytest.mark.asyncio
async def test_file_read_requires_absolute_path(tmp_path: Path):
    file_path = tmp_path / "test.txt"
    file_path.write_text("hello")

    tool = FileReadTool(workspace_root=tmp_path)
    result = await tool.execute(file_path="test.txt")

    assert "absolute path" in result


@pytest.mark.asyncio
async def test_file_read_rejects_workspace_escape(tmp_path: Path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    outside = tmp_path / "outside.txt"
    outside.write_text("secret")

    tool = FileReadTool(workspace_root=workspace)
    result = await tool.execute(file_path=str(outside.resolve()))

    assert "outside the workspace" in result


@pytest.mark.asyncio
async def test_file_read_uses_one_based_offset_and_original_line_numbers(tmp_path: Path):
    file_path = tmp_path / "lines.txt"
    file_path.write_text("a\nb\nc\nd\n")

    tool = FileReadTool(workspace_root=tmp_path)
    result = await tool.execute(file_path=str(file_path), offset=3, limit=2)

    assert result.splitlines() == ["3: c", "4: d"]


@pytest.mark.asyncio
async def test_file_write_rejects_unread_existing_file(tmp_path: Path):
    file_path = tmp_path / "existing.txt"
    file_path.write_text("old")

    tool = FileWriteTool(workspace_root=tmp_path)
    result = await tool.execute(file_path=str(file_path), content="new")

    assert "Read tool first" in result
    assert file_path.read_text() == "old"


@pytest.mark.asyncio
async def test_file_write_allows_existing_file_after_read(tmp_path: Path):
    file_path = tmp_path / "existing.txt"
    file_path.write_text("old")

    read_tool = FileReadTool(workspace_root=tmp_path)
    write_tool = FileWriteTool(workspace_root=tmp_path, read_tracker=read_tool.read_tracker)

    await read_tool.execute(file_path=str(file_path))
    result = await write_tool.execute(file_path=str(file_path), content="new")

    assert "Success" in result
    assert file_path.read_text() == "new"


@pytest.mark.asyncio
async def test_ls_rejects_relative_paths(tmp_path: Path):
    tool = LSTool(workspace_root=tmp_path)

    result = await tool.execute(path=".")

    assert "absolute path" in result


@pytest.mark.asyncio
async def test_ls_lists_without_emoji_and_respects_ignore(tmp_path: Path):
    (tmp_path / "keep.txt").write_text("x")
    (tmp_path / "skip.log").write_text("y")
    (tmp_path / "folder").mkdir()

    tool = LSTool(workspace_root=tmp_path)
    result = await tool.execute(path=str(tmp_path), ignore=["*.log"])

    assert result.splitlines() == ["folder/", "keep.txt"]
