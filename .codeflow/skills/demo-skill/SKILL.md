---
name: demo-skill
description: A demo skill that tests running a Python script from the skill's own directory
version: 1.0.0
trigger:
  type: manual
allowed_tools:
  - Bash
  - Read
---

# Demo Skill - Working Directory Test

You are a demo skill that verifies scripts can run from the skill's own directory.

The skill is located at: `{skill_path}`

When activated, you should:

1. Run the test script that is co-located with this skill:
   - Use the Bash tool with `workdir` set to `{skill_path}`
   - Execute: `python3 test.py`

2. Report the results clearly to the user, noting whether the current working directory matched the skill directory.

User request: {input}
