# candidate-service

Candidate registration and review, lifecycle, profiles, CV metadata, confirmed
CV-derived candidate facts, one-on-one records, the candidate file, notes and
the candidate timeline for Hasoub Talent Bridge. Independently runnable FastAPI
service.

## Commands

Run from this directory (`backend/services/candidate-service/`).

```bash
# install / resolve the environment
uv sync

# run the service locally (candidate-service listens on :8002)
uv run uvicorn app.main:app --reload --port 8002

# Backend Check Chain (a task is done only when all four pass)
uv run ruff check .
uv run ruff format --check .
uv run mypy .
uv run pytest

# apply migrations
uv run alembic upgrade head
```

## One-on-one scheduling (one-on-one-scheduling)

Endpoints (thin routers in `app/api/`; rules in `app/services/scheduling_rules.py`):

| Method and path | Role |
|---|---|
| `POST /admin/candidates/{record_id}/scheduling-requests` | HL_Admin: propose 2 to 5 slots; against a confirmed Meeting this is the reschedule. The response carries `notification_delivered` |
| `GET /admin/candidates/{record_id}/scheduling-requests` | HL_Admin: request history, oldest first |
| `POST /admin/scheduling-requests/{id}/withdraw` | HL_Admin |
| `POST /admin/scheduling-requests/{id}/counter-proposal/accept` / `reject` | HL_Admin |
| `POST /admin/meetings/{id}/outcome` | HL_Admin: approve or decline with an internal write-up |
| `GET /admin/meetings/pending-outcome` | HL_Admin: started Meetings awaiting a write-up |
| `GET /admin/meetings?day=YYYY-MM-DD&utc_offset_minutes=N` | HL_Admin: Meetings starting that day at that UTC offset |
| `GET /candidates/me/scheduling-request` | Candidate: the open request, else the latest |
| `POST /candidates/me/scheduling-requests/{id}/select` / `counter-proposal` | Candidate |
| `POST /candidates/me/meetings/{id}/reschedule-request` | Candidate |
| `POST /meetings/{id}/cancel` | HL_Admin, or the linked Candidate |

Candidate responses use separate `*Self` schemas with no outcome or write-up
field; the write-up lives in its own `meeting_outcome` table, read only on
HL_Admin paths.

**Notifications.** Every scheduling email goes through the shared
Email_Capability, selected by the same `NOTIFIER` setting as the decline email
(`logging` logs the intent only). Recipients are resolved through
identity-service's service-to-service `GET /internal/accounts/{id}/contact`,
authenticated by `IDENTITY_INTERNAL_API_KEY` (must equal identity-service's
value; outside `APP_ENV=dev` the placeholder key refuses to start).

**Reminders.** A Reminder row per party is planned when a Meeting is confirmed
or moved (`meeting_reminder`), due `REMINDER_LEAD_TIME_MINUTES` (default 1440)
before the start. The `ReminderTrigger` selected by `REMINDER_TRIGGER` calls the
dispatcher: `local` ticks at startup and then every
`REMINDER_POLL_INTERVAL_SECONDS` (claiming up to `REMINDER_BATCH_SIZE` rows),
`disabled` dispatches nothing. A Reminder is sent at most once; a cancelled,
completed, moved or started Meeting gets none. In the cloud Environment
`REMINDER_TRIGGER=scheduled` and a cloud scheduler runs
`python -m app.cli reminders-run` (`.kiro/specs/infra-baseline/design.md`).

**Inspecting `.ics` invitations locally.** With `NOTIFIER=email` and
`EMAIL_LOCAL_SINK_MODE=console`, each message is logged with one line per
attachment (`meeting.ics`, `text/calendar`, `method=REQUEST|CANCEL`); the full
bytes are kept in `LocalEmailSink.recorded`. With `EMAIL_LOCAL_SINK_MODE=smtp`
and a local catcher such as Mailpit at `EMAIL_LOCAL_SMTP_URL`, the invitation
arrives as a real attachment you can open in a calendar application.

## Matching contracts (matching-and-scoring)

candidate-service stays the source of truth for the confirmed profile; ai-matching-service
only holds a snapshot of it. Full table of contracts C1 to C6:
`../ai-matching-service/README.md`. What this service provides and calls:

- **C1** `GET /internal/matching/profiles` (keyset pages, `since`, `cursor`, `limit` up to
  200) and `GET /internal/matching/profiles/{record_id}`, behind `X-Internal-Key`
  (`INTERNAL_SERVICE_KEY`). They serve current, non-erased records only. `facts` and
  `facts_version_id` are null until a CV version is Confirmed, so a parsed but unconfirmed
  CV never reaches search or scoring. Contact fields (`contact_email`, `phone_number`,
  `profile_url`) are never exported, and neither are Confirmed facts named like a contact
  detail (email, phone, address, link).
- **C2** is the AI_Notes_Contract of candidate-file-and-admin-notes
  (`GET /internal/candidates/{record_id}/ai-notes`, `INTERNAL_AI_NOTES_TOKEN`). It reads
  only the AI-usable note table; human-only notes are in another table that no matching
  code imports.
- **C3** is called, not served: after a CV version is confirmed, `AiMatchingClient` posts
  `{record_id, facts_version_id, occurred_at}` to ai-matching-service's
  `/internal/profile-events`. A failure is logged and never reaches the Candidate; the
  matching reconciler finds the change.
- **C6** `POST /internal/matching/timeline-events` accepts one event type,
  `match_override_recommended` (an HL_Admin recommended a candidate below the Recommended
  band), idempotent on `idempotency_key`. It appears on the admin timeline and never on the
  Candidate's.

Locally, the two services need the same `INTERNAL_SERVICE_KEY` (default `dev-internal-key`).

## Configuration

Every setting the service reads is documented in `.env.example`; copy it to
`.env` and fill in local values. No secrets are committed to the repository.
