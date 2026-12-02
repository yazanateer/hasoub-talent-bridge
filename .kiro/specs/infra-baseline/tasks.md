# Implementation Plan

**Status:** approved (2026-11-29)

## Overview

Tasks follow `design.md` (approved 2026-11-29). Requirement ids are `<n>.<m>` as in
`requirements.md`; `NFR n.m` refers to the non-functional requirements. Order: what
every Service shares (version, images, error tracking), then each Cloud_Implementation
behind its existing factory, all testable without an AWS account; then the
Infrastructure_Code module by module; then the Pipeline; then the Integration_Checks;
then the documentation. Groups 1 and 2 change application code and keep every local
default; groups 3 to 6 add `infra/`, workflows and tests. Nothing here applies to a real
account: provisioning follows the tasks, once the Open Questions marked "blocks
provisioning" are answered.

Conventions for every task:

- A backend task is done when `uv run ruff check .`, `uv run ruff format --check .`,
  `uv run mypy .` and `uv run pytest` pass in each service it touches.
- A frontend task is done when `npm run lint && npm run format:check && npm run typecheck && npm run test && npm run build` pass.
- An `infra/` task is done when `terraform fmt -check -recursive`, `terraform validate`
  (per module and `envs/dev`) and `tflint` pass, with no AWS credentials.
- AWS calls are tested with `moto`, or `botocore.stub.Stubber` where `moto` lacks the
  API. No test needs an AWS account or network.
- `boto3` is imported only inside the Cloud_Implementation modules named in the design.
- A Cloud_Implementation runs the same test cases as its local twin, by parametrizing
  the existing test module over both kinds.
- No log line, error report or pipeline output carries a credential or
  Private_Candidate_Data.

## Tasks

- [ ] 1. What every Service shares
  - [x] 1.1 Report the running commit
    - `/health/live` in all five Services returns `{"status": "alive", "version": <GIT_SHA or "local">}`; `GIT_SHA` is a new optional setting in each `Settings` and `.env.example`.
    - Tests: the field is present, `"local"` without the setting, the value with it; `/health/ready` unchanged.
    - _Requirements: 7.7, 2.8_
  - [x] 1.2 Service_Images
    - A `Dockerfile` and `.dockerignore` in each Service directory as the design says: `python:3.12-slim`, `uv sync --frozen --no-dev`, non-root user, `GIT_SHA` build argument, `.env*`, `.venv` and `tests` excluded.
    - A CI job builds the image of each changed Service (no push) and fails if a `.env` file is inside it.
    - _Requirements: 2.1, 5.3_
  - [x] 1.3 Error tracking in the Services
    - `backend/shared/shared/observability/sentry.py`: `init_error_tracking(service, release, dsn)` and the `before_send` scrubber (no bodies, query strings, cookies, or headers other than the route; `send_default_pii=False`). Each Service calls it at start-up when `SENTRY_DSN` is set; the setting is in each `.env.example`, empty.
    - `sentry-sdk` added to `backend/shared` (the design names it).
    - Tests: the scrubber on a sample event holding an email, a CV snippet and an `Authorization` header; nothing sent without a DSN.
    - _Requirements: 7.3, 7.4, 5.4, NFR 1.3_
  - [x] 1.4 Error tracking in the SPA
    - `@sentry/react` initialised in `src/main.tsx` only when `VITE_SENTRY_DSN` is set, with the same scrubbing rules and the build's commit as release.
    - Tests: the `beforeSend` scrubber; nothing initialised without the DSN.
    - _Requirements: 7.3, 7.4_
  - [x] 1.5 Keep the local setup free of AWS
    - A static test in each Service (and `backend/shared`) fails if `boto3` or `botocore` is imported outside the Cloud_Implementation modules.
    - _Requirements: 4.10_

- [ ] 2. Cloud implementations behind the existing Switches
  - [x] 2.1 `SesEmailSender`
    - `backend/shared/shared/email/senders/ses.py`; `build_email_sender` accepts `ses` (moved from reserved to known) and names a missing `SES_SENDER_ADDRESS`, `SES_CONFIGURATION_SET` or `CLOUD_REGION`. `boto3` and `moto` added to `backend/shared`.
    - SES v2 `SendEmail`; throttling and 5xx are transient outcomes, a rejected address is permanent.
    - Tests: the shared sender test cases run for `local` and `ses`; outcome mapping; the missing-setting errors.
    - _Requirements: 4.2, 4.8_
  - [x] 2.2 `S3ObjectStore`
    - `candidate-service/app/services/object_storage_s3.py`; `build_object_store` accepts `s3` and names a missing `OBJECT_STORE_BUCKET` or `CLOUD_REGION`.
    - Presigned PUT and GET with the local time limits; delete raises `ObjectStoreError` when S3 refuses.
    - Tests: the existing object store cases for `local` and `s3`; a refused delete makes the erasure report a failure, as locally.
    - _Requirements: 4.3, 4.8, 4.9, NFR 1.5_
  - [x] 2.3 `SqsQueue` and Worker in application-service
    - `app/worker/queue_sqs.py`; `build_queue` accepts `sqs` and names a missing `QUEUE_URL`. `python -m app.worker` runs the consumer alone (the API process only sends when `QUEUE_KIND=sqs`).
    - Long poll, delete on success, visible again on failure; `QUEUE_MAX_ATTEMPTS` matches the DLQ's `maxReceiveCount`.
    - Tests: the existing queue cases for `local` and `sqs`; a failing handler is retried, then the message lands in the DLQ; a consumer stopped mid-message loses nothing.
    - _Requirements: 4.4, 4.8, 8.2_
  - [x] 2.4 `SqsQueue` and Worker in ai-matching-service
    - As 2.3, in `app/services/queue_sqs.py` and `python -m app.worker`; the visibility timeout covers a CV parse (300 seconds).
    - Tests: as 2.3, with a parse task and a match task.
    - _Requirements: 4.4, 4.8, 8.2_
  - [x] 2.5 `BedrockModelClient`
    - `app/services/model_client_bedrock.py`; `build_model_client` accepts `bedrock` and names a missing `BEDROCK_MODEL_SMALL`, `BEDROCK_MODEL_LARGE` or `CLOUD_REGION`. Converse API with structured JSON output; the small model for extraction and routing, the large one for guidance and Answers.
    - It is wrapped by the existing `LoggedModelClient`, unchanged.
    - Tests (Stubber): each `ModelClient` method parses a recorded Bedrock response into the same draft types as the stub; the input guard, the `model_invocation` row and grounding behave as with the stub; a timeout and an error raise what callers already handle.
    - _Requirements: 4.5, 4.8_
  - [x] 2.6 `BedrockEmbeddingClient`
    - `app/services/embeddings_bedrock.py`; the embedding factory accepts `bedrock` and names a missing `BEDROCK_EMBEDDING_MODEL`. Cohere Embed Multilingual v3, `search_document` for profiles and jobs, `search_query` for questions, 1024 dimensions.
    - Tests (Stubber): vectors of 1024 floats; a wrong dimension fails loudly; batch splitting at the model's limit.
    - _Requirements: 4.5, 4.8_
  - [x] 2.7 Widen `AuthProvider` without changing local behaviour
    - The protocol in `identity-service/app/services/auth_provider/base.py` gains `create_user`, `check_password`, `set_password` and `delete_user` as the design writes them; `hash_password` and `verify_password` leave the protocol. `LocalAuthProvider` implements them with today's bcrypt hashing; `AuthService`, `AccountService`, `seed.py` and the Google sign-in path call the new methods.
    - Tests: every existing identity test passes unchanged; the timing-safe check for an unknown email is kept.
    - _Requirements: 4.1, 4.10_
  - [x] 2.8 `CognitoAuthProvider`
    - `app/services/auth_provider/cognito.py`; `build_auth_provider` accepts `cognito` and names a missing `COGNITO_USER_POOL_ID`, `COGNITO_CLIENT_ID` or `CLOUD_REGION`.
    - `AdminCreateUser` in the role's group, `AdminInitiateAuth` to check a password, `AdminSetUserPassword`, `AdminDeleteUser`; no hash stored; tokens stay identity's own.
    - Tests (moto and Stubber): registration puts the user in the right group; sign-in succeeds and fails as locally; a password reset changes the pool's password; a Google-only account has none; erasure deletes the pool user.
    - _Requirements: 4.1, 4.8, NFR 1.5_
  - [x] 2.9 Scheduled reminders in candidate-service
    - `REMINDER_TRIGGER=scheduled` (known kind) runs no loop; `python -m app.cli reminders-run` calls `ReminderDispatcher.dispatch_due` once inside an advisory lock released on its own connection.
    - Tests: no loop with `scheduled`; the command sends due reminders once; a second run while the lock is held does nothing.
    - _Requirements: 4.6_
  - [x] 2.10 Scheduled expiry sweep in job-service
    - As 2.9: `EXPIRY_SWEEP_TRIGGER=scheduled` and `python -m app.cli expiry-sweep-run`.
    - _Requirements: 4.6_
  - [x] 2.11 Scheduled sweeps in application-service
    - As 2.9: `SWEEP_TRIGGER=scheduled` and `python -m app.cli sweep-run`.
    - _Requirements: 4.6_
  - [x] 2.12 Refuse local placeholders outside dev
    - With `APP_ENV` other than `dev`, every Service refuses to start while any credential it uses still has its `.env.example` value, naming the setting; add the check where a Service lacks it.
    - Tests: per Service, each credential setting with its example value and `APP_ENV=aws-dev` fails start-up with its name.
    - _Requirements: 5.5, 4.8_

- [ ] 3. Infrastructure_Code
  - [x] 3.1 State, CI access and checks
    - `infra/bootstrap/`: state bucket (versioned, KMS, public access blocked) and the GitHub OIDC role trusting only this repository's `main` and the `dev` environment. `.gitignore` for state and plan files.
    - A CI job runs `terraform fmt -check -recursive`, `validate` and `tflint` on every change under `infra/`.
    - _Requirements: 1.3, 1.5, 1.7, NFR 4.2_
  - [x] 3.2 Network
    - `infra/modules/network/`: VPC, two public subnets, the task, ALB and database security groups as the design writes them, the Cloud Map private namespace.
    - _Requirements: 3.5, 6.4, NFR 3.3_
  - [x] 3.3 Database
    - `infra/modules/database/`: RDS PostgreSQL 17 `db.t4g.micro`, encrypted, `rds.force_ssl=1`, not public, daily backups kept 7 days, deletion protection, RDS-managed master secret, backup-failure event subscription.
    - `infra/scripts/db-bootstrap.sql`: one database and one `NOSUPERUSER NOCREATEDB NOCREATEROLE` role per Service, `REVOKE CONNECT ... FROM PUBLIC`, `vector` in ai_matching; idempotent. A test runs it twice against the local Postgres and checks that a role cannot connect to another Service's database and cannot create an extension.
    - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.6, 3.7, 3.8, 3.9, 3.12, NFR 1.1_
  - [x] 3.4 Storage and queues
    - `infra/modules/storage/`: the private CV bucket (SSE; no CORS, since uploads go through candidate-service, see design 2.2 note) and the private SPA bucket.
    - `infra/modules/queues/`: a queue and DLQ for application-service, and two for ai-matching-service (Parse_Jobs and match tasks, design 2.4 note), `maxReceiveCount` and visibility timeout as the design writes them.
    - _Requirements: 4.3, 4.4, NFR 1.1_
  - [x] 3.5 Secrets
    - `infra/modules/secrets/`: the KMS key and the SSM parameter names under `/hasoub/dev/<service>/` and `/hasoub/dev/shared/`, created with a placeholder and `ignore_changes` on the value, so no value is in state.
    - _Requirements: 5.1, 5.2, 1.7_
  - [x] 3.6 Cognito and SES
    - `infra/modules/identity/`: the user pool, the three groups (`HL_Admin`, `Candidate`, `Referrer`), an app client with no secret allowing `ADMIN_USER_PASSWORD_AUTH`, and a password policy of at least 12 characters with no character-class requirement (implementation note, task 2.8).
    - `infra/modules/email/`: the SES sender identity and configuration set.
    - _Requirements: 4.1, 4.2_
  - [x] 3.7 Services and Workers
    - `infra/modules/service/`: task definition, ECR repository, execution and task roles with the least privilege the design lists, log group (30 days), target group on `/health/ready` or container health check, Cloud Map registration, circuit breaker with rollback, ECS Exec on.
    - `envs/dev` calls it for the five Services and the two Workers with the cloud Switch values; every `<SERVICE>_SERVICE_BASE_URL` is the target's Cloud Map name, so ai-matching reads jobs and AI-usable notes with `JOB_SOURCE_KIND=http` and `NOTES_SOURCE_KIND=http` inside the Environment.
    - _Requirements: 2.3, 2.4, 2.7, 4.7, 5.2, 5.7, 7.1, NFR 1.4, NFR 2.1_
  - [x] 3.8 Public_Origin
    - `infra/modules/edge/`: CloudFront with the SPA origin (Origin Access Control) and the ALB origin for `/api/*`, HTTP redirected to HTTPS; the CloudFront Function; the ALB with one rule per Service on `X-Hasoub-Service` and `X-Origin-Verify`, 403 otherwise.
    - JavaScript unit tests for the function: prefix removed, header set, unknown service 404, `internal/` 404.
    - _Requirements: 6.1, 6.2, 6.3, 6.5, 6.7_
  - [x] 3.9 Schedules
    - `infra/modules/scheduler/`: EventBridge Scheduler schedules that run the commands of 2.9 to 2.11 as one-off tasks of each Service's current task definition.
    - _Requirements: 4.6_
  - [x] 3.10 Monitoring and budget
    - `infra/modules/monitoring/`: SNS topic with the email inputs; alarms for healthy count, 5xx rate, DLQ messages, RDS backup failure; the Route 53 health check on the Public_Origin; the AWS Budgets alert at 80 percent. Each alarm description names the Environment, the Service and its log group link.
    - _Requirements: 7.1, 7.2, 7.5, 7.6, 3.12, NFR 3.2_
  - [x] 3.11 The `dev` Environment
    - `infra/envs/dev/`: the module calls, the documented inputs, `default_tags` and the `Service` tag, the S3 backend with `use_lockfile`.
    - `terraform test` with mocked providers: every resource carries the three tags; no output holds a credential.
    - _Requirements: 1.1, 1.6, 1.7, NFR 1.2_

- [ ] 4. Pipeline
  - [x] 4.1 Infrastructure workflow
    - `.github/workflows/infra.yml`: on pull requests, plan posted on the pull request; on `main`, apply after approval in the `dev` environment; weekly `plan -detailed-exitcode` that fails on drift.
    - _Requirements: 1.2, 1.4, 1.7_
  - [x] 4.2 Service deployment
    - `.github/workflows/deploy.yml`: per changed Service, build and push the image tagged with the commit, register the task definition, run `alembic upgrade head` as a one-off task and stop on failure with its log, update the service and wait for it to be stable, write `/hasoub/dev/deployed/<service>`. Values are masked.
    - _Requirements: 2.1, 2.4, 2.5, 2.7, 2.8, 5.4_
  - [x] 4.3 SPA deployment
    - In `deploy.yml`: build with `VITE_API_BASE=/api`, sync to the SPA bucket, invalidate CloudFront, write `/hasoub/dev/deployed/spa`; a step fails the job if the built files contain an address other than `/api`.
    - _Requirements: 2.2, 2.8, 6.6_
  - [x] 4.4 Rollback
    - `.github/workflows/rollback.yml`: manual, `service` and `image_tag`; registers a task definition with the existing image and updates the service, no build.
    - _Requirements: 2.6_
  - [x] 4.5 Stop, start and restore check
    - `infra/scripts/env-stop.sh` and `env-start.sh` (ECS desired counts, RDS stop and start); `infra/scripts/restore-check.sh` runs, for each Service against a given database, the readiness check and `alembic current` and fails on a pending revision. `shellcheck` in CI.
    - _Requirements: NFR 3.4, 3.10, 3.11, NFR 2.2_

- [ ] 5. Integration_Checks
  - [x] 5.1 Remote mode and the first flows
    - `backend/tests/e2e/harness.py` gains a remote mode (`CLOUD_BASE_URL`): no local start, public calls through the Public_Origin. `backend/tests/cloud/`: sign in as each role with `cloudcheck.<run-id>.*@example.org` accounts; CV upload and download through the links; the background parse, confirmed; the score read by the Candidate and the HL_Admin. Each failure names the interface and the difference.
    - _Requirements: 8.1, 8.2, 8.3, 8.4_
  - [x] 5.2 Email, Worker restart and the edge
    - An email sent and received (SES simulator and the team's inbox); a Worker task stopped with a parse queued, and the parse finished after ECS replaces it; an Internal_Route through the Public_Origin returns 404; HTTP redirects to HTTPS.
    - _Requirements: 8.2, 8.3, 6.3, 6.5_
  - [x] 5.3 Erasure and leaks
    - Each run's Candidates erased through the product's erasure flow, with rows, CV objects and matches checked gone; the other accounts disabled, so the suite can run again. The run's log groups and Sentry events searched for the run's invented markers: none found.
    - _Requirements: 8.5, NFR 1.5, 7.4, NFR 1.3_

- [ ] 6. Documentation and wiring
  - [ ] 6.1 Hand-over documentation and the last wiring
    - `infra/README.md`: prerequisites and model access, bootstrap, apply, writing the SSM values, the database bootstrap, deploy, rollback, restore with `restore-check.sh`, rotating a single and a shared credential, stop, start and destroy, the cost table, and a table for recording the restore and rollback drills.
    - Each Service's `.env.example` documents its cloud Switch values and settings next to the local defaults; the "reserved for infra-baseline" notes in the factories and `docs/tech-stack.md`'s cost and ingress items point to the design; the roadmap row 12 is updated.
    - _Requirements: NFR 4.1, NFR 2.2, NFR 3.1, 4.10, 5.6_
