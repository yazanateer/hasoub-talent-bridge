# Cloud Integration_Checks

Black-box checks of a deployed Environment (infra-baseline 5; requirements 8.1 to 8.5).
They drive it through its Public_Origin, at `/api/<prefix>/...` as the SPA does, and
import no service code. Each failure names the interface and how it differs from the
local implementation, for example
`object store: download of the uploaded CV through its link: returned 403 (...), local returns 200`.

## Run

From any service directory (they need only `httpx` and `pytest`):

```bash
CLOUD_BASE_URL=https://<the Public_Origin> \
CLOUD_ADMIN_EMAIL=<an existing HL_Admin> CLOUD_ADMIN_PASSWORD=<its password> \
uv run pytest ../../tests/cloud -m cloud
```

- The first HL_Admin does not come from the API: it is created once with
  `python -m app.cli seed-admin` in the identity-service (`SEED_ADMIN_EMAIL` and
  `SEED_ADMIN_PASSWORD`, 12 characters or more), for example as an ECS one-off task. The
  checks use it to create their own accounts.
- With `CLOUD_BASE_URL` unset they skip. Nothing is read from the environment but the
  variables above and, to tune the waits, `CLOUD_PARSE_TIMEOUT_SECONDS` (300),
  `CLOUD_SCORE_TIMEOUT_SECONDS` (900) and `CLOUD_POLL_INTERVAL_SECONDS` (5).
  `CLOUD_RUN_ID` fixes the run id; otherwise a fresh one names each run's accounts.
  `CLOUD_EMAIL_TIMEOUT_SECONDS` (300) and `CLOUD_REPLACE_TIMEOUT_SECONDS` (420) bound the
  email and Worker waits.
  Locally, `E2E_LOG_DIR=<dir>` keeps each service's output in `<dir>/<service>.log`.
- Data is invented: accounts are `cloudcheck.<run id>.<role>@example.org`, with a made-up
  profile, CV and job. Never put a real person's data through these checks.

## What it checks

`test_flows.py`, in order, each flow building on the one before (a flow whose
predecessor failed is skipped):

1. sign in as an HL_Admin, a Candidate and a Referrer;
2. upload a CV and download it again through its link, byte for byte;
3. wait for the background parse, and confirm it;
4. post a job, wait for the score, and read it as the Candidate and as the HL_Admin: the
   same score and band; the Candidate's has no score components and no record id, the
   HL_Admin's has the components. (A confirmed CV is enough for a score; the review and the
   one-on-one are left out because they email the account, and email is checked on its own.)

`test_email.py`, `test_resilience.py` and `test_edge.py` (infra-baseline 5.2) check the
parts that need more than the Public_Origin's API:

- **email received:** a password-reset email reaches a mailbox that can be read and its
  link works: the new password signs in. Locally the mailbox is the SMTP sink. In an
  Environment it is the team's own address, which has to be verified in SES while the account
  is in its sandbox, and is read over IMAP: set `CLOUD_INBOX_IMAP_HOST`,
  `CLOUD_INBOX_IMAP_USER`, `CLOUD_INBOX_IMAP_PASSWORD` (an app password) and, if it differs
  from the user, `CLOUD_INBOX_ADDRESS`. The check signs that address up as a Candidate (or
  reuses its account) and resets its password. Without them it skips.
- **email to the SES simulator:** a reset for `success+cloudcheck<run>@simulator.amazonses.com`
  must raise SES's send count. Needs `CLOUD_AWS_REGION`; cloud only.
- **a Worker restart:** the ai-matching Worker's task is stopped, a CV is uploaded while it is
  gone, and the parse must finish after ECS starts a replacement. It stops the Environment's
  real Worker task. Needs `CLOUD_AWS_REGION` and your own AWS credentials with
  `ecs:ListTasks`, `ecs:DescribeTasks`, `ecs:StopTask` and `ses:GetAccount`;
  `CLOUD_ENV_NAME` (default `dev`) gives the cluster `hasoub-<env>`. Cloud only.
- **the edge:** a request to an Internal_Route (a real one of each Service, in six spellings,
  with and without a session) returns 404 from the edge; a public route reaches its Service
  and reports the commit it runs; HTTP is redirected to HTTPS. Cloud only.

The run prints, in its header, which of these it is set up for; a skipped check says why
(`-rs`). A run with no AWS access and no mailbox checks less than the full suite.

Later, 5.3 adds erasure, leak scans and cleanup. Until then a run leaves its accounts, its
Candidate and its job in the Environment.

The score takes minutes, not seconds: ai-matching learns about a new job when its
reconciler next runs (every `MATCH_RECONCILE_INTERVAL_SECONDS`, 300 by default in the
cloud), and the check nudges it with a recompute once it can.

## The same checks, locally

`CLOUD_CHECKS_LOCAL=1` runs them against the local stack instead (`DATABASE_URL` set to
anything, and the `*_e2e` databases as in `../e2e/threads/README.md`; `ai_matching_e2e`
needs `CREATE EXTENSION vector`). The local implementations are what the cloud ones must
behave like: a check that passes there and fails in the cloud is a difference, and a check
that fails there is a bug in the check.

```bash
cd backend/services/candidate-service
CLOUD_CHECKS_LOCAL=1 DATABASE_URL=1 uv run pytest ../../tests/cloud -m cloud
```

`test_cloudkit.py` and `test_inbox.py` test the helpers and need no Environment.
