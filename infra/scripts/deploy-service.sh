#!/usr/bin/env bash
# Rolls one Service out to the Environment (infra-baseline 4.2; requirements 2.1, 2.4,
# 2.5, 2.7, 2.8, 5.4). The image is already in ECR, tagged with the commit.
#
#   deploy-service.sh <service> <commit sha>                 service: identity, candidate, ...
#   deploy-service.sh <service> <image tag> --rollback       an earlier image, no migration
#
# In order:
#   1. register a task definition revision with the new image, copied from the family's
#      latest active revision, so settings Terraform changed are kept;
#   2. run `alembic upgrade head` as a one-off task with that revision and wait. A
#      non-zero exit stops the deployment before any new code serves traffic, prints the
#      task's log and names the last migration it started (2.5);
#   3. update the ECS service and wait for the rollout to COMPLETE. The deployment
#      circuit breaker rolls a bad version back by itself (2.4); this reports it;
#   4. do the same for the Service's Worker, if it has one (same image, own command);
#   5. write the commit to /hasoub/<env>/deployed/<service> (2.8).
#
# With --rollback (infra-baseline 4.4; requirement 2.6) the image is one already in ECR,
# named by its tag (a commit). Nothing is built and step 2 is skipped: the database stays
# at the revision the newer code migrated it to, and downgrading it is never automatic,
# because it can destroy data. The older code has to work with that schema. Otherwise the
# steps and the failure handling are the same, and the tag is recorded as what runs.
#
# A revision this run registered and that did not roll out is deregistered, so the
# scheduler (which runs a family's latest active revision) never runs a broken image.
# Nothing it prints holds a secret: task definitions are never printed, and a database
# address in a log has its password replaced.
#
# Needs the AWS CLI, jq and credentials. DEPLOY_ENV (default dev) names the Environment;
# ROLLOUT_TIMEOUT_SECONDS (default 900) and ROLLOUT_INTERVAL_SECONDS (default 15) bound
# the wait for a rollout.
set -Eeuo pipefail

service="${1:?usage: deploy-service.sh <service> <commit sha> | <service> <image tag> --rollback}"
sha="${2:?missing commit sha or image tag}"
case "${3:-deploy}" in
  deploy) rollback=false ;;
  --rollback) rollback=true ;;
  *)
    echo "usage: deploy-service.sh <service> <commit sha> | <service> <image tag> --rollback" >&2
    exit 2
    ;;
esac
env_name="${DEPLOY_ENV:-dev}"
cluster="hasoub-$env_name"
ecs_name="hasoub-$env_name-$service"
timeout="${ROLLOUT_TIMEOUT_SECONDS:-900}"
interval="${ROLLOUT_INTERVAL_SECONDS:-15}"
export AWS_PAGER=""

pending=() # revisions this run registered that have not rolled out

on_exit() {
  local status=$? arn
  if [ "$status" -ne 0 ] && [ "${#pending[@]}" -gt 0 ]; then
    for arn in "${pending[@]}"; do
      echo "Deregistering $arn, so no scheduled task runs it."
      aws ecs deregister-task-definition --task-definition "$arn" >/dev/null || true
    done
  fi
}
trap on_exit EXIT

fail() {
  echo "::error title=Deploying $service failed::$1"
  exit 1
}

# A database address in a log keeps its host and loses its password.
redact() {
  sed -E 's#(://[^:/@[:space:]]+):[^@[:space:]]+@#\1:***@#g'
}

repository_uri="$(aws ecr describe-repositories --repository-names "hasoub-$env_name/$service" \
  --query 'repositories[0].repositoryUri' --output text)"
image="$repository_uri:$sha"

if [ "$rollback" = true ]; then
  if ! aws ecr describe-images --repository-name "hasoub-$env_name/$service" --image-ids "imageTag=$sha" >/dev/null 2>&1; then
    echo "::group::The latest images of $service"
    aws ecr describe-images --repository-name "hasoub-$env_name/$service" \
      --query 'sort_by(imageDetails, &imagePushedAt)[-8:].imageTags[0]' --output text 2>/dev/null || true
    echo "::endgroup::"
    fail "No image tagged $sha in hasoub-$env_name/$service. A rollback does not build; name a tag that was deployed before."
  fi
  running="$(aws ssm get-parameter --name "/hasoub/$env_name/deployed/$service" \
    --query 'Parameter.Value' --output text 2>/dev/null || true)"
  echo "Rolling $service back from ${running:-an unknown commit} to $sha." >&2
fi

described="$(aws ecs describe-services --cluster "$cluster" --services "$ecs_name" "$ecs_name-worker" --output json)"
if [ "$(jq -r --arg n "$ecs_name" '[.services[] | select(.serviceName == $n and .status == "ACTIVE")] | length' <<<"$described")" != "1" ]; then
  fail "The ECS service $ecs_name does not exist in $cluster. Apply the infrastructure first."
fi
network="$(jq -c --arg n "$ecs_name" '.services[] | select(.serviceName == $n) | .networkConfiguration' <<<"$described")"
workers=()
while IFS= read -r worker; do
  [ -n "$worker" ] && workers+=("$worker")
done < <(jq -r --arg n "$ecs_name" '.services[] | select(.serviceName != $n and .status == "ACTIVE") | .serviceName' <<<"$described")

# register_revision <family>: a new revision of the family's latest active one, with
# the new image. Prints its ARN.
register_revision() {
  local family="$1" current input arn
  current="$(aws ecs describe-task-definition --task-definition "$family" --include TAGS --output json)"
  input="$(mktemp)"
  jq --arg image "$image" '
      . as $d
      | $d.taskDefinition
      | del(.taskDefinitionArn, .revision, .status, .requiresAttributes, .compatibilities,
            .registeredAt, .registeredBy, .deregisteredAt)
      | .containerDefinitions |= map(.image = $image)
      | if ($d.tags // [] | length) > 0 then . + {tags: $d.tags} else . end
      | walk(if type == "object" then with_entries(select(.value != null)) else . end)
    ' <<<"$current" >"$input"
  arn="$(aws ecs register-task-definition --cli-input-json "file://$input" \
    --query 'taskDefinition.taskDefinitionArn' --output text)"
  rm -f "$input"
  echo "Registered $arn" >&2
  echo "$arn"
}

# run_migration <task definition arn>
run_migration() {
  local arn="$1" overrides result task_arn task task_id exit_code logs last
  overrides="$(jq -cn --arg c "$service" '{containerOverrides: [{name: $c, command: ["alembic", "upgrade", "head"]}]}')"
  result="$(aws ecs run-task --cluster "$cluster" --task-definition "$arn" --launch-type FARGATE \
    --count 1 --propagate-tags TASK_DEFINITION --network-configuration "$network" --overrides "$overrides" --output json)"
  task_arn="$(jq -r '.tasks[0].taskArn // empty' <<<"$result")"
  if [ -z "$task_arn" ]; then
    fail "The migration task did not start: $(jq -r '[.failures[]?.reason] | join(", ")' <<<"$result")"
  fi
  echo "Running alembic upgrade head in ${task_arn##*/}" >&2
  aws ecs wait tasks-stopped --cluster "$cluster" --tasks "$task_arn" || fail "The migration task did not stop in time."

  task="$(aws ecs describe-tasks --cluster "$cluster" --tasks "$task_arn" --output json)"
  exit_code="$(jq -r '.tasks[0].containers[0].exitCode // "none"' <<<"$task")"
  if [ "$exit_code" = "0" ]; then
    echo "Migrations are at head." >&2
    return 0
  fi

  task_id="${task_arn##*/}"
  logs="$(aws logs get-log-events --log-group-name "/hasoub/$env_name/$service" \
    --log-stream-name "$service/$service/$task_id" --limit 200 --output json 2>/dev/null |
    jq -r '.events[].message' 2>/dev/null | redact || true)"
  echo "::group::alembic upgrade head, exit code $exit_code"
  if [ -n "$logs" ]; then echo "$logs"; else echo "(no log)"; fi
  echo "::endgroup::"
  last="$(grep -E 'Running upgrade' <<<"$logs" | tail -n 1 || true)"
  fail "The migration failed (exit code $exit_code), so no new code serves traffic. Last migration started: ${last:-none}. Stopped: $(jq -r '[.tasks[0].stoppedReason, .tasks[0].containers[0].reason] | map(select(. != null)) | join("; ")' <<<"$task")"
}

# roll_out <ECS service name> <task definition arn>: update, then wait until the new
# deployment is COMPLETED. The waiter `services-stable` is not enough: it also succeeds
# when the circuit breaker has rolled the service back.
roll_out() {
  local name="$1" arn="$2" previous waited=0 out state
  previous="$(aws ecs describe-services --cluster "$cluster" --services "$name" \
    --query 'services[0].taskDefinition' --output text)"
  aws ecs update-service --cluster "$cluster" --service "$name" --task-definition "$arn" >/dev/null
  echo "Updating $name to $arn" >&2
  while :; do
    out="$(aws ecs describe-services --cluster "$cluster" --services "$name" --output json)"
    state="$(jq -r --arg td "$arn" '[.services[0].deployments[] | select(.taskDefinition == $td)][0].rolloutState // "UNKNOWN"' <<<"$out")"
    case "$state" in
      COMPLETED)
        echo "$name runs $arn" >&2
        return 0
        ;;
      FAILED)
        echo "::group::Recent events of $name"
        jq -r '.services[0].events[0:8][].message' <<<"$out"
        echo "::endgroup::"
        fail "$name did not become ready ($(jq -r --arg td "$arn" '[.services[0].deployments[] | select(.taskDefinition == $td)][0].rolloutStateReason // "no reason given"' <<<"$out")). The previous version keeps serving."
        ;;
    esac
    if [ "$waited" -ge "$timeout" ]; then
      echo "::group::Recent events of $name"
      jq -r '.services[0].events[0:8][].message' <<<"$out"
      echo "::endgroup::"
      aws ecs update-service --cluster "$cluster" --service "$name" --task-definition "$previous" >/dev/null || true
      fail "$name was not ready after ${timeout}s, so it was put back on $previous."
    fi
    sleep "$interval"
    waited=$((waited + interval))
  done
}

main_arn="$(register_revision "$ecs_name")"
pending+=("$main_arn")
if [ "$rollback" = true ]; then
  echo "::notice title=No migration::The database stays at its current revision. The older code has to work with it."
else
  run_migration "$main_arn"
fi
roll_out "$ecs_name" "$main_arn"
pending=()

# A Worker runs the Service's image with its own command, so it moves with the Service.
if [ "${#workers[@]}" -gt 0 ]; then
  for worker in "${workers[@]}"; do
    worker_arn="$(register_revision "$worker")"
    pending+=("$worker_arn")
    roll_out "$worker" "$worker_arn"
    pending=()
  done
fi

aws ssm put-parameter --name "/hasoub/$env_name/deployed/$service" --value "$sha" \
  --type String --overwrite >/dev/null
if [ "$rollback" = true ]; then
  echo "::notice title=Rolled back $service::${sha:0:7} is running in $env_name."
else
  echo "::notice title=Deployed $service::${sha:0:7} is running in $env_name."
fi
if [ -n "${GITHUB_STEP_SUMMARY:-}" ]; then
  if [ "$rollback" = true ]; then
    echo "- **$service**: rolled back to \`${sha:0:7}\` in $env_name" >>"$GITHUB_STEP_SUMMARY"
  else
    echo "- **$service**: \`${sha:0:7}\` is running in $env_name" >>"$GITHUB_STEP_SUMMARY"
  fi
fi
