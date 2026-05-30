# KV Cache / Prefix Cache Hit Rate Optimization Design

> **Date**: 2026-05-30
> **Status**: Approved
> **Target**: Reduce input token cost by maximizing KC (KV cache) prefix hit rate
> **Current hit rate**: ~13% (145,536 / 1,103,134)
> **Target hit rate**: 80%+ (90%+ in no-429 scenarios)

## Problem Analysis

Based on debug.txt analysis of a 10-request session on `mangguo/deepseek-v4-flash` (Aliyun/litellm proxy):

| Request | prompt_tokens | cached_tokens | cache_rate | Root cause of miss |
|---------|--------------|--------------|------------|---------------------|
| 1 | 8,291 | 0 | 0% | First request, no cache |
| 2 | 8,565 | 2,688 | 31% | Small request, system prefix cached |
| 3 | 13,283 | 8,320 | 63% | Prefix continuation after 429 retry |
| 4 | 108,613 | **0** | 0% | 3 ReadBatch results injected, context jumps 8K→108K |
| 5 | 165,957 | **0** | 0% | More tool results, 429 retry delay (~15s) |
| 6 | 182,273 | **0** | 0% | Continued growth, 429 retry |
| 7 | 163,477 | **0** | 0% | Context compressed (182K→163K), multiple 429 retries |
| 8 | 156,614 | **0** | 0% | Further compression, 429 retry |
| 9 | 147,980 | **0** | 0% | Continued compression, 429 retry |
| 10 | 148,081 | 134,528 | **91%** | Context stable, no 429 |

Three root causes identified:

1. **429 rate limiting → cache TTL expiry**: 6 large requests (4-9) all 0% hit, each preceded by 429 retry delays of 10-60+ seconds. Server-side KV cache has a TTL that expires during these delays.
2. **Context compression destroys prefix**: micro_compact replaces tool outputs with `[Previous tool output compacted]`, prune uses `[Tool output pruned to save context]`. These content changes invalidate the entire cached prefix from the change point onward.
3. **Dynamic volatile system message**: The second system message (plan + facts + loaded files) is fully replaced each turn, shifting the prefix after the stable system message.

## Design: 6 Changes

### Change 1: 429 Smart Retry + Cache Keepalive Ping

**Files**: `codeflow/model/client.py`

**Current**: Fixed exponential backoff (1s→2s→4s→8s→16s), no `Retry-After` header parsing.

**Changes**:

1. Parse `Retry-After` header from 429 response (seconds or HTTP-date). Use it as wait time, falling back to exponential backoff if absent.
2. **Cache keepalive ping**: When 429 backoff wait exceeds 30 seconds, send a lightweight request at ~half the wait time containing only the stable prefix: `{"model": "...", "messages": [{"role": "system", "content": DEFAULT_SYSTEM_PROMPT}], "max_tokens": 1}`. This consumes ~8K input tokens but keeps the server-side KV cache alive. If the ping also gets 429, don't retry ping.
3. **Preserve partial streaming content on 429**: If a streaming request has already emitted content chunks before hitting 429, buffer the received content instead of discarding it.

**Implementation**:
- `_should_retry()` → parse `Retry-After` from response headers
- `stream()` → add ping logic between backoff waits
- New method `_cache_ping(model)` → sends lightweight prefix-only request

### Change 2: Delayed Compression Strategy

**Files**: `codeflow/agent/context.py`

**Current**: `MICRO_COMPACT_AGE_TURNS=3`, prune checks every `build_messages()`, auto_compress threshold 0.85.

**Changes**:

1. Raise `MICRO_COMPACT_AGE_TURNS` from 3 to **10**.
2. Add budget-driven precondition: micro_compact only executes when rendered tokens exceed **80%** of budget. Below threshold, skip compacting.
3. prune: only trigger when rendered tokens exceed **90%** of budget. Below threshold, skip pruning entirely.
4. auto_compress threshold: change from `max_tokens * 0.85` to `max_tokens * 0.92`.
5. New method `_should_compact(budget_ratio)` to centralize the decision.

**Key principle**: Prefer spending extra tokens on full context (more info for model + cache hits) over frequent compression that destroys cache.

### Change 3: Volatile System Message Incremental Update + Prefix Zone Refactoring

**Files**: `codeflow/agent/context.py`, `codeflow/agent/core.py`

**Current**: Volatile system message (2nd `system` message) contains plan + facts + loaded files, fully replaced each turn. Mode overlay is a separate 3rd `system` message that appears/disappears on mode switch, making prefix structure `[system, system, system?, user, ...]` unstable.

**Changes**:

1. **Incremental plan update**: Maintain `_plan_lines` list. TodoWrite only updates the line for the changed todo id (status mark `□→✔`), leaving other lines byte-identical.
2. **Append-only facts**: New facts append to end (sort only when new fact added). Existing fact content never changes.
3. **Append-only loaded files**: New files append then re-sort once. Already-loaded file content stays identical.
4. **Prefix zone refactoring**: Merge mode overlay into volatile system message. Structure changes from:
   ```
   [0] system: stable prefix
   [1] system: volatile (plan + facts + loaded files)
   [2] system: mode overlay (optional, appears/disappears)
   [3] user: original question
   ```
   to:
   ```
   [0] system: stable prefix (unchanged)
   [1] system: volatile-structural (plan + facts + loaded files + mode overlay merged)
   [2] user: original question (unchanged)
   ```
   This eliminates the 3rd system message's positional uncertainty. Prefix structure is always `[system, system, user, ...]` regardless of mode.

5. **User message anchor**: Original user message always stays at position [2]. System-reminder injections go into volatile layer, not appended after user message.

**Implementation**:
- `_inject_plan_state()` → diff-style update on `_plan_lines`
- `_build_volatile_system_message()` → merge mode overlay content
- `build_messages()` → remove independent 3rd system message generation
- facts → append-only with deferred sorting

### Change 4: Incremental Message Construction + Tool Result Ordering

**Files**: `codeflow/agent/context.py`

**Current**: `build_messages()` does full re-render of all layers every call.

**Changes**:

1. **Cache last rendered messages**: Add `_last_rendered_messages: list | None` attribute. On non-destructive calls (only new tool result / assistant message appended), reuse `_last_rendered_messages` and append new messages. Only full re-render when `_invalidate_rendered_cache()` is called (compression, prune, plan update, facts change).
2. **Deterministic tool result ordering**: Within the same turn, tool results sorted by tool call id (lexicographic) to ensure consistent ordering across requests.
3. New method `_invalidate_rendered_cache()` called by: micro_compact, prune, auto_compress, plan update, facts update.

### Change 5: Compression Cache Warmup

**Files**: `codeflow/model/client.py`, `codeflow/agent/core.py`, `codeflow/stats.py`

**Current**: After compression, next request has 0% cache hit. Debug.txt shows 3 consecutive 0-hit requests after compression.

**Changes**:

1. After any destructive operation (micro_compact / prune / auto_compress), send a cache warmup request before the next real API request:
   - Content: stable system prefix + volatile system message + original user message + last 2 conversation turns
   - `max_tokens=1`, `temperature=0`
   - Consumes ~10-15K input tokens to rebuild prefix cache
   - Response content ignored
2. **Warmup timing**: Execute immediately after compression, before next agent turn's real API call.
3. **Warmup failure tolerance**: 429 → use smart retry (no additional ping); other errors → ignore; timeout (10s) → ignore.
4. **Cost tracking**: New field `warmup_input_tokens` in `ModelUsage` stats for ROI evaluation.

**ROI**: Warmup costs ~15K tokens, saves ~130-150K cached tokens per subsequent request. Net savings ~50-80K tokens per compression event.

**Implementation**:
- New method `_warm_cache(messages, model)` in `client.py`
- `context.py` `_invalidate_rendered_cache()` sets `_needs_warmup = True`
- `agent/core.py` `_run_agent_turn()` checks warmup flag, sends warmup before real request
- `stats.py` `ModelUsage` add `warmup_input_tokens` field

### Change 6: Auto-compress Threshold Adjustment

**Files**: `codeflow/agent/context.py`

**Current**: `COMPRESS_THRESHOLD = 0.85`

**Change**: `COMPRESS_THRESHOLD = 0.92`

This is included in Change 2 but listed separately for clarity. Higher threshold means fewer auto_compress triggers, more context retained, better cache stability.

## Implementation Order

| Phase | Changes | Risk | Expected Impact |
|-------|---------|------|-----------------|
| Phase 1 | #1 (429 smart retry + ping) | Low | Eliminates 6 of 7 0-hit requests in debug.txt scenario |
| Phase 2 | #2 + #6 (delayed compression + threshold) | Medium-low | Eliminates 3 post-compression 0-hit requests |
| Phase 3 | #5 (warmup mechanism) | Medium-low | Fast cache recovery after compression events |
| Phase 4 | #3 + #4 (prefix refactor + incremental build) | Medium | Structural optimization for long sessions |

## Risk Assessment

| Risk | Mitigation |
|------|------------|
| Delayed compression → token budget overflow | Budget-driven preconditions (80%/90%) prevent infinite delay |
| Mode overlay merged into volatile → model behavior change | Content unchanged, only position moved; model sees same text |
| Warmup cost ROI uncertain | Separate `warmup_input_tokens` tracking; can disable if ROI negative |
| Incremental plan update → stale plan display | Diff update preserves line structure; full rebuild on explicit `/compact` |
| Cache ping during 429 → additional rate limit hit | Ping only sent once per 429 cycle; if ping also 429, stop |

## Existing Optimizations (Preserved)

All current cache-friendly mechanisms remain:
- Stable vs volatile system message split
- Environment vars excluded from stable prefix
- `reasoning_content` excluded from API payload
- Deterministic ordering (files by path, docs by name, overlays by tag, facts by category:key, tools by name)
- micro_compact/prune message-count guards
- Always-emitted volatile system message placeholder
- Fork-compact preserving stable prefix