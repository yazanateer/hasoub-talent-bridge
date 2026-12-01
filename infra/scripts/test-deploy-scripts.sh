#!/usr/bin/env bash
# Tests changed-services.sh and deploy-service.sh (infra-baseline 4.2). They need bash,
# git and jq; they never reach AWS: deploy-service.sh runs against a stand-in `aws` that
# answers from fixtures and logs every call.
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

# --- changed-services.sh ----------------------------------------------------------
repo="$work/repo"
mkdir -p "$repo" && cd "$repo" || exit 1
git init -q
git config user.email test@example.org
git config user.name test
for dir in identity-service candidate-service job-service application-service ai-matching-service; do
  mkdir -p "backend/services/$dir/app" "backend/services/$dir/tests"
  echo x >"backend/services/$dir/app/main.py"
done
mkdir -p backend/shared/shared && echo x >backend/shared/shared/a.py && echo 3.12 >backend/.python-version
git add -A && git commit -qm base
base="$(git rev-parse HEAD)"

commit_change() { # commit_change <file> ...
  local file
  for file in "$@"; do
    mkdir -p "$(dirname "$file")"
    echo "$RANDOM" >>"$file"
  done
  git add -A && git commit -qm change
}
changed() { "$here/changed-services.sh" changed "$base" "$(git rev-parse HEAD)"; }

commit_change backend/services/job-service/app/main.py
[ "$(changed)" = '["job"]' ]; check "a change in one Service selects only that Service" $?

commit_change backend/services/identity-service/app/main.py backend/services/ai-matching-service/Dockerfile
[ "$(changed)" = '["identity","job","ai-matching"]' ]; check "several Services come out in a fixed order" $?

git reset -q --hard "$base"
commit_change backend/services/job-service/tests/test_x.py backend/services/job-service/README.md docs/notes.md frontend/src/a.ts
[ "$(changed)" = '[]' ]; check "tests, Markdown, the SPA and docs select nothing" $?

commit_change backend/shared/shared/a.py
[ "$(changed)" = '["identity","candidate","job","application","ai-matching"]' ]; check "a change to backend/shared selects all five" $?

git reset -q --hard "$base"
commit_change backend/.python-version
[ "$(changed)" = '["identity","candidate","job","application","ai-matching"]' ]; check "a change to the Python version selects all five" $?

[ "$("$here/changed-services.sh" named "job, identity")" = '["identity","job"]' ]; check "named Services come out in the fixed order" $?
[ "$("$here/changed-services.sh" named all)" = '["identity","candidate","job","application","ai-matching"]' ]; check "'all' names all five" $?
"$here/changed-services.sh" named "job,billing" >/dev/null 2>&1
[ $? -eq 2 ]; check "an unknown name is refused" $?

# The SPA.
[ "$("$here/changed-services.sh" named spa)" = '[]' ]; check "naming only the SPA names no Service" $?
[ "$("$here/changed-services.sh" named "job,spa")" = '["job"]' ]; check "the SPA is not a Service in the array" $?
[ "$("$here/changed-services.sh" spa-named "job,spa")" = true ]; check "naming the SPA selects it" $?
[ "$("$here/changed-services.sh" spa-named all)" = true ]; check "'all' includes the SPA" $?
[ "$("$here/changed-services.sh" spa-named job)" = false ]; check "naming a Service does not select the SPA" $?
git reset -q --hard "$base"
commit_change frontend/src/App.tsx
[ "$("$here/changed-services.sh" spa-changed "$base" "$(git rev-parse HEAD)")" = true ]; check "a change under frontend/ selects the SPA" $?
[ "$(changed)" = '[]' ]; check "a change to the SPA selects no Service" $?
git reset -q --hard "$base"
commit_change frontend/src/App.test.tsx frontend/src/test/setup.ts frontend/README.md backend/services/job-service/app/main.py
[ "$("$here/changed-services.sh" spa-changed "$base" "$(git rev-parse HEAD)")" = false ]; check "SPA tests and Markdown select nothing, nor does a Service" $?

# --- running-newer.sh: still inside the temporary repository ----------------------
# History: base, then "older" and "newer" on top of it. HEAD is "newer".
git reset -q --hard "$base"
commit_change backend/services/job-service/app/main.py
older="$(git rev-parse HEAD)"
commit_change backend/services/job-service/app/main.py
newer="$(git rev-parse HEAD)"
cd "$work" || exit 1

# --- deploy-service.sh, against a stand-in aws ------------------------------------
stub_dir="$work/stub"
mkdir -p "$stub_dir/bin"
cat >"$stub_dir/bin/aws" <<'STUB'
#!/usr/bin/env bash
# A stand-in for the AWS CLI. Every call is logged; answers come from fixtures.
# Scenario knobs: STUB_WORKER (1: the Service has a Worker), STUB_MIGRATION_EXIT,
# STUB_FAIL_SERVICE and STUB_PENDING_SERVICE (an ECS service name).
set -euo pipefail
echo "$*" >>"$STUB_DIR/calls.log"
cmd="$1 $2"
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
case "$cmd" in
  "ecr describe-repositories")
    echo "111111111111.dkr.ecr.eu-central-1.amazonaws.com/hasoub-dev/identity"
    ;;
  "ecs describe-services")
    name="$(arg --services)"
    if [ "${STUB_MISSING:-0}" = 1 ]; then
      echo '{"services": [], "failures": [{"reason": "MISSING"}]}'
      exit 0
    fi
    if [[ "${ARGS[*]}" == *"hasoub-dev-identity hasoub-dev-identity-worker"* ]]; then
      # The discovery call names both the Service and its Worker.
      workers=""
      if [ "${STUB_WORKER:-0}" = 1 ]; then
        workers=',{"serviceName":"hasoub-dev-identity-worker","status":"ACTIVE","networkConfiguration":null,"taskDefinition":"old-worker","deployments":[],"events":[]}'
      fi
      cat <<JSON
{"services":[{"serviceName":"hasoub-dev-identity","status":"ACTIVE","taskDefinition":"old","deployments":[],"events":[],
 "networkConfiguration":{"awsvpcConfiguration":{"subnets":["subnet-a"],"securityGroups":["sg-1"],"assignPublicIp":"ENABLED"}}}$workers],"failures":[]}
JSON
      exit 0
    fi
    # A rollout poll, or the lookup of the current revision.
    latest="$(cat "$STUB_DIR/latest.$name" 2>/dev/null || echo "old")"
    state=COMPLETED
    [ "${STUB_FAIL_SERVICE:-}" = "$name" ] && state=FAILED
    [ "${STUB_PENDING_SERVICE:-}" = "$name" ] && state=IN_PROGRESS
    if [[ "${ARGS[*]}" == *"services[0].taskDefinition"* ]]; then
      echo "old-$name"
      exit 0
    fi
    cat <<JSON
{"services":[{"serviceName":"$name","status":"ACTIVE","taskDefinition":"old","events":[{"message":"service $name has reached a steady state"}],
 "deployments":[{"taskDefinition":"$latest","rolloutState":"$state","rolloutStateReason":"tasks failed to start"}]}],"failures":[]}
JSON
    ;;
  "ecs describe-task-definition")
    family="$(arg --task-definition)"
    cat <<JSON
{"taskDefinition":{"taskDefinitionArn":"arn:old/$family:1","revision":1,"status":"ACTIVE","family":"$family",
  "taskRoleArn":"arn:role/task","executionRoleArn":"arn:role/exec","networkMode":"awsvpc","cpu":"256","memory":"512",
  "requiresCompatibilities":["FARGATE"],"compatibilities":["EC2","FARGATE"],"requiresAttributes":[{"name":"x"}],
  "registeredAt":"2026-01-01T00:00:00Z","registeredBy":"arn:someone","volumes":[],"placementConstraints":[],
  "containerDefinitions":[{"name":"identity","image":"old/image:bootstrap","essential":true,
     "secrets":[{"name":"DATABASE_URL","valueFrom":"arn:ssm:param"}],"environment":[{"name":"APP_ENV","value":"aws-dev"}],
     "command":null,"user":null}]},
 "tags":[{"key":"Service","value":"identity-service"}]}
JSON
    ;;
  "ecs register-task-definition")
    file="$(arg --cli-input-json)"
    family="$(jq -r .family "${file#file://}")"
    cp "${file#file://}" "$STUB_DIR/register.$family.json"
    n=$(($(cat "$STUB_DIR/counter" 2>/dev/null || echo 1) + 1))
    echo "$n" >"$STUB_DIR/counter"
    arn="arn:new/$family:$n"
    echo "$arn" >"$STUB_DIR/latest.$family"
    echo "$arn"
    ;;
  "ecs run-task")
    jq -cn '{tasks:[{taskArn:"arn:aws:ecs:eu-central-1:111111111111:task/hasoub-dev/abc123"}],failures:[]}'
    ;;
  "ecs wait") ;;
  "ecs describe-tasks")
    code="${STUB_MIGRATION_EXIT:-0}"
    jq -cn --argjson code "$code" '{tasks:[{stoppedReason:"Essential container in task exited",containers:[{exitCode:$code}]}]}'
    ;;
  "logs get-log-events")
    jq -cn '{events:[{message:"INFO  [alembic.runtime.migration] Running upgrade 0004 -> 0005, add column"},{message:"sqlalchemy.exc.OperationalError: could not connect to postgresql+asyncpg://identity_svc:hunter2@db.internal:5432/identity"}]}'
    ;;
  "ecr describe-images")
    if [[ "${ARGS[*]}" == *"--image-ids"* ]]; then
      [ "${STUB_NO_IMAGE:-0}" = 1 ] && exit 254 || exit 0
    fi
    printf 'abc1234\tdef5678\n'
    ;;
  "ssm get-parameter")
    if [ -z "${STUB_RUNNING:-}" ]; then
      echo "ParameterNotFound" >&2
      exit 254
    fi
    echo "$STUB_RUNNING"
    ;;
  "ecs update-service" | "ecs deregister-task-definition" | "ssm put-parameter") ;;
  *)
    echo "stub aws: no answer for '$*'" >&2
    exit 1
    ;;
esac
STUB
chmod +x "$stub_dir/bin/aws"

run_deploy() { # run_deploy <name> [VAR=value ...]: leaves $work/<name>.out and .status
  local name="$1"
  shift
  rm -f "$stub_dir"/calls.log "$stub_dir"/latest.* "$stub_dir"/counter "$stub_dir"/register.*
  env "$@" STUB_DIR="$stub_dir" PATH="$stub_dir/bin:$PATH" \
    ROLLOUT_TIMEOUT_SECONDS=0 ROLLOUT_INTERVAL_SECONDS=0 \
    "$here/deploy-service.sh" identity abcdef1234567 >"$work/$name.out" 2>&1
  echo $? >"$work/$name.status"
  cp "$stub_dir/calls.log" "$work/$name.calls" 2>/dev/null || : >"$work/$name.calls"
}
status_of() { cat "$work/$1.status"; }

# --- running-newer.sh, in the temporary repository --------------------------------
running_newer() { # running_newer <sha> <value of the deployed parameter>
  (cd "$repo" && STUB_DIR="$stub_dir" STUB_RUNNING="$2" PATH="$stub_dir/bin:$PATH" "$here/running-newer.sh" job "$1")
}
running_newer "$older" "$newer" >/dev/null
[ $? -eq 0 ]; check "a Service on a newer commit is not moved back" $?
running_newer "$newer" "$newer" >/dev/null
[ $? -eq 0 ]; check "a Service already on the commit is left alone" $?
running_newer "$newer" "$older" >/dev/null
[ $? -eq 1 ]; check "a Service on an older commit is deployed" $?
running_newer "$newer" "" >/dev/null
[ $? -eq 1 ]; check "a Service with no record is deployed" $?
running_newer "$newer" "0123456789abcdef0123456789abcdef01234567" >/dev/null
[ $? -eq 1 ]; check "a Service on a commit this checkout does not know is deployed" $?

# A Service with a Worker, everything fine.
run_deploy ok STUB_WORKER=1
[ "$(status_of ok)" = 0 ]; check "a good deployment succeeds" $?
has "$work/ok.calls" "ecs run-task"; check "the migration runs as a one-off task" $?
has "$work/ok.calls" "--propagate-tags TASK_DEFINITION"; check "the migration task keeps the cost tags" $?
has "$work/ok.calls" "ssm put-parameter --name /hasoub/dev/deployed/identity --value abcdef1234567"; check "the commit is recorded" $?
lacks "$work/ok.calls" "deregister-task-definition"; check "a good deployment deregisters nothing" $?
has "$work/ok.calls" "update-service --cluster hasoub-dev --service hasoub-dev-identity-worker"; check "the Worker moves with the Service" $?
migration_line="$(grep -n 'ecs run-task' "$work/ok.calls" | head -1 | cut -d: -f1)"
update_line="$(grep -n 'update-service --cluster hasoub-dev --service hasoub-dev-identity ' "$work/ok.calls" | head -1 | cut -d: -f1)"
[ -n "$migration_line" ] && [ -n "$update_line" ] && [ "$migration_line" -lt "$update_line" ]; check "migrations finish before the Service is updated" $?
cp "$stub_dir/register.hasoub-dev-identity.json" "$work/register.json"
[ "$(jq -r '.containerDefinitions[0].image' "$work/register.json")" = "111111111111.dkr.ecr.eu-central-1.amazonaws.com/hasoub-dev/identity:abcdef1234567" ]; check "the revision carries the new image" $?
[ "$(jq -r '.containerDefinitions[0].secrets[0].valueFrom' "$work/register.json")" = "arn:ssm:param" ]; check "the revision keeps the secrets references" $?
[ "$(jq 'has("taskDefinitionArn") or has("revision") or has("status") or has("registeredAt") or has("compatibilities")' "$work/register.json")" = false ]; check "the revision drops the fields ECS refuses" $?
[ "$(jq '[.. | nulls] | length' "$work/register.json")" = 0 ]; check "the revision holds no nulls" $?
[ "$(jq -r '.tags[0].key' "$work/register.json")" = "Service" ]; check "the revision keeps its tags" $?

# A Service with no Worker.
run_deploy plain
[ "$(status_of plain)" = 0 ]; check "a Service without a Worker deploys" $?
lacks "$work/plain.calls" "describe-task-definition --task-definition hasoub-dev-identity-worker"; check "no Worker is touched when there is none" $?

# The migration fails.
run_deploy migration STUB_MIGRATION_EXIT=1
[ "$(status_of migration)" != 0 ]; check "a failing migration fails the deployment" $?
lacks "$work/migration.calls" "update-service"; check "a failing migration stops before the Service is updated" $?
lacks "$work/migration.calls" "put-parameter"; check "a failing migration records nothing" $?
has "$work/migration.calls" "deregister-task-definition --task-definition arn:new/hasoub-dev-identity:2"; check "a failing migration deregisters its revision" $?
has "$work/migration.out" "Running upgrade 0004 -> 0005"; check "the migration's log is shown" $?
has "$work/migration.out" "Last migration started: INFO  [alembic.runtime.migration] Running upgrade 0004 -> 0005"; check "the failing migration is named" $?
lacks "$work/migration.out" "hunter2"; check "a password in the log is hidden" $?
has "$work/migration.out" "identity_svc:***@db.internal"; check "the address in the log keeps its host" $?

# The rollout fails: the circuit breaker rolled it back.
run_deploy rollout STUB_FAIL_SERVICE=hasoub-dev-identity
[ "$(status_of rollout)" != 0 ]; check "a rollout the circuit breaker undid fails the deployment" $?
has "$work/rollout.out" "The previous version keeps serving"; check "the failure says the previous version serves" $?
has "$work/rollout.calls" "deregister-task-definition --task-definition arn:new/hasoub-dev-identity:2"; check "a failed rollout deregisters its revision" $?
lacks "$work/rollout.calls" "put-parameter"; check "a failed rollout records nothing" $?

# The rollout never finishes.
run_deploy slow STUB_PENDING_SERVICE=hasoub-dev-identity
[ "$(status_of slow)" != 0 ]; check "a rollout that never finishes fails the deployment" $?
has "$work/slow.calls" "--task-definition old-hasoub-dev-identity"; check "a rollout that never finishes is put back" $?

# The Worker fails after the Service rolled out.
run_deploy worker STUB_WORKER=1 STUB_FAIL_SERVICE=hasoub-dev-identity-worker
[ "$(status_of worker)" != 0 ]; check "a Worker that fails fails the deployment" $?
has "$work/worker.calls" "deregister-task-definition --task-definition arn:new/hasoub-dev-identity-worker:3"; check "the Worker's revision is deregistered" $?
lacks "$work/worker.calls" "deregister-task-definition --task-definition arn:new/hasoub-dev-identity:2"; check "the Service's revision, which is running, is kept" $?
lacks "$work/worker.calls" "put-parameter"; check "nothing is recorded when the Worker fails" $?

# The ECS service is missing.
run_deploy missing STUB_MISSING=1
[ "$(status_of missing)" != 0 ]; check "a missing ECS service is refused" $?
has "$work/missing.out" "Apply the infrastructure first"; check "a missing ECS service says what to do" $?
lacks "$work/missing.calls" "register-task-definition"; check "a missing ECS service registers nothing" $?

# --- deploy-service.sh --rollback ---------------------------------------------------
run_rollback() { # run_rollback <name> [VAR=value ...]: rolls identity back to oldtag1234
  local name="$1"
  shift
  rm -f "$stub_dir"/calls.log "$stub_dir"/latest.* "$stub_dir"/counter "$stub_dir"/register.*
  env "$@" STUB_DIR="$stub_dir" PATH="$stub_dir/bin:$PATH" \
    ROLLOUT_TIMEOUT_SECONDS=0 ROLLOUT_INTERVAL_SECONDS=0 \
    "$here/deploy-service.sh" identity oldtag1234 --rollback >"$work/$name.out" 2>&1
  echo $? >"$work/$name.status"
  cp "$stub_dir/calls.log" "$work/$name.calls" 2>/dev/null || : >"$work/$name.calls"
}

run_rollback back STUB_WORKER=1 STUB_RUNNING=abcdef1234567
[ "$(status_of back)" = 0 ]; check "a rollback to an earlier image succeeds" $?
has "$work/back.calls" "ecr describe-images --repository-name hasoub-dev/identity --image-ids imageTag=oldtag1234"; check "a rollback checks the image exists" $?
lacks "$work/back.calls" "ecs run-task"; check "a rollback runs no migration" $?
has "$work/back.out" "The database stays at its current revision"; check "a rollback says the database is left alone" $?
has "$work/back.out" "from abcdef1234567 to oldtag1234"; check "a rollback says what it moves from and to" $?
[ "$(jq -r '.containerDefinitions[0].image' "$stub_dir/register.hasoub-dev-identity.json")" = "111111111111.dkr.ecr.eu-central-1.amazonaws.com/hasoub-dev/identity:oldtag1234" ]; check "the revision carries the earlier image" $?
has "$work/back.calls" "update-service --cluster hasoub-dev --service hasoub-dev-identity "; check "a rollback updates the Service" $?
has "$work/back.calls" "update-service --cluster hasoub-dev --service hasoub-dev-identity-worker"; check "a rollback moves the Worker too" $?
has "$work/back.calls" "ssm put-parameter --name /hasoub/dev/deployed/identity --value oldtag1234"; check "a rollback records the tag as what runs" $?
lacks "$work/back.calls" "deregister-task-definition"; check "a good rollback deregisters nothing" $?
has "$work/back.calls" "ecs describe-services"; check "a rollback waits for its rollout" $?

run_rollback noimage STUB_NO_IMAGE=1
[ "$(status_of noimage)" != 0 ]; check "a rollback to a tag that does not exist fails" $?
has "$work/noimage.out" "No image tagged oldtag1234"; check "a missing image is named" $?
has "$work/noimage.out" "abc1234"; check "the latest tags are listed" $?
lacks "$work/noimage.calls" "register-task-definition"; check "nothing is registered for a missing image" $?
lacks "$work/noimage.calls" "update-service"; check "nothing is updated for a missing image" $?

run_rollback badroll STUB_FAIL_SERVICE=hasoub-dev-identity
[ "$(status_of badroll)" != 0 ]; check "a rollback that does not become ready fails" $?
has "$work/badroll.calls" "deregister-task-definition --task-definition arn:new/hasoub-dev-identity:2"; check "a failed rollback deregisters its revision" $?
lacks "$work/badroll.calls" "put-parameter"; check "a failed rollback records nothing" $?

run_deploy plainagain
lacks "$work/plainagain.calls" "ecr describe-images"; check "a deployment does not look for the image: the workflow just pushed it" $?

PATH="$stub_dir/bin:$PATH" STUB_DIR="$stub_dir" "$here/deploy-service.sh" identity abc --sideways >/dev/null 2>&1
[ $? -eq 2 ]; check "an unknown option is refused" $?

if [ "$failures" -ne 0 ]; then
  echo "$failures check(s) failed"
  exit 1
fi
echo "all checks passed"
