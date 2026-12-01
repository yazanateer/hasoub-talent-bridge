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

## Tests

```bash
terraform init -backend=false
terraform test
```

`tests/` runs a full plan and apply against mocked providers: no AWS account, no
credentials. The three tags on every resource are checked by `tflint` with
`../../.tflint-tags.hcl` (see `infra.yml`).
