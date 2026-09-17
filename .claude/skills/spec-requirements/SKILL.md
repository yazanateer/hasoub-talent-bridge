---
name: spec-requirements
description: Phase 1 of the spec workflow. Create or revise .kiro/specs/<feature>/requirements.md with EARS acceptance criteria, then stop for the user's approval.
argument-hint: <feature-name> [what the feature should do]
disable-model-invocation: true
---

Full arguments: `$ARGUMENTS`

- Feature: `$0` — kebab-case; the spec folder is `.kiro/specs/$0/`.
- Idea: everything after the first word. May be empty when revising.

## Steps

1. Read `AGENTS.md` and every file in `.kiro/steering/`. If they still hold
   unfilled `[placeholders]`, say so in one line and continue with what is there.
2. Decide the mode:
   - `.kiro/specs/$0/requirements.md` exists → **revise**: read it, apply the
     feedback the user gave in this conversation, keep existing numbering.
     The file may have been written by a teammate in Kiro; keep their content
     and structure, and add the status line if it is missing.
   - It does not exist → **create** from [template.md](template.md). Replace
     every bracketed placeholder; delete sections that do not apply.
3. Write the document. Constraints:
   - Introduction states the problem and the user, not the solution.
   - Three to eight requirements, each with a user story and EARS criteria.
   - Every user story has at least one unhappy-path criterion (IF …).
   - No technology choices, file names, or API shapes. Those belong in design.
   - If the idea is too vague to write testable criteria, write your best
     draft and list the open questions under a `## Open Questions` heading
     rather than stopping to ask first.
4. Do not create `design.md` or `tasks.md`. Do not touch source code.
5. Reply with a five-line summary: feature, number of requirements, the
   open questions if any, and this exact question:
   "Do the requirements look good? Reply **approved** to move on, or tell me what to change."
6. Stop. Do not start the design phase in this turn, even if the user asked
   for the whole spec at once.
