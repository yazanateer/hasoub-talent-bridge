# Hasoub Talent Bridge

The operational platform for [HasoubLabs](https://hasoub.org): one file per
candidate, a controlled channel for referral jobs, and AI-assisted CV parsing
and matching. Built by Group 1 as a spec-driven project that works from both
the Kiro IDE and Claude Code.

- Product: `docs/prd-v0.2.md` (team baseline) · distilled in `.kiro/steering/product.md`
- Stack: `docs/tech-stack.md` · distilled in `.kiro/steering/tech.md`
- Plan: `docs/roadmap.md` (proposed spec slicing)
- Working here: `CONTRIBUTING.md`

## Clickable prototype

A clickable design prototype with made-up data shows the product story across
every role (visitor, job seeker, referrer, HL admin), in Arabic and English:
<https://claude.ai/artifact/J357Gv6AFRF5ezLzEJot4i>. It opens on the open jobs
page; switch "View as" to change roles. It is a design reference only: the
specs in `.kiro/specs/` stay the source of truth, and its "Decisions" page lists
what still needs a decision. The link always shows the latest version.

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

## Run the full local demo

Everything runs on this machine; no AWS. The demo accounts, flows and
credentials are in [`docs/demo/demo-script.md`](docs/demo/demo-script.md).

| Part | Port | Directory |
|------|------|-----------|
| identity-service | 8001 | `backend/services/identity-service` |
| candidate-service | 8002 | `backend/services/candidate-service` |
| job-service | 8003 | `backend/services/job-service` |
| application-service | 8004 | `backend/services/application-service` |
| ai-matching-service | 8005 | `backend/services/ai-matching-service` |
| Frontend | 5173 | `frontend` |
| Mailpit (optional) | 8025 (UI), 1025 (SMTP) | `docker-compose.yml`, profile `mail` |

1. **Database.** From the repo root: `docker compose up -d`.
2. **Environment files.** In each of the five service directories:
   `cp .env.example .env`. The example values connect the services over HTTP
   (`JOB_SOURCE_KIND=http`, `NOTES_SOURCE_KIND=http`,
   `REFERRAL_COUNT_SOURCE_KIND=http`, `TOKEN_NOTIFIER=email`) and use the local
   demo admin. If you already have a `.env`, compare it with `.env.example`
   and take over those keys, the shared internal keys, `SEED_ADMIN_*` and
   `MATCH_RECONCILE_INTERVAL_SECONDS`. Then `cp backend/demo/.env.example
   backend/demo/.env`.
3. **Migrate.** In each service directory: `uv sync && uv run alembic upgrade head`.
4. **Start the five services**, each in its own terminal, from its directory:
   `uv run uvicorn app.main:app --reload --port <port>` (ports above).
5. **Seed the demo data.** From `backend/demo`: `uv sync && uv run python -m demo seed`.
   It creates the demo HL_Admin with identity-service's own `seed-admin`
   command, then everything else through the services' public APIs, and
   prints what it did. Running it again changes nothing. It refuses to run
   (exit 2) unless every service has `APP_ENV=dev` and a loopback address, and
   stops before writing if a service is down or not migrated, naming the fix.
6. **Start the Frontend.** From `frontend`: `npm install && npm run dev`, then
   open http://localhost:5173 and sign in as `demo.admin@example.org`.

**Reading verification and password-reset emails.** By default
(`EMAIL_LOCAL_SINK_MODE=console`) every email, link included, is written to the
log of the service that sent it; registration and reset emails come from
identity-service. To read them in a mailbox instead, start Mailpit with
`docker compose --profile mail up -d`, set `EMAIL_LOCAL_SINK_MODE=smtp` in each
service's `.env` (`EMAIL_LOCAL_SMTP_URL=smtp://localhost:1025` is already the
default) and restart the services; the mail is at http://localhost:8025. Open the
`http://localhost:5173/verify-email?token=…` or `/reset-password?token=…` link
from the message in the browser where the Frontend runs.

**Sign in with Google in the demo.** identity-service's `.env.example` turns
Google sign-in on with the fake provider (`GOOGLE_SIGN_IN_ENABLED=true`,
`GOOGLE_PROVIDER=fake`): the "Sign in with Google" button opens a small local
form instead of Google, where you type any email and name. Use a
`demo.*@example.org` address so `demo purge` removes it. Nothing reaches Google.
If your `.env` predates this, add those two keys. To try real Google on
localhost, see `.kiro/specs/google-sign-in/tasks.md`, task 6.2.

**The help assistant in the demo.** ai-matching-service's `.env.example` turns it on
with the local stub model (`ASSISTANT_ENABLED=true`, `MODEL_CLIENT_KIND=stub`):
**Ask the assistant** in the header answers from the signed-in account's own data,
with no network call, 20 Questions a day per account. If your `.env` predates this,
add the `ASSISTANT_*` keys from `.env.example`. Questions to try per account are in
the demo script, "Flow 5"; settings and how answers are built are in
`backend/services/ai-matching-service/README.md`.

**Removing the demo data.** From `backend/demo`: `uv run python -m demo purge`.
It finds the demo accounts (`demo.*@example.org`) and their records through the
public APIs, then runs each service's own `uv run python -m app.cli demo-purge`
(application, job, ai-matching, candidate, identity). Nothing else is touched.
Seed again at any time.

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
