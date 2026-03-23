import pytest
import tempfile
from pathlib import Path
from codeflow.tools.file_ops import FileReadTool, FileWriteTool


@pytest.mark.asyncio
async def test_file_read():
    with tempfile.NamedTemporaryFile(mode="w", delete=False, suffix=".txt") as f:
        f.write("hello world")
        f.flush()
        
        tool = FileReadTool()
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
        
        tool = FileWriteTool()
        result = await tool.execute(
            file_path=str(filepath),
            content="test content"
        )
        assert "Success" in result
        assert filepath.read_text() == "test content"
