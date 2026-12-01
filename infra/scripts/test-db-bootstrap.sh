#!/usr/bin/env bash
# Test of db-bootstrap.sql (infra-baseline 3.3; requirements 3.1 to 3.4).
#
# Runs the script twice against a PostgreSQL 17 server with pgvector, given by the
# usual PGHOST, PGPORT, PGUSER and PGPASSWORD (an administrator). It refuses to run
# if any of the five Service databases or roles already exist, so it never touches a
# working setup, and it removes what it created when it ends.
#
# Checks: both runs succeed; each role connects to its own database, creates a table
# there, and cannot connect to any other Service's database; no role is a superuser
# or can create databases or roles; no role can create an extension, trusted or not;
# vector exists in ai_matching only and its role cannot drop it; a second run changes
# the passwords; a missing or short password stops the script.
set -Eeuo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
script="$here/db-bootstrap.sql"
dbs=(identity candidate job application ai_matching)
failures=0

admin() { psql -X -v ON_ERROR_STOP=1 -At -d postgres "$@"; }
as_role() { # as_role ROLE PASSWORD DB SQL
  PGUSER="$1" PGPASSWORD="$2" psql -X -v ON_ERROR_STOP=1 -At -d "$3" -c "$4"
}
pass() { echo "ok   - $*"; }
fail() { echo "FAIL - $*"; failures=$((failures + 1)); }
expect_ok() { local what="$1"; shift; if "$@" >/dev/null 2>&1; then pass "$what"; else fail "$what"; fi; }
expect_refused() { local what="$1"; shift; if "$@" >/dev/null 2>&1; then fail "$what"; else pass "$what"; fi; }

names="'identity','candidate','job','application','ai_matching'"
roles="'identity_svc','candidate_svc','job_svc','application_svc','ai_matching_svc'"
existing="$(admin -c "SELECT count(*) FROM pg_database WHERE datname IN ($names)")
$(admin -c "SELECT count(*) FROM pg_roles WHERE rolname IN ($roles)")"
if [[ "$existing" != $'0\n0' ]]; then
  echo "Refusing to run: Service databases or roles already exist on ${PGHOST:-localhost}:${PGPORT:-5432}." >&2
  echo "Point PGHOST/PGPORT at a throwaway server." >&2
  exit 2
fi

cleanup() {
  for db in "${dbs[@]}"; do admin -c "DROP DATABASE IF EXISTS \"$db\" WITH (FORCE)" >/dev/null || true; done
  for db in "${dbs[@]}"; do admin -c "DROP ROLE IF EXISTS \"${db}_svc\"" >/dev/null || true; done
}
trap cleanup EXIT

password() { echo "test-$1-password-$2"; } # password DB RUN
run_bootstrap() { # run_bootstrap RUN
  local args=() db
  for db in "${dbs[@]}"; do args+=(-v "${db}_password=$(password "$db" "$1")"); done
  psql -X -d postgres "${args[@]}" -f "$script"
}

expect_ok "first run succeeds" run_bootstrap one
expect_ok "second run succeeds (idempotent)" run_bootstrap two
expect_refused "the first run's password no longer works after the second run" \
  as_role identity_svc "$(password identity one)" identity "SELECT 1"
expect_refused "a missing password variable stops the script" \
  psql -X -d postgres -v identity_password=only-one-of-five-given -f "$script"
expect_refused "a short password stops the script" \
  psql -X -d postgres -v identity_password=short -v candidate_password=short \
  -v job_password=short -v application_password=short -v ai_matching_password=short -f "$script"

for db in "${dbs[@]}"; do
  role="${db}_svc"
  pw="$(password "$db" two)"
  expect_ok "$role connects to $db" as_role "$role" "$pw" "$db" "SELECT 1"
  expect_ok "$role creates a table in $db" as_role "$role" "$pw" "$db" \
    "CREATE TABLE bootstrap_probe (id int); DROP TABLE bootstrap_probe"
  for other in "${dbs[@]}"; do
    [[ "$other" == "$db" ]] && continue
    expect_refused "$role cannot connect to $other" as_role "$role" "$pw" "$other" "SELECT 1"
  done
  expect_refused "$role cannot create a trusted extension (pgcrypto)" \
    as_role "$role" "$pw" "$db" "CREATE EXTENSION pgcrypto"
  expect_refused "$role cannot create an untrusted extension (dblink)" \
    as_role "$role" "$pw" "$db" "CREATE EXTENSION dblink"
  expect_refused "$role cannot create a database" \
    as_role "$role" "$pw" "$db" "CREATE DATABASE bootstrap_probe"
  expect_refused "$role cannot create a role" \
    as_role "$role" "$pw" "$db" "CREATE ROLE bootstrap_probe"
  attrs="$(admin -c "SELECT rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls FROM pg_roles WHERE rolname = '$role'")"
  if [[ "$attrs" == "f" ]]; then pass "$role has no privileged attribute"; else fail "$role has no privileged attribute"; fi
  if [[ "$db" == "ai_matching" ]]; then
    expect_refused "$role cannot drop the vector extension" \
      as_role "$role" "$pw" "$db" "DROP EXTENSION vector"
  fi
  has_vector="$(psql -X -At -d "$db" -c "SELECT count(*) FROM pg_extension WHERE extname = 'vector'")"
  want=0; [[ "$db" == "ai_matching" ]] && want=1
  if [[ "$has_vector" == "$want" ]]; then pass "vector in $db: $want"; else fail "vector in $db: want $want, got $has_vector"; fi
done

if ((failures)); then
  echo "$failures check(s) failed"
  exit 1
fi
echo "all checks passed"
