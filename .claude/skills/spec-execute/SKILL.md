---
name: spec-execute
description: Phase 4 of the spec workflow. Implement exactly one task from .kiro/specs/<feature>/tasks.md, verify it, mark it done, and stop for review.
argument-hint: <feature-name> [task-id]
disable-model-invocation: true
---

Feature: `$0`. Optional task id: `$1`. Spec folder: `.kiro/specs/$0/`.

## Gate

`tasks.md` must exist and be marked approved. If it is not, ask whether it has
been approved and stop; if the user confirmed approval in this conversation,
write the status line and go on.

## Steps

1. Read `AGENTS.md`, `.kiro/steering/*.md`, `requirements.md`, `design.md`,
   and `tasks.md`. Always read all three spec documents, even for a tiny task.
2. Choose the task:
   - `$1` given → that task.
   - Otherwise → the first unchecked, non-optional task in order. Optional
     tasks (`- [ ]*`) are skipped unless the user names one explicitly.
   - If the chosen task has unchecked sub-tasks, do the first unchecked
     non-optional sub-task instead. A parent task is done when all its
     non-optional sub-tasks are done; mark it `[x]` at that point.
   - If everything is checked, run step 8 (roadmap sync), say the spec is
     complete, and stop.
   - A teammate may have completed tasks in Kiro since you last looked; trust
     the checkboxes in the file, not memory.
3. State in one or two lines which task you are doing and which requirements
   it cites.
4. Implement only that task. Follow `design.md` for structure and
   `.kiro/steering/tech.md` for conventions. Do not start on later tasks, even
   if they are small. Do not refactor unrelated code.
5. Verify: run the test, typecheck, or lint command from `tech.md` that
   applies. Check the cited acceptance criteria one by one.
6. If the task cannot be done as designed, stop before changing code, explain
   the gap, and propose the edit to `design.md` or `requirements.md`.
   Never silently diverge from the spec.
7. On success, change that task's `[ ]` to `[x]` in `tasks.md` (and its
   parent if all sub-tasks are now done). Change nothing else in the file.
8. Sync `docs/roadmap.md`. This is Claude Code workflow behaviour; `.kiro/`
   stays the shared spec source and is not changed by this step.
   - Re-read `tasks.md` from disk (a teammate may have changed it). The
     implementation tasks are all checklist items, sub-tasks included,
     except optional ones (`- [ ]*` / `- [x]*`).
   - Find the roadmap table row whose Spec cell is exactly `` `$0` ``. If
     there is none, change nothing, do not add a row, and say so in the
     reply.
   - Set only that row's Status cell:
     - every implementation task is `[x]` → `done`;
     - otherwise, at least one implementation task is `[x]` → `in progress`;
     - otherwise leave it unchanged.
   - Never set `done` because requirements.md, design.md or tasks.md exist;
     only checked implementation tasks count.
   - Change nothing else in the roadmap: no other rows, cells or text. If
     the Status is already correct, leave the file untouched.
9. Reply with: files changed, how it was verified (with the actual command
   output if a check failed), any spec deviation, the roadmap Status change
   (or "unchanged" / "feature not in roadmap"), and the next unchecked task
   as "Next: `N.M …` — run `/spec-execute $0` to continue."
10. Stop. Do not begin the next task.
