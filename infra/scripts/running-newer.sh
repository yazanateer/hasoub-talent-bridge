#!/usr/bin/env bash
# Whether a Service already runs a commit that is the same as, or newer than, the one a
# deployment would put there (infra-baseline 4.2; requirement 2.8).
#
#   running-newer.sh <service> <commit sha>
#
# Exit 0, printing the commit that runs, when /hasoub/<env>/deployed/<service> holds
# <sha> or a descendant of it: deploying <sha> would move the Service backwards. That
# happens when two merges finish their checks in the opposite order. Exit 1 when the
# Service has no record, runs something older, or runs a commit this checkout does not
# know. Needs the full git history and the AWS CLI.
#
# Going back on purpose is rollback.yml's job, not this script's.
set -euo pipefail

service="${1:?usage: running-newer.sh <service> <commit sha>}"
sha="${2:?missing commit sha}"
env_name="${DEPLOY_ENV:-dev}"
export AWS_PAGER=""

running="$(aws ssm get-parameter --name "/hasoub/$env_name/deployed/$service" \
  --query 'Parameter.Value' --output text 2>/dev/null || true)"

if [ -z "$running" ] || [ "$running" = "None" ]; then
  exit 1
fi
if git merge-base --is-ancestor "$sha" "$running" 2>/dev/null; then
  echo "$running"
  exit 0
fi
exit 1
