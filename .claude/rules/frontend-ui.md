---
paths:
  - "frontend/src/**/*.tsx"
  - "frontend/src/index.css"
---

# Frontend UI

Before creating, restyling or reviewing any page, layout or component in
`frontend/src/`, follow `.claude/skills/ui-reference-implementation/SKILL.md`
(run `/ui-reference-implementation <target>` or read the file). Read its
`visual-principles.md` and `component-patterns.md` before editing, and run
its `review-checklist.md` before reporting the change done.

This applies inside `/spec-execute` tasks too. It does not replace the spec
workflow in `AGENTS.md`: UI code still needs an approved task or must be a
genuinely small fix. Changes to logic-only files (`*.ts` hooks, API clients,
schemas) are not UI work.
