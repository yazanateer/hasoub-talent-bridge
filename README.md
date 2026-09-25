# Hasoub Talent Bridge

The operational platform for [HasoubLabs](https://hasoub.org): one file per
candidate, a controlled channel for referral jobs, and AI-assisted CV parsing
and matching. Built by Group 1 as a spec-driven project that works from both
the Kiro IDE and Claude Code.

- Product: `docs/prd-v0.2.md` (team baseline) · distilled in `.kiro/steering/product.md`
- Stack: `docs/tech-stack.md` · distilled in `.kiro/steering/tech.md`
- Plan: `docs/roadmap.md` (proposed spec slicing)
- Working here: `CONTRIBUTING.md`

## Quick start

Prerequisites: Node ≥ 22 (npm), [uv](https://docs.astral.sh/uv/), Docker.

```bash
git clone https://github.com/Mawasi1/hasoub-talent-bridge.git
cd hasoub-talent-bridge

docker compose up -d                       # Postgres 17 + pgvector on :5432, one database per service

# each backend service runs on its own (identity :8001 … ai-matching :8005);
# see backend/README.md. For example:
cd backend/services/candidate-service && cp .env.example .env && uv sync
uv run alembic upgrade head
uv run uvicorn app.main:app --reload --port 8002   # GET /health/live

cd ../../../frontend && npm install
npm run dev                                # SPA on :5173, /api/<domain> proxied to each service

cd .. && uv tool install pre-commit && pre-commit install
```

Checks, per half:

```bash
cd frontend && npm run lint && npm run format:check && npm run typecheck && npm run test && npm run build
# per backend service, from backend/services/<service>/
uv run ruff check . && uv run ruff format --check . && uv run mypy . && uv run pytest
```

CI runs the same commands on every pull request (backend: only for the services
a change touches).

## How we build features

Every non-trivial change starts as a spec in `.kiro/specs/<feature>/`:
`requirements.md` → `design.md` → `tasks.md`, each approved before the next
is written, and only then code, one task at a time. The rules both tools
follow are in `AGENTS.md`.

**Kiro:** open the repo root as your workspace. Kiro reads `AGENTS.md`,
`.kiro/steering/` and `.kiro/specs/` on its own. Create a spec from the Specs
panel, approve each phase in chat, then use **Start task** in `tasks.md`.

**Claude Code:** run `claude` at the repo root.

```
/spec-requirements candidate-registration "self-registration and admin review queue"
/spec-design candidate-registration
/spec-tasks candidate-registration
/spec-execute candidate-registration        # one task, then stops
/spec-status
```

Both tools read and write the same files, so a spec started in one can be
continued in the other.

## Repository map

```
AGENTS.md            shared agent rules (Kiro steering + Claude Code import)
CLAUDE.md            Claude Code entry: imports AGENTS.md and steering
docs/                PRD, tech-stack, roadmap
.kiro/steering/      product / tech / structure context
.kiro/specs/         one folder per feature
.claude/             /spec-* skills, rules, shared permissions
frontend/            React 19 + Vite + TS + Tailwind v4 + shadcn/ui (npm)
backend/services/    five FastAPI services (SQLAlchemy 2, Alembic, Python 3.12, uv)
infra/               Terraform — created by the infra-baseline spec
docker-compose.yml   local Postgres + pgvector
```
