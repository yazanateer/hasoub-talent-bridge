#!/usr/bin/env bash
# Tests render-plan.sh and ci-inputs.sh (infra-baseline 4.1). They need nothing but bash.
# No -e: a failing check is counted and reported, not fatal.
set -uo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
work="$(mktemp -d)"
trap 'rm -r "$work"' EXIT

failures=0
check() { # check <description> <condition exit status>
  if [ "$2" -eq 0 ]; then
    echo "ok   $1"
  else
    echo "FAIL $1"
    failures=$((failures + 1))
  fi
}
has() { grep -qF -- "$2" "$1"; }
lacks() { ! grep -qF -- "$2" "$1"; }

# --- render-plan.sh ---------------------------------------------------------------
cat >"$work/plan.txt" <<'EOF'
Terraform will perform the following actions:

  # module.monitoring.aws_sns_topic_subscription.email["ops@example.org"] will be created
  + resource "aws_sns_topic_subscription" "email" {
      + endpoint = "ops@example.org"
      + sender   = "no-reply@mail.example.org"
    }

Plan: 1 to add, 0 to change, 0 to destroy.
EOF

"$here/render-plan.sh" "$work/plan.txt" success "Planned from the state." >"$work/ok.md"
has "$work/ok.md" "<!-- infra-plan -->"; check "the comment starts with its marker" $?
has "$work/ok.md" "Planned from the state."; check "the note is shown" $?
has "$work/ok.md" "**Plan: 1 to add, 0 to change, 0 to destroy.**"; check "the summary line is shown" $?
lacks "$work/ok.md" "ops@example.org"; check "an alert address is redacted" $?
lacks "$work/ok.md" "no-reply@mail.example.org"; check "a sender address is redacted" $?
has "$work/ok.md" "<email>"; check "a redacted address leaves a placeholder" $?
lacks "$work/ok.md" "did not finish"; check "a successful plan has no failure notice" $?

PLAN_COMMENT_LIMIT=120 "$here/render-plan.sh" "$work/plan.txt" success "" >"$work/cut.md"
has "$work/cut.md" "the first 120 are shown"; check "a long plan is cut and says so" $?

printf 'Error: Invalid count argument\n' >"$work/bad.txt"
"$here/render-plan.sh" "$work/bad.txt" failure "" >"$work/bad.md"
has "$work/bad.md" "The plan did not finish (failure)"; check "a failed plan says so" $?
has "$work/bad.md" "**Error: Invalid count argument**"; check "a failed plan shows its error" $?

: >"$work/empty.txt"
"$here/render-plan.sh" "$work/empty.txt" success "" >"$work/empty.md"
has "$work/empty.md" "The plan produced no output."; check "an empty plan is reported" $?

# --- ci-inputs.sh -----------------------------------------------------------------
mkdir "$work/env"
TFVARS_DEV='region = "eu-central-1"
ses_sender   = "no-reply@mail.example.org"
alert_emails = ["ops@example.org", "dev@example.org"]' \
  "$here/ci-inputs.sh" "$work/env" >"$work/masks.txt"
has "$work/env/ci.auto.tfvars" 'alert_emails = ["ops@example.org", "dev@example.org"]'; check "the inputs are written as given" $?
has "$work/masks.txt" "::add-mask::ops@example.org"; check "an alert address is masked in the logs" $?
has "$work/masks.txt" "::add-mask::no-reply@mail.example.org"; check "the sender is masked in the logs" $?

TFVARS_DEV='region = "eu-central-1"' "$here/ci-inputs.sh" "$work/env" >"$work/masks2.txt"
lacks "$work/masks2.txt" "::add-mask::"; check "inputs with no address mask nothing" $?

TFVARS_DEV="" "$here/ci-inputs.sh" "$work/env" >/dev/null 2>&1
status=$?
[ "$status" -ne 0 ]; check "empty inputs are refused" $?

if [ "$failures" -ne 0 ]; then
  echo "$failures check(s) failed"
  exit 1
fi
echo "all checks passed"
