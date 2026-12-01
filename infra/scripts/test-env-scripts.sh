#!/usr/bin/env bash
# Tests env-stop.sh, env-start.sh and restore-check.sh (infra-baseline 4.5). They need bash
# and jq, and run against a stand-in `aws` that answers from fixtures and logs every call:
# nothing reaches AWS. restore-probe.py, which runs inside a Service's task, was run for
# real against a throwaway PostgreSQL once; see the design note.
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
[ "$(status_of stop)" = 0 ]; rc=$?; check "stop succeeds" "$rc"
[ "$(count "$work/stop.calls" "--desired-count 0")" = 7 ]; rc=$?; check "stop sets all seven ECS services to 0, Workers included" "$rc"
has "$work/stop.calls" "ecs wait services-stable --cluster hasoub-dev --services hasoub-dev-identity"; rc=$?; check "stop waits for the tasks to stop" "$rc"
has "$work/stop.calls" "rds stop-db-instance --db-instance-identifier hasoub-dev"; rc=$?; check "stop stops the database" "$rc"
last_ecs="$(grep -nF 'ecs wait' "$work/stop.calls" | tail -1 | cut -d: -f1)"
stop_db="$(line_of "$work/stop.calls" 'rds stop-db-instance')"
[ -n "$last_ecs" ] && [ -n "$stop_db" ] && [ "$last_ecs" -lt "$stop_db" ]; rc=$?; check "stop empties the cluster before it stops the database" "$rc"
has "$work/stop.out" "AWS starts the database again after 7 days"; rc=$?; check "stop says the database restarts after 7 days" "$rc"

STUB_DESIRED=1 STUB_DB_STATUS=available run stopdry env-stop.sh --dry-run
[ "$(status_of stopdry)" = 0 ]; rc=$?; check "a dry run of stop succeeds" "$rc"
lacks "$work/stopdry.calls" "update-service"; rc=$?; check "a dry run of stop changes no ECS service" "$rc"
lacks "$work/stopdry.calls" "stop-db-instance"; rc=$?; check "a dry run of stop does not stop the database" "$rc"
has "$work/stopdry.out" "[dry run] Setting hasoub-dev-identity to 0"; rc=$?; check "a dry run of stop says what it would do" "$rc"

STUB_DESIRED=0 STUB_DB_STATUS=stopped run stopagain env-stop.sh
[ "$(status_of stopagain)" = 0 ]; rc=$?; check "stopping what is stopped succeeds" "$rc"
lacks "$work/stopagain.calls" "update-service"; rc=$?; check "stopping what is stopped changes no ECS service" "$rc"
lacks "$work/stopagain.calls" "stop-db-instance"; rc=$?; check "stopping what is stopped does not stop the database again" "$rc"

STUB_DESIRED=0 STUB_DB_STATUS=backing-up run stopbusy env-stop.sh
has "$work/stopbusy.calls" "rds wait db-instance-available"; rc=$?; check "a busy database is waited for before it is stopped" "$rc"
has "$work/stopbusy.calls" "rds stop-db-instance"; rc=$?; check "a busy database is then stopped" "$rc"

STUB_DESIRED=0 STUB_DB_STATUS=available STUB_DB_STUCK=1 RDS_TIMEOUT_SECONDS=0 run stopstuck env-stop.sh
[ "$(status_of stopstuck)" != 0 ]; rc=$?; check "a database that does not stop fails stop" "$rc"
has "$work/stopstuck.out" "did not reach stopped"; rc=$?; check "stop says which state it was waiting for" "$rc"

run stopbad env-stop.sh --sideways
[ "$(status_of stopbad)" = 2 ]; rc=$?; check "stop refuses an unknown option" "$rc"

# --- env-start.sh -------------------------------------------------------------------
STUB_DESIRED=0 STUB_DB_STATUS=stopped run start env-start.sh
[ "$(status_of start)" = 0 ]; rc=$?; check "start succeeds" "$rc"
has "$work/start.calls" "rds start-db-instance --db-instance-identifier hasoub-dev"; rc=$?; check "start starts the database" "$rc"
[ "$(count "$work/start.calls" "--desired-count 1")" = 7 ]; rc=$?; check "start sets all seven ECS services to 1" "$rc"
start_db="$(line_of "$work/start.calls" 'rds start-db-instance')"
wait_db="$(line_of "$work/start.calls" 'rds wait db-instance-available')"
first_ecs="$(line_of "$work/start.calls" 'ecs update-service')"
[ -n "$start_db" ] && [ -n "$wait_db" ] && [ -n "$first_ecs" ] && [ "$start_db" -lt "$wait_db" ] && [ "$wait_db" -lt "$first_ecs" ]; rc=$?; check "start brings the database up before the Services" "$rc"
has "$work/start.calls" "ecs wait services-stable"; rc=$?; check "start waits for the Services to run" "$rc"

STUB_DESIRED=1 STUB_DB_STATUS=available run startagain env-start.sh
[ "$(status_of startagain)" = 0 ]; rc=$?; check "starting what runs succeeds" "$rc"
lacks "$work/startagain.calls" "update-service"; rc=$?; check "starting what runs changes no ECS service" "$rc"
lacks "$work/startagain.calls" "start-db-instance"; rc=$?; check "starting what runs does not start the database" "$rc"

STUB_DESIRED=0 STUB_DB_STATUS=stopped run startdry env-start.sh --dry-run
lacks "$work/startdry.calls" "update-service"; rc=$?; check "a dry run of start changes no ECS service" "$rc"
lacks "$work/startdry.calls" "start-db-instance"; rc=$?; check "a dry run of start does not start the database" "$rc"

STUB_DESIRED=0 STUB_DB_STATUS=available DESIRED_COUNT=2 run startmore env-start.sh
[ "$(count "$work/startmore.calls" "--desired-count 2")" = 7 ]; rc=$?; check "DESIRED_COUNT sets the count" "$rc"

STUB_DESIRED=0 STUB_DB_STATUS=available run startnowait env-start.sh --no-wait
lacks "$work/startnowait.calls" "ecs wait"; rc=$?; check "--no-wait does not wait for the Services" "$rc"

run startbad env-start.sh --sideways
[ "$(status_of startbad)" = 2 ]; rc=$?; check "start refuses an unknown option" "$rc"

# --- restore-check.sh ---------------------------------------------------------------
run restoreok restore-check.sh db.restored.internal
[ "$(status_of restoreok)" = 0 ]; rc=$?; check "a restore check where every Service passes succeeds" "$rc"
[ "$(count "$work/restoreok.calls" "ecs run-task")" = 5 ]; rc=$?; check "it runs a check task for each of the five Services" "$rc"
has "$work/restoreok.calls" "--task-definition hasoub-dev-ai-matching"; rc=$?; check "each task uses the Service's own task definition" "$rc"
has "$work/restoreok.calls" "RESTORE_HOST"; rc=$?; check "each task is told the restored host" "$rc"
has "$work/restoreok.calls" "db.restored.internal"; rc=$?; check "the restored host is the one given" "$rc"
has "$work/restoreok.calls" "--propagate-tags TASK_DEFINITION"; rc=$?; check "the tasks keep the cost tags" "$rc"
has "$work/restoreok.calls" "alembic"; rc=$?; check "the task's command runs the probe" "$rc"
[ "$(count "$work/restoreok.calls" "ecs wait tasks-stopped")" = 1 ]; rc=$?; check "the tasks run together and are waited for once" "$rc"
has "$work/restoreok.out" "Every Service passes against db.restored.internal"; rc=$?; check "a passing restore check says so" "$rc"
lacks "$work/restoreok.calls" "update-service"; rc=$?; check "a restore check changes nothing" "$rc"
lacks "$work/restoreok.calls" "put-parameter"; rc=$?; check "a restore check records nothing" "$rc"

STUB_CODE_job=1 STUB_CODE_ai_matching=2 run restorebad restore-check.sh db.restored.internal
[ "$(status_of restorebad)" != 0 ]; rc=$?; check "a restore check with a failing Service fails" "$rc"
has "$work/restorebad.out" "job"; rc=$?; check "the failing Services are listed" "$rc"
grep -E '^  job +FAIL: a migration is pending' "$work/restorebad.out" >/dev/null; rc=$?; check "a pending migration is named" "$rc"
grep -E '^  ai-matching +FAIL: not ready' "$work/restorebad.out" >/dev/null; rc=$?; check "a Service that is not ready is named" "$rc"
grep -E '^  identity +ok' "$work/restorebad.out" >/dev/null; rc=$?; check "the passing Services are shown too" "$rc"
lacks "$work/restorebad.out" "hunter2"; rc=$?; check "a password in a task's log is hidden" "$rc"
has "$work/restorebad.out" "identity_svc:***@db.restored.internal"; rc=$?; check "the address in the log keeps its host" "$rc"

run restoreone restore-check.sh db.restored.internal identity
[ "$(count "$work/restoreone.calls" "ecs run-task")" = 1 ]; rc=$?; check "a named Service is the only one checked" "$rc"

run restorehost restore-check.sh "db host;rm"
[ "$(status_of restorehost)" = 2 ]; rc=$?; check "a host that is not a host name is refused" "$rc"
lacks "$work/restorehost.calls" "run-task"; rc=$?; check "nothing runs for a bad host" "$rc"

run restoreunknown restore-check.sh db.restored.internal billing
[ "$(status_of restoreunknown)" = 2 ]; rc=$?; check "an unknown Service is refused" "$rc"

STUB_MISSING=job run restoremissing restore-check.sh db.restored.internal job identity
[ "$(status_of restoremissing)" != 0 ]; rc=$?; check "a missing ECS service fails the check" "$rc"
grep -E '^  job +FAIL: no such ECS service' "$work/restoremissing.out" >/dev/null; rc=$?; check "a missing ECS service is named" "$rc"
[ "$(count "$work/restoremissing.calls" "ecs run-task")" = 1 ]; rc=$?; check "the others still run" "$rc"

STUB_NOT_STARTED=identity run restorenostart restore-check.sh db.restored.internal identity job
[ "$(status_of restorenostart)" != 0 ]; rc=$?; check "a check task that does not start fails the check" "$rc"
grep -E '^  identity +FAIL: the check task did not start' "$work/restorenostart.out" >/dev/null; rc=$?; check "a check task that did not start is named" "$rc"
grep -E '^  job +ok' "$work/restorenostart.out" >/dev/null; rc=$?; check "the others still run when one does not start" "$rc"

if [ "$failures" -ne 0 ]; then
  echo "$failures check(s) failed"
  exit 1
fi
echo "all checks passed"
