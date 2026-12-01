# infra/bootstrap

Applied **once per AWS account**, by a Platform_Maintainer with their own credentials,
before anything else in `infra/` (infra-baseline task 3.1). It creates:

- the Terraform state bucket: versioned, encrypted with its own KMS key, public access
  blocked, TLS only, earlier versions kept for 90 days. `envs/dev` locks its state in it
  with `use_lockfile = true`, so two applies never run at once;
- the GitHub OIDC provider (unless the account already has one) and the
  `hasoub-<environment>-github-deploy` role. Only this repository's `main` branch and its
  `dev` environment can assume the role, so no long-lived AWS key exists.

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

Then, in the repository's GitHub **dev** environment (Settings, Environments), set the
outputs as **variables**: `AWS_ROLE_ARN`, `TF_STATE_BUCKET` and `AWS_REGION`, and add
the required reviewers that make every apply wait for a manual approval.

The state of this directory stays on the maintainer's machine (it creates the bucket
the other states live in). It holds no secret; keep it, or move it into the bucket
afterwards with a `backend "s3"` block and `terraform init -migrate-state`.
