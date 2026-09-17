---
name: spec-tasks
description: Phase 3 of the spec workflow. Turn an approved design.md into .kiro/specs/<feature>/tasks.md, an ordered checklist of coding tasks, then stop for the user's approval.
argument-hint: <feature-name>
disable-model-invocation: true
---

Feature: `$0`. Spec folder: `.kiro/specs/$0/`.

## Gate

`requirements.md` and `design.md` must both exist and both be marked approved.
If `design.md` is not, ask whether it has been approved and stop; if the user
confirmed approval in this conversation, write the status line and go on.

## Steps

1. Read `.kiro/steering/tech.md`, `requirements.md`, and `design.md`.
2. Decide the mode: `tasks.md` exists → revise with feedback, keep numbering
   of tasks already marked `[x]`; otherwise create from [template.md](template.md).
3. Write the checklist. Constraints:
   - Use exactly the `- [ ] N. Title` / `- [ ] N.M Title` syntax from the
     template. Kiro renders "Start task" buttons from it.
   - Every task is a coding activity: create, change, or test code. No
     deployment, no "gather feedback", no manual QA.
   - Ordered so each task builds on the previous and the project still
     compiles and tests pass after each one.
   - Each task is one focused change that fits a single `/spec-execute` run.
     If it would touch more than a handful of files, split it.
   - Each task cites `_Requirements: N.M_`. Every acceptance criterion in
     requirements.md is covered by at least one task.
   - Tests are tasks too. Mark them `- [ ]*` only when the design's testing
     strategy calls them optional.
   - Two levels max: `N` and `N.M`.
   - The last task wires everything together and removes any stubs.
4. Do not write source code.
5. Reply with: task count, the first task, and this exact question:
   "Does the plan look good? Reply **approved** to start, then run `/spec-execute $0`."
6. Stop.
