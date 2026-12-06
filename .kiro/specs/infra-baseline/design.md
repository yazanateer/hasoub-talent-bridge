# Design Document

**Status:** approved (2026-11-29)

## Overview

This design puts the platform on AWS as one development Environment, defined in
Terraform under `infra/`, deployed by GitHub Actions, and wired to the cloud
implementations of the interfaces that specs 1 to 11 already select by configuration.
No product behaviour changes: every Service keeps its routes, schemas and rules, and
each local stand-in stays the default (requirement 4.10).

What exists and is reused:

- **Every Switch already has one factory that refuses unknown values at start-up.**
  `build_auth_provider` (identity-service, with `cognito` reserved),
  `build_email_sender` (`backend/shared`, with `ses` reserved), `build_object_store`
  (candidate-service), `build_queue` (application-service and ai-matching-service),
  `build_model_client` and the embedding factory (ai-matching-service), and the trigger
  factories `build_reminder_trigger`, the expiry sweep trigger and `build_sweep_trigger`
  (candidate, job and application services, each knowing `local` and `disabled`). This
  spec adds one cloud value to each factory and nothing else to the calling code.
- **Services authenticate callers through identity-service** (`resolve_session` in
  each `app/clients/identity.py`), so changing identity's auth provider changes no
  other Service.
- **Every Service has `/health/live` and `/health/ready`**, and `/health/ready` runs a
  database query (requirement 2.3 holds already).
- **Settings refuse development secrets outside `APP_ENV=dev`** (for example
  application-service's check on its internal keys); the cloud Environment runs with
  `APP_ENV=aws-dev`, which turns those checks on (requirement 5.5).
- **ai-matching-service's operator command** (`python -m app.cli job-alerts-run`) is the
  pattern for running one piece of background work once, outside the request path.

Decisions made between alternatives (each is explained where it is designed):

| Decision | Chosen | Instead of | Section |
|---|---|---|---|
| Public routing (6.7, Open Question 3) | CloudFront in front of the SPA bucket and one Application Load Balancer, with a CloudFront Function that removes the service prefix and blocks `/internal/` | API Gateway HTTP API with a VPC link | Edge |
| Who holds passwords and tokens with Cognito (4.1, Open Question 9) | Cognito holds users, passwords and groups; identity-service keeps issuing its own access and refresh tokens, so the SPA and the other Services do not change | Cognito tokens end to end, or Cognito's hosted sign-in screens | Cloud implementations |
| Periodic work (4.6) | EventBridge Scheduler starts a one-off ECS task running the Service's operator command | An in-process loop with a database lock in every instance | Scheduled work |
| Secrets (5.1) | SSM Parameter Store `SecureString` | Secrets Manager | Secrets |
| Network (NFR 3.3) | Public subnets, no NAT gateway; tasks have public IPs and security groups that accept nothing from the internet | Private subnets with a NAT gateway or VPC endpoints | Network |
| Terraform state locking (1.3) | S3 native locking (`use_lockfile`) | A DynamoDB lock table | Infrastructure_Code |

Proposed answers to the requirements' Open Questions are collected at the end; the
design works with them, and each one that is still open blocks only provisioning, not
the code tasks.

## Architecture

```mermaid
graph TD
    B[Browser] -->|HTTPS| CF[CloudFront: Public_Origin]
    CF -->|default| SPA[(S3: SPA bucket, private)]
    CF -->|/api/* after CloudFront Function| ALB[Application Load Balancer]
    ALB -->|header X-Hasoub-Service| ID[identity]
    ALB --> CA[candidate]
    ALB --> JO[job]
    ALB --> AP[application]
    ALB --> AI[ai-matching]
    subgraph VPC [VPC, two AZs, public subnets, no NAT]
      ID & CA & JO & AP & AI
      AIW[ai-matching worker]
      APW[application worker]
      RDS[(RDS PostgreSQL 17: five databases)]
    end
    ID & CA & JO & AP & AI & AIW & APW --> RDS
    CA & JO & AP & AI -.->|Cloud Map private DNS| ID
    AI -.->|private DNS| CA & JO & AP
    CA -->|presigned URLs| S3CV[(S3: CV bucket)]
    AP & AI --> SQS[(SQS queues + DLQs)]
    SQS --> AIW & APW
    AI --> BR[Bedrock: Claude, Cohere Embed]
    ID & CA & JO & AP & AI --> SES[SES]
    ID --> COG[Cognito user pool]
    SCH[EventBridge Scheduler] -->|RunTask| ONE[one-off tasks: reminders, expiry, sweeps]
    ALL[all tasks] --> CW[CloudWatch logs, metrics, alarms]
    ALL --> SEN[Sentry]
    GHA[GitHub Actions via OIDC] --> ECR[(ECR)] & TF[Terraform state in S3]
```

Service-to-service calls keep their current shape: a typed client in `app/clients/`
calls the target's base URL. In the cloud the base URL is the target's private DNS
name in an AWS Cloud Map namespace (`http://identity.hasoub-dev.internal:8000`), so
internal traffic never leaves the VPC and never passes the load balancer
(requirement 6.4).

## Components and Interfaces

### Infrastructure_Code layout

- **Responsibility:** define every resource of the Environment, and nothing that is
  secret.
- **Location:** `infra/`

```text
infra/
  bootstrap/            # applied once per account: state bucket, GitHub OIDC role
  modules/
    network/            # VPC, two public subnets, security groups, Cloud Map namespace
    database/           # RDS instance, parameter group, backup, event subscription
    storage/            # CV bucket, SPA bucket
    queues/             # one queue + DLQ per queue-using Service
    secrets/            # SSM parameter names (values set out of band), KMS key
    identity/           # Cognito user pool, three groups, app client
    email/              # SES domain/address identity, configuration set
    service/            # one ECS service: task definition, roles, target group, logs
    scheduler/          # EventBridge schedules that run one-off tasks
    edge/               # CloudFront, CloudFront Function, ALB, listener rules
    monitoring/         # alarms, SNS topic, Route 53 health check, budget
  envs/dev/             # the one Environment: module calls and variables
  scripts/              # env-stop.sh, env-start.sh, db-bootstrap.sql
```

- **Interface:** the documented inputs of `envs/dev` (requirement 1.1):

```hcl
variable "environment"       { type = string }  # "dev"
variable "region"            { type = string }  # Open Question 2
variable "budget_monthly_usd"{ type = number }  # Open Question 1
variable "alert_emails"      { type = list(string) }  # Open Question 8
variable "ses_sender"        { type = string }  # Open Question 5
variable "bedrock_model_small" { type = string }  # Open Question 6
variable "bedrock_model_large" { type = string }
variable "github_repository" { type = string }  # "yazanateer/hasoub-talent-bridge"
```

- **State** (1.3, 1.5): an S3 bucket created by `infra/bootstrap`, versioned,
  encrypted with KMS, public access blocked, with `use_lockfile = true` so a second
  apply waits for the first. Terraform 1.10 or later is required for S3 locking; the
  DynamoDB lock table is not needed. State and plan files are in `.gitignore`.
- **Tags** (1.6): the AWS provider's `default_tags` set `Environment`, `Repository` and
  `ManagedBy=terraform` on every resource; the `service` module adds `Service`.
- **No secret in the repository** (1.7): account ids, the state bucket name and the
  GitHub role are inputs from the workflow's environment, not files. Secret values are
  written to SSM by a Platform_Maintainer (see Secrets), never by Terraform.
- **Depends on:** Terraform 1.10 or later, the `hashicorp/aws` provider `~> 6.0`,
  `tflint`.
- *Implementation note (task 3.11):* `infra/envs/dev` is complete.
  - **State:** the `s3` backend block holds only `key`, `encrypt` and
    `use_lockfile = true`. The bucket and region come from
    `terraform init -backend-config=...`, so no account-specific name is in the
    repository (1.7).
  - **Inputs** (1.1): `terraform.tfvars.example` lists every input with an example
    and the Open Question it answers, and `envs/dev/README.md` gives the apply steps.
    Terraform 1.11 or later is required there, for the secrets module's write-only
    attributes.
  - **Tags** (1.6): the `Service` tag is set on every resource that belongs to one
    Service: the service module's resources, the queues, the secrets (`shared` for
    the shared keys), the CV bucket (candidate-service) and the Cognito pool
    (identity-service).
  - **Correction: the three tags are checked by `tflint`, not by `terraform test`.**
    A mocked provider does not run the AWS provider's merge of `default_tags` into
    `tags_all`, so a test cannot see them. The CI step `tflint tags` runs the AWS
    ruleset's `aws_resource_missing_tags` rule with `infra/.tflint-tags.hcl` on
    `envs/dev`, with its modules evaluated in place. That rule reads the provider's
    `default_tags`, and requires `Environment`, `Repository` and `ManagedBy` on every
    resource type that supports tags. *Limit found by CI:* tflint cannot evaluate
    `each.value` in a `for_each` module call, so it reports every taggable resource of
    `module.service` and `module.worker` as untagged; those two calls carry a
    `tflint-ignore` for this rule, and their resources are checked for the `Service`
    tag by `terraform test`. They get the other three tags from the provider's
    `default_tags` like every other resource.
  - **Correction: the service module registers in Cloud Map on a flag
    (`register_in_namespace`), not on `namespace_id == null`.** The first CI run of
    the new `envs/dev` test failed with "Invalid count argument": a namespace created
    in the same apply has an id that is unknown at plan time, and a `count` cannot
    depend on it. The same failure would have stopped the first real `terraform plan`
    of a fresh environment, which `validate` cannot show. `namespace_id` stays as the
    value and a `precondition` requires it when the flag is true.
  - **`terraform test` with mocked providers** (the CI step `terraform test`, on every
    directory with a `tests/` folder; no AWS access):
    - `envs/dev/tests` applies the whole Environment from the documented inputs. It
      checks five image repositories and an https Public_Origin, that
      `parameter_names` holds exactly the 20 paths under `/hasoub/dev/`, and that no
      output carries the secret store's placeholder or a password.
    - `modules/service/tests` checks:
      - a Service tags every resource with its Service, runs with ECS Exec and the
        circuit breaker, registers in its target group, and receives secrets as SSM
        references only;
      - a Worker creates no repository, no Cloud Map name and no load balancer
        registration, and overrides the command.
- *Implementation note (task 3.1):* `infra/bootstrap` holds the state bucket (versioned,
  its own KMS key with rotation, public access blocked, bucket-owner ownership, TLS only,
  earlier versions kept 90 days, `prevent_destroy`) and the GitHub OIDC provider (or the
  account's existing one) with the role `hasoub-<environment>-github-deploy`, trusting
  only `repo:<repository>:ref:refs/heads/main` and `repo:<repository>:environment:dev`.
  Its outputs become variables of the GitHub `dev` environment (`AWS_ROLE_ARN`,
  `TF_STATE_BUCKET`, `AWS_REGION`), so the account id stays out of the repository; its
  own state stays local (it creates the bucket). The design did not say what the role
  may do. It may read and lock the state, manage the services the layout above uses
  (EC2, ECS, ECR, RDS, S3, SQS, SES, Cognito, SSM, KMS, load balancing, CloudFront,
  logs and alarms, EventBridge and Scheduler, SNS, Route 53, budgets, Cloud Map,
  ACM, read Bedrock), and manage IAM roles and policies named `hasoub-*` only. It
  cannot create IAM users or access keys, change itself, or remove the state bucket,
  its policy, versioning or encryption, or the state key. Its reach is bounded by who
  can assume it: `main` and the `dev` environment with its manual approval.
  *Decided in task 4.1:* a pull request cannot assume a role that trusts only `main`
  and `dev`, so bootstrap also creates a second, read-only role,
  `hasoub-<environment>-github-plan`, that only this repository's pull requests can
  assume (see the Pipeline note). Task 3.1's `infra.yml` runs `fmt -check -recursive`,
  `validate` on every root module (`bootstrap` and each `envs/*`) and `tflint` with the
  AWS ruleset, with no AWS access; Terraform 1.17.1, tflint 0.65.0 and ruleset 0.50.0
  are pinned. The provider lock file is not committed yet: it is created by the first
  `terraform init` on a maintainer's machine.

### Network

- **Responsibility:** a VPC that nothing on the internet can reach except the load
  balancer and CloudFront.
- **Location:** `infra/modules/network/`
- Two public subnets in two availability zones. Tasks get public IPs so they can reach
  AWS APIs, Bedrock, Sentry and Google without a NAT gateway (tech.md: no NAT in dev).
  Their security group allows inbound traffic only from the load balancer's security
  group and from each other on the Service port; the database's security group allows
  only the task security group (requirement 3.5).
- The load balancer's security group allows HTTPS only from the AWS-managed CloudFront
  origin-facing prefix list, so the load balancer is not reachable directly.
  *Superseded by the task 3.8 note:* the load balancer is internal, in two private
  subnets, and takes HTTP from inside the VPC only (CloudFront's VPC origin).
- *Alternative not chosen:* private subnets with a NAT gateway (about 35 USD a month
  plus traffic) or with interface endpoints for each AWS API (about 8 USD a month
  each, eight or more needed). Public subnets with closed security groups give the same
  inbound protection for the development Environment; a production Environment would
  revisit this.
- *Implementation note (task 3.2):* `infra/modules/network` fills in what the design
  left open.
  - Outbound rules, which the design did not list: tasks may send only HTTPS (443) to
    anywhere (AWS APIs, ECR, Bedrock, SES, Cognito, Sentry, Google), PostgreSQL to the
    database group, and the Service port to other tasks. The load balancer may send
    only the Service port to tasks. The database has no outbound rule. DNS goes to the
    VPC resolver, which security groups do not filter.
  - The VPC's default security group is kept with no rules, so nothing uses it by
    accident.
  - Subnets do not hand out public IPs on their own (`map_public_ip_on_launch = false`).
    The service module (task 3.7) must set `assign_public_ip = true` on each ECS
    service and one-off task, or tasks cannot reach AWS APIs without a NAT gateway.
  - The VPC is `10.20.0.0/16` by default, with one `/20` subnet in each of two
    availability zones. The Cloud Map namespace is `hasoub-<env>.internal`, and the
    Service port defaults to 8000, as the Dockerfiles use.
  - Rules are separate `aws_vpc_security_group_*_rule` resources, so each has its own
    description and no inline rule set fights another.
  - The CI `validate` step now also runs on every directory under `infra/modules/`.

### Database

- **Responsibility:** one RDS PostgreSQL 17 instance with five databases, one role
  each, encrypted, backed up daily.
- **Location:** `infra/modules/database/`, `infra/scripts/db-bootstrap.sql`
- Instance `db.t4g.micro`, single AZ, 20 GB gp3, storage encrypted with KMS (3.6),
  parameter group `rds.force_ssl = 1` (3.7), not publicly accessible (3.5), deletion
  protection on. Automated backups daily with a retention of 7 days (3.8, 3.9; Open
  Questions 7 and 11). The master password is managed by RDS in Secrets Manager (the
  one secret not in SSM, because RDS creates and rotates it there).
- **Bootstrap** (3.1 to 3.4): a one-off ECS task, run by a Platform_Maintainer with
  the master credential, applies `db-bootstrap.sql`:

```sql
-- per service s in (identity, candidate, job, application, ai_matching):
CREATE ROLE s_svc LOGIN PASSWORD :'s_password' NOSUPERUSER NOCREATEDB NOCREATEROLE;
CREATE DATABASE s;                          -- owned by the master (task 3.3 note)
REVOKE ALL ON DATABASE s FROM PUBLIC;       -- other roles cannot connect (3.2)
GRANT CONNECT, TEMPORARY ON DATABASE s TO s_svc;
\c s
GRANT USAGE, CREATE ON SCHEMA public TO s_svc;
-- ai_matching only, as the master role (3.3, 3.4):
\c ai_matching
CREATE EXTENSION IF NOT EXISTS vector;
```

  The five role passwords are generated by the Platform_Maintainer and stored in SSM
  as each Service's `DATABASE_URL` (see Secrets). The script is idempotent, so it can
  run again after a restore.
- **Access for a Platform_Maintainer** (3.5, NFR 1.4): ECS Exec into a running task of
  the Service, through Session Manager, with a named IAM user; every session is in
  CloudTrail. No bastion host and no public endpoint.
- **Backup alerts** (3.12): an RDS event subscription for backup failures to the
  monitoring SNS topic.
- *Implementation note (task 3.3):* a correction and three details.
  - **Correction: the master owns each database, not the Service role.** A database
    owner may create *trusted* extensions (pgcrypto, citext, hstore and others) in
    it, so `CREATE DATABASE s OWNER s_svc` would let each Service create extensions,
    against requirement 3.4. The script creates each database as the master and grants
    the Service role `CONNECT` and `TEMPORARY` on it and `USAGE, CREATE` on the public
    schema, so its migrations create and own their tables as before. Checked: all five
    Services' migrations reach head under their roles against a bootstrapped database.
    Local development (`docker/postgres/initdb`) and the CI test databases still make
    the role the owner; that is outside the Environment and left as is.
  - The script is idempotent through `\gexec` statements guarded by `NOT EXISTS`. A
    second run sets each role's password to the one given, so the SSM values can be
    rotated by running it again. It stops if a password is missing or shorter than 16
    characters, or if a Service role already has a privileged attribute.
  - `infra/scripts/test-db-bootstrap.sh` runs it twice against a throwaway PostgreSQL
    17 with pgvector (the CI job `database bootstrap` in `infra.yml`). It refuses to
    run where the five databases or roles already exist. It runs as a superuser, so it
    does not reproduce RDS's non-superuser master; the first real run on RDS is the
    check of that.
  - The event subscription takes the `backup` and `failure` categories. RDS has no
    category for backup failures alone, so the daily "backup started" and "backup
    finished" notices also reach the topic. Task 3.10 decides whether to filter them
    (for example an EventBridge rule on the failure event IDs instead).
  - Module defaults: backup window 01:00 to 02:00 UTC, maintenance Sunday 03:00 to
    04:00 UTC, master user `hasoub_admin`, AWS-managed KMS keys unless a key is given,
    a final snapshot on deletion, minor versions upgraded automatically.

### Service runtime

- **Responsibility:** run each Service, and each Worker, as its own ECS service, so
  each deploys, scales and fails on its own (2.1, 2.7).
- **Location:** `infra/modules/service/`, and per Service `Dockerfile` (structure.md
  names it; this spec creates it).
- One ECS Fargate service per Service: 0.25 vCPU and 0.5 GB, ai-matching 0.5 vCPU and
  1 GB; desired count 1. Two Workers, as separate ECS services from the same image
  with another command: `ai-matching-worker` and `application-worker` (4.4).
- Each Service registers in the Cloud Map namespace (internal calls) and in one ALB
  target group (public routes). The target group's health check is `/health/ready`;
  a container health check runs the same path for Workers, which have no target group.
- Deployment settings: minimum healthy 100 percent, maximum 200 percent, and the ECS
  deployment circuit breaker with rollback on (2.4, 2.7, NFR 2.1). A new task that is
  not ready within the health check grace period of 120 seconds is replaced by the
  previous task definition, and the Pipeline reports the failure.
- Every task gets `GIT_SHA` and `APP_VERSION` from the image build.
- *Implementation note (task 3.7):* `infra/modules/service` and
  `infra/envs/dev/services.tf`. Two corrections and the details the design left open.
  - **Correction: Workers have no health check.** A Worker (`python -m app.worker`)
    serves no HTTP, so `/health/ready` cannot be checked inside it. ECS replaces a
    Worker whose process exits, and the circuit breaker rolls a deploy back when new
    Worker tasks keep stopping.
  - **Correction: the interface takes an image tag, not an image.**
    - The module creates the Service's ECR repository (immutable tags, scan on push,
      the last 30 images kept); a Worker reuses its Service's repository.
    - Terraform registers only the first task definition, tagged `bootstrap`. Each
      deploy registers its own revision with the commit SHA (Pipeline), so the ECS
      service ignores later `task_definition` changes, and `desired_count` changes
      from env-stop and env-start.
  - **Roles:**
    - The execution role may pull only its own repository, write only its own log
      group, and read only the parameters in that Service's `service_secrets` map,
      decrypting through SSM only.
    - The task role gets ECS Exec's `ssmmessages` actions plus the Service's own
      statements:
      - identity: the five Cognito admin calls on its pool;
      - candidate: put, get and delete on objects in the CV bucket;
      - application and ai-matching: send to their own queues;
      - ai-matching: `bedrock:InvokeModel` on the three chosen models;
      - every Service: `ses:SendEmail` and `ses:SendRawEmail` on the sender identity
        and configuration set.
    - Each Worker adds receive, delete, visibility change and attributes on its
      Service's queues.
    - A Bedrock id may be a cross-region inference profile (`eu.anthropic...`), so the
      model is allowed in any region and the profile in this account.
  - **Settings:** every Switch takes its cloud value, plus the settings the design's
    list did not name:
    - `TOKEN_NOTIFIER`, candidate's and application's `NOTIFIER`, and job's
      `THREAD_NOTIFIER` are `email`;
    - candidate's `CANDIDATE_ACTIVITY_SOURCE_KIND` and job's two count sources are
      `http`;
    - `SCHEDULING_ORGANIZER_EMAIL` is the sender address;
    - job's `PUBLIC_JOBS_TRUSTED_PROXY_HOPS` is 2, because `X-Forwarded-For` arrives
      as "viewer, CloudFront".
  - **Checked:** each Service's `create_app()`, which runs every start-up check,
    succeeds with exactly these values and dummy secrets. With the SSM placeholder in
    the secrets, each one refuses to start and names a setting.
  - **Other details:**
    - Tasks run on X86_64, because CI builds the images on x86 runners.
    - They get a public IP (network note).
    - `linuxParameters.initProcessEnabled` is on, for ECS Exec.
    - Target groups check `/health/ready` every 15 seconds.
    - `envs/dev` holds the cluster (Container Insights off, for cost) and the module
      calls the Services need. The rest of `envs/dev` comes with tasks 3.8 to 3.11.
    - `public_origin` is an input until the edge module provides the CloudFront
      address (3.8).
- **Interface:** the module's inputs.

```hcl
module "service" {
  name              = string              # "candidate"
  image             = string              # ECR repository URL + ":" + commit SHA
  command           = optional(list(string))  # Workers and one-off tasks
  cpu, memory       = number
  port              = number              # 8000
  environment       = map(string)         # non-secret settings, Switch values
  secrets           = map(string)         # NAME => SSM parameter ARN
  public_route      = optional(string)    # "candidates" => /api/candidates/*
  iam_statements    = list(object({ ... }))  # least privilege (5.7)
  log_retention_days = number
}
```

- **Service_Image** (5.3): `services/<service>/Dockerfile`, `python:3.12-slim`,
  `uv sync --frozen --no-dev --no-editable`, non-root user, no `.env` file copied.
  The image runs `uvicorn app.main:app --host 0.0.0.0 --port 8000`.
  *Implementation note (task 1.2):* every Service depends on `backend/shared` by
  path, so the build context is `backend/`, not the Service's own directory, and the
  ignore rules are in `services/<service>/Dockerfile.dockerignore` (BuildKit reads
  the file next to the Dockerfile), which lets in only `shared/` and that Service and
  excludes `.env*`, `.venv` and tests. ai-matching's image adds Tesseract with the
  Hebrew and Arabic packs for the OCR fallback.
- **Commit exposed** (7.7): `/health/live` gains a `version` field (`GIT_SHA`, or
  `"local"` when unset). This is the only change to an existing route, and it adds a
  field without changing the existing ones.

### Edge: one Public_Origin

- **Responsibility:** serve the SPA and every public route at one HTTPS address, and
  refuse Internal_Routes from outside (6.1 to 6.6).
- **Location:** `infra/modules/edge/`
- **CloudFront distribution** with the default `*.cloudfront.net` domain and its
  certificate (Open Question 4), HTTPS only with redirect from HTTP (6.5).
  - Default behaviour: the SPA bucket through Origin Access Control, so the bucket
    stays private; SPA routes fall back to `index.html`.
  - Behaviour `/api/*`: the ALB origin, no caching, all query strings and the
    `Authorization` header forwarded.
- **CloudFront Function** on `/api/*` (viewer request):

```js
// /api/{service}/{rest} -> /{rest}, with header X-Hasoub-Service: {service}
// 404 when {service} is unknown or {rest} starts with "internal/" (6.3)
// adds X-Origin-Verify: <value from the function's key-value store>
function handler(event) { /* signature only in design */ }
```

  The prefixes are the ones the SPA already uses in `frontend/vite.config.ts`:
  `identity`, `candidates`, `jobs`, `applications`, `ai`.
- **ALB:** one HTTPS listener (an ACM certificate for the ALB's AWS name is not
  possible, so CloudFront talks to the ALB over HTTPS with the ALB's default
  certificate check relaxed only for this origin; see Open Question 4) whose rules
  forward to a Service's target group only when `X-Origin-Verify` matches and
  `X-Hasoub-Service` names that Service; anything else gets 403. The verify value is
  rotated like any shared credential.
- The SPA is built with `VITE_API_BASE=/api` only, so it learns no other address
  (6.6).
- **Decision recorded (6.7):**

| | CloudFront + ALB (chosen) | CloudFront + API Gateway HTTP API |
|---|---|---|
| Monthly cost at dev load | about 22 USD (ALB hours and LCUs) | about 1 USD |
| Prefix removal | CloudFront Function | API Gateway parameter mapping |
| Stopping a direct call that skips CloudFront | security group on CloudFront's prefix list, and the verify header | needs a Lambda authorizer for the verify header |
| Health checks for rollback | target group on `/health/ready` | ECS container health checks only |
| Request time limit | 60 s (configurable) | 30 s, fixed |
| Internal_Routes | blocked by the function; never routed by the ALB; Services call each other through Cloud Map | same function; Cloud Map |

  The ALB costs about 21 USD a month more, and in exchange it needs no Lambda, keeps
  the health-check-based rollback simple and has no 30-second limit on an Assistant or
  search call. Defence in depth stays in the Services: every Internal_Route already
  checks its internal key.
- *Implementation note (task 3.8):* `infra/modules/edge`. One correction, which
  changes how CloudFront reaches the load balancer, and the details.
  - **Correction: CloudFront reaches an internal load balancer through a VPC origin,
    over HTTP, with no verify header.**
    - The design's path cannot be built without a domain. A load balancer's HTTPS
      listener needs a certificate, and there is no "default certificate" for its AWS
      name. CloudFront also accepts no origin certificate it cannot validate, so the
      check cannot be "relaxed".
    - A CloudFront *VPC origin* reaches a load balancer inside the VPC, so the load
      balancer is `internal`, in two new private subnets with no route out, and has no
      internet address at all. Only the VPC origin can reach it: its security group
      takes port 80 from the VPC range only.
    - Traffic between CloudFront and the load balancer stays on AWS's network, and the
      viewer's connection to CloudFront is HTTPS, as before. With a custom domain later
      (Open Question 4), the listener can move to HTTPS with an ACM certificate, the
      origin to `https-only`, and nothing else changes.
    - The `X-Origin-Verify` header is dropped. It was there to refuse a direct call
      that skips CloudFront, and an internal load balancer cannot be called directly.
      VPC origins belong to the account, so no other distribution can use this one.
      This also removes the one shared value Terraform would have kept in its state,
      so `/hasoub/dev/edge/ORIGIN_VERIFY` is not created (secrets note).
    - VPC origins cost nothing extra. The decision table's row "stopping a direct
      call" now reads: internal load balancer, reachable only through the VPC origin.
  - **The SPA fallback is a second CloudFront Function, not error responses.**
    `functions/spa-rewrite.js` serves `/index.html` for any path whose last segment
    has no `.`. A distribution-wide 403/404 error response would also have turned the
    API's own 403 and 404 into the SPA's page.
  - **`functions/api-router.js`:**
    - It checks the decoded path with empty and `.` segments removed, so
      `/api/jobs/%69nternal/...`, `//internal` and `./internal` are refused like
      `internal/`. A `..` segment or a path that does not decode is also 404.
    - It replaces any `X-Hasoub-Service` header the viewer sent.
    - Its prefixes are the SPA's, and the module refuses a route it does not know.
  - **Load balancer:**
    - Any request without a known `X-Hasoub-Service` gets 403.
    - A first rule answers 404 for `/internal` and `/internal/*` whatever the header
      says, so an Internal_Route is refused at two layers.
    - `drop_invalid_header_fields` is on.
  - **Target groups live in the edge module, not the service module.**
    - The edge module creates one target group per public prefix, and its
      `target_group_arns` output depends on the listener rules. Each Service module
      takes its target group from there, so its ECS service is created after the rule
      that uses its target group, which ECS requires.
    - With the target groups in the service module, the two modules would each have
      needed the other's output, a cycle in Terraform.
    - This changes the task 3.7 service module: `public_route` becomes
      `target_group_arn`.
  - **CloudFront details:**
    - `/api/*` is never cached and forwards every viewer header but `Host`, and the
      query string.
    - The SPA uses the managed caching and security-header policies.
    - The distribution uses the cheapest price class (North America and Europe edges).
    - The SPA bucket's policy (CloudFront's reads through Origin Access Control, plus
      TLS only) is written here (storage note).
  - **Wiring and CI:**
    - `envs/dev` now takes `public_origin` from the distribution instead of an input.
    - The CI job `edge functions` runs the functions' 10 unit tests with Node's own
      test runner. The design named `terraform test` for them; plain `node --test`
      tests the same code without Terraform.

### Cloud implementations behind the existing Switches

Each is a new class next to the local one, returned by the existing factory for one new
value. AWS SDK calls use `boto3` inside `asyncio.to_thread`, as `LocalObjectStore`
already does for file input and output; `boto3` is imported only inside these modules.
A missing setting fails start-up with the setting's name (4.8), in the same way as the
factories' current errors.

| Switch | New value | Class | Location | Settings it needs |
|---|---|---|---|---|
| `AUTH_PROVIDER` | `cognito` | `CognitoAuthProvider` | `identity-service/app/services/auth_provider/cognito.py` | `COGNITO_USER_POOL_ID`, `COGNITO_CLIENT_ID`, `CLOUD_REGION` |
| `EMAIL_SENDER` | `ses` | `SesEmailSender` | `backend/shared/shared/email/senders/ses.py` | `SES_SENDER_ADDRESS`, `SES_CONFIGURATION_SET`, `CLOUD_REGION` |
| `OBJECT_STORE_KIND` | `s3` | `S3ObjectStore` | `candidate-service/app/services/object_storage.py` (new module `object_storage_s3.py`) | `OBJECT_STORE_BUCKET`, `CLOUD_REGION` |
| `QUEUE_KIND` | `sqs` | `SqsQueue` | `application-service/app/worker/queue_sqs.py`, `ai-matching-service/app/services/queue_sqs.py` | `QUEUE_URL`, `QUEUE_MAX_ATTEMPTS`, `CLOUD_REGION` |
| `MODEL_CLIENT_KIND` | `bedrock` | `BedrockModelClient` | `ai-matching-service/app/services/model_client_bedrock.py` | `BEDROCK_MODEL_SMALL`, `BEDROCK_MODEL_LARGE`, `CLOUD_REGION` |
| `EMBEDDING_CLIENT_KIND` | `bedrock` | `BedrockEmbeddingClient` | `ai-matching-service/app/services/embeddings_bedrock.py` | `BEDROCK_EMBEDDING_MODEL` (Cohere Embed Multilingual v3, 1024 dimensions, as the `vector(1024)` columns expect), `CLOUD_REGION` |
| `REMINDER_TRIGGER`, `EXPIRY_SWEEP_TRIGGER`, `SWEEP_TRIGGER` | `scheduled` | `ScheduledTrigger` (does nothing in the process) | each Service's trigger module | none; the schedule lives in Terraform |

Details per implementation:

- **`CognitoAuthProvider`** (4.1). The current `AuthProvider` protocol assumes the
  platform keeps password hashes (`hash_password`, `verify_password`), which a managed
  user pool does not allow. The protocol is widened, in identity-service only, to the
  operations identity's `AuthService` and `AccountService` actually perform:

```python
class AuthProvider(Protocol):
    name: str
    async def create_user(self, *, account_id: str, email: str, password: str | None, role: Role) -> str: ...
    async def check_password(self, *, account_id: str, email: str, password: str, stored: str | None) -> bool: ...
    async def set_password(self, *, account_id: str, email: str, password: str | None) -> str: ...
    async def delete_user(self, *, account_id: str) -> None: ...
    def issue_access_token(self, *, account_id: str, role: Role) -> str: ...
    def verify_access_token(self, token: str) -> TokenClaims: ...
    def role_to_group(self, role: Role) -> str: ...
    def group_to_role(self, group: str) -> Role: ...
```

  `LocalAuthProvider` implements `create_user` and `set_password` by returning the bcrypt
  hash that identity stores today, and `check_password` by comparing it, so local
  behaviour and the timing-safe dummy check stay as they are. `CognitoAuthProvider`
  creates the user in the pool with `AdminCreateUser` (username = account id, email
  verified by identity's own flow), puts it in the group of its role, checks a password
  with `AdminInitiateAuth` (`ADMIN_USER_PASSWORD_AUTH`), sets one with
  `AdminSetUserPassword`, and returns a marker in place of a hash, so no hash is stored. A Google-only account
  is created without a password, as today. Access and refresh tokens stay identity's
  own, signed with `JWT_SECRET` from SSM, so `/auth/refresh`, `/auth/logout`, the SPA and
  the four other Services do not change.
  *Alternative not chosen:* Cognito's own tokens end to end. Every Service would
  verify Cognito JWTs, the refresh and logout flows and the SPA's token storage would
  change, and Cognito's hosted screens would replace the SPA's sign-in (a product
  change, Open Question 9). The chosen way meets 4.1 (users authenticate against one
  pool with one group per role) without a product change.
  *Implementation note (task 2.7):* `create_user` and `set_password` return `str`,
  never `None`: the value is what identity stores in `Account.hashed_password`, a
  non-null column whose `UNUSABLE_PASSWORD` value (`"!"`) is how `has_password` tells
  a Google-only account apart. Locally it is the bcrypt hash; `CognitoAuthProvider`
  returns a fixed marker in place of a hash (task 2.8), and a missing password gives
  `UNUSABLE_PASSWORD` for both. `set_password` also takes `None`, which the Google
  path uses when it activates an existing account without its password.
  `check_password` returns `False` for a `stored` of `None` or `UNUSABLE_PASSWORD`
  after the same hash work, so the timing-safe refusal of an unknown email or a
  Google-only account now lives in the provider (the dummy hash is made once per
  provider). `LocalAuthProvider` keeps `hash_password` and `verify_password` as its
  own methods, outside the protocol. The auth-and-roles contract test (Property 21)
  now exercises the protocol through `create_user` and `check_password`; every other
  identity test is unchanged. `delete_user` has no caller yet: identity has no
  account erasure flow, so task 2.8's "erasure deletes the pool user" needs one.
  *Implementation note (task 2.8):* the pool username is the account id; the email
  attribute is set with `email_verified=true` and `MessageAction=SUPPRESS`, because
  identity verifies addresses and sends every email itself. Identity stores the marker
  `cognito-pool` for an account whose password the pool holds. A Google-only account
  is created in its group with no password Cognito can be signed in with (the pool's
  own temporary one answers only with a challenge, which is a refusal). Cognito has no
  "no password", so clearing one sets a long random password nobody knows. A check
  without a usable password makes one `AdminInitiateAuth` for a username no account
  has and ignores the answer, so its timing matches a wrong password. A wrong
  password, an unknown user or a challenge is `False`; throttling, an outage or a
  password the pool's policy refuses raises `AuthProviderError` (in `base.py`) with
  the Cognito error code only, never the password or the email, so the request fails
  instead of reading as a wrong password. `create_user` carries on when the user
  already exists (a retry after the Account row failed to commit). Task 3.6 must
  provision what this assumes: an app client with no secret and
  `ALLOW_ADMIN_USER_PASSWORD_AUTH`; groups named `HL_Admin`, `Candidate` and
  `Referrer` (the `ROLE_GROUP_MAP` values); and a password policy of at least
  `AUTH_PASSWORD_MIN_LENGTH` (12) characters with no character-class requirement,
  or the pool refuses passwords identity accepted and sign-up fails. The task role
  needs `AdminCreateUser`, `AdminAddUserToGroup`, `AdminSetUserPassword`,
  `AdminInitiateAuth` and `AdminDeleteUser` on the pool only. `delete_user` is built
  and tested, but no code calls it yet: no approved spec gives identity an account
  erasure flow, and `demo-purge` is refused outside `APP_ENV=dev`, so it never runs
  in the cloud. Erasing a Candidate end to end (NFR 1.5) therefore does not yet reach
  the pool; that needs a spec decision.
  *Implementation note (task 3.6):* `infra/modules/identity` provisions what the
  2.8 note lists.
  - The pool keeps usernames as given (identity's account id) with `email` as a
    plain attribute, so no alias or uniqueness rule can disagree with identity's own.
  - Self sign-up is off (`allow_admin_create_user_only`), and account recovery is
    `admin_only`, since identity sends resets itself.
  - The password policy is a minimum length (input, default 12) with no class
    requirement. MFA is off, and deletion protection is on.
  - The app client `hasoub-<env>-identity-service` has no secret. It allows
    `ADMIN_USER_PASSWORD_AUTH` plus `ALLOW_REFRESH_TOKEN_AUTH`, which Cognito requires
    alongside, and no OAuth.
  - `prevent_user_existence_errors` is on, so an unknown user answers
    `NotAuthorizedException` like a wrong password. `CognitoAuthProvider` already maps
    both to `False`, and `AdminCreateUser`'s `UsernameExistsException` is not affected.
  - The pool tier is left at the AWS default; dev volume is within its free usage.
- **`SesEmailSender`** (4.2). SES v2 `SendEmail` with the rendered plain-text message
  the `DeliveryEngine` already produces. Throttling and 5xx map to the transient
  outcome, a rejected recipient to the permanent one, so the engine's existing retry
  and dedup rules apply unchanged.
  *Implementation note (task 3.6):* `infra/modules/email`: one SES v2 identity and
  one configuration set `hasoub-<env>`, which is the identity's default and the
  `SES_CONFIGURATION_SET` every message names.
  - The identity is the sender address, verified by the link SES mails to it, or,
    with `verify_domain = true`, its whole domain through Easy DKIM. The module then
    outputs the three CNAME records for the domain's DNS.
  - The configuration set:
    - turns on reputation metrics;
    - suppresses addresses after a bounce or a complaint;
    - requires TLS to the receiving server, since messages can name a Candidate.
  - Production access (leaving the SES sandbox) is a request to AWS, not Terraform;
    Open Question 5 names who asks.
  - The module outputs the identity and configuration set ARNs, because
    `ses:SendEmail` permissions must name both (task 3.7).
  *Implementation note (task 2.1):* every message goes as raw MIME
  (`Content.Raw`), built by `shared/email/mime.py`, the same builder the local SMTP
  sink uses. The one-on-one invitation carries a calendar attachment
  (`method=REQUEST`), which a simple `SendEmail` body cannot carry; the reserved
  `ses.py` slot already required this. The region setting is `CLOUD_REGION`, one
  name for every Cloud_Implementation: identity's auth-and-roles guard (10.7, 10.8)
  allows no setting named `aws_*` in identity-service, which inherits the email
  settings.
- **`S3ObjectStore`** (4.3, 4.9). Private bucket, public access blocked, SSE-S3, a
  CORS rule allowing `PUT` from the Public_Origin. Upload and download links are
  presigned per object with the same time limits the local store signs today; delete
  raises the same `ObjectStoreError` when S3 refuses, so the erasure flow reports the
  failure as it does locally. The bucket has no listing permission for the task role
  beyond its own prefix.
  *Implementation note (task 2.2):* uploads keep going through candidate-service,
  which validates and scans each file before `ObjectStore.put`, so there is no
  presigned PUT; only downloads use a presigned GET, signed with Signature Version 4
  in every region (us-east-1 would otherwise default to the older SigV2). Objects are
  written with `ServerSideEncryption=AES256`. The region is `CLOUD_REGION`. The bucket
  therefore needs no CORS rule (task 3.4). There is no `ObjectStoreError`: a refused
  delete raises the S3 error itself, and the erasure flow treats any error from
  `delete` as `storage_delete_failed`.
- **`SqsQueue`** (4.4, 8.2). One standard queue per queue-using Service, with a DLQ and
  `maxReceiveCount = QUEUE_MAX_ATTEMPTS` (default 5). The API task only sends; the
  Worker task long-polls, runs the handler the local queue runs, deletes on success and
  lets the message become visible again on failure, so a restarted Worker loses
  nothing. The visibility timeout is longer than the slowest handler (CV parsing:
  300 seconds).
  *Implementation note (task 2.4):* ai-matching-service has two queues, each with one
  handler: Parse_Jobs (`QUEUE_URL`) and match tasks (`MATCH_QUEUE_URL`), each with its
  own DLQ. Its Worker consumes both; the reconciler and the job-alert dispatcher stay in
  the API process, since they only enqueue or hold a database lock. The match worker
  records its own retries and never raises, so its messages are deleted after one
  delivery, as with the local queue.
  *Implementation note (task 3.4):* `infra/modules/storage` and `infra/modules/queues`.
  - **CV bucket:** private, owner-enforced, SSE-S3, TLS only, no CORS. Versioning is
    deliberately off, so a deleted CV leaves no earlier version behind (NFR 1.5).
    Incomplete uploads are aborted after one day.
  - **SPA bucket:** private, SSE-S3, versioned, with earlier builds kept 30 days for a
    quick rollback. It has no bucket policy yet. A bucket has one policy, and only the
    edge module (task 3.8) knows the CloudFront distribution, so the edge module writes
    the policy: read for its Origin Access Control, plus TLS only.
  - Bucket names carry the account ID (`hasoub-<env>-cvs-<account>`,
    `hasoub-<env>-spa-<account>`), since S3 names are global.
  - **Queues:** `application`, `ai-matching-parse` (`QUEUE_URL`) and
    `ai-matching-match` (`MATCH_QUEUE_URL`), each with its own DLQ. Each DLQ accepts
    messages only from its own queue.
    - `maxReceiveCount` is 5, the Services' `QUEUE_MAX_ATTEMPTS` default; the module
      outputs it so the two stay equal.
    - Long poll 20 seconds, as the code waits.
    - SQS-managed encryption.
    - Messages kept 4 days, DLQ messages 14 days.
  - **Visibility timeout** is 300 seconds for all three queues, not only parsing. The
    application Worker sends email through SES, whose client can wait up to about four
    minutes in the worst case (two attempts with botocore's 60-second timeouts), so a
    shorter timeout could deliver the same nudge twice.
- **`BedrockModelClient`** (4.5). Implements the existing `ModelClient` protocol with
  the Bedrock Converse API and structured JSON output. It sits behind the same
  `LoggedModelClient`, so the input guard (no notes, no contact details), the
  `model_invocation` log with ids only, and `ground_*` run exactly as with the stub.
  The small model parses and routes; the large one writes guidance and Answers.
  *Implementation note (task 2.5):* the structured output is a forced tool call: one
  tool whose input schema is the output shape, with `toolChoice` set to it, and each
  input sent as JSON inside `<data>`, which the system prompt marks as never an
  instruction. `extract` asks for values only and finds each span in the raw text
  itself, so a value that is not in the CV gets no span and `ground` drops it; field
  names are limited to the forms matching reads (`full_name`, `email`, `phone`,
  `profile_url`, `location`, `summary`, numbered `skill_N`, `experience_N`,
  `education_N`, `project_N`, `certification_N`, `language_N`). Model ids are
  `BEDROCK_MODEL_SMALL` and `BEDROCK_MODEL_LARGE`, chosen at provisioning (Open
  Question 6).
- *Implementation note (task 2.6):* `BedrockEmbeddingClient` calls Cohere Embed
  Multilingual v3 with `input_type` `search_document` for profiles and jobs and
  `search_query` for a search question. The `EmbeddingClient.embed` interface gains
  an optional `purpose` ("document" or "query"); `LoggedEmbeddingClient` sets "query"
  whenever it is given a query, and the local client ignores it (its vectors are
  symmetric). Requests carry at most 96 texts, long texts are truncated at the end,
  an empty text gets the zero vector without a request, and any vector that is not
  `EMBEDDING_DIMENSION` wide fails loudly. The model id is `BEDROCK_EMBEDDING_MODEL`.
- **`ScheduledTrigger`** (4.6): see Scheduled work.
- **Job and notes sources** (4.7): already `http` in `.env.example`; in the cloud their
  base URLs are the Cloud Map names. No code change.

### Scheduled work

- **Responsibility:** run reminders, the job expiry sweep and the application sweeps on
  a schedule, once per run, whether or not a Service instance is up (4.6).
- **Location:** `infra/modules/scheduler/`; operator commands in each Service's
  `app/cli.py`.
- With a trigger set to `scheduled`, the Service's process runs no loop. EventBridge
  Scheduler starts one ECS task from the Service's current task definition with the
  command override `python -m app.cli <command>`:

| Work | Service | Command | Schedule |
|---|---|---|---|
| One-on-one reminders | candidate | `reminders-run` | every 5 minutes |
| Job expiry sweep | job | `expiry-sweep-run` | every 5 minutes from 00:00 to 00:55 UTC (corrected in task 2.10) |
| Stale and nudge sweeps | application | `sweep-run` | hourly |

- Each command calls the same function the local loop calls (`dispatch_due`,
  the expiry sweep, `run_once`) once, inside a PostgreSQL advisory lock taken and
  released on one connection, as `JobAlertRunService._locked` does. A manual run that
  overlaps a scheduled one therefore does nothing.
- Job alerts already run once per day under an advisory lock in the ai-matching
  process, and the match reconciler is idempotent; both stay as they are.
- *Implementation note (task 2.9):* `reminders-run` builds the service with
  `create_app()` and calls its `reminder_dispatcher.dispatch_due`, so the command uses
  exactly the service's wiring (notifier, email engine, identity client), then closes
  the clients through `close_clients`, which the service's lifespan now shares. The
  lock helper is `app/services/run_lock.py` (`run_locked`, key `REMINDERS_LOCK_KEY`),
  a copy of `JobAlertRunService._locked`; tasks 2.10 and 2.11 add the same helper
  to their Services. The command prints `reminders-run: sent=N` and exits 0, or exits
  3 when another run holds the lock. One run claims at most `REMINDER_BATCH_SIZE`
  (50) Reminders, so every 5 minutes is up to 600 an hour, far above one-on-one
  volume. The claim already uses `FOR UPDATE SKIP LOCKED` and commits before sending,
  so even a local loop overlapping a scheduled run never sends a Reminder twice; the
  command does not refuse when `REMINDER_TRIGGER` is `local`.
- *Implementation note (task 2.10):* the schedule above first read "daily 00:15
  Asia/Jerusalem", which breaks referrers-and-jobs requirement 9.2: a job closes
  within `EXPIRY_MAX_DELAY_MINUTES` (15) after the end of its expiry date in UTC, and
  the sweep compares with the UTC date. 00:15 in Jerusalem is 22:15 or 21:15 UTC on
  the day before, while the UTC date has not changed, so a job would close about 22
  hours late. The schedule is now every 5 minutes during the first UTC hour
  (`cron(0/5 0 * * ? *)` in UTC): the 00:00 run closes the day's expired jobs, the
  00:05 and 00:10 runs are retries inside the 15 minutes, and the rest find nothing
  (12 short tasks a day). A job can only pass its expiry date at a UTC midnight, and
  Is_Open is computed at read time (9.1, 9.3), so no run is needed during the day.
  `expiry-sweep-run` follows task 2.9: `create_app()` wiring, `close_clients` shared
  with the lifespan, `run_lock.py` with key `EXPIRY_SWEEP_LOCK_KEY`, output
  `expiry-sweep-run: closed=N`, exit 3 while another run holds the lock.
  `ExpiryService.run_once` already sweeps with `FOR UPDATE SKIP LOCKED` and a closed job
  is never selected again, so overlapping runs could not close a job twice anyway.
- *Implementation note (task 2.11):* `sweep-run` follows task 2.9 (`create_app()`
  wiring, `close_clients` shared with the lifespan, `run_lock.py` with key
  `SWEEP_LOCK_KEY`, exit 3 while another run holds the lock) and prints
  `sweep-run: staled=N flagged=N nudge_emails=N placements=N`. The sweep applies the
  stale and attention transitions itself but only queues the nudge emails and
  placements for the Worker. A scheduled run is its own process, so work it put on
  the in-process queue would die with it, and with `scheduled` the service no longer
  sweeps: no nudge email or placement would ever be sent. So `SWEEP_TRIGGER=scheduled`
  with `QUEUE_KIND=local` refuses start-up naming both settings, and `sweep-run`
  refuses a queue consumed inside the service (exit 2) before sweeping, also when
  run by hand under `SWEEP_TRIGGER=local`. Nothing queued is lost either way: each
  sweep picks due rows from the database state again.
- *Implementation note (task 3.9):* `infra/modules/scheduler`, called from
  `envs/dev/scheduler.tf` with the three schedules of the table, in UTC.
  - **"The current task definition" is the family's latest ACTIVE revision.**
    Scheduler calls ECS `RunTask` through its universal target
    (`aws-sdk:ecs:runTask`), with the task definition named by family only. `RunTask`
    documents that a family without a revision runs the latest ACTIVE one, so no
    schedule has to change on a deploy. Scheduler's own ECS target needs a
    task-definition ARN, and does not document what a missing revision does.
  - **Open point for the Pipeline task** (resolved in task 4.2: `deploy-service.sh`
    deregisters the revision of a failed deploy): the latest ACTIVE revision is the one
    the last deploy registered, even when that deploy rolled back. `deploy.yml` should
    deregister the revision of a failed deploy, or a scheduled run uses the broken
    image until the next good deploy.
  - **The Scheduler role** may only:
    - `ecs:RunTask` on the three families, in this cluster only;
    - pass their task and execution roles to ECS only;
    - tag the tasks it starts.
  - **Each run is a one-off task:**
    - in the public subnets with a public IP and the task security group, as the
      Services' own tasks;
    - its command overridden to `python -m app.cli <command>`;
    - `StartedBy` names the schedule.
  - **Retries:** up to 2 when ECS refuses to start the task, and only within 5
    minutes, since the next run is never more than an hour away. A run that finds
    the lock held exits 3, which is not a failure to start.
- *Alternative not chosen:* keep the local loop in every instance with an advisory
  lock. It runs once, but not at all while no instance is up, and it ties a sweep's
  memory and failure to a request-serving process.

### Secrets

- **Responsibility:** hold every Service_Credential in one managed place and give each
  Service only its own (5.1, 5.2, 5.7).
- **Location:** `infra/modules/secrets/`
- SSM Parameter Store `SecureString`, encrypted with one customer-managed KMS key, under
  `/hasoub/dev/<service>/<SETTING>`. Credentials two Services share (the internal keys)
  live once under `/hasoub/dev/shared/<SETTING>` and are granted to both. Terraform
  creates the parameter names with a placeholder; a Platform_Maintainer writes the
  values with `aws ssm put-parameter` (documented), so no value is in state or in the
  repository.
- ECS injects them as environment variables through the task definition's `secrets`
  block; the task execution role may read only that Service's paths and the shared
  names it uses (5.2). A changed value is picked up on the next start (5.6).
- **Rotating a shared credential** (5.6): the documented procedure writes the new
  value and forces a new deployment of both Services, the one that checks the key
  first. During the few seconds between the two, calls fail with the existing 503 and
  are retried by the existing clients.
- Placeholders refused (5.5): `APP_ENV=aws-dev` turns on the existing non-dev checks.
  Where a Service lacks such a check for a credential it uses, the task adds it, with a
  test.
  *Implementation note (task 2.12):* the existing checks compared a key with its code
  default only, and several `.env.example` values differ from it: identity's
  `AUTH_JWT_SECRET` (`replace-with-...`), `GOOGLE_CLIENT_SECRET` and
  `SEED_ADMIN_PASSWORD`, and every `DATABASE_URL` with its `changeme` password.
  ai-matching had no check at all. So every Service now lists each credential it reads
  in `PLACEHOLDER_CREDENTIALS` with its example value and code default, and
  `check_placeholder_credentials` refuses start-up outside `APP_ENV=dev` while one in
  use still holds one of them. The rule and an `.env.example` reader live in
  `shared/config/placeholders.py`; the check runs in identity's and candidate's
  `create_app`, inside job's and application's `check_settings`, and as a Settings
  validator in ai-matching. The message names the setting, never the value (5.4). A
  credential counts only while its Service uses it: candidate's
  `OBJECT_STORE_SIGNING_KEY` only with the local store, candidate's and job's
  `APPLICATION_INTERNAL_API_KEY` only with an `http` source, identity's
  `GOOGLE_CLIENT_SECRET` only with real Google sign-in, ai-matching's job key, notes
  token and alert link secret only with their `http` source or job alerts on, and an
  unset value (seed password, optional keys) never. Each Service's
  `tests/core/test_placeholder_credentials.py` reads its `.env.example` and fails when
  a credential-like setting is not listed or its example value is missing, so a new
  credential cannot be added without the check.
  *Follow-up (after task 3.7):* every Service's `Settings` sets pydantic's
  `hide_input_in_errors`. ai-matching's placeholder check is a model validator, and
  pydantic put the whole settings input, credentials included, into that error's text
  (5.4). A field error likewise echoed its value. Each Service's
  `tests/core/test_settings_errors.py` checks that an error names settings, never
  values.
- *Implementation note (task 3.5):* `infra/modules/secrets`: one customer-managed KMS
  key (rotation on, alias `alias/hasoub-<env>-secrets`) and 20 SecureString parameters
  (15 of one Service each, 5 shared). One correction and four details.
  - **Correction: `ignore_changes` does not keep values out of the state.** The AWS
    provider's read function stores the current value on every refresh, ignored or
    not (checked in its source, `internal/service/ssm/parameter.go`). The module
    therefore writes the placeholder through the write-only `value_wo` attribute with
    `value_wo_version = 1`. The provider then keeps no value in the state, and
    Terraform never writes the parameter again. This needs Terraform 1.11 or later,
    which the module requires; CI runs 1.17.1.
  - **The placeholder is refused.** It was not one of the values the Services refused.
    `shared/config/placeholders.py` now refuses `SECRET_STORE_PLACEHOLDER` for every
    credential outside `APP_ENV=dev`, so a parameter nobody filled in stops start-up
    with the setting's name. A shared test checks that the module writes the same
    string. `SENTRY_DSN` starts as `disabled` instead, which the Services read as "off".
  - **Names follow the settings**, not the shorter names in the Configuration list
    above, which this note corrects (`AUTH_JWT_SECRET`, not `JWT_SECRET`).
    - Each shared key is named after the setting of the Service that checks it, and
      is mapped to each caller's own setting name. For example
      `shared/JOB_INTERNAL_API_KEY` is read by ai-matching as
      `JOB_SERVICE_INTERNAL_API_KEY`.
    - candidate's `INTERNAL_SERVICE_KEY`, which application calls
      `CANDIDATE_INTERNAL_KEY` and ai-matching `INTERNAL_SERVICE_KEY`, is
      `shared/CANDIDATE_INTERNAL_SERVICE_KEY`.
    - The module's `service_secrets` output gives each Service its map of environment
      variable to parameter ARN, for the task definition and for the execution role's
      read permission (5.2).
  - **Left out on purpose:**
    - `OBJECT_STORE_SIGNING_KEY`, used only by the local object store.
    - `SEED_ADMIN_PASSWORD`, which a placeholder would turn into a refused start; the
      first admin is seeded by a one-off task given the value at run time.
    - `ORIGIN_VERIFY`, which the edge module turned out not to need (task 3.8 note).
  - Every credential in each Service's `PLACEHOLDER_CREDENTIALS` is mapped, except the
    two local-only ones above (checked by hand against the five config files).
- *Alternative not chosen:* Secrets Manager, 0.40 USD per secret a month (about 20
  secrets) and built-in rotation that none of these keys can use. tech.md already names
  SSM.

### Pipeline

- **Responsibility:** check, plan and deploy from this repository (1.2, 2.1 to 2.8,
  NFR 4.2).
- **Location:** `.github/workflows/deploy.yml`, `rollback.yml`, `infra.yml`
- GitHub Actions authenticates to AWS with OIDC and a role that trusts only this
  repository's `main` branch and the `dev` environment, so no long-lived key exists
  (1.7).
- **`infra.yml`:** on every pull request that touches `infra/`: `terraform fmt
  -check`, `terraform validate`, `tflint` (NFR 4.2) and `terraform plan`, with the plan
  posted on the pull request (1.2). On merge, `apply` waits for a manual approval in the
  GitHub `dev` environment. A weekly scheduled `plan -detailed-exitcode` reports drift
  (1.4) by failing the run and alerting.
- **`deploy.yml`:** on push to `main`, after the existing CI passes. The same
  path filter as `ci.yml` (`dorny/paths-filter`) decides which Services and whether the
  SPA changed (2.1, 2.2). For each changed Service, one job:
  1. build the Service_Image, tag it with the commit SHA, push to the Service's ECR
     repository;
  2. register a task definition with that image;
  3. run a one-off task `alembic upgrade head` with it and wait; on a non-zero exit,
     stop and show the task's log, which names the failing revision (2.5);
  4. update the ECS service and wait for it to become stable; the circuit breaker
     rolls back and the job fails if it does not (2.4);
  5. write the SHA to `/hasoub/dev/deployed/<service>` (2.8).

  For the SPA: build with `VITE_API_BASE=/api`, sync to the SPA bucket, invalidate
  CloudFront, write `/hasoub/dev/deployed/spa`.
- **`rollback.yml`:** manual, with inputs `service` and `image_tag`; registers a task
  definition with the existing image and updates the service, with no build (2.6).
- Pipeline output never prints a parameter value: values are read only inside the
  tasks, and the workflows mask any value they handle (5.4).

- *Implementation note (task 4.1):* `.github/workflows/infra.yml` has five pipeline
  jobs beside the checks. `settings` reads the repository variables and, while any is
  missing, the others are skipped with a notice, so the checks stay green before the
  bootstrap is applied.
  - **Pull request** (`plan`): posts the plan as one comment, updated on each push. It
    assumes the read-only plan role and runs `terraform plan -refresh=false -lock=false`.
    **Decision:** no refresh, because refreshing the SSM parameters needs `kms:Decrypt` on
    the secrets key, which would let a pull request read a secret. The plan role can read
    the state (`envs/*`), decrypt the state key, describe availability zones and read
    CloudFront's managed policies (the four data sources in `modules/edge` and
    `modules/network`; a data source runs during a plan even without a refresh), and
    nothing else. **Whoever adds a data source that reads from AWS must add its
    permission to the plan role**, or every pull request's plan fails with AccessDenied. **Consequence for requirement 1.4:** a change made by hand is not in a
    pull request's plan; it is in the plan on `main` and in the weekly one, which refresh.
    A pull request from this repository can change the workflow and so use the plan role:
    it can read the state, which holds no secret value by design (write-only secrets, the
    RDS-managed password), and nothing else. Forks and Dependabot are excluded.
  - **`main`** (`plan-main`, `apply`): a plan with a refresh and `-detailed-exitcode`,
    saved with the provider lock file as an artifact kept one day; `apply` runs in the
    `dev` environment, so it waits for a reviewer, and applies that file. Terraform
    refuses a plan the state has moved on from. One concurrency group,
    `infra-dev-environment`, never cancelled, serialises plan, apply and drift.
    **Correction after review:** a first version had the apply job check that `dev` has a
    required reviewer. It cannot work: reading an environment needs the Administration
    permission, which `GITHUB_TOKEN` cannot have, so the check could only warn. An
    environment that does not exist is created without reviewers by the first job that
    names it, so an unapproved apply is possible if `dev` is never set up. The gate is
    now a repository variable, `DEV_REVIEWERS_CONFIRMED=yes`, which `settings` requires
    before any plan or apply runs. It is a statement by whoever set the reviewers, not a
    check; the only way to enforce it would be a token with Administration access,
    which this pipeline does not hold.
  - **Monday 05:00 UTC** (`drift`): a plan with a refresh; exit code 2 fails the run and
    the summary says it is either a change by hand or a merge not yet applied. GitHub
    emails the failure to whoever last edited the cron line. There is no other alert.
  - **Inputs:** the `TFVARS_DEV` repository variable holds `terraform.tfvars` without
    `region`; `ci-inputs.sh` writes it to the ignored `ci.auto.tfvars` and asks GitHub to
    mask every e-mail address in it, and `render-plan.sh` replaces every e-mail address
    in a plan with `<email>` before it is commented, because the alert addresses are
    personal data. The variables are repository variables, not `dev` environment
    variables, because the plan jobs do not run in that environment. Both scripts are
    tested by `test-pipeline-scripts.sh` in the checks.
  - **Not verified here:** the jobs need an AWS account, so they first run after the
    bootstrap is applied and the variables are set. The YAML parses and the scripts are
    tested. *Open points:* the provider lock file is still not committed (the plan job's
    artifact carries it so plan and apply use the same providers); `apply` assumes the
    deploy role without a second factor beyond the reviewer's approval.

- *Implementation note (task 4.2):* `.github/workflows/deploy.yml`, with
  `infra/scripts/changed-services.sh`, `running-newer.sh` and `deploy-service.sh`, tested
  by `test-deploy-scripts.sh` against a stand-in for the AWS CLI (48 checks, run in the
  `terraform checks` job). Corrections and details the design left open:
  - **Correction: the changed Services come from a script, not `dorny/paths-filter`.**
    The trigger is `workflow_run` on CI (so it runs only after CI is green), and that
    event carries no "before" commit, so the script compares the commit with its parent.
    It uses ci.yml's rules and is unit-tested; tests and Markdown files select nothing,
    because the image holds neither. A manual run takes a list of Services or `all`.
  - **A Service's Worker moves with it.** The design deployed the Service only. The
    Worker runs the same image, so it would stay on the old one. `deploy-service.sh`
    finds `hasoub-<env>-<service>-worker` by name and rolls it out after the Service.
  - **A rollout is "done" when its deployment is `COMPLETED`**, not when the
    `services-stable` waiter returns: that also returns after the circuit breaker has
    rolled the Service back. A `FAILED` deployment fails the job and prints the
    service's recent events; a rollout that is still going after 15 minutes is put back
    on the previous revision and fails.
  - **A revision that did not roll out is deregistered** (the open point of task 3.9),
    so a scheduled task, which runs the family's latest active revision, never runs it.
    The Service's own revision is kept when only its Worker fails.
  - **Migrations run first, with the new revision,** as a one-off task with the
    Service's own network settings, role and database credentials. A non-zero exit
    prints the log (a database address has its password replaced), names the last
    `Running upgrade` line and stops before the Service is updated (2.5).
  - **The new revision is copied from the family's latest active one,** with the image
    replaced, so settings Terraform changed since are kept, and its tags with it.
  - **Image tags are immutable, so a re-run does not push again,** and the deployment
    never moves a Service back: if the recorded commit is the same or a descendant, the
    Service is skipped (merges can finish their checks out of order). Going back is
    `rollback.yml`.
  - **There is no approval step and no smoke test.** The gate is a reviewed pull request
    and green CI; ECS rolls a bad version back (2.4). Nothing calls the Public_Origin
    after a deployment; the integration checks (section 5) do.
  - **Not verified here:** the workflow needs AWS and the bootstrap's variables. The
    OIDC role is assumed from a `workflow_run` job on `main`: GitHub should give it the
    `ref:refs/heads/main` subject the role trusts, but that is first seen on a real run.
    The AWS CLI calls are checked against the CLI's documented shapes, not run.
    *Open points:* a manual run cannot redeploy the commit that already runs (the
    newer-commit check skips it); the commit is recorded after the Worker rolled out, so
    a Worker failure leaves the Service on the new commit without a record, and the next
    deployment of it simply repeats.

- *Implementation note (task 4.3):* the `deploy-spa` job in `deploy.yml`, with
  `infra/scripts/scan-spa.sh`, `spa-allowed-hosts.txt` and `deploy-spa.sh`, tested by
  `test-spa-scripts.sh` (32 checks) and by the SPA cases in `test-deploy-scripts.sh`.
  - **Correction: the variable is `VITE_API_ORIGIN`, not `VITE_API_BASE`.** The SPA reads
    `VITE_API_ORIGIN` (default `/api`); the design and the task named a variable the
    code never reads.
  - **Correction: "no address other than `/api`" cannot be a scan for any URL.** The real
    production bundle holds ten library hosts (an SVG namespace, links in React's error
    messages, the `http://localhost` base axios and React Router parse URLs against).
    The scan has two parts: a cloud or internal identifier (an AWS endpoint, a CloudFront
    domain, an ARN, `hasoub-<env>-spa-<account>`, a Cloud Map address) always fails, and a
    URL whose host is not in `spa-allowed-hosts.txt` fails. The list was taken from the
    real build and each host carries its reason; the Sentry host of the DSN in use is
    added by the workflow. CI scans every frontend build too (`ci.yml`), so a new library
    link fails the pull request that adds it, not a deployment (6.6).
  - **Upload order and caching:** the hashed `assets/` first, cached for a year and never
    deleted (a tab holding the previous `index.html` still asks for its own files); the
    other root files next, with `--delete`; `index.html` last, `no-cache`. Then a `/*`
    invalidation, and the job waits for it, so success means the Public_Origin serves the
    new version (2.2). The commit goes to `/hasoub/<env>/deployed/spa` after that (2.8).
  - **Finding the bucket and the distribution:** `hasoub-<env>-spa-<account>`, and the
    distribution whose comment is `hasoub <env>: SPA and /api`. A comment in the edge
    module says the script depends on it. No Terraform output is read, so the job needs no
    Terraform.
  - **Same ordering guard as the Services:** `running-newer.sh spa` skips a commit older
    than the one served.
  - **Not verified here:** it needs AWS. *Open points:* old hashed assets stay in the
    bucket (the lifecycle rule only expires earlier versions of a key, so they grow slowly
    until someone prunes them); whether CloudFront's managed caching policy honours
    `no-cache` on `index.html` is first seen on a real run, and the `/*` invalidation
    covers it either way.

- *Implementation note (task 4.4):* `.github/workflows/rollback.yml`, which runs
  `deploy-service.sh <service> <image tag> --rollback`. The rollback is a mode of the
  deployment script, so it has the same rollout rules, the same Worker handling and the
  same cleanup, and the script's tests cover both (21 more checks).
  - **What it does differently:** it checks that the tag exists in ECR and, if not, lists
    the latest tags and stops before registering anything; it runs no migration; it
    records the tag as what runs (2.8). It does not apply the newer-commit guard: going
    back is the point.
  - **The database is not rolled back, by decision.** `alembic upgrade head` with an older
    image would fail on a revision it does not know, and a downgrade can destroy data. The
    older code has to work with the newer schema, which is why each migration should be
    compatible with the previous release. The workflow says so in its log.
  - **Same queue as the Service's deployments** (`deploy-<service>`), never cancelled, so
    a rollback and a deployment of one Service never overlap. GitHub keeps one waiting run
    per queue: a rollback waiting behind a running deployment can be replaced by a newer
    deployment, so the operator checks that it ran.
  - **No approval step.** It is the way out of a bad version and only someone who can run
    workflows can start it. A rollback is not recorded as "newer": the next deployment of
    a commit newer than the recorded tag goes ahead, which is the fix being deployed.
  - **Not covered:** the SPA has no rollback workflow (the task and requirement 2.6 name
    Services); its bucket keeps earlier versions of each file for 30 days, so a previous
    `index.html` can be restored by hand. *Not verified here:* it needs AWS.

- *Implementation note (task 4.5):* `infra/scripts/env-stop.sh`, `env-start.sh`,
  `restore-check.sh` and `restore-probe.py`, tested by `test-env-scripts.sh` (59 checks,
  against a stand-in for the AWS CLI) and by a real run of the probe, and a `shellcheck`
  step in `infra.yml` over every script in `infra/scripts` (warnings and errors).
  - **Stop and start** work from what exists, not from a list: every ECS service in the
    cluster (so the Workers too), and the RDS instance `hasoub-<env>`. Stop empties the
    cluster first and waits until no task runs, then stops the database and waits for
    `stopped`; start does it the other way round, because a Service that cannot reach its
    database never becomes ready. Both are idempotent and take `--dry-run` and
    `--no-wait`. The count they restore is 1, the count Terraform creates the services
    with (`DESIRED_COUNT` overrides it); a service scaled by hand is reset to it.
  - **What stopping does not do, and why:** AWS starts a stopped database again after 7
    days, so it has to be run again. The uptime alarm and the load balancer's alarms
    report the outage and scheduled tasks fail without a database: muting them (alarm
    actions, schedule state) would put resources the Terraform owns out of step with it,
    and the weekly drift run would report it. The scripts say so; the recipients are told
    by whoever stops the Environment. *Open point:* if stopping at night becomes routine,
    give the monitoring module an input that mutes the alarms, so it is Terraform's own
    state.
  - **Restore check** (requirements 3.10, 3.11; NFR 2.2): for each Service, one one-off
    task with the Service's latest task definition and the command in
    `restore-probe.py`, so it uses the Service's own image, settings and credentials. The
    probe swaps the host in `DATABASE_URL` for `RESTORE_HOST`, compares `alembic current`
    with `alembic heads`, starts the Service and waits for `/health/ready` to answer 200.
    Exit codes: 0 passes, 1 a migration is pending, 2 not ready, 3 it could not tell. It
    prints the host and revision ids, never a URL. The five tasks run together and cost
    pennies.
  - **Run for real:** the probe was run against a throwaway PostgreSQL with the
    identity-service: exit 0 at head (with the original host unresolvable, so the swap
    is what made it pass), exit 1 one revision behind, exit 3 when the host is
    unreachable. The ECS side (run-task shapes, the override size, which has a limit of
    8 KB) is checked against the stand-in only; *not verified here:* a restore into a real
    instance, which is the manual drill of the Testing section and has not been done.

### Monitoring and error tracking

- **Responsibility:** tell the named people when something is down or failing, and help
  find out why, without Private_Candidate_Data (7.1 to 7.7, 3.12, NFR 3.2).
- **Location:** `infra/modules/monitoring/`; `sentry-sdk` in each Service,
  `@sentry/react` in the SPA.
- Logs: each task's stdout goes to its own CloudWatch log group, kept 30 days (7.1;
  Open Question 11). Metrics: ALB, ECS, RDS and SQS standard metrics.
- Alarms to one SNS topic with email subscriptions (Open Question 8):
  - a Service's healthy target count below 1 for 3 minutes (7.2);
  - its 5xx rate above 5 percent for 10 minutes (7.2; thresholds to confirm);
  - a DLQ with any message (4.4);
  - a Route 53 health check on `https://<Public_Origin>/api/identity/health/live`
    failing for 3 minutes (7.5);
  - an RDS backup failure (3.12);
  - an AWS Budgets alert at 80 percent of the monthly budget (NFR 3.2).

  Each alarm's description names the Environment and the Service and links to its log
  group (7.6).
- Sentry (7.3): `sentry_sdk.init` with `send_default_pii=False`, the Service name, the
  `GIT_SHA` release and the route template as the transaction, and a `before_send` that
  drops request bodies, query strings, cookies and headers other than the route (7.4).
  The SPA uses the same rules. The DSN is a setting; without it nothing is sent, so the
  local setup does not change.
- Private data stays out (7.4, NFR 1.3): the Services already log ids rather than
  bodies (for example the Assistant's request logging); the Integration_Checks scan
  the run's log groups for the invented marker values they use (see Testing).
- *Implementation note (task 3.10):* `infra/modules/monitoring`, plus
  `envs/dev/monitoring.tf` and `envs/dev/uptime.tf`.
  - **The uptime check is not in the module.** Route 53 publishes health check
    metrics in us-east-1 only, so its alarm and topic must be created there, through a
    second `aws` provider. A module that declares a provider alias fails
    `terraform validate` when CI validates it alone (hashicorp/terraform#28490, still
    open). So the health check, its alarm and a second topic `...-alerts-uptime` are
    in `envs/dev/uptime.tf`, which owns both providers. Each address therefore confirms
    two subscriptions.
  - **Backup alerts (the open point of the task 3.3 note) use EventBridge, not the RDS
    event subscription.**
    - An event rule takes this instance's events in the `backup` category except
      `RDS-EVENT-0001` and `RDS-EVENT-0002` (the daily "started" and "finished"
      notices), plus every `failure` event, and sends one line with the event id and
      message to the topic.
    - The database module's subscription and its `event_topic_arn` input are removed.
    - The database's subnet group now uses the private subnets of task 3.8; the tasks
      still reach it inside the VPC.
  - **Alarms:**
    - **Healthy target count:** each Service with a public route alarms when its
      count falls below 1 for 3 minutes. Missing data counts as unhealthy.
    - **5xx share:** each such Service also alarms when `HTTPCode_Target_5XX_Count /
      RequestCount` stays above 5% for two 5-minute periods. A period with no
      requests counts as 0%.
    - **DLQ:** each DLQ alarms on any visible message, linking the log group of the
      Worker that consumed the queue.
    - **Descriptions:** each names `<env> / <service>` and carries a console link to
      the log group (7.6).
    - **Workers:** they have no alarm of their own. A Worker that keeps failing shows
      as DLQ messages. A Worker that is not running at all is not detected, since
      ECS's running-task metric needs Container Insights, which is off for cost. That
      is a known gap.
  - **The topic** has a policy that lets CloudWatch, EventBridge and Budgets publish
    for this account only. It is not KMS-encrypted: an alert carries names, ids and
    counts only, and AWS's managed SNS key cannot be used by CloudWatch.
  - **The budget** covers the whole account's monthly cost and alerts at 80% of
    `budget_monthly_usd` (actual cost). Filtering by the `Environment` tag would need
    the tag activated as a cost allocation tag first, by hand in the billing console.
  - `envs/dev` gains the `alert_emails` and `budget_monthly_usd` inputs (Open
    Questions 8 and 1), and now calls the database module.

### Integration_Checks

- **Responsibility:** prove each Cloud_Implementation behaves like the local one (8.1
  to 8.5).
- **Location:** `backend/tests/cloud/` (new), reusing `backend/tests/e2e/harness.py`'s
  client helpers.
- The harness gains a remote mode: with `CLOUD_BASE_URL` set it starts nothing and
  sends every public call to `https://<Public_Origin>/api/<service>/...`. The flows of
  8.2 run as one suite:
  1. sign in as an HL_Admin, a Candidate and a Referrer (accounts created for the run);
  2. upload a CV through the presigned link and download it again;
  3. wait for the background parse, confirm it;
  4. wait for the score; read it as the Candidate and as the HL_Admin;
  5. trigger an email (password reset) and receive it at a test inbox (SES mailbox
     simulator `success@simulator.amazonses.com` for delivery, plus one real inbox
     the team owns while SES is in its sandbox);
  6. stop the ai-matching Worker task with a parse queued, and see the parse finish
     after ECS replaces it.

  Each check fails with the interface and the difference (8.3), for example
  `object store: download returned 403 after upload, local returns 200`.
- Data (8.4, 8.5): accounts are `cloudcheck.<run-id>.*@example.org` with invented
  content. At the end the suite erases each Candidate through the product's own
  erasure flow and disables the other accounts, so the Environment is ready for another
  run. The same erasure checks NFR 1.5 end to end: the rows, the CV object and the
  derived matches are gone.

- *Implementation note (task 5.1):* `backend/tests/e2e/harness.py` gains `remote_stack` and
  `backend/tests/cloud/` holds the first flows (`cloudkit.py`, `conftest.py`,
  `test_flows.py`, `test_cloudkit.py`, a README).
  - **Remote mode:** `CLOUD_BASE_URL` (https only) makes a `Stack` whose clients start
    nothing and send every call to `<origin>/api/<prefix>`, with the SPA's prefixes
    (`/api/identity`, `/candidates`, `/jobs`, `/applications`, `/ai`). A path therefore means
    the same remotely and locally, and the same checks run on both: `CLOUD_CHECKS_LOCAL=1`
    starts the local stack for them. Internal routes are not reachable through the Public_Origin
    by design, so the checks use only public ones. The harness also gains `E2E_LOG_DIR`,
    which keeps each local service's output in a file.
  - **The four flows** (each skipped when the one before failed, and each failure naming the
    interface and the local answer, 8.3): sign in as an HL_Admin, a Candidate and a Referrer on
    accounts the run creates through an existing HL_Admin; upload a DOCX CV and download it
    again through its link, byte for byte (an absolute S3 link as it is, a relative local one
    through the candidate-service); wait for the background parse, read the extraction and
    confirm; post a job, wait for the score, and read it as the Candidate and as the HL_Admin
    (the same score and band; the Candidate's has no score components and no record id).
  - **Findings that change the design text:**
    - **The first HL_Admin cannot be made through the API.** It is
      `python -m app.cli seed-admin` in identity-service; the checks take its credentials
      (`CLOUD_ADMIN_EMAIL`, `CLOUD_ADMIN_PASSWORD`). 6.1 documents creating it.
    - **No approval is needed for a score.** A confirmed CV makes a Candidate eligible, and the
      lifecycle states before Approved_Active may read their scores. The design's "sign in,
      upload, parse, score" needs no one-on-one; going through it emails the account, which is
      5.2's subject, so 5.1 leaves it out (the path, review, proposal, slot choice and approval,
      was run locally and works).
    - **A new job reaches ai-matching only through its reconciler.** Nothing pushes job events,
      and `services.tf` does not set `MATCH_RECONCILE_INTERVAL_SECONDS`, so the cloud default of
      300 seconds applies: the score can take five minutes or more. The check waits up to 15
      minutes and asks for a recompute once it can. *Open point:* set the interval to 60 seconds
      in `services.tf` if five minutes is too slow for the checks.
    - **Erasure leaves matches until a full reconcile pass.** ai-matching's erasure does not
      delete match results, guidance or the candidate snapshot; the reconciler forgets them
      on its next full pass, every twelfth, about an hour at 300 seconds. 5.3's "matches
      gone" check has to wait for that, or the erasure has to delete them.
    - **Local databases must be UTF8.** A first local run on a `--locale=C` cluster (SQL_ASCII)
      failed on the Arabic explanation (`unsupported Unicode escape sequence`). RDS is UTF8.
  - **Run for real, locally:** all four flows pass against the local stack in about 40 seconds;
    with the parse timeout set to 0 the second flow fails with
    `ai-matching-service: background parse of the uploaded CV: the CV version reaching Parsed
    did not happen within 0s; last answer: parse_status 'Parsing'`, and the third is skipped.
    *Not verified here:* any of it against the Environment, which does not exist yet. The
    cloud answers that may differ are what the checks are for: the S3 link, the SQS and Worker
    parse, Bedrock's extraction and score, Cognito's password rules (the run's password has
    twelve characters and the four classes). Cognito errors may surface as a 500 rather than a
    422 (identity's API has no handler for them): found by reading, not run.
    The run's accounts, Candidate and job stay in the Environment until 5.3.

- *Implementation note (task 5.2):* `backend/tests/cloud/` gains `test_email.py`,
  `test_resilience.py`, `test_edge.py` and the helpers `inbox.py` and `awskit.py`
  (`test_inbox.py` tests them).
  - **Email received:** a password-reset request is the one public call that sends mail.
    The product answers 202 whether or not anything was sent, so the check reads the mailbox
    (an `Inbox` with two implementations: the harness's SMTP sink locally, a real mailbox
    over IMAP in an Environment), takes the token from the `/reset-password?token=` link,
    confirms the reset and signs in with the new password. It passes locally. In an
    Environment the mailbox is the team's own address (verified in SES while the account is
    in its sandbox), given as `CLOUD_INBOX_*`; the check signs it up as a Candidate or
    reuses its account, so it must not be an address a person signs in with.
  - **The SES simulator is only counted.** The mailbox simulator delivers nowhere, and the
    configuration set has no event destination, so the only public sign of a send is SES's
    own `SentLast24Hours`. The check asks for it before and after a reset request for
    `success+cloudcheck<run>@simulator.amazonses.com`. *Open point:* SES may take a minute
    or more to move that figure, and any other send in the window also moves it; an event
    destination on the configuration set (to CloudWatch) would give a per-set count.
  - **The Worker restart uses AWS.** The checks gain their first AWS calls, with the
    runner's own credentials: `ListTasks`, `DescribeTasks` and `StopTask` on the ai-matching
    Worker service, `GetAccount` on SES. It stops the real Worker task, waits until it is
    STOPPED, uploads a CV, checks the parse has not finished without a Worker, waits for a
    replacement task, then for the parse. Without `CLOUD_AWS_REGION` these skip; the run's
    header says which checks it is set up for. It cannot run locally (the local ai-matching
    consumes its queue in its own process).
  - **The edge checks are cloud-only.** For each Service, a real Internal_Route (so a leak
    would answer 401 or 405, not 404) is requested in six spellings, with and without an
    HL_Admin's session: 404 each time, and not a JSON 404 from a Service. A public route's
    `/health/live` must answer 200 with a commit that is not `local` or `bootstrap`
    (requirement 7.7, which also needs a first deployment), and HTTP must redirect to the same
    host over HTTPS. *Limit:* an HTTP client may normalise `..` and `.` segments before
    sending, so those two spellings are covered for real by the edge function's own unit
    tests (3.8).
  - **Not verified here:** none of it has run against an Environment. Run locally: the
    email flow (with the sink), and the helpers' tests with a fake IMAP server and stubbed
    ECS and SES. The cloud-only checks skip locally, with their reason.

- *Implementation note (task 5.3):* `backend/tests/cloud/test_erasure.py`, `sentrykit.py`,
  the log search in `awskit.py`, and the run registry in `conftest.py` (`RunState`, a cleanup
  at the end of the session, erasure ordered last). `test_runstate.py` tests the registry,
  the cleanup and both searches.
  - **A gap the checks found in the edge, fixed in the same change.** ai-matching's contract
    with candidate-service (`POST /parse-jobs`, `GET /cv-versions/{id}/extraction`,
    `POST /erasure-requests`) is not under `/internal` and carries no key; its routers say
    "production ingress must not route these paths publicly". The edge blocked only
    `/internal`, so all three were reachable from the internet through `/api/ai/`. Anyone
    could have started a parse for a `file_url` of their choosing (ai-matching fetches it),
    read the extracted text of a CV version by its id, or erased another Candidate's parse
    artifacts. `api-router.js` now refuses these first segments for `ai`, the load balancer
    refuses the same paths (`aws_lb_listener_rule.service_only`), and `test_edge.py` checks
    all three against an Environment. The function's own tests cover the spellings. The
    Environment is not applied yet, so nothing was exposed. *Spec gap:* requirement 6.3 and
    the design define an Internal_Route as a path under `/internal/`; a Service route that
    is service-only must either live there or be named in the edge, and the next Service
    that adds one has to do the same.
  - **Erased through the product flow:** the Candidate asks, an HL_Admin fulfils, and a retry
    finishes a `Completed_Pending_Downstream`. Gone, as the public API can show it: the admin
    and Candidate reads are 404, the tombstone exists, the Candidate is not found by name,
    and the CV link minted just before the erasure no longer serves the file. The extraction
    of the version is not checked: after the fix above it is not reachable from outside.
  - **What ai-matching derived is forgotten lazily.** Its erasure endpoint removes parse
    artifacts and job-alert rows; match results, guidance and the candidate snapshot go
    when the reconciler next makes a full pass (the first, then every twelfth). The check
    waits for that (`slow`, up to 4500 s by default, about an hour at 300 s). *Open point,
    recommended:* have the erasure request delete them at once (it already carries
    `record_id`), so NFR 1.5's derived data goes with the erasure and not up to an hour later.
    That changes ai-matching, so it is a change of its own.
  - **Leaks:** every profile, CV and job of the run carries `CCMARK<run id>`, and the
    Candidates' names and addresses are invented; the search reports the log group and the
    term, never the line. The log search is checked by a control (the run's own sign-ins must
    be in the identity log group). Sentry's issue search covers titles and messages, not every
    byte of an event, so a clean result there is evidence, not proof; the scrubber is what
    removes the rest.
  - **Cleanup:** at the end of the session the run's jobs are closed and its accounts disabled
    (not the seed HL_Admin). An account the run reused, the team's mailbox, is made active
    again by the next run. A run whose erasure failed leaves the Candidate's data in the
    Environment, and the README says to finish the erasure by hand.
  - **Run locally:** the four flows, the email, the erasure and the forgotten-matches check
    pass against the local stack (the last in a few minutes at its 30-second reconcile
    interval); the log and Sentry searches and the edge checks skip there. *Not verified
    here:* any cloud-only check against an Environment, and the Terraform change to the load
    balancer (formatting and validity run in CI).

## Data Models

No product table changes. New and changed configuration:

```text
# Switch values in the cloud task definitions (non-secret environment)
APP_ENV=aws-dev
AUTH_PROVIDER=cognito            EMAIL_SENDER=ses
OBJECT_STORE_KIND=s3             QUEUE_KIND=sqs
MODEL_CLIENT_KIND=bedrock        EMBEDDING_CLIENT_KIND=bedrock
REMINDER_TRIGGER=scheduled       EXPIRY_SWEEP_TRIGGER=scheduled
SWEEP_TRIGGER=scheduled          JOB_SOURCE_KIND=http  NOTES_SOURCE_KIND=http
<SERVICE>_SERVICE_BASE_URL=http://<service>.hasoub-dev.internal:8000
EMAIL_LINK_BASE_URL / FRONTEND_BASE_URL=https://<Public_Origin>

# Secrets (SSM SecureString), per Service where used
# (the full list is in infra/modules/secrets/main.tf; task 3.5 note)
/hasoub/dev/<service>/DATABASE_URL, SENTRY_DSN
/hasoub/dev/identity/AUTH_JWT_SECRET, GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET
/hasoub/dev/candidate/INTERNAL_CALLBACK_SIGNING_KEY
/hasoub/dev/ai-matching/JOB_ALERT_LINK_SECRET
/hasoub/dev/shared/IDENTITY_INTERNAL_API_KEY, APPLICATION_INTERNAL_API_KEY,
  JOB_INTERNAL_API_KEY, CANDIDATE_INTERNAL_SERVICE_KEY, INTERNAL_AI_NOTES_TOKEN

# Deployment record
/hasoub/dev/deployed/<service|spa> = <commit SHA>
```

Each new setting is added to the owning Service's `Settings` and `.env.example` with
its local default, so 4.10 holds: with the defaults, nothing needs AWS.

`/health/live` response, extended (7.7); today it is `{"status": "alive"}`:

```json
{ "status": "alive", "version": "a1b2c3d" }
```

## Sequence / Data Flow

Deploying one Service:

```mermaid
sequenceDiagram
    participant G as GitHub Actions
    participant E as ECR
    participant T as ECS one-off task
    participant S as ECS service
    participant P as SSM
    G->>E: push image :sha
    G->>T: run "alembic upgrade head" (new image)
    T-->>G: exit 0 (or stop: failing revision in log)
    G->>S: update to task definition :sha
    S->>S: start new task, wait for /health/ready
    alt ready within grace period
      S->>S: drain old task
      G->>P: deployed/<service> = sha
    else not ready
      S->>S: circuit breaker rolls back to previous task definition
      S-->>G: deployment failed
    end
```

## Error Handling

| Situation | Detection | Response | Requirement |
|---|---|---|---|
| Two applies at once | S3 lock file exists | the second `terraform` run waits, then fails with the lock holder | 1.3 |
| Console change to a resource | weekly `plan -detailed-exitcode` | the drift run fails and alerts | 1.4 |
| Migration fails | one-off task exits non-zero | deploy job stops before the service update; log names the revision | 2.5 |
| New task never ready | ALB health check, circuit breaker | previous task definition keeps serving; job fails | 2.4 |
| Cloud Switch without its settings | factory at start-up | the task exits naming the setting; ECS shows the stopped reason | 4.8 |
| Placeholder credential in the cloud | `APP_ENV=aws-dev` checks | the task exits naming the setting | 5.5 |
| S3 refuses a delete during erasure | `S3ObjectStore.delete` raises | erasure reported as failed, as locally | 4.9 |
| A message keeps failing | `maxReceiveCount` reached | message moves to the DLQ; alarm | 4.4 |
| Bedrock timeout or error | `BedrockModelClient` raises | the existing `AssistantUnavailable`, `ModelUnavailable` paths and retries | 4.5 |
| SES throttles | SES error code | transient outcome; the delivery engine retries as locally | 4.2 |
| Call to `/api/x/internal/...` from outside | CloudFront Function | 404 | 6.3 |
| Direct call to the ALB | security group, verify header | connection refused, or 403 | 6.3 |
| Backup fails | RDS event | alarm to the SNS topic | 3.12 |
| Site unreachable | Route 53 health check | alarm within 3 minutes | 7.5 |
| Cost over 80 percent of budget | AWS Budgets | email alert | NFR 3.2 |

## Testing Strategy

- **Unit, per Cloud_Implementation**, with `moto` (AWS API mocks, Apache 2.0) or
  `botocore.stub.Stubber` where `moto` lacks the API (Bedrock, Cognito admin auth):
  - Each new class runs the **same test cases as its local twin**, by parametrizing
    the existing test modules over `local` and the cloud kind. Examples: object store
    put, presign, get and delete; queue at-least-once and the DLQ after N failures;
    email transient and permanent outcomes; model client output through the same guard
    and grounding tests (4.2 to 4.5, 4.9, 8.3).
  - Each factory refuses the cloud value without its settings and names the missing
    one (4.8).
  - `LocalAuthProvider` keeps passing every existing identity test after the protocol
    change. `CognitoAuthProvider` creates the user in the right group, checks passwords
    through the pool, and stores no hash (4.1).
  - Each `scheduled` trigger runs no loop. Each new `app.cli` command calls the same
    function once and does nothing while the advisory lock is held (4.6).
  - The `before_send` scrubber removes bodies, query strings and headers from a sample
    event (7.4).
  - `/health/live` reports `version` (7.7).
- **Local still works** (4.10): the existing suites run unchanged with no AWS
  settings; CI has no AWS credentials, and any import of `boto3` outside the cloud
  modules would fail a static scan added with the first cloud class.
- **Infrastructure_Code:** `fmt`, `validate` and `tflint` in CI (NFR 4.2);
  `terraform test` for the `edge` module's CloudFront Function. The function's rules
  are also tested with plain JavaScript unit tests: prefix removal, unknown service,
  `internal/` refused (6.2, 6.3).
- **Integration_Checks** (`backend/tests/cloud/`, against the Environment): the six
  flows of 8.2; a request to an Internal_Route through the Public_Origin returns 404
  (6.3); HTTP redirects to HTTPS (6.5); the served SPA files contain no other address
  (6.6, a scan of the built files); the end-to-end erasure (NFR 1.5); and a scan of
  the run's log groups and Sentry events for the run's invented markers (7.4, NFR 1.3).
- **Manual, recorded once** (NFR 2.2, 3.10, 3.11): restore the latest backup into a new
  instance, run the bootstrap, point one Service's task at it, and check
  `/health/ready` and `alembic current` (no pending revision) for each Service. Roll back
  one Service with `rollback.yml`. Both are recorded in `infra/README.md` with the date.

## Cost (NFR 3.1)

Estimate for one Environment in eu-central-1 at development load, in USD a month,
before free tiers:

| Resource | Size | Estimate |
|---|---|---|
| ECS Fargate, 5 Services | 4 x 0.25 vCPU/0.5 GB, 1 x 0.5 vCPU/1 GB | 62 |
| ECS Fargate, 2 Workers | 0.5 vCPU/1 GB, 0.25 vCPU/0.5 GB | 31 |
| One-off tasks (migrations, schedules) | minutes a day | 2 |
| Public IPv4 addresses | 7 tasks + ALB | 33 |
| RDS PostgreSQL | db.t4g.micro, 20 GB gp3, 7-day backups | 17 |
| Application Load Balancer | 1, low LCU | 22 |
| CloudFront, S3, ECR | low traffic, under 5 GB | 3 |
| CloudWatch logs, alarms, Route 53 health check | about 2 GB logs, 15 alarms | 6 |
| SSM, KMS | standard parameters, 1 key | 1 |
| SQS, SES, Cognito, EventBridge Scheduler | within free tiers at dev volume | 1 |
| Bedrock (Claude, Cohere Embed) | depends on use; demo-level testing | 10 to 30 |
| Sentry | developer plan | 0 |
| **Total** | | **about 190 to 210** |

Ways to lower it, if the budget asks: one Worker inside its Service's process (minus
about 31), stopping the Environment outside working hours with `env-stop.sh` (ECS
desired counts to 0, RDS stopped for up to 7 days; minus about 60 percent of compute
and database), or API Gateway instead of the ALB (minus about 21, with the trade-offs
above). `env-stop.sh`, `env-start.sh` and `terraform destroy` (after turning deletion
protection off, documented) meet NFR 3.4.

## Documentation (NFR 4.1)

`infra/README.md`: account prerequisites and Bedrock model access, `bootstrap` once,
`envs/dev` apply, writing the SSM values, running the database bootstrap, deploying a
Service, rolling back, restoring the database, rotating a credential (single and
shared), stopping, starting and destroying the Environment, and the record of the
restore and rollback drills.

*Implementation note (task 6.1):* `infra/README.md` is the runbook; the sub-READMEs under
`infra/` keep the pipeline details. Each Service's `.env.example` ends with its cloud
Switch values, settings and SSM names, and the "reserved for infra-baseline" notes in the
code, the Service READMEs and `docs/tech-stack.md` now say what was built or point here.
Writing it found these:

- **Correction: nothing could run the database bootstrap.** The Database section has "a
  one-off ECS task" apply `db-bootstrap.sql`, and no task built one. The runbook's task is
  only a tunnel (ECS Exec and Session Manager port forwarding) and `psql` runs on the
  Platform_Maintainer's machine, so no password goes into a task override, which ECS and
  CloudTrail would keep. `sslmode=verify-full` still checks the database's certificate
  (the real host name, with `hostaddr` at the tunnel), and the script's `\connect` keeps
  it: checked against a local PostgreSQL with TLS.
- **`aws ssm put-parameter` must name the key** (`--key-id alias/hasoub-<env>-secrets`):
  without it an overwrite falls back to the account's default SSM key.
- **Two features are off in the Environment.** Job alerts: Terraform does not set
  `JOB_ALERTS_ENABLED`, whose default is `false`. Whether to send them is a product
  decision. Google sign-in: not set either, and the Cognito Google federation that
  google-sign-in left to this spec is in none of its requirements, so it is not built.
- **Not verified here:** no step of the runbook has run against AWS. The AWS CLI
  parameters were checked offline, the shell blocks for syntax in bash and zsh, and the
  links resolve. The restore swap, the destroy steps and the ECS Exec sessions are first
  seen on a real Environment.
- **Found while rebasing: `external-job-feed` is not wired.** It was merged after the
  Environment was built. ai-matching checks `JOB_NORMALIZATION_INTERNAL_API_KEY` outside
  `APP_ENV=dev` and Terraform creates no such parameter, so `create_app()` with the cloud
  settings refuses to start it; the other four Services start. Its scheduled ingestion,
  which its design leaves to this spec, is not scheduled. Both are a change of their own.
  *Fixed after task 6.1:* the key is a sixth shared parameter (21 in all), read by
  ai-matching and job-service, so ai-matching starts. Each Service's tests now fail when a
  credential it checks is not in `modules/secrets`. The feed itself is still not wired.

## Open Questions: proposed answers

| # | Question | Proposed answer in this design | Blocks |
|---|---|---|---|
| 1 | Account, payer, budget | The team's account until HasoubLabs takes over; budget input, alert at 80 percent | provisioning |
| 2 | Region | eu-central-1 (Frankfurt): Bedrock Claude and Cohere Embed Multilingual are offered there, data stays in the EU. To confirm model availability for the account when access is requested | provisioning |
| 3 | Public routing | CloudFront + ALB, recorded above | decided here, for approval |
| 4 | Domain and certificate | The CloudFront address first; a custom domain later changes only `edge` | nothing |
| 5 | Email | A sender address the team controls, verified in SES; someone named requests production access | sending to real addresses |
| 6 | Models | Small: a Claude Haiku-class model; large: a Claude Sonnet-class model; embeddings: Cohere Embed Multilingual v3. Exact ids as inputs | provisioning |
| 7 | Recovery targets | Up to one day of data loss (daily backup); a restore within 2 hours | nothing |
| 8 | Alert recipients and thresholds | Almaza and Yazan by email; thresholds as in Monitoring | provisioning |
| 9 | Auth in the SPA | No SPA change: Cognito holds users, identity keeps its tokens (above) | decided here, for approval |
| 10 | A second Environment | Not now; a production Environment gets its own spec, with a manual approval step | nothing |
| 11 | Retention | Logs 30 days, backups 7 days, Sentry events 30 days | provisioning |

## Requirements Traceability

| Requirement | Design element(s) |
|-------------|-------------------|
| 1.1 | Infrastructure_Code layout, `envs/dev` inputs |
| 1.2 | Pipeline: `infra.yml` plan on pull requests |
| 1.3 | Infrastructure_Code: S3 state with `use_lockfile` |
| 1.4 | Pipeline: weekly drift plan |
| 1.5 | Infrastructure_Code: versioned, KMS-encrypted state bucket |
| 1.6 | Infrastructure_Code: `default_tags`, `Service` tag |
| 1.7 | Infrastructure_Code: inputs from the workflow; Secrets: values out of band; Pipeline: OIDC |
| 2.1 | Pipeline: `deploy.yml` per changed Service |
| 2.2 | Pipeline: SPA job |
| 2.3 | Existing `/health/ready`; target group health check |
| 2.4 | Service runtime: circuit breaker; Pipeline step 4 |
| 2.5 | Pipeline step 3: migration task before rollout |
| 2.6 | Pipeline: `rollback.yml` |
| 2.7 | Service runtime: one ECS service each, 100/200 percent |
| 2.8 | Pipeline: `/hasoub/dev/deployed/*` |
| 3.1 | Database: bootstrap, one database and role each |
| 3.2 | Database: `REVOKE CONNECT ... FROM PUBLIC` |
| 3.3 | Database: `CREATE EXTENSION vector` in ai_matching |
| 3.4 | Database: roles `NOSUPERUSER NOCREATEDB NOCREATEROLE`; extension by the master role |
| 3.5 | Network: database security group; Database: ECS Exec access path |
| 3.6 | Database: storage encrypted |
| 3.7 | Database: `rds.force_ssl` |
| 3.8 | Database: daily automated backups |
| 3.9 | Database: 7-day retention; Open Question 11 |
| 3.10 | Testing: restore drill, `/health/ready` |
| 3.11 | Testing: restore drill, `alembic current` |
| 3.12 | Database: event subscription; Monitoring alarm |
| 4.1 | Cloud implementations: `CognitoAuthProvider` |
| 4.2 | Cloud implementations: `SesEmailSender` |
| 4.3 | Cloud implementations: `S3ObjectStore` |
| 4.4 | Cloud implementations: `SqsQueue`, DLQ; Service runtime: Workers |
| 4.5 | Cloud implementations: `BedrockModelClient`, `BedrockEmbeddingClient` behind `LoggedModelClient` |
| 4.6 | Scheduled work |
| 4.7 | Cloud implementations: job and notes sources over Cloud Map |
| 4.8 | Cloud implementations: factories name the missing setting |
| 4.9 | `S3ObjectStore.delete` raises as locally |
| 4.10 | Data Models: local defaults; Testing: suites without AWS |
| 5.1 | Secrets: SSM SecureString |
| 5.2 | Secrets: per-Service paths, execution role scope |
| 5.3 | Service runtime: image build without `.env` |
| 5.4 | Pipeline: masked values; Monitoring: Sentry scrubber |
| 5.5 | Secrets: `APP_ENV=aws-dev` checks |
| 5.6 | Secrets: picked up on start; shared rotation procedure |
| 5.7 | Service runtime: `iam_statements` least privilege; Secrets |
| 6.1 | Edge: CloudFront, HTTPS |
| 6.2 | Edge: CloudFront Function, ALB rules per Service |
| 6.3 | Edge: function refuses `internal/`; ALB only with the verify header |
| 6.4 | Architecture: Cloud Map private DNS |
| 6.5 | Edge: redirect HTTP to HTTPS |
| 6.6 | Edge: SPA built with `/api` only; Testing scan |
| 6.7 | Edge: decision table |
| 7.1 | Monitoring: log groups, 30 days |
| 7.2 | Monitoring: healthy count and 5xx alarms |
| 7.3 | Monitoring: Sentry in Services and SPA |
| 7.4 | Monitoring: scrubber; Testing: marker scan |
| 7.5 | Monitoring: Route 53 health check |
| 7.6 | Monitoring: alarm descriptions |
| 7.7 | Service runtime: `version` in `/health/live` |
| 8.1 | Integration_Checks |
| 8.2 | Integration_Checks: six flows |
| 8.3 | Integration_Checks: failure names interface and difference; Testing: shared test cases |
| 8.4 | Integration_Checks: invented `cloudcheck` accounts |
| 8.5 | Integration_Checks: erasure at the end |
| NFR 1.1 | Database, storage, SSM and logs encrypted at rest |
| NFR 1.2 | Edge HTTPS; `rds.force_ssl`; AWS APIs over TLS |
| NFR 1.3 | Monitoring: scrubber, marker scan; Database: 7-day backups |
| NFR 1.4 | Database access path: named IAM users, ECS Exec, CloudTrail |
| NFR 1.5 | Integration_Checks: end-to-end erasure |
| NFR 2.1 | Service runtime: ECS replaces failed tasks |
| NFR 2.2 | Testing: restore and rollback drills recorded |
| NFR 3.1 | Cost |
| NFR 3.2 | Monitoring: budget alert |
| NFR 3.3 | Service runtime sizes; Network: no NAT |
| NFR 3.4 | Cost: `env-stop.sh`, `env-start.sh`, destroy |
| NFR 4.1 | Documentation |
| NFR 4.2 | Pipeline: `fmt`, `validate`, `tflint` |

New dependencies this design names (AGENTS.md: added only when the design names
them): `boto3` in identity, candidate, application and ai-matching services and in
`backend/shared`; `sentry-sdk` in every Service; `@sentry/react` in the SPA; `moto` as a
test dependency where a Cloud_Implementation lives. All are permissively licensed.
