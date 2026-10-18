---
name: spec-execute-all
description: Phase 4 of the spec workflow, batch mode. Implement every remaining task in .kiro/specs/<feature>/tasks.md in one run, verifying and checking off each, and stop only when the list is done or a real blocker needs the user.
argument-hint: <feature-name>
disable-model-invocation: true
---

Feature: `$0`. Spec folder: `.kiro/specs/$0/`.

This is the batch counterpart of `/spec-execute`. Each task is implemented,
verified and checked off exactly as `/spec-execute` would, but without
stopping for review between tasks. `AGENTS.md` permits this only for this
command.

## Gate

1. If `.kiro/specs/$0/` does not exist, list the folders in `.kiro/specs/`
   and stop.
2. `requirements.md`, `design.md` must all exist and all carry
   `**Status:** approved (YYYY-MM-DD)` under the title. If any is missing,
   stop and say which. If any has no status line or says `draft`, ask once
   whether it was approved and stop; if the user confirmed approval in this
   conversation, write the status line and go on.

## Read first

Read all of these before touching code, even if you think you remember them:

- `AGENTS.md`
- `.kiro/steering/product.md`, `.kiro/steering/tech.md`,
  `.kiro/steering/structure.md`
- `docs/roadmap.md`
- `.kiro/specs/$0/requirements.md`, `design.md`, `tasks.md`

`tasks.md` is the implementation source of truth. A teammate may have changed
it or checked tasks off in Kiro; trust the file on disk, not memory.

## Order

- Work through the unchecked, non-optional tasks starting from the first one.
  Optional tasks (`- [ ]*`) are skipped and listed in the final summary.
- Within a parent task, do its unchecked non-optional sub-tasks in order. A
  parent is done when all its non-optional sub-tasks are done; mark it `[x]`
  at that point.
- Follow the order in `tasks.md`. If it ends with a dependency/wave block,
  never start a task before every task it depends on is `[x]`.
- A checkpoint task means: run the full checks it names for every affected
  service and the frontend, fix failures, then mark it `[x]`.
- If every task is already checked, skip to "Finish".

## Loop: for each task

1. State in one line which task you are starting and the requirements it
   cites. Do not ask for confirmation.
2. Implement only that task. Follow `design.md` for structure and
   `.kiro/steering/tech.md` for conventions. Put code in the owning service
   per `structure.md`; respect every rule in `AGENTS.md` (service
   boundaries, `app/clients/` for cross-service calls, i18n in EN/AR/HE,
   privacy invariants, timeline entry per transition, no new dependency the
   design does not name). No unrelated refactors, no extra features, no work
   from later tasks.
3. Verify:
   - Backend: from each affected service's directory, `uv run ruff check .`,
     `uv run ruff format --check .`, `uv run mypy .`, `uv run pytest`.
   - Frontend (if touched): from `frontend/`,
     `npm run lint && npm run format:check && npm run typecheck && npm run test && npm run build`.
   - Migrations: if the task changes a schema, generate the revision as
     `tech.md` describes, review it by hand, and run `uv run alembic upgrade head`
     when a local database is available.
   - Anything else the task or `design.md` requires (integration or contract
     tests for cross-service changes).
   - Check each cited acceptance criterion one by one.
   Run the commands; never assume they pass.
4. If a check fails because of the implementation, fix it and re-run. Do not
   weaken, skip or delete tests to get green. If the same failure survives
   several honest attempts, treat it as a blocker.
5. Only when the criteria and checks pass, change that task's `[ ]` to `[x]`
   in `tasks.md` (and its parent if now complete). Change nothing else in the
   file.
6. Go straight to the next task.

## Stop conditions

Stop immediately, leave the current task unchecked, and report when you hit:

- a genuine blocker (missing dependency the design does not name, required
  service or tool unavailable, a failure you cannot fix within the spec);
- a contradiction between `requirements.md`, `design.md`, `tasks.md`,
  steering or existing code;
- an ambiguity where a guess could be destructive (data loss, migrations on
  existing data, deleting files, changing public contracts);
- a product decision the spec does not make.

Never edit `requirements.md` or `design.md` in this command. If one of them
is wrong or incomplete, stop, explain the gap, and propose the edit for the
user to approve. Never silently diverge from the spec.

Do not commit, push or open a PR; the user does that.

When stopping, still run "Roadmap sync" below, then report: tasks completed
this run, the task you stopped on, the exact problem (with command output if
a check failed), and the proposed resolution.

## Finish

When no executable task is left unchecked:

1. Run the final verification suite: the backend checks for every service the
   feature touched, the frontend checks if it was touched, and any
   integration/contract tests `design.md` defines. If something fails, fix it
   (that is still implementation work) or stop as a blocker.
2. Roadmap sync (the project's completion metadata; `.kiro/` is not changed
   by this step):
   - Re-read `tasks.md` from disk. Implementation tasks are all checklist
     items, sub-tasks included, except optional ones (`- [ ]*` / `- [x]*`).
   - Find the `docs/roadmap.md` table row whose Spec cell is exactly
     `` `$0` ``. If there is none, change nothing, do not add a row, and say
     so.
   - Set only that row's Status cell: every implementation task `[x]` →
     `done`; otherwise at least one `[x]` → `in progress`; otherwise leave it.
   - Never set `done` because the spec documents exist; only checked
     implementation tasks count. Change nothing else in the roadmap.
3. Reply with a concise summary:
   - tasks completed this run (ids and titles);
   - components changed, grouped by service / frontend;
   - checks and tests run, with results;
   - skipped optional tasks and anything blocked;
   - any spec deviation (should be none) and the roadmap Status change
     (or "unchanged" / "feature not in roadmap");
   - final spec status: complete, or what remains.
