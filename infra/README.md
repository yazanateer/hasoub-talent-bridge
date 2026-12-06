# Running the dev Environment

How to create the one cloud Environment of `infra-baseline`, look after it and remove it
(NFR 4.1). The decisions behind each step are in the
[design](../.kiro/specs/infra-baseline/design.md).

**Read this first:** the code is tested against mocks and local stand-ins. **No step on this
page has been run against a real AWS account yet.** Expect to correct something on the first
pass, and correct this page when you do.

| Directory | What it is |
| --- | --- |
| [`bootstrap/`](bootstrap/README.md) | Applied once per AWS account: state bucket and GitHub roles |
| [`envs/dev/`](envs/dev/README.md) | The Environment itself, and how the pipeline plans, applies and deploys it |
| `modules/` | The parts `envs/dev` is built from |
| `scripts/` | The pipeline's scripts and the operator's (stop, start, database, restore) |

## Before you start

- An AWS account, and a named IAM user or role with administrator rights for you. No
  long-lived key goes into GitHub or this repository.
- On your machine: AWS CLI v2 with the
  [Session Manager plugin](https://docs.aws.amazon.com/systems-manager/latest/userguide/session-manager-working-with-install-plugin.html),
  Terraform 1.11 or later (CI runs 1.17.1), `psql`, `jq` and `openssl`.
- **A region.** The default is `eu-central-1`. It has to offer the three models below.
- **Bedrock models.** In the Bedrock console of that region, check that your account can use a
  small Claude model, a large Claude model and Cohere Embed Multilingual v3. Anthropic models
  may ask for use-case details the first time. Write down the exact ids: for Claude they are
  usually inference profile ids (`aws bedrock list-inference-profiles`).
- **A sender mailbox** you can open. SES sends it a confirmation link.
- **SES production access.** A new account is in the SES sandbox: it delivers only to
  addresses you have verified, so real users get no verification or reset email. Ask AWS for
  production access before inviting anyone.
- Optional: a Sentry project, for error reports.

> **Not ready to deploy as it stands.** `external-job-feed`, merged after this Environment was
> built, gave ai-matching a credential that Terraform does not create
> (`JOB_NORMALIZATION_INTERNAL_API_KEY`). ai-matching refuses to start without it. Wire it
> before step 5: see [Known gaps](#known-gaps).

## Create the Environment

Set these in the shell you work in:

```bash
export AWS_REGION=eu-central-1
```

### 1. Bootstrap, once per account

Follow [`bootstrap/README.md`](bootstrap/README.md): apply it, set the repository variables
from its outputs, create the GitHub `dev` environment **with required reviewers**, and only
then set `DEV_REVIEWERS_CONFIRMED` to `yes`.

### 2. Apply

Fill in the inputs listed in
[`envs/dev/terraform.tfvars.example`](envs/dev/terraform.tfvars.example) and put them in the
`TFVARS_DEV` repository variable (without the `region` line). Then run the **Infrastructure**
workflow on `main` and approve the apply. To apply from your machine instead, see
[`envs/dev/README.md`](envs/dev/README.md#apply).

Then confirm the emails: SES's link to the sender, and **two** alert subscriptions for each
address in `alert_emails`.

Until step 5 the ECS services keep failing to start, and the alarms say so: their first image
does not exist yet.

### 3. Write the secrets

Terraform created every name with a placeholder, and a Service refuses to start while one it
uses still holds it. Always pass `--key-id`: without it the value is no longer encrypted with
the Environment's own key.

```bash
put() { aws ssm put-parameter --overwrite --type SecureString --key-id alias/hasoub-dev-secrets --name "/hasoub/dev/$1" --value "$2" >/dev/null && echo "written: $1"; }
```

The internal keys two Services share, and each Service's own keys:

```bash
for key in IDENTITY_INTERNAL_API_KEY APPLICATION_INTERNAL_API_KEY JOB_INTERNAL_API_KEY CANDIDATE_INTERNAL_SERVICE_KEY INTERNAL_AI_NOTES_TOKEN; do put "shared/$key" "$(openssl rand -hex 32)"; done
```

```bash
put identity/AUTH_JWT_SECRET "$(openssl rand -hex 32)"
put candidate/INTERNAL_CALLBACK_SIGNING_KEY "$(openssl rand -hex 32)"
put ai-matching/JOB_ALERT_LINK_SECRET "$(openssl rand -hex 32)"
```

The database addresses, with a new password for each Service (`ssl=require` because the
database refuses unencrypted connections):

```bash
host=$(aws rds describe-db-instances --db-instance-identifier hasoub-dev --query 'DBInstances[0].Endpoint.Address' --output text)
for pair in identity:identity candidate:candidate job:job application:application ai-matching:ai_matching; do
  service=${pair%:*}; db=${pair#*:}
  put "$service/DATABASE_URL" "postgresql+asyncpg://${db}_svc:$(openssl rand -hex 24)@${host}:5432/${db}?ssl=require"
done
```

Optional: `put identity/SENTRY_DSN <dsn>`, and the same for the other four. Left at
`disabled`, nothing is sent. Leave `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` as they are:
Google sign-in is off in this Environment.

### 4. Prepare the database

The database accepts connections from the Environment's tasks only. Open a temporary tunnel
through a small task, using Session Manager. Your `psql` then runs on your machine, so no
password is put into a task's settings.

**Terminal 1**, the tunnel:

```bash
export AWS_REGION=eu-central-1
account=$(aws sts get-caller-identity --query Account --output text)
host=$(aws rds describe-db-instances --db-instance-identifier hasoub-dev --query 'DBInstances[0].Endpoint.Address' --output text)
network=$(aws ecs describe-services --cluster hasoub-dev --services hasoub-dev-job --query 'services[0].networkConfiguration' --output json)
aws ecs register-task-definition --family hasoub-dev-db-tunnel --requires-compatibilities FARGATE --network-mode awsvpc --cpu 256 --memory 512 --task-role-arn "arn:aws:iam::${account}:role/hasoub-dev-job-task" --container-definitions '[{"name":"tunnel","image":"public.ecr.aws/amazonlinux/amazonlinux:2023","command":["sleep","3600"],"linuxParameters":{"initProcessEnabled":true}}]' >/dev/null
task=$(aws ecs run-task --cluster hasoub-dev --task-definition hasoub-dev-db-tunnel --launch-type FARGATE --enable-execute-command --network-configuration "$network" --query 'tasks[0].taskArn' --output text)
aws ecs wait tasks-running --cluster hasoub-dev --tasks "$task"
runtime=$(aws ecs describe-tasks --cluster hasoub-dev --tasks "$task" --query 'tasks[0].containers[0].runtimeId' --output text)
```

Wait half a minute for the session agent, then keep this running:

```bash
aws ssm start-session --target "ecs:hasoub-dev_${task##*/}_${runtime}" --document-name AWS-StartPortForwardingSessionToRemoteHost --parameters "{\"host\":[\"$host\"],\"portNumber\":[\"5432\"],\"localPortNumber\":[\"15432\"]}"
```

**Terminal 2**, from the repository root. The master password is the one RDS keeps in Secrets
Manager; the Service passwords are read back from what you wrote in step 3.

```bash
export AWS_REGION=eu-central-1
curl -sSfo /tmp/rds-ca.pem "https://truststore.pki.rds.amazonaws.com/${AWS_REGION}/${AWS_REGION}-bundle.pem"
host=$(aws rds describe-db-instances --db-instance-identifier hasoub-dev --query 'DBInstances[0].Endpoint.Address' --output text)
secret=$(aws rds describe-db-instances --db-instance-identifier hasoub-dev --query 'DBInstances[0].MasterUserSecret.SecretArn' --output text)
export PGPASSWORD=$(aws secretsmanager get-secret-value --secret-id "$secret" --query SecretString --output text | jq -r .password)
conn="host=$host hostaddr=127.0.0.1 port=15432 dbname=postgres user=hasoub_admin sslmode=verify-full sslrootcert=/tmp/rds-ca.pem"
pw() { aws ssm get-parameter --name "/hasoub/dev/$1/DATABASE_URL" --with-decryption --query Parameter.Value --output text | sed -E 's#^[^:]+://[^:]+:([^@]+)@.*#\1#'; }
psql "$conn" -v identity_password="$(pw identity)" -v candidate_password="$(pw candidate)" -v job_password="$(pw job)" -v application_password="$(pw application)" -v ai_matching_password="$(pw ai-matching)" -f infra/scripts/db-bootstrap.sql
```

It ends with `five databases and roles are in place`, and can be run again. Then
`unset PGPASSWORD`, stop the tunnel with Ctrl+C in terminal 1, and remove the task:

```bash
aws ecs stop-task --cluster hasoub-dev --task "$task" >/dev/null
aws ecs list-task-definitions --family-prefix hasoub-dev-db-tunnel --query 'taskDefinitionArns[]' --output text | xargs -n 1 aws ecs deregister-task-definition --task-definition >/dev/null
```

### 5. Deploy everything

Run the **Deploy** workflow by hand on `main` with `all`. It builds each image, runs its
migrations, rolls it out and publishes the SPA. See
[`envs/dev/README.md`](envs/dev/README.md#deploying-the-services).

### 6. Create the first HL_Admin and check

Open a shell in the running identity task:

```bash
task=$(aws ecs list-tasks --cluster hasoub-dev --service-name hasoub-dev-identity --query 'taskArns[0]' --output text)
aws ecs execute-command --cluster hasoub-dev --task "$task" --container identity --interactive --command /bin/bash
```

Inside it, type the password when `read` waits for it (12 characters or more):

```bash
cd /srv/backend/services/identity-service
read -rs SEED_ADMIN_PASSWORD && export SEED_ADMIN_PASSWORD
SEED_ADMIN_EMAIL=<the admin's address> .venv/bin/python -m app.cli seed-admin
```

Then find the public address and open it:

```bash
aws cloudfront list-distributions --query "DistributionList.Items[?Comment=='hasoub dev: SPA and /api'].DomainName" --output text
```

Last, run the Integration_Checks: [`backend/tests/cloud/README.md`](../backend/tests/cloud/README.md).

## Day to day

| Task | How |
| --- | --- |
| Change infrastructure | Pull request (a plan is posted on it), merge, approve the apply |
| Deploy a Service or the SPA | Merge to `main`; only what changed is deployed |
| Roll back a Service | **Roll back a Service** workflow, with the Service and an earlier commit: [details](envs/dev/README.md#rolling-back-a-service). The database is not rolled back |
| Read logs | CloudWatch log group `/hasoub/dev/<service>`, kept 30 days |
| Open a shell in a Service | `aws ecs execute-command`, as in step 6 |
| See what runs | SSM parameters `/hasoub/dev/deployed/<service or spa>` |

## Restore the database

Backups are daily and kept 7 days. A restore makes a **new** instance; nothing is
overwritten.

```bash
sg=$(aws rds describe-db-instances --db-instance-identifier hasoub-dev --query 'DBInstances[0].VpcSecurityGroups[0].VpcSecurityGroupId' --output text)
aws rds restore-db-instance-to-point-in-time --source-db-instance-identifier hasoub-dev --target-db-instance-identifier hasoub-dev-restore --use-latest-restorable-time --db-subnet-group-name hasoub-dev --db-parameter-group-name hasoub-dev-postgres17 --vpc-security-group-ids "$sg" --no-publicly-accessible
aws rds wait db-instance-available --db-instance-identifier hasoub-dev-restore
host=$(aws rds describe-db-instances --db-instance-identifier hasoub-dev-restore --query 'DBInstances[0].Endpoint.Address' --output text)
infra/scripts/restore-check.sh "$host"
```

To use another point in time, replace `--use-latest-restorable-time` with
`--restore-time <UTC time>`. `restore-check.sh` reports, for each Service, whether it starts
against the restored data with no migration pending.

**For a drill**, delete the copy afterwards and record the result [below](#drills):

```bash
aws rds delete-db-instance --db-instance-identifier hasoub-dev-restore --skip-final-snapshot
```

**To really use the restored data**, stop the Environment's tasks, swap the names so the
address the Services know points at the copy, and tell Terraform:

1. `infra/scripts/env-stop.sh`, then `aws rds start-db-instance --db-instance-identifier hasoub-dev` and wait until it is available (a stopped instance cannot be renamed).
2. Rename `hasoub-dev` to `hasoub-dev-old`, then `hasoub-dev-restore` to `hasoub-dev`
   (`aws rds modify-db-instance --new-db-instance-identifier ... --apply-immediately`).
3. From `infra/envs/dev`: `terraform state rm module.database.aws_db_instance.this`, then
   `terraform import module.database.aws_db_instance.this hasoub-dev`, then `terraform plan`
   and read it before applying. It should put back settings a restore does not copy, such
   as deletion protection and the backup retention.
4. `infra/scripts/env-start.sh`. Keep `hasoub-dev-old` until you are sure.

## Rotate a credential

A new value is read when a task starts. Restart what uses it:

```bash
redeploy() { aws ecs update-service --cluster hasoub-dev --service "hasoub-dev-$1" --force-new-deployment >/dev/null && aws ecs wait services-stable --cluster hasoub-dev --services "hasoub-dev-$1" && aws ecs describe-services --cluster hasoub-dev --services "hasoub-dev-$1" --query 'services[0].deployments[0].rolloutState' --output text; }
```

It should print `COMPLETED`. Anything else means the tasks did not start: read the service's
events and logs.

### One Service's own credential

`put` the new value (step 3), then `redeploy` the Service, and its Worker if it has one
(`application-worker`, `ai-matching-worker`).

| Parameter | What the change does |
| --- | --- |
| `identity/AUTH_JWT_SECRET` | Sessions in use end; people may have to sign in again |
| `candidate/INTERNAL_CALLBACK_SIGNING_KEY` | A CV being parsed at that moment may have to be parsed again |
| `ai-matching/JOB_ALERT_LINK_SECRET` | The stop links in emails already sent stop working |
| `<service>/SENTRY_DSN` | Only where errors are reported |

### A shared internal key

Write it once, then restart the Services that check it first, and the callers right after.
In between, calls with that key fail with 503 and are retried.

| `shared/` parameter | Restart first | Then |
| --- | --- | --- |
| `IDENTITY_INTERNAL_API_KEY` | identity | candidate, job, application, application-worker, ai-matching, ai-matching-worker |
| `APPLICATION_INTERNAL_API_KEY` | application, application-worker | candidate, job, ai-matching, ai-matching-worker |
| `JOB_INTERNAL_API_KEY` | job | application, application-worker, ai-matching, ai-matching-worker |
| `CANDIDATE_INTERNAL_SERVICE_KEY` | candidate, ai-matching, ai-matching-worker | application, application-worker |
| `INTERNAL_AI_NOTES_TOKEN` | candidate | ai-matching, ai-matching-worker |

### A database password

Open the tunnel and set `host`, `conn` and `PGPASSWORD` as in step 4, and define `put` as in
step 3. Then, for example for identity (the role is `<database>_svc`):

```bash
new=$(openssl rand -hex 24)
psql "$conn" -v pw="$new" <<<"ALTER ROLE identity_svc PASSWORD :'pw';"
put identity/DATABASE_URL "postgresql+asyncpg://identity_svc:${new}@${host}:5432/identity?ssl=require"
redeploy identity
```

The master password is managed and rotated by RDS; no Service uses it.

## Stop, start, destroy

When nobody uses the Environment, stop it, and start it again later. Both take `--dry-run`:

```bash
infra/scripts/env-stop.sh
```

```bash
infra/scripts/env-start.sh
```

AWS starts a stopped database again after 7 days, and the alarms report the outage: see
[details](envs/dev/README.md#stopping-the-environment).

### Destroy

This deletes the data. Take what you need first.

1. Delete the repository variable `DEV_REVIEWERS_CONFIRMED`, so no workflow creates it again.
2. Turn deletion protection off on the database:
   `aws rds modify-db-instance --db-instance-identifier hasoub-dev --no-deletion-protection --apply-immediately`.
3. Turn deletion protection off on the Cognito user pool (Cognito console, the pool's
   settings).
4. Empty the two buckets, `hasoub-dev-cvs-<account>` and `hasoub-dev-spa-<account>` (S3
   console, **Empty**, which also removes earlier versions).
5. Delete the image repositories:

   ```bash
   for service in identity candidate job application ai-matching; do aws ecr delete-repository --repository-name "hasoub-dev/$service" --force >/dev/null; done
   ```

6. From `infra/envs/dev`, `terraform destroy`.

What stays and may still cost: the final database snapshot `hasoub-dev-final` (delete it
before destroying a second time, or the name is taken), and the bootstrap's state bucket and
roles, which Terraform refuses to delete by design.

## Cost

Estimate for eu-central-1 at development load, in USD a month, before free tiers (NFR 3.1).
Check it against the first real bill.

| Resource | Size | Estimate |
| --- | --- | --- |
| ECS Fargate, 5 Services | 4 x 0.25 vCPU/0.5 GB, 1 x 0.5 vCPU/1 GB | 62 |
| ECS Fargate, 2 Workers | 0.5 vCPU/1 GB, 0.25 vCPU/0.5 GB | 31 |
| One-off tasks (migrations, schedules) | minutes a day | 2 |
| Public IPv4 addresses | 7 tasks + load balancer | 33 |
| RDS PostgreSQL | db.t4g.micro, 20 GB gp3, 7-day backups | 17 |
| Application Load Balancer | 1, low traffic | 22 |
| CloudFront, S3, ECR | low traffic, under 5 GB | 3 |
| CloudWatch logs, alarms, Route 53 health check | about 2 GB logs, 15 alarms | 6 |
| SSM, KMS | standard parameters, 1 key | 1 |
| SQS, SES, Cognito, EventBridge Scheduler | mostly free tier | 1 |
| Bedrock | depends on use | 10 to 30 |
| Sentry | developer plan | 0 |
| **Total** | | **about 190 to 210** |

Stopping the Environment outside working hours takes about 60 percent off the compute and
database lines. The budget alert fires at 80 percent of `budget_monthly_usd`.

## Drills

Do each once after the first deployment, and again after a change that affects it
(NFR 2.2).

| Drill | Date | By | Result |
| --- | --- | --- | --- |
| Restore the latest backup and run `restore-check.sh` | not done yet | | |
| Roll back one Service with **Roll back a Service** | not done yet | | |

## Known gaps

- **ai-matching does not start** until `JOB_NORMALIZATION_INTERNAL_API_KEY` is a parameter in
  `modules/secrets`, shared by ai-matching and job-service.
- The external job feed is not wired: job-service keeps its default
  `JOB_NORMALIZATION_CLIENT_KIND=unavailable`, nothing schedules
  `python -m app.cli run-external-job-ingestion`, and the manual trigger is off.
- A Worker that is not running at all raises no alarm; one that keeps failing shows up in its
  dead-letter queue.
- Google sign-in is off. The Cognito Google federation is not built.
- Job alert emails are off: Terraform does not set `JOB_ALERTS_ENABLED`, whose default is
  `false`. Turning them on is a setting of ai-matching in `envs/dev/services.tf`.
- Erasing a Candidate does not delete their Cognito user, and match scores derived from them
  are removed by the next full reconcile pass (up to about an hour), not at once.
- The SPA has no rollback workflow; its bucket keeps earlier file versions for 30 days.
