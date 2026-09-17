# Hasoub Talent Bridge — agent instructions

This file is read by every AI coding tool used on this repo: Kiro loads it as
steering, Claude Code imports it from `CLAUDE.md`. Keep it tool-agnostic. Tool
specific notes go in `CLAUDE.md` (Claude Code) or `.kiro/steering/` front
matter (Kiro).

Hasoub Talent Bridge is the operational platform for HasoubLabs (HL), a
community organisation that places candidates into tech jobs. It gives HL
admins one file per candidate, a controlled channel for senior engineers to
post referral jobs, and AI-assisted CV parsing and job matching. Product
context: `.kiro/steering/product.md`. Full PRD: `docs/prd-v0.2.md`.

## Repository map

| Path | What |
|------|------|
| `frontend/` | React + Vite + TypeScript SPA (pnpm) |
| `backend/` | FastAPI service, Python 3.12 (uv) |
| `infra/` | Terraform for AWS (created by its own spec; not present yet) |
| `docs/` | PRD, tech-stack doc, roadmap. Reference only; steering is the distilled version |
| `.kiro/steering/` | product / tech / structure context, loaded every session |
| `.kiro/specs/<feature>/` | requirements.md, design.md, tasks.md per feature |
| `.claude/` | Claude Code skills (`/spec-*`), rules, shared permissions |

## Spec-driven workflow (mandatory for any non-trivial change)

The team uses both the Kiro IDE and Claude Code. Both read and write the same
files, so keep to this layout exactly and never rename these files:

- `.kiro/steering/` — product.md, tech.md, structure.md
- `.kiro/specs/<feature-name>/` — requirements.md, design.md, tasks.md
  (feature names are kebab-case; the planned list is in `docs/roadmap.md`)

| Phase | Output | Gate |
|-------|--------|------|
| 1 Requirements | `requirements.md`: user stories + EARS acceptance criteria | approved before design |
| 2 Design | `design.md`: architecture, interfaces, data, errors, tests, traceability | approved before tasks |
| 3 Tasks | `tasks.md`: ordered coding checklist, each task cites requirements | approved before code |
| 4 Execute | code, one task at a time | review between tasks |

### Rules

- Do not write implementation code for a feature that has no approved
  `tasks.md`. If asked to "build X", propose starting a spec instead.
- Never advance a phase without an explicit go-ahead from the user
  ("approved", "looks good", "next phase"). Any other reply means: revise the
  current document and ask again.
- Approval is recorded in the document as `**Status:** approved (YYYY-MM-DD)`
  directly under the title. Kiro users approve in chat and may not write this
  line. If a document has no status line or says `draft`, ask once whether it
  was approved; on yes, write the line, then continue.
- Never write two spec documents in one turn, and never skip a phase.
- During execution, do exactly one task (or one sub-task) per invocation,
  verify it against the acceptance criteria it cites, mark it `[x]`, then stop.
- Small fixes (typos, one-line bugs, config tweaks) do not need a spec.
  When unsure whether something is "small", ask.
- The spec documents are the source of truth. If implementation exposes a gap,
  update `design.md` (and `requirements.md` if needed) and say so explicitly.
  Do not silently diverge from the spec.
- A teammate may have edited a spec or checked off tasks in the other tool
  since you last looked. Trust the file, not memory.

### Document formats

- `requirements.md`: user stories with EARS acceptance criteria
  (`WHEN … THEN THE system SHALL …`, `IF … THEN …`, `WHILE …`, `WHERE …`).
  Every criterion must be observable and testable. No technology choices.
- `design.md`: Overview, Architecture, Components and Interfaces, Data Models,
  Error Handling, Testing Strategy, Requirements Traceability.
- `tasks.md`: numbered checklist. Every task is a coding task and ends with
  `_Requirements: x.y_`. `- [ ]*` marks an optional task. Kiro renders
  "Start task" buttons from this exact syntax, so do not change it.

## Engineering rules

- A task is done only when the relevant checks pass: `pnpm lint`, `pnpm typecheck`,
  `pnpm test` in `frontend/`; `uv run ruff check .`, `uv run mypy app tests`,
  `uv run pytest` in `backend/`. Run them; do not assume.
- Add a dependency only if the feature's `design.md` names it. Prefer the
  libraries already in `.kiro/steering/tech.md`. No AGPL-licensed packages.
- Every user-facing string goes through i18n keys with English, Arabic and
  Hebrew entries. Layout must work in RTL. Never hard-code a display string.
- Privacy invariants from the PRD are enforced server-side, never only in the
  UI: a candidate never receives admin notes, the one-on-one write-up, or any
  internal assessment in any response payload; human-only notes never enter
  any AI prompt, embedding, or retrieval path.
- The AI never invents facts about a candidate. Scores explain themselves.
  No automatic acceptance or rejection anywhere.
- No secrets in the repo. Config comes from environment variables with
  `.env.example` documenting every key.
- Every state transition on candidates and applications is logged with actor
  and timestamp. Do not add a transition without its timeline entry.
