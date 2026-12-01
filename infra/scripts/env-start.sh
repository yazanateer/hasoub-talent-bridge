#!/usr/bin/env bash
# Brings a stopped Environment back (infra-baseline 4.5; NFR 3.4).
#
#   env-start.sh [--dry-run] [--no-wait]
#
# 1. starts the RDS instance if it is stopped and waits until it is available;
# 2. sets every ECS service that is at 0 back to its desired count (1, the count
#    Terraform creates them with; DESIRED_COUNT overrides it) and waits until they run.
#
# Services that already run are left as they are, so it is safe to run twice. Needs the
# AWS CLI and credentials. DEPLOY_ENV (default dev) names the Environment.
#
# The database comes first because a Service that cannot reach it never becomes ready.
# A Service that has not been deployed since the infrastructure was applied runs the
# placeholder image, which does not exist: deploy it first (deploy.yml).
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
      echo "usage: env-start.sh [--dry-run] [--no-wait]" >&2
      exit 2
      ;;
  esac
done

env_name="${DEPLOY_ENV:-dev}"
cluster="hasoub-$env_name"
database="hasoub-$env_name"
count="${DESIRED_COUNT:-1}"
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

# --- RDS ----------------------------------------------------------------------------
status="$(aws rds describe-db-instances --db-instance-identifier "$database" \
  --query 'DBInstances[0].DBInstanceStatus' --output text)"
say "Database $database: $status"
case "$status" in
  available)
    say "The database is already available."
    ;;
  stopped)
    act "Starting the database $database" aws rds start-db-instance --db-instance-identifier "$database" --query 'DBInstance.DBInstanceStatus' --output text
    ;;
  stopping)
    # It has to finish stopping before it can start.
    if [ "$dry_run" = true ]; then
      say "[dry run] Waiting for the database to stop, then starting it"
    else
      say "Waiting for the database to finish stopping"
      while [ "$(aws rds describe-db-instances --db-instance-identifier "$database" --query 'DBInstances[0].DBInstanceStatus' --output text)" != "stopped" ]; do
        sleep "${RDS_INTERVAL_SECONDS:-20}"
      done
      aws rds start-db-instance --db-instance-identifier "$database" --query 'DBInstance.DBInstanceStatus' --output text
    fi
    ;;
  *)
    say "The database is $status; waiting for it to be available."
    ;;
esac
if [ "$wait_for" = true ] && [ "$dry_run" = false ]; then
  say "Waiting for the database to be available"
  aws rds wait db-instance-available --db-instance-identifier "$database"
fi

# --- ECS ----------------------------------------------------------------------------
arns="$(aws ecs list-services --cluster "$cluster" --query 'serviceArns' --output text)"
services=()
for arn in $arns; do
  [ "$arn" = "None" ] || services+=("${arn##*/}")
done

stopped=()
if [ "${#services[@]}" -eq 0 ]; then
  say "No ECS service in $cluster."
else
  for ((i = 0; i < ${#services[@]}; i += 10)); do
    chunk=("${services[@]:i:10}")
    described="$(aws ecs describe-services --cluster "$cluster" --services "${chunk[@]}" --output json)"
    while IFS=$'\t' read -r name desired; do
      say "$name: desired $desired"
      if [ "$desired" -eq 0 ]; then
        stopped+=("$name")
      fi
    done < <(jq -r '.services[] | [.serviceName, .desiredCount] | @tsv' <<<"$described")
  done
fi

if [ "${#stopped[@]}" -eq 0 ]; then
  say "No ECS service is at 0."
else
  for name in "${stopped[@]}"; do
    act "Setting $name to $count" aws ecs update-service --cluster "$cluster" --service "$name" --desired-count "$count" --output text --query 'service.serviceName'
  done
  if [ "$wait_for" = true ] && [ "$dry_run" = false ]; then
    for ((i = 0; i < ${#stopped[@]}; i += 10)); do
      chunk=("${stopped[@]:i:10}")
      say "Waiting for ${chunk[*]} to run"
      aws ecs wait services-stable --cluster "$cluster" --services "${chunk[@]}"
    done
  fi
fi

if [ "$dry_run" = true ]; then
  say "Dry run: nothing was changed."
else
  say "Started. The Services need a few minutes to pass their health checks."
fi
