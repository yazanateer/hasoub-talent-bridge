#!/usr/bin/env bash
# Tests env-stop.sh, env-start.sh and restore-check.sh (infra-baseline 4.5). They need bash
# and jq, and run against a stand-in `aws` that answers from fixtures and logs every call:
# nothing reaches AWS. restore-probe.py, which runs inside a Service's task, was run for
# real against a throwaway PostgreSQL once; see the design note.
# `[ condition ]; check "..." $?` reads the condition's own status, which is the point:
# shellcheck disable=SC2319
set -uo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
work="$(mktemp -d)"
trap 'rm -r "$work"' EXIT

failures=0
check() { # check <description> <exit status of the condition>
  if [ "$2" -eq 0 ]; then
    echo "ok   $1"
  else
    echo "FAIL $1"
    failures=$((failures + 1))
  fi
}
has() { grep -qF -- "$2" "$1"; }
lacks() { ! grep -qF -- "$2" "$1"; }
count() { grep -cF -- "$2" "$1" || true; }
line_of() { grep -nF -- "$2" "$1" | head -1 | cut -d: -f1; }

stub_dir="$work/stub"
mkdir -p "$stub_dir/bin"
cat >"$stub_dir/bin/aws" <<'STUB'
#!/usr/bin/env bash
# A stand-in for the AWS CLI: logs each call, answers from fixtures.
# Knobs: STUB_DESIRED (desired count of every ECS service), STUB_DB_STATUS (the database's
# status at the start), STUB_DB_STUCK=1 (it never reaches the status it is moving to),
# STUB_CODE_<service> (exit code of a restore check task; dashes become underscores),
# STUB_MISSING (a service with no ECS service), STUB_NOT_STARTED (a task that does not start).
set -euo pipefail
echo "$*" >>"$STUB_DIR/calls.log"
ARGS=("$@")
arg() { # arg <flag>: the value after a flag
  local i
  for ((i = 0; i < ${#ARGS[@]}; i++)); do
    if [ "${ARGS[$i]}" = "$1" ]; then
      echo "${ARGS[$((i + 1))]}"
      return 0
    fi
  done
}
db_state() { cat "$STUB_DIR/db" 2>/dev/null || echo "${STUB_DB_STATUS:-available}"; }
names=(identity candidate job application ai-matching application-worker ai-matching-worker)
case "$1 $2" in
  "ecs list-services")
    for n in "${names[@]}"; do printf 'arn:aws:ecs:eu-central-1:111111111111:service/hasoub-dev/hasoub-dev-%s\t' "$n"; done
    echo
    ;;
  "ecs describe-services")
    # The services named after --services, up to the next flag.
    wanted=()
    i=0
    while [ "${ARGS[$i]}" != "--services" ]; do i=$((i + 1)); done
    i=$((i + 1))
    while [ "$i" -lt "${#ARGS[@]}" ] && [[ "${ARGS[$i]}" != --* ]]; do
      wanted+=("${ARGS[$i]}")
      i=$((i + 1))
    done
    jq -cn --arg desired "${STUB_DESIRED:-1}" --arg missing "${STUB_MISSING:-}" --args '
      [$ARGS.positional[] | select(. != ("hasoub-dev-" + $missing))
        | {serviceName: ., status: "ACTIVE", desiredCount: ($desired | tonumber),
           networkConfiguration: {awsvpcConfiguration: {subnets: ["subnet-a"], securityGroups: ["sg-1"], assignPublicIp: "ENABLED"}}}]
      | {services: ., failures: []}' "${wanted[@]}"
    ;;
  "ecs update-service" | "ecs wait") ;;
  "rds describe-db-instances") db_state ;;
  "rds stop-db-instance")
    [ "${STUB_DB_STUCK:-0}" = 1 ] && echo stopping >"$STUB_DIR/db" || echo stopped >"$STUB_DIR/db"
    echo stopping
    ;;
  "rds start-db-instance")
    echo available >"$STUB_DIR/db"
    echo starting
    ;;
  "rds wait") ;;
  "ecs run-task")
    task_def="$(arg --task-definition)"
    if [ "${STUB_NOT_STARTED:-}" = "${task_def#hasoub-dev-}" ]; then
      jq -cn '{tasks: [], failures: [{reason: "RESOURCE:FARGATE"}]}'
    else
      jq -cn --arg a "arn:aws:ecs:eu-central-1:111111111111:task/hasoub-dev/${task_def#hasoub-dev-}" '{tasks: [{taskArn: $a}], failures: []}'
    fi
    ;;
  "ecs describe-tasks")
    tasks=()
    i=0
    while [ "${ARGS[$i]}" != "--tasks" ]; do i=$((i + 1)); done
    i=$((i + 1))
    while [ "$i" -lt "${#ARGS[@]}" ] && [[ "${ARGS[$i]}" != --* ]]; do
      tasks+=("${ARGS[$i]}")
      i=$((i + 1))
    done
    out='{"tasks": []}'
    for t in "${tasks[@]}"; do
      service="${t##*/}"
      var="STUB_CODE_${service//-/_}"
      code="${!var:-0}"
      out="$(jq -c --arg t "$t" --argjson code "$code" '.tasks += [{taskArn: $t, stoppedReason: "Essential container in task exited", containers: [{exitCode: $code}]}]' <<<"$out")"
    done
    echo "$out"
    ;;
  "logs get-log-events")
    jq -cn '{events: [{message: "migrations: at head 0006"}, {message: "could not connect to postgresql+asyncpg://identity_svc:hunter2@db.restored.internal:5432/identity"}]}'
    ;;
  *)
    echo "stub aws: no answer for '$*'" >&2
    exit 1
    ;;
esac
STUB
chmod +x "$stub_dir/bin/aws"

run() { # run <name> <script> [args...]; the environment variables are the caller's
  local name="$1" script="$2"
  shift 2
  rm -f "$stub_dir/calls.log" "$stub_dir/db"
  env STUB_DIR="$stub_dir" PATH="$stub_dir/bin:$PATH" RDS_INTERVAL_SECONDS=0 \
    "$here/$script" "$@" >"$work/$name.out" 2>&1
  echo $? >"$work/$name.status"
  cp "$stub_dir/calls.log" "$work/$name.calls" 2>/dev/null || : >"$work/$name.calls"
}
status_of() { cat "$work/$1.status"; }

# --- env-stop.sh --------------------------------------------------------------------
STUB_DESIRED=1 STUB_DB_STATUS=available run stop env-stop.sh
[ "$(status_of stop)" = 0 ]; check "stop succeeds" $?
[ "$(count "$work/stop.calls" "--desired-count 0")" = 7 ]; check "stop sets all seven ECS services to 0, Workers included" $?
has "$work/stop.calls" "ecs wait services-stable --cluster hasoub-dev --services hasoub-dev-identity"; check "stop waits for the tasks to stop" $?
has "$work/stop.calls" "rds stop-db-instance --db-instance-identifier hasoub-dev"; check "stop stops the database" $?
last_ecs="$(grep -nF 'ecs wait' "$work/stop.calls" | tail -1 | cut -d: -f1)"
stop_db="$(line_of "$work/stop.calls" 'rds stop-db-instance')"
[ -n "$last_ecs" ] && [ -n "$stop_db" ] && [ "$last_ecs" -lt "$stop_db" ]; check "stop empties the cluster before it stops the database" $?
has "$work/stop.out" "AWS starts the database again after 7 days"; check "stop says the database restarts after 7 days" $?

STUB_DESIRED=1 STUB_DB_STATUS=available run stopdry env-stop.sh --dry-run
[ "$(status_of stopdry)" = 0 ]; check "a dry run of stop succeeds" $?
lacks "$work/stopdry.calls" "update-service"; check "a dry run of stop changes no ECS service" $?
lacks "$work/stopdry.calls" "stop-db-instance"; check "a dry run of stop does not stop the database" $?
has "$work/stopdry.out" "[dry run] Setting hasoub-dev-identity to 0"; check "a dry run of stop says what it would do" $?

STUB_DESIRED=0 STUB_DB_STATUS=stopped run stopagain env-stop.sh
[ "$(status_of stopagain)" = 0 ]; check "stopping what is stopped succeeds" $?
lacks "$work/stopagain.calls" "update-service"; check "stopping what is stopped changes no ECS service" $?
lacks "$work/stopagain.calls" "stop-db-instance"; check "stopping what is stopped does not stop the database again" $?

STUB_DESIRED=0 STUB_DB_STATUS=backing-up run stopbusy env-stop.sh
has "$work/stopbusy.calls" "rds wait db-instance-available"; check "a busy database is waited for before it is stopped" $?
has "$work/stopbusy.calls" "rds stop-db-instance"; check "a busy database is then stopped" $?

STUB_DESIRED=0 STUB_DB_STATUS=available STUB_DB_STUCK=1 RDS_TIMEOUT_SECONDS=0 run stopstuck env-stop.sh
[ "$(status_of stopstuck)" != 0 ]; check "a database that does not stop fails stop" $?
has "$work/stopstuck.out" "did not reach stopped"; check "stop says which state it was waiting for" $?

run stopbad env-stop.sh --sideways
[ "$(status_of stopbad)" = 2 ]; check "stop refuses an unknown option" $?

# --- env-start.sh -------------------------------------------------------------------
STUB_DESIRED=0 STUB_DB_STATUS=stopped run start env-start.sh
[ "$(status_of start)" = 0 ]; check "start succeeds" $?
has "$work/start.calls" "rds start-db-instance --db-instance-identifier hasoub-dev"; check "start starts the database" $?
[ "$(count "$work/start.calls" "--desired-count 1")" = 7 ]; check "start sets all seven ECS services to 1" $?
start_db="$(line_of "$work/start.calls" 'rds start-db-instance')"
wait_db="$(line_of "$work/start.calls" 'rds wait db-instance-available')"
first_ecs="$(line_of "$work/start.calls" 'ecs update-service')"
[ -n "$start_db" ] && [ -n "$wait_db" ] && [ -n "$first_ecs" ] && [ "$start_db" -lt "$wait_db" ] && [ "$wait_db" -lt "$first_ecs" ]; check "start brings the database up before the Services" $?
has "$work/start.calls" "ecs wait services-stable"; check "start waits for the Services to run" $?

STUB_DESIRED=1 STUB_DB_STATUS=available run startagain env-start.sh
[ "$(status_of startagain)" = 0 ]; check "starting what runs succeeds" $?
lacks "$work/startagain.calls" "update-service"; check "starting what runs changes no ECS service" $?
lacks "$work/startagain.calls" "start-db-instance"; check "starting what runs does not start the database" $?

STUB_DESIRED=0 STUB_DB_STATUS=stopped run startdry env-start.sh --dry-run
lacks "$work/startdry.calls" "update-service"; check "a dry run of start changes no ECS service" $?
lacks "$work/startdry.calls" "start-db-instance"; check "a dry run of start does not start the database" $?

STUB_DESIRED=0 STUB_DB_STATUS=available DESIRED_COUNT=2 run startmore env-start.sh
[ "$(count "$work/startmore.calls" "--desired-count 2")" = 7 ]; check "DESIRED_COUNT sets the count" $?

STUB_DESIRED=0 STUB_DB_STATUS=available run startnowait env-start.sh --no-wait
lacks "$work/startnowait.calls" "ecs wait"; check "--no-wait does not wait for the Services" $?

run startbad env-start.sh --sideways
[ "$(status_of startbad)" = 2 ]; check "start refuses an unknown option" $?

# --- restore-check.sh ---------------------------------------------------------------
run restoreok restore-check.sh db.restored.internal
[ "$(status_of restoreok)" = 0 ]; check "a restore check where every Service passes succeeds" $?
[ "$(count "$work/restoreok.calls" "ecs run-task")" = 5 ]; check "it runs a check task for each of the five Services" $?
has "$work/restoreok.calls" "--task-definition hasoub-dev-ai-matching"; check "each task uses the Service's own task definition" $?
has "$work/restoreok.calls" "RESTORE_HOST"; check "each task is told the restored host" $?
has "$work/restoreok.calls" "db.restored.internal"; check "the restored host is the one given" $?
has "$work/restoreok.calls" "--propagate-tags TASK_DEFINITION"; check "the tasks keep the cost tags" $?
has "$work/restoreok.calls" "alembic"; check "the task's command runs the probe" $?
[ "$(count "$work/restoreok.calls" "ecs wait tasks-stopped")" = 1 ]; check "the tasks run together and are waited for once" $?
has "$work/restoreok.out" "Every Service passes against db.restored.internal"; check "a passing restore check says so" $?
lacks "$work/restoreok.calls" "update-service"; check "a restore check changes nothing" $?
lacks "$work/restoreok.calls" "put-parameter"; check "a restore check records nothing" $?

STUB_CODE_job=1 STUB_CODE_ai_matching=2 run restorebad restore-check.sh db.restored.internal
[ "$(status_of restorebad)" != 0 ]; check "a restore check with a failing Service fails" $?
has "$work/restorebad.out" "job"; check "the failing Services are listed" $?
grep -E '^  job +FAIL: a migration is pending' "$work/restorebad.out" >/dev/null; check "a pending migration is named" $?
grep -E '^  ai-matching +FAIL: not ready' "$work/restorebad.out" >/dev/null; check "a Service that is not ready is named" $?
grep -E '^  identity +ok' "$work/restorebad.out" >/dev/null; check "the passing Services are shown too" $?
lacks "$work/restorebad.out" "hunter2"; check "a password in a task's log is hidden" $?
has "$work/restorebad.out" "identity_svc:***@db.restored.internal"; check "the address in the log keeps its host" $?

run restoreone restore-check.sh db.restored.internal identity
[ "$(count "$work/restoreone.calls" "ecs run-task")" = 1 ]; check "a named Service is the only one checked" $?

run restorehost restore-check.sh "db host;rm"
[ "$(status_of restorehost)" = 2 ]; check "a host that is not a host name is refused" $?
lacks "$work/restorehost.calls" "run-task"; check "nothing runs for a bad host" $?

run restoreunknown restore-check.sh db.restored.internal billing
[ "$(status_of restoreunknown)" = 2 ]; check "an unknown Service is refused" $?

STUB_MISSING=job run restoremissing restore-check.sh db.restored.internal job identity
[ "$(status_of restoremissing)" != 0 ]; check "a missing ECS service fails the check" $?
grep -E '^  job +FAIL: no such ECS service' "$work/restoremissing.out" >/dev/null; check "a missing ECS service is named" $?
[ "$(count "$work/restoremissing.calls" "ecs run-task")" = 1 ]; check "the others still run" $?

STUB_NOT_STARTED=identity run restorenostart restore-check.sh db.restored.internal identity job
[ "$(status_of restorenostart)" != 0 ]; check "a check task that does not start fails the check" $?
grep -E '^  identity +FAIL: the check task did not start' "$work/restorenostart.out" >/dev/null; check "a check task that did not start is named" $?
grep -E '^  job +ok' "$work/restorenostart.out" >/dev/null; check "the others still run when one does not start" $?

if [ "$failures" -ne 0 ]; then
  echo "$failures check(s) failed"
  exit 1
fi
echo "all checks passed"
