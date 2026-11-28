# Design Document

**Status:** approved (2026-11-28)

## Overview

Job alerts send an Eligible_Candidate one email a day, at 09:00 Israel time, listing the
new jobs that fit them in the Recommended band. The roadmap places the decision in
ai-matching-service and the sending in the shared transactional-email capability
(roadmap slice 11j), and this design follows that:

- **ai-matching-service owns the feature.** It already stores every Match
  (`match_result`), a snapshot of every candidate (`candidate_snapshot`, with lifecycle
  state and confirmed facts) and of every job (`job_snapshot`, with status). It gains the
  Alert_Setting, a ledger of which jobs each candidate has been told about, the
  Job_Alert records, a daily dispatcher and the email adapter.
- **application-service** gains one internal read contract: which of a batch of accounts
  already applied to which jobs (1.4).
- **identity-service** is used as it is: its existing internal contact read gives the
  address and language of an Active (verified) account.
- **candidate-service** adds the account identifier to the erasure request it already
  sends to ai-matching-service (an additive, optional field), so alert records are
  deleted with the rest (5.5).
- **backend/shared** gains the `job_alert` email template (text in three languages and
  layout only; no rule).
- **frontend** gains the setting on the account page, the Stop_Link page and the
  admin line on the candidate record.

No new service, table outside ai-matching-service, broker or language-model call is
added. An Alert_Run reads stored Matches only (NFR 1.2).

### How the rules are met

| Rule | Mechanism |
|------|-----------|
| A job is new for a candidate only once (1.2) | `job_alert_item` has one row per (account, job), created once and never deleted except by erasure. |
| Jobs open before launch are not sent (1.8) | On the first start with alerts enabled, a baseline marks every current Recommended pair on an Open job as `suppressed`. |
| Jobs that fitted while alerts were off are not sent (4.4) | Discovery marks new pairs of a candidate whose setting is off as `suppressed`; turning the setting on first marks the current pairs `suppressed`. |
| At most one email a day, also when a run is repeated (2.1, 5.3) | `job_alert` is unique on (account, business date). |
| A missed day is caught up (2.6) | Unsent items stay `pending` and are picked up by the next run. |
| A failed send is retried and the jobs stay eligible (5.2) | The shared capability retries; on final failure the alert is `failed` and its items go back to `pending`. |

## Architecture

```mermaid
flowchart LR
  subgraph AIM[ai-matching-service]
    D[JobAlertDispatcher<br/>ticks every 60 s] --> R[JobAlertRunService]
    R --> DB[(job_alert_setting<br/>job_alert_item<br/>job_alert<br/>job_alert_run)]
    R --> MR[(match_result<br/>candidate_snapshot<br/>job_snapshot)]
    R --> AC[clients/applications.py]
    R --> IC[clients/identity.py<br/>get_contact]
    R --> N[JobAlertNotifier<br/>shared Email_Capability]
    API1[/candidate/job-alerts/] --> S[JobAlertSettingService]
    API2[/job-alerts/stop/] --> S
    API3[/admin/job-alerts/] --> S
    S --> DB
  end
  AC -->|POST /internal/v1/applied-jobs| APP[application-service]
  IC -->|GET internal account contact| ID[identity-service]
  CAND[candidate-service] -->|POST /erasure-requests<br/>+ account_identifier| AIM
  FE[frontend] --> API1 & API2 & API3
```

### Run, step by step

1. **Tick.** `JobAlertDispatcher` runs inside the ai-matching-service process (the same
   pattern as candidate-service's `DigestDispatcher`). It ticks at start-up and every
   60 seconds. A tick does nothing unless `JOB_ALERTS_ENABLED` is true.
2. **Baseline (once).** If `job_alert_run` has no baseline row, the tick runs the
   baseline in one transaction (1.8) and records it. Decided in task 3.2: the
   baseline suppresses every stored Match on an Open job, in any band and stale or
   not, for every candidate snapshot. A pair that is Possible fit at launch and turns
   Recommended later is still a job that was open at launch, which 1.8 says is never
   sent. The baseline row's `skipped` holds the number of pairs it suppressed; its
   `sent` and `failed` stay 0. A job that was paused or closed at the baseline gets no
   item, so it is new if it reopens (1.7).
3. **Due?** The run for business date *d* (today in `BUSINESS_DAY_TIMEZONE`) is due when
   the local time is at or after `JOB_ALERT_RUN_TIME` and `job_alert_run` has no finished
   row for *d*. A Postgres advisory lock (`pg_try_advisory_lock`) lets one instance run
   it; the others skip the tick.
4. **Discover.** One `INSERT … SELECT … ON CONFLICT DO NOTHING` adds a `job_alert_item`
   for every pair with a non-stale Recommended Match, an Open job and an eligible
   candidate snapshot, with state `pending` when the candidate's setting is on and
   `suppressed` when it is off.
5. **Send.** For each candidate with at least one `pending` item, in batches of 100
   (bounded concurrency `JOB_ALERT_SEND_CONCURRENCY`, default 10):
   1. Ask application-service which of the batch's pending jobs each account applied to;
      mark those items `applied` (1.4).
   2. Insert `job_alert(account, d)`; if the row already exists, skip the candidate (5.3).
   3. Select the pending items whose Match is still Recommended and not stale and whose
      job is still Open, highest score first (1.3, 1.5, 2.2). None left: delete the
      alert row, send nothing (2.3).
   4. Read the contact from identity-service. Not found (not Active, not verified): delete
      the alert row; the items stay `pending` (Eligible_Candidate requires a verified
      email).
   5. Render and send through the shared capability, with idempotency key
      `job-alert:{account}:{d}`. Sent: alert `sent`, items `sent` with the alert id.
      Failed after the capability's retries: alert `failed`, items stay `pending` (5.2).
6. **Finish.** Mark `job_alert_run(d)` finished with counts (sent, skipped, failed).

Decided in task 3.4:

- Only the listed jobs (at most `JOB_ALERT_MAX_JOBS`) become `sent`. The ones beyond the
  limit are only counted in the email ("N more", 2.5), so they stay `pending` and lead
  the next Job_Alert; 1.2 is about a job that was included.
- The send step reads only candidates that are eligible now and whose setting is not
  off, so pending items of a candidate placed or switched off after discovery are not
  sent (1.6, 4.3). Items of an account with no candidate snapshot are never read (5.4).
- A day with nothing left to send (every pending job paused, closed or demoted) and a
  contact that is unavailable or missing both delete the day's alert row, so a later
  run that day can still send. `skipped` counts candidates whose batch or contact was
  unavailable; a candidate already handled today, or with nothing to send, is not
  counted. Counts of several runs on one day add up.
- `JobAlertRunService` takes a session factory, like the workers, and opens a short
  session per step.

A crash part-way is safe: the next tick finds the run unfinished and repeats it; the
unique alert row stops a second email to anyone already handled (5.3). If the platform
is down at 09:00 the run happens at the first tick after start-up that day; if it is
down all day, the next day's run sends everything still pending (2.6).

## Components and Interfaces

All new backend code is in `backend/services/ai-matching-service/` unless stated.

### Configuration (`app/core/config.py`, `.env.example`)

| Setting | Default | Meaning |
|---------|---------|---------|
| `JOB_ALERTS_ENABLED` | `false` | Master switch; the dispatcher is idle when false. |
| `JOB_ALERT_RUN_TIME` | `09:00` | Local time of the Alert_Run (2.4); `HH:MM`, validated at start-up. |
| `BUSINESS_DAY_TIMEZONE` | `Asia/Jerusalem` | Counts the day and the run time; an unknown zone fails at start-up. |
| `JOB_ALERT_MAX_JOBS` | `10` | Jobs listed in one email (2.5). |
| `JOB_ALERT_SEND_CONCURRENCY` | `10` | Parallel sends. |
| `JOB_ALERT_LINK_SECRET` | none, required when enabled | HMAC key of the Stop_Link token. |
| `JOB_ALERT_LINK_TTL_DAYS` | `90` | Stop_Link lifetime (4.5). |
| `EMAIL_LINK_BASE_URL` | `http://localhost:5173` | Origin for links in the email (same name as candidate-service). |
| `APPLICATION_SERVICE_INTERNAL_API_KEY` | none | Key for the applied-jobs contract. |
| `IDENTITY_INTERNAL_API_KEY` | none | Key for the identity contact read. |
| `EMAIL_*` | as in the shared capability | Sender kind and SMTP sink, as the other services. |

### Models (`app/models/job_alert.py`)

See Data Models.

### `app/services/job_alert_rules.py` (pure)

```python
def business_date(now: datetime, tz: ZoneInfo) -> date
def run_is_due(now: datetime, tz: ZoneInfo, run_time: time, finished: bool) -> bool
def choose_jobs(items: Sequence[Candidate], limit: int) -> tuple[list[Candidate], int]  # listed, more
def is_eligible(snapshot: CandidateSnapshot) -> bool  # Approved_Active and confirmed facts
```

`is_eligible` is stricter than the snapshot's own `eligible` flag (which is true for any
non-Declined record with confirmed facts, for matching): alerts need `lifecycle_state ==
"Approved_Active"` (glossary, 1.6). Placed candidates are therefore never alerted.

### `app/services/job_alert_run.py` — `JobAlertRunService`

```python
class JobAlertRunService:
    async def baseline(self) -> int                       # 1.8; returns rows suppressed
    async def tick(self) -> RunOutcome | None              # due check, lock, run
    async def run(self, day: date) -> RunOutcome           # steps 4 to 6
```

Runs outside any request; opens its own sessions; never holds a transaction across a
peer call (the convention of the other services).

### Operator command (`python -m app.cli job-alerts-run`)

Added in task 5.1, approved 2026-11-29: the end-to-end test needs to start a run on
demand, and an operator may need to re-run a missed day. `job-alerts-run [--date
YYYY-MM-DD] [--baseline]` runs one business day now (today in `BUSINESS_DAY_TIMEZONE` by
default) through `JobAlertRunService.run_now`, under the same advisory lock as the tick,
so it never races a dispatcher; it exits 3 when the lock is taken. `--baseline` runs the
one-time baseline first (a no-op once done). It refuses (exit 2) while
`JOB_ALERTS_ENABLED` is false. Re-running a day sends nothing more (5.3). The e2e harness
keeps each service's environment (`Stack.envs`) and runs a service's command with it
(`Stack.run_cli`).

### `app/services/job_alert_settings.py` — `JobAlertSettingService`

```python
class JobAlertSettingService:
    async def get_own(self, session: Session) -> JobAlertSettingSelf
    async def set_own(self, session: Session, enabled: bool) -> JobAlertSettingSelf
    async def stop(self, token: str) -> StopOutcome        # Stopped | Invalid
    async def get_for_admin(self, session: Session, record_id: str) -> JobAlertSettingAdmin
    async def ensure_row(self, account_identifier: str, record_id: str) -> None
```

- `get_own` / `set_own`: Candidate only, own account only (from the session, never from
  the body). Turning on marks the candidate's current Recommended pairs on Open jobs
  that have no item as `suppressed`, in the same transaction (4.4). Turning off takes
  effect from the next run (4.3): the run reads the setting per candidate.
- `ensure_row`: called by the snapshot sync when a candidate snapshot first becomes
  `is_eligible`; creates the setting `on` (4.6) and never changes an existing row.
  A candidate with no row is treated as on and gets one at the next sync.
- `stop`: verifies the token (below). Valid: the setting goes off, `Stopped`. Altered,
  expired, wrong purpose or unknown account: no change, `Invalid` (4.5).
- `get_for_admin`: HL_Admin only; returns `enabled` and the last `sent_at` (6.1). There
  is no admin write method (6.2).

Every method re-checks the role; the router also has the role dependency (NFR 2.1).

Decided in task 2.4, where the above left it open:

- `set_own` for a Candidate with no snapshot yet (no confirmed CV): 404 `not_found`.
  `record_id` is required and only the snapshot knows it; the setting can be chosen
  once the CV is confirmed, and the account page shows the switch from then on.
- The suppression on turning on runs only on a change from off to on. Run on every
  "on", it would hide a pair found while on that is still waiting for the next run.
- `stop` for a valid link whose account has no row yet but has a snapshot creates the
  row `off`; an account with neither is `Invalid`.
- `get_for_admin` finds the account from the record's snapshot, or from the setting
  row when the snapshot is gone; neither is 404. `last_sent_at` is the newest `sent_at`
  of a `sent` alert; no row reads as `enabled: true`.
- The `job-alerts` tag joins the tags whose validation errors use the error envelope.

### Stop_Link token (`app/services/job_alert_token.py`)

`base64url(payload) + "." + base64url(HMAC-SHA256(secret, payload))`, payload
`{"a": account_identifier, "p": "job-alert-stop", "e": expiry_unix}`. Compared with
`hmac.compare_digest`. No database row; the setting change is idempotent. The token
names an account identifier only, never an email.

### Routers

| Route | Auth | Body / response | Requirement |
|-------|------|-----------------|-------------|
| `GET /candidate/job-alerts/setting` | Candidate | `JobAlertSettingSelf {enabled}` | 4.1 |
| `PUT /candidate/job-alerts/setting` | Candidate | `{enabled: bool}` → `JobAlertSettingSelf` | 4.1, 4.3, 4.4 |
| `POST /job-alerts/stop` | none | `{token}` → `200 {result: "stopped"}` or `400 {result: "invalid"}` | 4.2, 4.5 |
| `GET /admin/job-alerts/candidates/{record_id}` | HL_Admin | `JobAlertSettingAdmin {enabled, last_sent_at}` | 6.1, 6.2 |

`app/api/candidate_job_alerts.py`, `app/api/job_alert_stop.py`,
`app/api/admin_job_alerts.py`, included in `app/api/router.py`. Candidates and
Referrers asking for the admin route get 403; there is no route that takes another
account's identifier for a Candidate (6.3). The stop route is rate-limited by the
existing per-IP limiter if one is configured; it reveals nothing either way (4.5).

### Clients

- `app/clients/applications.py` — `AppliedJobsClient.applied_jobs(account_ids) ->
  dict[str, set[str]]`, batches of 100, fixed-message `AppliedJobsUnavailableError`.
  When unavailable, the run skips that batch's candidates for the day (their items stay
  `pending`) rather than risk alerting about a job already applied to.
- `app/clients/identity.py` — gains `get_contact(account_identifier) -> Contact | None`
  over identity-service's existing internal contact read (`{email, preferred_locale}`,
  404 for a non-Active account), with `IDENTITY_INTERNAL_API_KEY`.

### application-service: applied-jobs contract

`POST /internal/v1/applied-jobs` behind `require_internal_api_key`, following
`app/schemas/contract.py`: body `{account_ids: [uuid] (1..100)}`, response
`{applied: {account_id: [job_id]}}` with every requested id present (empty list when
none). Every status counts, Stale and closed included (1.4). Identifiers only.
New files: `app/api/internal_applied_jobs.py`, `app/services/applied_jobs.py`,
schemas in `app/schemas/contract.py`.

### candidate-service: erasure request

`ErasureRequestIn` (the contract ai-matching-service publishes) gains an optional
`account_identifier`. candidate-service's existing erasure client sends it. When
present, ai-matching-service deletes the candidate's `job_alert_setting`,
`job_alert_item` and `job_alert` rows in the same transaction as the artifact erasure
(5.5). Older callers without the field keep working (additive change).

Found in task 1.2: candidate-service overwrites the record's `account_identifier`
(`erased:{record_id}`) in the local step, before the downstream call, so the client
cannot read it from the record. `fulfil` therefore keeps it on the request, as it
already keeps `downstream_cv_version_ids`: a nullable `deletion_request.
downstream_account_identifier` (String(64), revision
`0012_deletion_downstream_account`), set when the request moves to `Erasing`, sent on
every downstream attempt including retries, and cleared at the `Completed` commit. A
request left pending from before the column has none; the field is then left out of
the body, which is the original contract.

### Email: `JobAlertNotifier` (`app/services/job_alert_email.py`)

A thin adapter, like the other services' notifiers: it builds the template context from
already-owned data and calls the shared `Email_Capability`. Adds the dependency
`hasoub-shared-notifications` (path `../../shared`, as application-service) and the
`email_delivery` table through the shared `DeliveryStore` pattern
(`app/services/email_delivery.py`, copied from application-service's SQL store).

Template `backend/shared/shared/email/templates/job_alert/` with `en`, `ar`, `he`, each
a one-line subject and a plain-text body, like every shared template. (Changed in task
3.3, approved 2026-11-28: the shared capability renders `string.Template` text only and
its senders send a text part only, so there is no HTML version; requirements 3.2 and
NFR 3.2 are amended to match. The message carries its locale, which the sender puts in
`Content-Language`, so mail clients lay Arabic and Hebrew right to left.)

`string.Template` has no loops, so the notifier renders the job list itself into one
`${jobs}` value, one block per job: title, company, location or the remote label, the
band label, the job link. The band label is read from `app/data/templates/{lang}.json`
(`bands`); the other per-job words (remote label, band prefix, the "N more" line) are in
their own file, `app/data/job_alert.json`, so the sentence templates, whose words the
grounding check reads, stay unchanged. The template holds the fixed text: the greeting, the guide-not-a-promise
sentence (3.3), and the matches, Stop_Link and settings links. `${more}` is the "and N
more" line, or empty. Context per job: `title`, `company_name`, `location` or the remote
label, `band_label` (localized "Recommended"), `job_url`
(`{EMAIL_LINK_BASE_URL}/candidate/jobs/{job_id}`). Plus `more_count`, `matches_url`
(`/candidate/matches`), `stop_url` (`/job-alerts/stop?token=…`), `settings_url`
(`/account`). Fixed text: the band is a guide, not a promise; the candidate may apply
to any job at any score (3.3). No numeric score, no promise of contact (3.4, 3.6). The
context has no field for a note, a write-up, an assessment or another candidate (3.5).
The locale comes from identity's `preferred_locale`, `en` when missing (3.2).

### Frontend

- `src/pages/AccountPage.tsx`: for Candidates, a "Job alerts" switch backed by
  `useJobAlertSetting` (TanStack Query, GET and PUT), with a one-line explanation
  (daily, at most once, Recommended jobs only).
- `src/pages/JobAlertStopPage.tsx` at `/job-alerts/stop`, public: reads `token` from the
  query, POSTs it once on load, shows "You will no longer get job alerts" with a link to
  the account page, or the neutral "This link can't be used. You can change job alerts
  on your account page." (4.2, 4.5). A GET alone never changes anything, so a mail
  scanner that only fetches the link does not unsubscribe the candidate.
- Admin candidate record: one line "Job alerts: on / off · last sent {date}" from
  `GET /admin/job-alerts/candidates/{record_id}`; "unavailable" when the call fails.
- Keys under `jobAlerts.*` in `en.json`, `ar.json`, `he.json` (NFR 3.1); RTL-safe.

## Data Models

All in ai-matching-service's own database, one Alembic revision.

```text
job_alert_setting
  account_identifier  varchar(64)  PK
  record_id           varchar(64)  not null, index
  enabled             boolean      not null
  changed_at          timestamptz  not null
  created_at          timestamptz  not null

job_alert_item
  account_identifier  varchar(64)  ┐ PK
  job_id              varchar(64)  ┘
  state               text  CHECK IN ('pending','sent','suppressed','applied')
  discovered_at       timestamptz  not null
  job_alert_id        uuid null    FK job_alert(id) ON DELETE SET NULL
  index (state, account_identifier)

job_alert
  id                  uuid         PK
  account_identifier  varchar(64)  not null
  business_date       date         not null
  state               text  CHECK IN ('preparing','sent','failed')
  job_ids             text[]       not null default '{}'   -- the Jobs listed (5.1)
  created_at          timestamptz  not null
  sent_at             timestamptz  null
  UNIQUE (account_identifier, business_date)               -- 2.1, 5.3

job_alert_run
  business_date       date         PK   -- '0001-01-01' marks the baseline
  started_at          timestamptz  not null
  finished_at         timestamptz  null
  sent / skipped / failed   integer not null default 0
```

Pydantic schemas (`app/schemas/job_alerts.py`): `JobAlertSettingSelf {enabled}`,
`JobAlertSettingIn {enabled}` (`extra="forbid"`), `JobAlertSettingAdmin {enabled,
last_sent_at}`, `StopIn {token}`, `StopOut {result}`. Separate self and admin shapes,
per `structure.md`. None has an email or a name.

Local demo purge (found in task 2.2; the service's purge test requires every table
to be purged or deliberately ignored): `job_alert_setting` by account and by record,
`job_alert` by account, and `job_alert_item` by account and by job (an item need not
point at an alert) are removed for demo accounts and demo jobs. `job_alert_run` is
ignored: dates and counts only, no person or job id.

An item is never moved out of `sent`, `suppressed` or `applied`; only `pending` items
change state. That is what makes "never sent twice" (1.2) and "not sent after being
off" (4.4) hold. A paused job keeps its `pending` items, so reopening it sends them
(1.7); a job paused when the baseline ran gets no item then, so it is new when it
reopens.

## Sequence / Data Flow

```mermaid
sequenceDiagram
  participant D as Dispatcher
  participant R as RunService
  participant DB as ai-matching DB
  participant A as application-service
  participant I as identity-service
  participant E as Email_Capability
  D->>R: tick()
  R->>DB: due? lock, discover items
  loop batch of 100 candidates with pending items
    R->>A: POST /internal/v1/applied-jobs
    R->>DB: mark applied; insert job_alert (unique)
    R->>DB: pick ≤10 by score (still Recommended, still Open)
    R->>I: get contact
    R->>E: send job_alert (idempotency key)
    R->>DB: sent → items sent | failed → items stay pending
  end
  R->>DB: run finished
```

## Error Handling

| Failure | Behaviour | Requirement |
|---------|-----------|-------------|
| application-service down | That batch is skipped for the day, items stay pending, counted as skipped; logged without addresses | 1.4, 2.6 |
| identity-service down | Same as above for that candidate | 2.6 |
| Contact 404 (not Active or not verified) | No email, items stay pending | glossary |
| Send fails after retries | `job_alert` failed, items pending, next run retries | 5.2 |
| Two instances tick together | Advisory lock: one runs | 5.3 |
| Run repeated for the same day | Unique alert row: no second email | 5.3 |
| Invalid or expired Stop_Link | 400 `invalid`, no change, neutral page | 4.5 |
| `JOB_ALERT_LINK_SECRET` missing while enabled, bad run time or timezone | Start-up fails with a fixed message | 2.4 |

Logs carry account identifiers and counts only, never an email or a name (NFR 2.2).

## Testing Strategy

- **Unit (no database):** `business_date` and `run_is_due` on both 2026 daylight-saving
  dates and around 09:00; `choose_jobs` ordering, the ten-job limit and `more_count`;
  `is_eligible` for every lifecycle state; token round-trip, tampering, expiry, wrong
  purpose; template rendering in three languages (RTL attribute, plain text equals HTML
  text, no digit score, the guide sentence present, no forbidden keys in the context).
- **Integration (ai-matching-service, `DATABASE_URL`):** baseline suppresses existing
  pairs and the first run sends only later ones (1.8); a job sent once is never sent
  again after an edit or a score change (1.2); Possible fit, Stretch, stale, paused and
  closed jobs are not sent (1.3, 1.5); applied jobs are not sent (1.4); a placed or
  unconfirmed candidate gets nothing (1.6); reopen sends (1.7); one email with all jobs
  by score, at most ten (2.2, 2.5); no matches, no email (2.3); a missed day catches up
  with one email (2.6); off stops from the next run, on does not send the jobs from
  the off period (4.3, 4.4); default on for a newly eligible candidate (4.6); failed
  send keeps the jobs pending (5.2); the run started twice and two concurrent ticks
  send one email each (5.3); erasure deletes the rows (5.5); routes: 401, 403 for the
  wrong role, own setting only, admin read and no admin write (4.1, 6.1–6.3).
- **application-service:** the applied-jobs contract: wrong key 401 with no read, 101
  ids 422, every id answered, Stale and closed statuses counted.
- **Frontend (Vitest):** the account switch, the stop page's two outcomes (it POSTs once
  and GET alone changes nothing), the admin line, RTL rendering, keys in three locales.
- **End to end (`backend/tests/e2e`):** with all services, a job created after launch
  that scores Recommended reaches the local mail sink in the candidate's language; the
  Stop_Link from that email turns alerts off.
- **Performance (pytest `slow`):** 5,000 eligible candidates and 500 open jobs with
  stored matches and fake peers finish a run within 15 minutes (NFR 1.1).

## Requirements Traceability

| Requirement | Design element |
|-------------|----------------|
| 1.1 | Discover step, `pending` items |
| 1.2 | `job_alert_item` PK; final states never change |
| 1.3 | Recommended filter at discover and at send |
| 1.4 | applied-jobs contract, `applied` state |
| 1.5 | Open-job filter at send |
| 1.6 | `is_eligible` (Approved_Active, confirmed facts) |
| 1.7 | Paused jobs keep `pending` items |
| 1.8 | Baseline run |
| 2.1 | `job_alert` unique (account, business date) |
| 2.2 | Ordering by score in the send step |
| 2.3 | No items left: no alert row, no email |
| 2.4 | `JOB_ALERT_RUN_TIME`, `BUSINESS_DAY_TIMEZONE`, dispatcher |
| 2.5 | `JOB_ALERT_MAX_JOBS`, `more_count`, `matches_url` |
| 2.6 | Pending items carry over; first tick after start-up |
| 3.1 | Template context per job |
| 3.2 | `preferred_locale`, three templates, RTL |
| 3.3, 3.4, 3.6 | Fixed template text; band label only |
| 3.5 | Context has no such field |
| 3.7 | `stop_url`, `settings_url` |
| 4.1 | Candidate routes, account page switch |
| 4.2, 4.5 | Stop_Link token, stop route and page |
| 4.3 | Run reads the setting per candidate |
| 4.4 | Suppression on discover while off and on switch-on |
| 4.6 | `ensure_row` on first eligibility |
| 4.7 | One daily run; no frequency setting |
| 5.1 | `job_alert` row with `job_ids`, `sent_at` |
| 5.2 | Shared capability retries; `failed`, items stay pending |
| 5.3 | Unique alert row, advisory lock |
| 5.4 | Only candidate snapshots are alerted |
| 5.5 | `account_identifier` in the erasure request |
| 6.1 | Admin route, admin line on the candidate record |
| 6.2 | No admin write route or method |
| 6.3 | Role checks; own account from the session |
| NFR 1.1 | Batches, bounded concurrency, performance test |
| NFR 1.2 | Stored `match_result` only; no scoring or model call |
| NFR 2.1 | Router dependency plus service re-check |
| NFR 2.2 | Logs with identifiers and counts only |
| NFR 3.1 | `jobAlerts.*` keys, three templates |
| NFR 3.2 | Plain-text body |
