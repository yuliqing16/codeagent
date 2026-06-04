import pytest
import tempfile
from pathlib import Path
from codeflow.tools.file_ops import FileReadTool, FileWriteTool, LSTool


def _extract_numbered_lines(lines: list[str]) -> list[str]:
    """Extract lines that follow the `<number>: <content>` pattern.

    This filters out metadata headers (`# File: ...`) and truncation
    markers that may also contain `: `.
    """
    result = []
    for ln in lines:
        if ln.startswith("# "):
            continue
        if ln.startswith("..."):
            continue
        # Must match "NUMBER: content" where NUMBER is digits
        colon_pos = ln.find(": ")
        if colon_pos > 0 and ln[:colon_pos].isdigit():
            result.append(ln)
    return result


@pytest.mark.asyncio
async def test_file_read():
    with tempfile.NamedTemporaryFile(mode="w", delete=False, suffix=".txt") as f:
        f.write("hello world")
        f.flush()
        
        tool = FileReadTool(workspace_root=Path(f.name).parent)
        result = await tool.execute(file_path=f.name)
        # Result includes metadata header and line numbers
        assert "hello world" in result
        assert result.splitlines()[0].startswith("# File:")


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
async def test_file_read_accepts_relative_path_inside_workspace(tmp_path: Path):
    file_path = tmp_path / "test.txt"
    file_path.write_text("hello")

    tool = FileReadTool(workspace_root=tmp_path)
    result = await tool.execute(file_path="test.txt")

    assert "hello" in result
    # Header should show relative path
    assert "test.txt" in result.splitlines()[0]


@pytest.mark.asyncio
async def test_file_read_allows_read_only_access_outside_workspace(tmp_path: Path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    outside = tmp_path / "outside.txt"
    outside.write_text("secret")

    tool = FileReadTool(workspace_root=workspace)
    result = await tool.execute(file_path=str(outside.resolve()))

    assert "secret" in result


@pytest.mark.asyncio
async def test_file_read_uses_one_based_offset_and_original_line_numbers(tmp_path: Path):
    file_path = tmp_path / "lines.txt"
    file_path.write_text("a\nb\nc\nd\n")

    tool = FileReadTool(workspace_root=tmp_path)
    result = await tool.execute(file_path=str(file_path), offset=3, limit=2)

    # Result now includes a header line, so check content lines only
    content_lines = _extract_numbered_lines(result.splitlines())
    assert content_lines == ["3: c", "4: d"]


@pytest.mark.asyncio
async def test_file_read_triggers_project_context_loader(tmp_path: Path):
    file_path = tmp_path / "src" / "feature" / "module.py"
    file_path.parent.mkdir(parents=True)
    file_path.write_text("print('x')\n")
    loaded_paths: list[Path] = []

    tool = FileReadTool(
        workspace_root=tmp_path,
        project_context_loader=loaded_paths.append,
    )
    result = await tool.execute(file_path=str(file_path))

    assert "print" in result
    assert loaded_paths == [file_path.resolve()]
    # Header should show relative path from workspace root
    header = result.splitlines()[0]
    assert "src/feature/module.py" in header


@pytest.mark.asyncio
async def test_file_write_allows_existing_file_without_prior_read_by_default(tmp_path: Path):
    file_path = tmp_path / "existing.txt"
    file_path.write_text("old")

    tool = FileWriteTool(workspace_root=tmp_path)
    result = await tool.execute(file_path=str(file_path), content="new")

    assert "Success" in result
    assert file_path.read_text() == "new"


@pytest.mark.asyncio
async def test_file_write_strict_mode_rejects_unread_existing_file(tmp_path: Path):
    file_path = tmp_path / "existing.txt"
    file_path.write_text("old")

    tool = FileWriteTool(workspace_root=tmp_path, security_level="strict")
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
async def test_file_write_triggers_project_context_loader(tmp_path: Path):
    file_path = tmp_path / "src" / "feature" / "created.py"
    loaded_paths: list[Path] = []

    tool = FileWriteTool(
        workspace_root=tmp_path,
        project_context_loader=loaded_paths.append,
    )
    result = await tool.execute(file_path=str(file_path), content="x = 1\n")

    assert "Success" in result
    assert loaded_paths == [file_path.resolve()]


@pytest.mark.asyncio
async def test_ls_accepts_relative_paths(tmp_path: Path):
    (tmp_path / "keep.txt").write_text("x")
    tool = LSTool(workspace_root=tmp_path)

    result = await tool.execute(path=".")

    assert "keep.txt" in result


@pytest.mark.asyncio
async def test_ls_lists_without_emoji_and_respects_ignore(tmp_path: Path):
    (tmp_path / "keep.txt").write_text("x")
    (tmp_path / "skip.log").write_text("y")
    (tmp_path / "folder").mkdir()

    tool = LSTool(workspace_root=tmp_path)
    result = await tool.execute(path=str(tmp_path), ignore=["*.log", "home"])

    assert result.splitlines() == ["folder/", "keep.txt"]


# ──────────────────────────────────────────────────────────
# EditTool tests
# ──────────────────────────────────────────────────────────

import pytest as _pytest


@_pytest.mark.asyncio
async def test_edit_replaces_unique_string(tmp_path: Path):
    from codeflow.tools.file_ops import EditTool, FileReadTool

    file_path = tmp_path / "code.py"
    file_path.write_text("def foo():\n    return 1\n")

    read = FileReadTool(workspace_root=tmp_path)
    edit = EditTool(workspace_root=tmp_path, read_tracker=read.read_tracker)
    await read.execute(file_path=str(file_path))

    result = await edit.execute(
        file_path=str(file_path),
        old_string="return 1",
        new_string="return 2",
    )
    assert "Success" in result or "Edited" in result
    assert file_path.read_text() == "def foo():\n    return 2\n"


@_pytest.mark.asyncio
async def test_edit_allows_without_prior_read_by_default(tmp_path: Path):
    from codeflow.tools.file_ops import EditTool

    file_path = tmp_path / "code.py"
    file_path.write_text("hello")

    edit = EditTool(workspace_root=tmp_path)
    result = await edit.execute(
        file_path=str(file_path),
        old_string="hello",
        new_string="hi",
    )
    assert "Success" in result or "Edited" in result
    assert file_path.read_text() == "hi"


@_pytest.mark.asyncio
async def test_edit_strict_mode_requires_prior_read(tmp_path: Path):
    from codeflow.tools.file_ops import EditTool

    file_path = tmp_path / "code.py"
    file_path.write_text("hello")

    edit = EditTool(workspace_root=tmp_path, security_level="strict")
    result = await edit.execute(
        file_path=str(file_path),
        old_string="hello",
        new_string="hi",
    )
    assert "Read tool first" in result
    assert file_path.read_text() == "hello"


@_pytest.mark.asyncio
async def test_edit_rejects_ambiguous_match(tmp_path: Path):
    from codeflow.tools.file_ops import EditTool, FileReadTool

    file_path = tmp_path / "code.py"
    file_path.write_text("x = 1\nx = 1\n")

    read = FileReadTool(workspace_root=tmp_path)
    edit = EditTool(workspace_root=tmp_path, read_tracker=read.read_tracker)
    await read.execute(file_path=str(file_path))

    result = await edit.execute(
        file_path=str(file_path),
        old_string="x = 1",
        new_string="x = 2",
    )
    assert "appears" in result or "multiple" in result.lower()
    assert file_path.read_text() == "x = 1\nx = 1\n"


@_pytest.mark.asyncio
async def test_edit_replace_all(tmp_path: Path):
    from codeflow.tools.file_ops import EditTool, FileReadTool

    file_path = tmp_path / "code.py"
    file_path.write_text("x = 1\nx = 1\n")

    read = FileReadTool(workspace_root=tmp_path)
    edit = EditTool(workspace_root=tmp_path, read_tracker=read.read_tracker)
    await read.execute(file_path=str(file_path))

    result = await edit.execute(
        file_path=str(file_path),
        old_string="x = 1",
        new_string="x = 2",
        replace_all=True,
    )
    assert "Success" in result or "Edited" in result
    assert file_path.read_text() == "x = 2\nx = 2\n"


@_pytest.mark.asyncio
async def test_edit_old_string_not_found(tmp_path: Path):
    from codeflow.tools.file_ops import EditTool, FileReadTool

    file_path = tmp_path / "code.py"
    file_path.write_text("hello\n")

    read = FileReadTool(workspace_root=tmp_path)
    edit = EditTool(workspace_root=tmp_path, read_tracker=read.read_tracker)
    await read.execute(file_path=str(file_path))

    result = await edit.execute(
        file_path=str(file_path),
        old_string="not there",
        new_string="x",
    )
    assert "not found" in result.lower()


@_pytest.mark.asyncio
async def test_edit_no_op_rejected(tmp_path: Path):
    from codeflow.tools.file_ops import EditTool, FileReadTool

    file_path = tmp_path / "code.py"
    file_path.write_text("hello\n")

    read = FileReadTool(workspace_root=tmp_path)
    edit = EditTool(workspace_root=tmp_path, read_tracker=read.read_tracker)
    await read.execute(file_path=str(file_path))

    result = await edit.execute(
        file_path=str(file_path),
        old_string="hello",
        new_string="hello",
    )
    assert "must differ" in result.lower() or "no-op" in result.lower()


@_pytest.mark.asyncio
async def test_multi_edit_applies_in_order(tmp_path: Path):
    from codeflow.tools.file_ops import MultiEditTool, FileReadTool

    file_path = tmp_path / "code.py"
    file_path.write_text("a\nb\nc\n")

    read = FileReadTool(workspace_root=tmp_path)
    multi = MultiEditTool(workspace_root=tmp_path, read_tracker=read.read_tracker)
    await read.execute(file_path=str(file_path))

    result = await multi.execute(
        file_path=str(file_path),
        edits=[
            {"old_string": "a", "new_string": "A"},
            {"old_string": "b", "new_string": "B"},
        ],
    )
    assert "Success" in result or "Edited" in result
    assert file_path.read_text() == "A\nB\nc\n"


@_pytest.mark.asyncio
async def test_multi_edit_atomic_on_failure(tmp_path: Path):
    from codeflow.tools.file_ops import MultiEditTool, FileReadTool

    file_path = tmp_path / "code.py"
    file_path.write_text("a\nb\nc\n")

    read = FileReadTool(workspace_root=tmp_path)
    multi = MultiEditTool(workspace_root=tmp_path, read_tracker=read.read_tracker)
    await read.execute(file_path=str(file_path))

    result = await multi.execute(
        file_path=str(file_path),
        edits=[
            {"old_string": "a", "new_string": "A"},
            {"old_string": "missing", "new_string": "X"},
        ],
    )
    assert "Error" in result or "not found" in result.lower()
    assert file_path.read_text() == "a\nb\nc\n"  # unchanged


# ──────────────────────────────────────────────────────────
# Read large-file safety
# ──────────────────────────────────────────────────────────


@_pytest.mark.asyncio
async def test_read_default_uses_token_budget(tmp_path: Path):
    """Read tool now uses token budget instead of fixed 2000-line limit."""
    from codeflow.tools.file_ops import FileReadTool

    file_path = tmp_path / "big.txt"
    file_path.write_text("\n".join(str(i) for i in range(5000)) + "\n")

    tool = FileReadTool(workspace_root=tmp_path)
    result = await tool.execute(file_path=str(file_path))
    lines = result.splitlines()

    # Should have a metadata header
    assert lines[0].startswith("# File:")
    assert "Lines: 5000" in lines[0]
    assert "Tokens:" in lines[0]

    # With default 10k token budget, the file may be truncated or fit entirely.
    # What matters is that we get significantly more than the old 2000-line
    # cap AND that the first/last lines are preserved.
    numbered = _extract_numbered_lines(lines)
    assert len(numbered) > 2000  # more than old fixed limit
    assert numbered[0] == "1: 0"
    # Last line should be preserved (either directly or via tail)
    assert any(ln.startswith("5000:") for ln in numbered)


@_pytest.mark.asyncio
async def test_read_middle_truncation_for_large_file(tmp_path: Path):
    """Large file exceeding token budget gets middle-truncated."""
    from codeflow.tools.file_ops import FileReadTool

    file_path = tmp_path / "huge.py"
    # Each line is ~80 chars, so ~20 tokens per line.
    # 1000 lines = ~20k tokens > 5k budget → truncation.
    file_path.write_text("\n".join(
        f"# This is line number {i:04d} with some content to make it longer"
        for i in range(1000)
    ) + "\n")

    tool = FileReadTool(workspace_root=tmp_path)
    result = await tool.execute(file_path=str(file_path), token_budget=5000)

    assert "[truncated]" in result
    assert "lines skipped" in result
    # First and last line should be preserved
    assert "1: " in result
    assert "1000: " in result


@_pytest.mark.asyncio
async def test_read_explicit_offset_limit_no_truncation(tmp_path: Path):
    """offset/limit mode returns contiguous slice without middle truncation."""
    from codeflow.tools.file_ops import FileReadTool

    file_path = tmp_path / "lines.txt"
    file_path.write_text("a\nb\nc\nd\n")

    tool = FileReadTool(workspace_root=tmp_path)
    result = await tool.execute(file_path=str(file_path), offset=3, limit=2)

    # Should still include header
    assert result.splitlines()[0].startswith("# File:")
    # But the content lines should be 3: c and 4: d
    content_lines = _extract_numbered_lines(result.splitlines())
    assert content_lines == ["3: c", "4: d"]


@_pytest.mark.asyncio
async def test_read_detects_binary_file(tmp_path: Path):
    from codeflow.tools.file_ops import FileReadTool

    file_path = tmp_path / "data.bin"
    file_path.write_bytes(b"\x00\x01\x02\x03binary\x00\xff")

    tool = FileReadTool(workspace_root=tmp_path)
    result = await tool.execute(file_path=str(file_path))
    assert "binary" in result.lower()


# ──────────────────────────────────────────────────────────
# Write mtime guard
# ──────────────────────────────────────────────────────────


@_pytest.mark.asyncio
async def test_write_allows_external_modification_by_default(tmp_path: Path):
    from codeflow.tools.file_ops import FileReadTool, FileWriteTool
    import os
    import time

    file_path = tmp_path / "f.txt"
    file_path.write_text("v1")

    read = FileReadTool(workspace_root=tmp_path)
    write = FileWriteTool(
        workspace_root=tmp_path,
        read_tracker=read.read_tracker,
        read_mtimes=read.read_mtimes,
    )
    await read.execute(file_path=str(file_path))

    # external modification with newer mtime
    time.sleep(0.01)
    file_path.write_text("v2 external")
    new_time = time.time() + 5
    os.utime(file_path, (new_time, new_time))

    result = await write.execute(file_path=str(file_path), content="v3 from agent")
    assert "Success" in result
    assert file_path.read_text() == "v3 from agent"


@_pytest.mark.asyncio
async def test_write_strict_mode_detects_external_modification(tmp_path: Path):
    from codeflow.tools.file_ops import FileReadTool, FileWriteTool
    import os
    import time

    file_path = tmp_path / "f.txt"
    file_path.write_text("v1")

    read = FileReadTool(workspace_root=tmp_path)
    write = FileWriteTool(
        workspace_root=tmp_path,
        read_tracker=read.read_tracker,
        read_mtimes=read.read_mtimes,
        security_level="strict",
    )
    await read.execute(file_path=str(file_path))

    time.sleep(0.01)
    file_path.write_text("v2 external")
    new_time = time.time() + 5
    os.utime(file_path, (new_time, new_time))

    result = await write.execute(file_path=str(file_path), content="v3 from agent")
    assert "modified" in result.lower() or "external" in result.lower()
    assert file_path.read_text() == "v2 external"


@_pytest.mark.asyncio
async def test_diff_shows_workspace_changes(tmp_path: Path):
    from codeflow.tools.file_ops import BaselineTracker, DiffTool, FileReadTool, EditTool

    file_path = tmp_path / "code.py"
    file_path.write_text("x = 1\n")
    baseline = BaselineTracker()
    read = FileReadTool(workspace_root=tmp_path, baseline=baseline)
    edit = EditTool(workspace_root=tmp_path, read_tracker=read.read_tracker, baseline=baseline)
    diff = DiffTool(workspace_root=tmp_path, baseline=baseline)

    await read.execute(file_path=str(file_path))
    await edit.execute(file_path=str(file_path), old_string="x = 1", new_string="x = 2")
    result = await diff.execute(file_path=str(file_path))

    assert "--- baseline/code.py" in result
    assert "+++ current/code.py" in result
    assert "-x = 1" in result
    assert "+x = 2" in result


@_pytest.mark.asyncio
async def test_revert_own_changes_restores_snapshot(tmp_path: Path):
    from codeflow.tools.file_ops import BaselineTracker, EditTool, FileReadTool, RevertTool

    file_path = tmp_path / "code.py"
    file_path.write_text("x = 1\n")
    baseline = BaselineTracker()
    read = FileReadTool(workspace_root=tmp_path, baseline=baseline)
    edit = EditTool(workspace_root=tmp_path, read_tracker=read.read_tracker, baseline=baseline)
    revert = RevertTool(workspace_root=tmp_path, baseline=baseline)

    await read.execute(file_path=str(file_path))
    await edit.execute(file_path=str(file_path), old_string="x = 1", new_string="x = 2")
    result = await revert.execute(file_path=str(file_path))

    assert "Reverted" in result
    assert file_path.read_text() == "x = 1\n"


@_pytest.mark.asyncio
async def test_patch_apply_applies_unified_diff(tmp_path: Path):
    from codeflow.tools.file_ops import PatchApplyTool

    file_path = tmp_path / "code.py"
    file_path.write_text("x = 1\n")
    patch = """--- a/code.py
+++ b/code.py
@@ -1 +1 @@
-x = 1
+x = 2
"""
    tool = PatchApplyTool(workspace_root=tmp_path)

    result = await tool.execute(patch=patch)

    assert "Applied patch" in result
    assert file_path.read_text() == "x = 2\n"


@_pytest.mark.asyncio
async def test_patch_apply_respects_no_newline_marker(tmp_path: Path):
    from codeflow.tools.file_ops import PatchApplyTool

    file_path = tmp_path / "code.py"
    file_path.write_text("x = 1", encoding="utf-8")
    patch = """--- a/code.py
+++ b/code.py
@@ -1 +1 @@
-x = 1
+x = 2
\\ No newline at end of file
"""
    tool = PatchApplyTool(workspace_root=tmp_path)

    result = await tool.execute(patch=patch)

    assert "Applied patch" in result
    assert file_path.read_text(encoding="utf-8") == "x = 2"


def test_file_tools_default_baselines_are_instance_scoped(tmp_path: Path):
    from codeflow.tools.file_ops import FileReadTool, get_file_change_status

    file_path = tmp_path / "code.py"
    file_path.write_text("x = 1\n", encoding="utf-8")

    first = FileReadTool(workspace_root=tmp_path)
    second = FileReadTool(workspace_root=tmp_path)

    assert first.baseline is not second.baseline
    assert get_file_change_status(file_path) == "untracked"


# ──────────────────────────────────────────────────────────
# ReadBatchTool tests
# ──────────────────────────────────────────────────────────


@_pytest.mark.asyncio
async def test_read_batch_reads_multiple_files(tmp_path: Path):
    from codeflow.tools.file_ops import ReadBatchTool

    (tmp_path / "a.txt").write_text("hello from a")
    (tmp_path / "b.txt").write_text("hello from b")

    tool = ReadBatchTool(workspace_root=tmp_path)
    result = await tool.execute(file_paths=["a.txt", "b.txt"])

    assert "hello from a" in result
    assert "hello from b" in result
    # Should have two file sections separated by ---
    assert "---" in result


@_pytest.mark.asyncio
async def test_read_batch_empty_paths_rejected():
    from codeflow.tools.file_ops import ReadBatchTool

    tool = ReadBatchTool()
    result = await tool.execute(file_paths=[])

    assert "Error" in result


@_pytest.mark.asyncio
async def test_read_batch_handles_missing_file(tmp_path: Path):
    from codeflow.tools.file_ops import ReadBatchTool

    (tmp_path / "exists.txt").write_text("I exist")

    tool = ReadBatchTool(workspace_root=tmp_path)
    result = await tool.execute(file_paths=["exists.txt", "missing.txt"])

    assert "I exist" in result
    assert "Error" in result  # missing.txt should produce an error section
