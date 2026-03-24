# Test-Driven Development (TDD)

## Overview

Write the test first. Watch it fail. Write minimal code to pass.

**Core principle:** If you didn't watch the test fail, you don't know if it tests the right thing.

## The Iron Law

```
NO PRODUCTION CODE WITHOUT A FAILING TEST FIRST
```

Write code before the test? Delete it. Start over.

## Red-Green-Refactor

1. **RED** - Write one minimal failing test.
2. **Verify RED** - Run it and WATCH IT FAIL. Confirm failure message is expected.
3. **GREEN** - Write simplest code to pass.
4. **Verify GREEN** - Run it and WATCH IT PASS.
5. **REFACTOR** - Clean up duplication, names, etc. Keep tests green.

## Common Rationalizations - STOP and Start Over
- "Too simple to test" -> Simple code breaks too.
- "I'll test after" -> That's not TDD.
- "Need to explore first" -> Fine, then throw away exploration and start TDD.
- "Manual test faster" -> Manual isn't systematic or repeatable.

## Final Rule
```
Production code -> test exists and failed first
Otherwise -> not TDD
```
