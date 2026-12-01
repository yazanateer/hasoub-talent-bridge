#!/usr/bin/env bash
# Stops the Environment while nobody uses it (infra-baseline 4.5; NFR 3.4).
#
#   env-stop.sh [--dry-run] [--no-wait]
#
# 1. sets the desired count of every ECS service in the cluster to 0 (the Services and
#    their Workers) and waits until no task runs;
# 2. stops the RDS instance and waits until it is stopped.
#
# That removes the Fargate and database compute from the bill (about 60 percent of the
# Environment's cost); the load balancer, the public addresses, storage and the rest keep
# costing. Nothing is deleted: env-start.sh brings it back. Needs the AWS CLI and
# credentials. DEPLOY_ENV (default dev) names the Environment.
#
# While it is stopped:
#   - AWS starts a stopped RDS instance again after 7 days. Run this again then.
#   - The uptime alarm and the load balancer's alarms report the outage, and scheduled
#     tasks (EventBridge Scheduler) still start and fail for lack of a database. Nothing
#     here mutes them: that would put them out of step with the Terraform that owns them.
#   - A deployment or a rollback waits for env-start.sh: it cannot reach the database.
#
# --dry-run prints what it would do and changes nothing. --no-wait returns once the
# commands are sent.
set -Eeuo pipefail

dry_run=false
wait_for=true
for arg in "$@"; do
  case "$arg" in
    --dry-run) dry_run=true ;;
    --no-wait) wait_for=false ;;
    *)
      echo "usage: env-stop.sh [--dry-run] [--no-wait]" >&2
      exit 2
      ;;
  esac
done

env_name="${DEPLOY_ENV:-dev}"
cluster="hasoub-$env_name"
database="hasoub-$env_name"
rds_timeout="${RDS_TIMEOUT_SECONDS:-1200}"
rds_interval="${RDS_INTERVAL_SECONDS:-20}"
export AWS_PAGER=""

say() { echo "$*" >&2; }
act() { # act <description> <command...>: run a command that changes something
  local description="$1"
  shift
  if [ "$dry_run" = true ]; then
    say "[dry run] $description"
  else
    say "$description"
    "$@"
  fi
}

db_status() {
  aws rds describe-db-instances --db-instance-identifier "$database" \
    --query 'DBInstances[0].DBInstanceStatus' --output text
}

# --- ECS ----------------------------------------------------------------------------
arns="$(aws ecs list-services --cluster "$cluster" --query 'serviceArns' --output text)"
services=()
for arn in $arns; do
  [ "$arn" = "None" ] || services+=("${arn##*/}")
done

if [ "${#services[@]}" -eq 0 ]; then
  say "No ECS service in $cluster."
else
  running=()
  for ((i = 0; i < ${#services[@]}; i += 10)); do
    chunk=("${services[@]:i:10}")
    described="$(aws ecs describe-services --cluster "$cluster" --services "${chunk[@]}" --output json)"
    while IFS=$'\t' read -r name desired; do
      say "$name: desired $desired"
      if [ "$desired" -gt 0 ]; then
        running+=("$name")
      fi
    done < <(jq -r '.services[] | [.serviceName, .desiredCount] | @tsv' <<<"$described")
  done

  if [ "${#running[@]}" -eq 0 ]; then
    say "Every ECS service is already at 0."
  else
    for name in "${running[@]}"; do
      act "Setting $name to 0" aws ecs update-service --cluster "$cluster" --service "$name" --desired-count 0 --output text --query 'service.serviceName'
    done
    if [ "$wait_for" = true ] && [ "$dry_run" = false ]; then
      for ((i = 0; i < ${#running[@]}; i += 10)); do
        chunk=("${running[@]:i:10}")
        say "Waiting for the tasks of ${chunk[*]} to stop"
        aws ecs wait services-stable --cluster "$cluster" --services "${chunk[@]}"
      done
    fi
  fi
fi

# --- RDS ----------------------------------------------------------------------------
status="$(db_status)"
say "Database $database: $status"
case "$status" in
  stopped | stopping)
    say "The database is already $status."
    ;;
  available)
    act "Stopping the database $database" aws rds stop-db-instance --db-instance-identifier "$database" --query 'DBInstance.DBInstanceStatus' --output text
    ;;
  *)
    # starting, backing-up, modifying, ...: it can be stopped once it is available.
    if [ "$dry_run" = true ]; then
      say "[dry run] Waiting for the database to be available, then stopping it"
    else
      say "Waiting for the database to be available before stopping it"
      aws rds wait db-instance-available --db-instance-identifier "$database"
      aws rds stop-db-instance --db-instance-identifier "$database" --query 'DBInstance.DBInstanceStatus' --output text
    fi
    ;;
esac

if [ "$wait_for" = true ] && [ "$dry_run" = false ]; then
  waited=0
  while [ "$(db_status)" != "stopped" ]; do
    if [ "$waited" -ge "$rds_timeout" ]; then
      echo "::error title=Database not stopped::$database did not reach stopped in ${rds_timeout}s." >&2
      exit 1
    fi
    sleep "$rds_interval"
    waited=$((waited + rds_interval))
  done
fi

if [ "$dry_run" = true ]; then
  say "Dry run: nothing was changed."
else
  say "Stopped. AWS starts the database again after 7 days; run env-start.sh to bring everything back."
fi
