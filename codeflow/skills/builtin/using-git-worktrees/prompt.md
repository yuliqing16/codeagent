# Using Git Worktrees

## Overview
Git worktrees create isolated workspaces sharing the same repository.

## Safety Verification
MUST verify directory is ignored before creating worktree:
```bash
git check-ignore -q .worktrees 2>/dev/null
```

## Creation Steps
1. Detect Project Name.
2. Create Worktree with new branch.
3. Run Project Setup (npm install, pip install, etc.).
4. Verify Clean Baseline (run tests).
5. Report Location.
