#!/usr/bin/env bash
# Checks every Service against a restored database (infra-baseline 4.5; requirements 3.10,
# 3.11; NFR 2.2): the restore drill's last step.
#
#   restore-check.sh <restored database host> [service ...]     default: all five
#
# For each Service it runs one-off task with the Service's current task definition, so
# the Service's own image, settings and credentials, and the command restore-probe.py. The
# probe swaps the host of the Service's DATABASE_URL for the restored instance, then
# checks that `alembic current` equals `alembic heads` (no pending revision) and that the
# Service starts and /health/ready answers 200. The tasks run together.
#
# The restored instance has to be reachable from the tasks: restore it into the same VPC
# with the same subnet group and the database security group. A restore keeps the roles
# and passwords of the backup, so the Services' own credentials work, after
# infra/scripts/db-bootstrap.sql if the backup predates it.
#
# Exit 0 when every Service passes; 1 when one does not, naming it and why. Nothing is
# changed: the tasks only read. DEPLOY_ENV (default dev) names the Environment.
set -Eeuo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
all=(identity candidate job application ai-matching)
host="${1:?usage: restore-check.sh <restored database host> [service ...]}"
shift
services=("$@")
if [ "${#services[@]}" -eq 0 ]; then
  services=("${all[@]}")
fi

if ! [[ "$host" =~ ^[A-Za-z0-9.-]+$ ]]; then
  echo "Not a host name: $host" >&2
  exit 2
fi
for service in "${services[@]}"; do
  known=false
  for one in "${all[@]}"; do
    [ "$one" = "$service" ] && known=true
  done
  if [ "$known" = false ]; then
    echo "Unknown Service '$service'. The Services are: ${all[*]}." >&2
    exit 2
  fi
done

env_name="${DEPLOY_ENV:-dev}"
cluster="hasoub-$env_name"
export AWS_PAGER=""
work="$(mktemp -d)"
trap 'rm -r "$work"' EXIT

redact() {
  sed -E 's#(://[^:/@[:space:]]+):[^@[:space:]]+@#\1:***@#g'
}

# One describe for the network settings of the running Services.
names=()
for service in "${services[@]}"; do
  names+=("hasoub-$env_name-$service")
done
described="$(aws ecs describe-services --cluster "$cluster" --services "${names[@]}" --output json)"

started=()
for service in "${services[@]}"; do
  network="$(jq -c --arg n "hasoub-$env_name-$service" '.services[] | select(.serviceName == $n and .status == "ACTIVE") | .networkConfiguration' <<<"$described")"
  if [ -z "$network" ]; then
    echo "::error title=$service::The ECS service hasoub-$env_name-$service does not exist in $cluster."
    echo "$service missing" >>"$work/results"
    continue
  fi
  overrides="$(jq -cn --arg c "$service" --arg host "$host" --rawfile code "$here/restore-probe.py" \
    '{containerOverrides: [{name: $c, command: ["python", "-c", $code], environment: [{name: "RESTORE_HOST", value: $host}]}]}')"
  result="$(aws ecs run-task --cluster "$cluster" --task-definition "hasoub-$env_name-$service" \
    --launch-type FARGATE --count 1 --propagate-tags TASK_DEFINITION \
    --network-configuration "$network" --overrides "$overrides" --output json)"
  task_arn="$(jq -r '.tasks[0].taskArn // empty' <<<"$result")"
  if [ -z "$task_arn" ]; then
    echo "$service did not start: $(jq -r '[.failures[]?.reason] | join(", ")' <<<"$result")" >&2
    echo "$service notstarted" >>"$work/results"
    continue
  fi
  echo "$service $task_arn" >>"$work/tasks"
  started+=("$task_arn")
done

if [ "${#started[@]}" -gt 0 ]; then
  echo "Waiting for ${#started[@]} check task(s) against $host" >&2
  aws ecs wait tasks-stopped --cluster "$cluster" --tasks "${started[@]}" || {
    echo "::error title=Check tasks::The tasks did not stop in time."
    exit 1
  }
  tasks="$(aws ecs describe-tasks --cluster "$cluster" --tasks "${started[@]}" --output json)"
  while read -r service task_arn; do
    exit_code="$(jq -r --arg a "$task_arn" '.tasks[] | select(.taskArn == $a) | .containers[0].exitCode // "none"' <<<"$tasks")"
    stopped="$(jq -r --arg a "$task_arn" '.tasks[] | select(.taskArn == $a) | [.stoppedReason, .containers[0].reason] | map(select(. != null)) | join("; ")' <<<"$tasks")"
    logs="$(aws logs get-log-events --log-group-name "/hasoub/$env_name/$service" \
      --log-stream-name "$service/$service/${task_arn##*/}" --limit 100 --output json 2>/dev/null |
      jq -r '.events[].message' 2>/dev/null | redact || true)"
    echo "::group::$service (exit code $exit_code)"
    if [ -n "$logs" ]; then echo "$logs"; else echo "(no log)"; fi
    echo "::endgroup::"
    echo "$service $exit_code $stopped" >>"$work/results"
  done <"$work/tasks"
fi

failed=0
echo
echo "Restore check against $host"
while read -r service code reason; do
  case "$code" in
    0) verdict="ok: no pending migration, ready" ;;
    1) verdict="FAIL: a migration is pending" ;;
    2) verdict="FAIL: not ready, it cannot serve with this database" ;;
    3) verdict="FAIL: the check could not tell" ;;
    missing) verdict="FAIL: no such ECS service" ;;
    notstarted) verdict="FAIL: the check task did not start" ;;
    *) verdict="FAIL: the check task ended without a result ${reason:+($reason)}" ;;
  esac
  case "$code" in 0) ;; *) failed=1 ;; esac
  printf '  %-12s %s\n' "$service" "$verdict"
done <"$work/results"

if [ "$failed" -ne 0 ]; then
  echo "::error title=Restore check failed::At least one Service does not work against $host. See the groups above."
  exit 1
fi
echo "Every Service passes against $host."
