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
  email and Worker waits; `CLOUD_LOG_SETTLE_SECONDS` (90) lets logs reach CloudWatch before they
  are searched.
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

`test_erasure.py` (infra-baseline 5.3) runs last, because it erases what the others made:

- **erased:** each Candidate of the run asks for deletion through the product's own flow and an
  HL_Admin fulfils it; the admin and Candidate reads then answer 404, the erasure record
  exists, the Candidate is not found by name, and the CV's download link, minted just before,
  no longer serves the file (404, or 403 where S3 does not say which).
- **forgotten** (`slow`): what ai-matching derived from the Candidate (matches, the ranking)
  is gone too. ai-matching forgets it when its reconciler next makes a full pass, every
  twelfth, so this waits up to `CLOUD_FORGET_TIMEOUT_SECONDS` (4500): about an hour at the
  cloud's 300-second interval, minutes locally. `-m 'cloud and not slow'` leaves it out.
- **no leak:** a marker (`CCMARK<run id>`) is in every profile, CV and job of the run, and the
  Candidates' names and addresses are invented. None of them may appear in a log group of the
  Environment (`/hasoub/<env>/*`; needs `CLOUD_AWS_REGION` and `logs:DescribeLogGroups` and
  `logs:FilterLogEvents`) or in a Sentry issue (needs `CLOUD_SENTRY_TOKEN` with `event:read`,
  `CLOUD_SENTRY_ORG`, and `CLOUD_SENTRY_URL` if it is not sentry.io). The log search first checks
  that the run's own sign-ins are in the logs, so a clean result means something, and it names
  the group and the term, never the line. Sentry's issue search reads titles and messages, not
  every byte of an event: a clean result is evidence, not proof.

When the run ends, its accounts are disabled and its jobs closed (the seed HL_Admin is left
alone), so the suite can run again; an account the run reused, such as the team's mailbox, is
made active again by the next run. If the erasure fails, the Candidate's data is still in the
Environment: read the failure and finish the erasure by hand before the next run.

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

`test_cloudkit.py`, `test_inbox.py` and `test_runstate.py` test the helpers and need no
Environment.
