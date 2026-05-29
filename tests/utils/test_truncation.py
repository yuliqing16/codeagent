"""Tests for the token-budget-based truncation utilities."""

import pytest
from codeflow.utils.truncation import (
    DEFAULT_READ_TOKEN_BUDGET,
    MAX_READ_TOKEN_BUDGET,
    MIN_HEAD_LINES,
    MIN_TAIL_LINES,
    TruncationResult,
    count_tokens,
    format_truncation_marker,
    select_lines_with_token_budget,
)


# ---------------------------------------------------------------------------
# count_tokens
# ---------------------------------------------------------------------------


def test_count_tokens_returns_positive_for_nonempty():
    assert count_tokens("hello world") > 0


def test_count_tokens_zero_for_empty():
    assert count_tokens("") == 0


def test_count_tokens_approximate_ratio():
    # Rough check: 1 token ≈ 4 chars for typical English text
    text = "a" * 400
    tokens = count_tokens(text)
    assert 50 <= tokens <= 200  # generous range for cl100k_base


# ---------------------------------------------------------------------------
# select_lines_with_token_budget — small file fits entirely
# ---------------------------------------------------------------------------


def test_small_file_fits_entirely():
    lines = [(i, f"line {i}") for i in range(1, 11)]
    result = select_lines_with_token_budget(lines, token_budget=10_000)
    assert result.lines == lines
    assert result.truncated is False
    assert result.head_line_count == 10
    assert result.tail_line_count == 0
    assert result.skipped_line_start == 0
    assert result.skipped_line_end == 0


def test_empty_file():
    result = select_lines_with_token_budget([], token_budget=10_000)
    assert result.lines == []
    assert result.truncated is False
    assert result.total_lines == 0


# ---------------------------------------------------------------------------
# select_lines_with_token_budget — large file triggers middle truncation
# ---------------------------------------------------------------------------


def test_large_file_triggers_middle_truncation():
    # Create a file with 1000 lines of ~50 chars each → ~10k+ tokens
    lines = [(i, f"this is line number {i} with some padding text") for i in range(1, 1001)]
    # Use a small budget to force truncation
    result = select_lines_with_token_budget(lines, token_budget=500)
    assert result.truncated is True
    assert result.total_lines == 1000
    assert result.skipped_line_start > 0
    assert result.skipped_line_end > result.skipped_line_start
    # Should have both head and tail lines
    assert result.head_line_count > 0
    assert result.tail_line_count > 0
    # First line should be preserved
    assert result.lines[0][0] == 1
    # Last line should be preserved
    assert result.lines[-1][0] == 1000


def test_middle_truncation_preserves_line_numbers():
    lines = [(i, f"line {i}") for i in range(1, 201)]
    result = select_lines_with_token_budget(lines, token_budget=200)
    assert result.truncated is True
    # Head lines should have ascending line numbers
    head = result.lines[:result.head_line_count]
    for i in range(len(head) - 1):
        assert head[i][0] < head[i + 1][0]
    # Tail lines should also be ascending and start after skipped range
    tail = result.lines[result.head_line_count:]
    for i in range(len(tail) - 1):
        assert tail[i][0] < tail[i + 1][0]
    assert tail[0][0] > result.skipped_line_end


def test_min_head_and_tail_lines():
    # Even with a very small budget, we should keep MIN_HEAD_LINES and
    # MIN_TAIL_LINES if the file is long enough
    lines = [(i, f"line {i}") for i in range(1, 201)]
    result = select_lines_with_token_budget(lines, token_budget=100)
    if result.truncated:
        assert result.head_line_count >= MIN_HEAD_LINES or len(lines) <= MIN_HEAD_LINES
        assert result.tail_line_count >= MIN_TAIL_LINES or len(lines) <= MIN_TAIL_LINES


# ---------------------------------------------------------------------------
# select_lines_with_token_budget — offset/limit mode (no middle truncation)
# ---------------------------------------------------------------------------


def test_offset_mode_no_middle_truncation():
    lines = [(i, f"line {i}") for i in range(1, 101)]
    result = select_lines_with_token_budget(lines, token_budget=500, offset=50)
    assert result.truncated is False
    assert result.lines[0][0] == 50


def test_limit_mode_no_middle_truncation():
    lines = [(i, f"line {i}") for i in range(1, 101)]
    result = select_lines_with_token_budget(lines, token_budget=50_000, limit=10)
    assert result.truncated is False
    assert len(result.lines) == 10


def test_offset_and_limit_combined():
    lines = [(i, f"line {i}") for i in range(1, 101)]
    result = select_lines_with_token_budget(lines, token_budget=50_000, offset=20, limit=5)
    assert result.truncated is False
    assert len(result.lines) == 5
    assert result.lines[0][0] == 20
    assert result.lines[-1][0] == 24


def test_offset_beyond_file():
    lines = [(i, f"line {i}") for i in range(1, 11)]
    result = select_lines_with_token_budget(lines, token_budget=50_000, offset=100)
    assert result.lines == []


# ---------------------------------------------------------------------------
# format_truncation_marker
# ---------------------------------------------------------------------------


def test_format_truncation_marker():
    marker = format_truncation_marker(10, 90, 5000)
    assert "81 lines skipped" in marker
    assert "lines 10-90" in marker
    assert "5,000 total tokens" in marker


# ---------------------------------------------------------------------------
# TruncationResult dataclass
# ---------------------------------------------------------------------------


def test_truncation_result_defaults():
    result = TruncationResult(
        lines=[(1, "hello")],
        total_lines=1,
        total_tokens=5,
        truncated=False,
    )
    assert result.head_line_count == 0
    assert result.tail_line_count == 0
    assert result.skipped_line_start == 0
    assert result.skipped_line_end == 0
