---
name: spec-design
description: Phase 2 of the spec workflow. Create or revise .kiro/specs/<feature>/design.md from an approved requirements.md, grounded in the real codebase, then stop for the user's approval.
argument-hint: <feature-name>
disable-model-invocation: true
---

Feature: `$0`. Spec folder: `.kiro/specs/$0/`.

## Gate

Read `.kiro/specs/$0/requirements.md`. If it is missing, say so and stop.
If it is not marked approved (no status line, or `draft`), ask:
"requirements.md is not marked approved. Has it been approved?" and stop.
If the user already said it is approved in this conversation, write
`**Status:** approved (YYYY-MM-DD)` under the title and go on.

## Steps

1. Read `AGENTS.md`, `.kiro/steering/*.md`, and `requirements.md`.
2. Explore the existing code this feature touches: entry points, the modules
   it will extend, existing patterns for the same kind of thing (errors,
   validation, data access, tests). Design must reuse what exists. Cite real paths.
3. Decide the mode:
   - `design.md` exists → **revise** with the user's feedback; keep section order.
   - Otherwise → **create** from [template.md](template.md).
4. Write the document. Constraints:
   - Every requirement number appears in the traceability table.
   - Interfaces show signatures, not implementations.
   - Where you chose between alternatives, name the alternative and the reason
     in one or two sentences.
   - Include a Mermaid diagram only when it clarifies more than prose would.
   - Testing strategy maps to the acceptance criteria, not to generic
     "write unit tests".
5. Do not create `tasks.md`. Do not write source code.
6. Reply with: the key decisions (bullets), anything in requirements that the
   design could not satisfy, and this exact question:
   "Does the design look good? Reply **approved** to move on, or tell me what to change."
7. Stop.
