---
name: spec-status
description: Show every spec in this project with the phase each document is in, task progress, and the next unchecked task. Read-only.
---

Run this and show the output to the user as a table, unchanged except for
formatting:

```bash
bash "${CLAUDE_SKILL_DIR}/status.sh"
```

Then add one sentence saying what the natural next command is for the spec
that is furthest along. Do not modify any files.
