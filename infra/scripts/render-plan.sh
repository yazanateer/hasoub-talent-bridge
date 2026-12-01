#!/usr/bin/env bash
# Turns a `terraform plan` output into Markdown for a pull request comment or a job
# summary (infra-baseline 4.1; requirements 1.2, 1.4).
#
# - Every e-mail address is replaced by <email>: the alert addresses are personal data and
#   a plan prints them (the pull request comment is not covered by GitHub's log masking).
# - The plan is cut at PLAN_COMMENT_LIMIT bytes (default 55000; a comment holds 65536),
#   with a note, so a very large plan still posts.
#
# usage: render-plan.sh <plan.txt> <outcome> <note>
#   outcome: the plan step's outcome (success, failure, ...)
#   note:    one line saying how the plan was made
set -euo pipefail

plan="${1:?usage: render-plan.sh <plan.txt> <outcome> <note>}"
outcome="${2:?missing outcome}"
note="${3:-}"
limit="${PLAN_COMMENT_LIMIT:-55000}"

printf '<!-- infra-plan -->\n### Terraform plan: dev\n\n'
[ -n "$note" ] && printf '%s\n\n' "$note"

if [ "$outcome" != "success" ]; then
  printf '**The plan did not finish (%s).** The end of its output names the error.\n\n' "$outcome"
fi

if [ ! -s "$plan" ]; then
  printf 'The plan produced no output.\n'
  exit 0
fi

redacted="$(mktemp)"
trap 'rm -f "$redacted"' EXIT
sed -E 's/[[:alnum:]._%+-]+@[[:alnum:].-]+\.[[:alpha:]]+/<email>/g' "$plan" >"$redacted"

summary="$(grep -E '^(Plan:|No changes\.|Error:)' "$redacted" | tail -n 1 || true)"
[ -n "$summary" ] && printf '**%s**\n\n' "$summary"

size="$(wc -c <"$redacted" | tr -d ' ')"
printf '<details><summary>Show the plan</summary>\n\n```text\n'
head -c "$limit" "$redacted"
printf '\n```\n'
if [ "$size" -gt "$limit" ]; then
  printf '\nThe plan is %s bytes; the first %s are shown. The job log has all of it.\n' "$size" "$limit"
fi
printf '\n</details>\n'
