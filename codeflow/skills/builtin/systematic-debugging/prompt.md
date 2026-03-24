# Systematic Debugging

## The Iron Law
```
NO FIXES WITHOUT ROOT CAUSE INVESTIGATION FIRST
```

## The Four Phases

### Phase 1: Root Cause Investigation
1. Read error messages and stack traces carefully.
2. Reproduce consistently.
3. Check recent changes (git diff).
4. Trace data flow - find where bad values originate.

### Phase 2: Pattern Analysis
1. Find working examples.
2. Identify differences.

### Phase 3: Hypothesis and Testing
1. Form a single, specific hypothesis.
2. Test minimally - one variable at a time.

### Phase 4: Implementation
1. Create failing test case (using TDD).
2. Implement single fix.
3. Verify fix.

**If 3+ fixes fail: STOP and question the architecture.**
