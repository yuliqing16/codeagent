"""Token-budget-based truncation utilities for file reads.

Design principles (informed by Codex CLI and Claude Code):

1. **Token budget over line limits**: Replacing the fixed 2000-line cap with a
   token budget gives much more precise control over context window usage.
   A 2000-line file of short statements and a 2000-line file of dense code
   consume wildly different numbers of tokens.

2. **Middle truncation**: When a file exceeds the budget, we preserve the
   head and tail of the file (imports, class definitions, and closing
   functions) while truncating the middle.  This is far more useful than
   tail-only truncation because it keeps the structural "skeleton" intact.

3. **Line-aligned truncation**: Unlike Codex's byte-level approach, we
   truncate at line boundaries so the output remains valid numbered-source
   format (`line_number: content`).

4. **Lazy tokenizer**: tiktoken is loaded on first use so that importing
   this module never blocks startup.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

# ---------------------------------------------------------------------------
# Lazy tiktoken encoder
# ---------------------------------------------------------------------------

_encoder = None


def _get_encoder():
    """Return the cl100k_base encoder, creating it lazily on first call."""
    global _encoder
    if _encoder is None:
        import tiktoken

        _encoder = tiktoken.get_encoding("cl100k_base")
    return _encoder


def count_tokens(text: str) -> int:
    """Count the number of tokens in *text* using cl100k_base."""
    return len(_get_encoder().encode(text))


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

# Default token budget for a single Read call.  This replaces the old
# DEFAULT_READ_LIMIT = 2000 lines.  10 000 tokens ≈ 30–40 KB of source
# code, enough for most files in a single call while leaving plenty of
# room in a 128 k context window.
DEFAULT_READ_TOKEN_BUDGET = 10_000

# Maximum token budget a caller may request explicitly.  Capped to prevent
# accidental context blowout.
MAX_READ_TOKEN_BUDGET = 50_000

# How many lines of context to show around the truncation marker so the
# model can see the boundary is "mid-file" rather than end-of-file.
TRUNCATION_CONTEXT_LINES = 2

# Minimum head / tail lines to always preserve regardless of token budget.
MIN_HEAD_LINES = 50
MIN_TAIL_LINES = 50


# ---------------------------------------------------------------------------
# Core truncation logic
# ---------------------------------------------------------------------------


@dataclass
class TruncationResult:
    """Result of a truncation operation."""

    lines: list[tuple[int, str]]
    """Selected (line_number, content) pairs."""

    total_lines: int
    """Total lines in the original file."""

    total_tokens: int
    """Approximate token count of the entire file."""

    truncated: bool
    """Whether the output was truncated."""

    head_line_count: int = 0
    """Number of head lines kept (before the truncation marker)."""

    tail_line_count: int = 0
    """Number of tail lines kept (after the truncation marker)."""

    skipped_line_start: int = 0
    """First line number that was skipped (1-based), 0 if no truncation."""

    skipped_line_end: int = 0
    """Last line number that was skipped (1-based), 0 if no truncation."""


def select_lines_with_token_budget(
    indexed_lines: list[tuple[int, str]],
    token_budget: int = DEFAULT_READ_TOKEN_BUDGET,
    *,
    offset: Optional[int] = None,
    limit: Optional[int] = None,
) -> TruncationResult:
    """Select lines from *indexed_lines* within *token_budget*.

    This is the central function that replaces the old fixed-line-limit
    logic.  When the file fits within budget, all lines are returned
    unchanged.  When it exceeds the budget, we apply **middle truncation**:
    keep the head and tail, drop the middle, and insert a marker.

    Parameters
    ----------
    indexed_lines:
        List of ``(1-based line number, line text)`` pairs.
    token_budget:
        Maximum approximate tokens the output may consume.
    offset:
        If provided, start reading from this 1-based line (no middle
        truncation – we just take a contiguous slice).
    limit:
        If provided, cap the number of lines returned (legacy compat).

    Returns
    -------
    TruncationResult
    """
    total_lines = len(indexed_lines)
    if total_lines == 0:
        return TruncationResult(
            lines=[],
            total_lines=0,
            total_tokens=0,
            truncated=False,
        )

    # Count tokens for the full file (needed for metadata regardless).
    full_text = "\n".join(line for _, line in indexed_lines)
    total_tokens = count_tokens(full_text)

    # ------------------------------------------------------------------
    # Explicit offset/limit mode: contiguous slice, no smart truncation.
    # This preserves backward compatibility when the model explicitly
    # asks for a specific region.
    # ------------------------------------------------------------------
    if offset is not None or limit is not None:
        start = max(1, int(offset)) if offset is not None else 1
        sliced = indexed_lines[start - 1 :]
        if limit is not None:
            sliced = sliced[: int(limit)]
        selected_text = "\n".join(line for _, line in sliced)
        selected_tokens = count_tokens(selected_text)
        return TruncationResult(
            lines=sliced,
            total_lines=total_lines,
            total_tokens=total_tokens,
            truncated=False,
            head_line_count=len(sliced),
            tail_line_count=0,
        )

    # ------------------------------------------------------------------
    # No offset/limit: apply token-budget with middle truncation.
    # ------------------------------------------------------------------

    # Fast path: entire file fits within budget.
    if total_tokens <= token_budget:
        return TruncationResult(
            lines=indexed_lines,
            total_lines=total_lines,
            total_tokens=total_tokens,
            truncated=False,
            head_line_count=total_lines,
            tail_line_count=0,
        )

    # Budget exceeds file – apply middle truncation.
    encoder = _get_encoder()

    # Strategy: greedily take head lines until we've used ~50% of the
    # budget, then greedily take tail lines for the remaining ~50%.
    head_budget = token_budget // 2
    tail_budget = token_budget - head_budget

    head_lines: list[tuple[int, str]] = []
    head_tokens = 0
    for entry in indexed_lines:
        line_tokens = len(encoder.encode(entry[1]))
        if head_tokens + line_tokens > head_budget:
            break
        head_lines.append(entry)
        head_tokens += line_tokens

    # Ensure we always keep at least MIN_HEAD_LINES (unless the file is
    # shorter than that).
    if len(head_lines) < MIN_HEAD_LINES and len(indexed_lines) > MIN_HEAD_LINES:
        head_lines = indexed_lines[:MIN_HEAD_LINES]

    tail_lines: list[tuple[int, str]] = []
    tail_tokens = 0
    for entry in reversed(indexed_lines):
        line_tokens = len(encoder.encode(entry[1]))
        if tail_tokens + line_tokens > tail_budget:
            break
        tail_lines.append(entry)
        tail_tokens += line_tokens
    tail_lines.reverse()

    # Ensure at least MIN_TAIL_LINES.
    if len(tail_lines) < MIN_TAIL_LINES and len(indexed_lines) > MIN_TAIL_LINES:
        tail_lines = indexed_lines[-MIN_TAIL_LINES:]

    # Make sure head and tail don't overlap.
    if head_lines and tail_lines:
        last_head_num = head_lines[-1][0]
        first_tail_num = tail_lines[0][0]
        if first_tail_num <= last_head_num:
            # Overlap – trim tail to start after head ends.
            tail_lines = [e for e in tail_lines if e[0] > last_head_num]
            if not tail_lines:
                # No tail lines left after trimming.
                return TruncationResult(
                    lines=head_lines,
                    total_lines=total_lines,
                    total_tokens=total_tokens,
                    truncated=True,
                    head_line_count=len(head_lines),
                    tail_line_count=0,
                    skipped_line_start=last_head_num + 1,
                    skipped_line_end=total_lines,
                )

    skipped_start = head_lines[-1][0] + 1 if head_lines else 1
    skipped_end = tail_lines[0][0] - 1 if tail_lines else total_lines

    # If head and tail cover the entire file (no gap), this is not actually
    # truncated even though the raw token count exceeded the budget.
    is_truncated = skipped_start <= skipped_end

    if not is_truncated:
        # No lines were skipped – the full file is represented.
        return TruncationResult(
            lines=head_lines + tail_lines,
            total_lines=total_lines,
            total_tokens=total_tokens,
            truncated=False,
            head_line_count=len(head_lines) + len(tail_lines),
            tail_line_count=0,
        )

    return TruncationResult(
        lines=head_lines + tail_lines,
        total_lines=total_lines,
        total_tokens=total_tokens,
        truncated=True,
        head_line_count=len(head_lines),
        tail_line_count=len(tail_lines),
        skipped_line_start=skipped_start,
        skipped_line_end=skipped_end,
    )


def format_truncation_marker(skipped_start: int, skipped_end: int, total_tokens: int) -> str:
    """Format a human-readable truncation marker to insert between head and tail."""
    skipped_count = skipped_end - skipped_start + 1
    return (
        f"... ({skipped_count} lines skipped, "
        f"lines {skipped_start}-{skipped_end}, "
        f"~{total_tokens:,} total tokens in file) ..."
    )
