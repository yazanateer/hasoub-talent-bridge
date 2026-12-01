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

After the first apply, a Platform_Maintainer writes each SSM parameter listed in the
`parameter_names` output with `aws ssm put-parameter --overwrite`, and runs
`infra/scripts/db-bootstrap.sql` (design: Database). Until then the Services refuse to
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

## Tests

```bash
terraform init -backend=false
terraform test
```

`tests/` runs a full plan and apply against mocked providers: no AWS account, no
credentials. The three tags on every resource are checked by `tflint` with
`../../.tflint-tags.hcl` (see `infra.yml`).
