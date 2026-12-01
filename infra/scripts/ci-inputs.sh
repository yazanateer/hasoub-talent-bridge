#!/usr/bin/env bash
# Writes the Environment's inputs for a pipeline run (infra-baseline 4.1; requirement 1.7).
#
# The inputs are the contents of terraform.tfvars, kept in the repository variable
# TFVARS_DEV, never in a file in the repository. This writes them to
# <env directory>/ci.auto.tfvars, which .gitignore covers, and asks GitHub to mask every
# e-mail address in them, so the alert addresses and the sender stay out of the logs.
#
# usage: TFVARS_DEV="$(cat terraform.tfvars)" ci-inputs.sh infra/envs/dev
set -euo pipefail

dir="${1:?usage: ci-inputs.sh <environment directory>}"
: "${TFVARS_DEV:?the repository variable TFVARS_DEV is empty}"

printf '%s\n' "$TFVARS_DEV" >"$dir/ci.auto.tfvars"

addresses="$(grep -Eo '[[:alnum:]._%+-]+@[[:alnum:].-]+\.[[:alpha:]]+' <<<"$TFVARS_DEV" | sort -u || true)"
while IFS= read -r address; do
  [ -n "$address" ] && echo "::add-mask::$address"
done <<<"$addresses"
exit 0
