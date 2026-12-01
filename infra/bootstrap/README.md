# infra/bootstrap

Applied **once per AWS account**, by a Platform_Maintainer with their own credentials,
before anything else in `infra/` (infra-baseline task 3.1). It creates:

- the Terraform state bucket: versioned, encrypted with its own KMS key, public access
  blocked, TLS only, earlier versions kept for 90 days. `envs/dev` locks its state in it
  with `use_lockfile = true`, so two applies never run at once;
- the GitHub OIDC provider (unless the account already has one) and the
  `hasoub-<environment>-github-deploy` role. Only this repository's `main` branch and its
  `dev` environment can assume the role, so no long-lived AWS key exists;
- the `hasoub-<environment>-github-plan` role, which only this repository's pull requests
  can assume. It reads the state and looks up AWS-owned names (availability zones,
  CloudFront's managed policies), and nothing else, so a pull request's plan cannot read
  the Environment's parameters (infra-baseline 4.1).

Nothing here is secret, but the bucket name and the account id are inputs, never files
in the repository (requirement 1.7).

## Apply

```bash
cd infra/bootstrap
terraform init
terraform apply \
  -var region=eu-central-1 \
  -var github_repository=yazanateer/hasoub-talent-bridge \
  -var state_bucket_name=<a globally unique name>
```

If the account already has a GitHub OIDC provider, add
`-var create_github_oidc_provider=false`.

Then, in the repository (Settings, Secrets and variables, Actions, **Variables**), set
the outputs as repository variables:

| Variable | Value |
| --- | --- |
| `AWS_ROLE_ARN` | output `github_deploy_role_arn` |
| `AWS_PLAN_ROLE_ARN` | output `github_plan_role_arn` |
| `TF_STATE_BUCKET` | output `state_bucket_name` |
| `AWS_REGION` | output `region` |
| `TFVARS_DEV` | the contents of `envs/dev/terraform.tfvars`, without the `region` line (see `envs/dev/terraform.tfvars.example`) |
| `DEV_REVIEWERS_CONFIRMED` | `yes`, set only after the `dev` environment has its required reviewers (next paragraph) |

They are repository variables, not variables of the `dev` environment, because the plan
jobs do not run in it. None is a secret; `TFVARS_DEV` holds the alert addresses, which
the pipeline hides from its logs and from plan comments.

Then create the GitHub **dev** environment (Settings, Environments, New environment) and
add **Required reviewers**: every `terraform apply` waits for one of them. Create it
before the first merge to `main`: an environment that does not exist is created without
reviewers by the first job that names it, and a workflow cannot read an environment's
rules to check. So the pipeline stays skipped until you set `DEV_REVIEWERS_CONFIRMED` to
`yes`, which you do after adding the reviewers.

Until these variables are set, the plan and apply jobs are skipped with a notice, and
the checks still run.

The state of this directory stays on the maintainer's machine (it creates the bucket
the other states live in). It holds no secret; keep it, or move it into the bucket
afterwards with a `backend "s3"` block and `terraform init -migrate-state`.
