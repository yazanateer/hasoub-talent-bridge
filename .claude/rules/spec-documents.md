---
paths:
  - ".kiro/specs/**/*.md"
---

# Spec document conventions

These files are shared with teammates who use the Kiro IDE. Keep the exact
file names and the task-list syntax; Kiro parses them.

## Status line

`**Status:** draft` or `**Status:** approved (YYYY-MM-DD)` directly under the
title. Only the user can approve. A document without the line was probably
written in Kiro: treat it as draft and ask once. A phase skill must refuse to
start if the previous phase's document is not approved.

## EARS acceptance criteria

| Pattern | Form | Use for |
|---------|------|---------|
| Ubiquitous | THE system SHALL … | Always-true behaviour |
| Event-driven | WHEN [event] THEN THE system SHALL … | Responses to triggers |
| State-driven | WHILE [state] THE system SHALL … | Behaviour that holds in a state |
| Unwanted | IF [condition] THEN THE system SHALL … | Errors, edge cases, abuse |
| Optional | WHERE [feature enabled] THE system SHALL … | Configurable behaviour |

Rules:
- One observable behaviour per criterion. If it contains "and", split it.
- Use the glossary term for the system or component, not "it" or "the app".
- Every criterion must be verifiable by a test or a manual check.
- Cover the unhappy path: each user story should have at least one IF criterion.
- Do not put technology choices in requirements. That belongs in design.

## Numbering

- Requirements are `Requirement N`; criteria are `N.M`. Never renumber on
  revision. Append new ones; mark removed ones `(removed)`.
- Tasks are `- [ ] N. Title` and `- [ ] N.M Title`. `- [ ]*` marks optional.
  Each task ends with `_Requirements: N.M, …_`.

## Quality bar

- requirements.md: someone who has never seen the codebase can tell what "done" means.
- design.md: a developer can implement it without asking a clarifying question.
- tasks.md: each task fits one focused change and leaves the code working.
