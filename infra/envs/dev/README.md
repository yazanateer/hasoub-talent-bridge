# The dev Environment

Terraform for the one cloud Environment of `infra-baseline`. It needs the state
bucket and GitHub role from [`../../bootstrap`](../../bootstrap/README.md) first.

## Inputs

Every input is listed, with an example, in
[`terraform.tfvars.example`](terraform.tfvars.example): the region, the SES sender,
the three Bedrock models, the alert addresses and the monthly budget. Nothing else is
asked for (requirement 1.1). Account ids, the state bucket and secrets are never
written in this directory (1.7).

## Apply

```bash
terraform init -backend-config="bucket=$TF_STATE_BUCKET" -backend-config="region=$AWS_REGION"
terraform plan -out tfplan
terraform apply tfplan
```

After the first apply, a Platform_Maintainer writes the SSM parameters listed in the
`parameter_names` output and runs `infra/scripts/db-bootstrap.sql`: steps 3 and 4 of
[`../../README.md`](../../README.md#3-write-the-secrets). Until then the Services refuse to
start, naming the first parameter that still holds Terraform's placeholder.

## Pipeline

`.github/workflows/infra.yml` plans and applies this directory from GitHub, with no AWS
key (requirement 1.7):

- **Pull request:** a plan is posted as a comment. It is made from the state, without
  refreshing, with a read-only role, so it shows what the change would do and cannot read
  the Environment.
- **Merge to `main`:** a plan with a refresh, then an apply of exactly that plan once a
  reviewer approves it in the `dev` environment. **Run workflow** on `main` repeats it.
- **Every Monday:** a plan with a refresh that fails the run when the Environment differs
  from the code. It also fails when a merge has not been applied yet.

Set it up with [`../../bootstrap/README.md`](../../bootstrap/README.md). The inputs come
from the `TFVARS_DEV` repository variable, the same lines as `terraform.tfvars` without
`region`.

## Deploying the Services

`.github/workflows/deploy.yml` deploys one Service at a time (it uses the same
`AWS_ROLE_ARN` and `AWS_REGION` variables, and is skipped with a notice until they are
set):

- **After a merge:** when CI finishes green on `main`, each Service the commit changed
  is built, pushed to ECR tagged with the commit, migrated (`alembic upgrade head` as a
  one-off task, run before any new code serves) and rolled out. A Service's Worker moves
  with it. The commit then shows in `/hasoub/dev/deployed/<service>`.
- **The first time:** the Services start from a placeholder image that does not exist, so
  after the first `terraform apply` run **Deploy** by hand on `main` with `all`.
- **When it fails:** a failed migration prints the task's log and the last migration it
  started, and nothing new serves traffic. A version that does not become ready is rolled
  back by ECS, and the run fails. Either way the revision it registered is deregistered.
  Fix the cause and re-run the failed job: the image is not pushed twice.

## Deploying the SPA

The same workflow publishes the SPA when a merge changes anything under `frontend/`
(tests and Markdown excluded). No Service is redeployed.

- It is built with `VITE_API_ORIGIN=/api`, the only API address it learns, and the
  commit as `VITE_GIT_SHA`. To report SPA errors to Sentry, set the repository variable
  `SPA_SENTRY_DSN`; without it nothing is sent.
- Before anything is uploaded, `infra/scripts/scan-spa.sh` checks the built files: no AWS
  endpoint, CloudFront domain, ARN, account-bearing bucket name or Cloud Map address, and
  no URL to a host outside `infra/scripts/spa-allowed-hosts.txt`. CI runs the same scan on
  every frontend change, so a library that adds a link fails the pull request, not the
  deployment; add its host to that file with the reason.
- The files go to `hasoub-dev-spa-<account>` (assets first, `index.html` last), CloudFront
  is invalidated, and the job waits until the new version is served. The commit shows in
  `/hasoub/dev/deployed/spa`.
- **The first time**, run **Deploy** by hand on `main` with `all`, or `spa` alone.

## Rolling back a Service

**Roll back a Service** (Actions, run by hand on `main`) takes the Service and an image
tag, the commit to run again, and puts that image back without building: a new task
definition revision, the Service and its Worker updated, the rollout waited for, and the
tag recorded in `/hasoub/dev/deployed/<service>`. The tags are the commits deployed before;
`hasoub-dev/<service>` in ECR lists them. Other Services keep serving.

- **The database is not rolled back.** The migrations stay where the newer code left
  them, and the older code has to work with that schema. Downgrading a schema can destroy
  data, so it is a decision for a person, not for a workflow.
- It queues behind a deployment of the same Service. GitHub keeps one waiting run per
  queue, so a newer deployment can replace a waiting rollback: check that it ran.
- The next merge that changes the Service deploys the new code again, as usual.

## Stopping the Environment

When nobody uses it, `infra/scripts/env-stop.sh` sets every ECS service (the Services and
their Workers) to 0, waits until no task runs, and stops the database; `env-start.sh`
starts the database, then sets each service that is at 0 back to 1. Both take `--dry-run`
and `--no-wait`, need the AWS CLI and your credentials, and can be run twice. A stopped
Environment costs about 60 percent less (compute and database); the load balancer, the
public addresses and storage still cost.

- **AWS starts a stopped database again after 7 days.** Run `env-stop.sh` again then.
- **The uptime alarm and the load balancer's alarms report the outage,** and scheduled
  tasks still start and fail without a database. Nothing mutes them: that would put them
  out of step with the Terraform that owns them. Tell the alert recipients first.
- A deployment or a rollback needs the Environment started.
- `terraform destroy` is the other way to stop paying; turn the database's deletion
  protection off first.

## Checking a restored database

After restoring a backup into a new instance (same VPC, subnet group and database security
group; the backup keeps the Services' roles and passwords), run

```bash
infra/scripts/restore-check.sh <restored instance host> [service ...]
```

For each Service it starts a one-off task with the Service's own image, settings and
credentials, swaps the database host for the restored one, and checks that `alembic
current` equals `alembic heads` (no pending revision) and that the Service starts and
`/health/ready` answers 200. The tasks run together; the output lists each Service as ok
or what failed, and the exit code is 1 if any did. Nothing is changed. Record the date
and the result of the drill in `infra/README.md` (NFR 2.2).

## Tests

```bash
terraform init -backend=false
terraform test
```

`tests/` runs a full plan and apply against mocked providers: no AWS account, no
credentials. The three tags on every resource are checked by `tflint` with
`../../.tflint-tags.hcl` (see `infra.yml`).
