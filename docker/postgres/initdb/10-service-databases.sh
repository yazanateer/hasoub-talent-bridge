#!/usr/bin/env bash
# Local-dev bootstrap: one database + one restricted login role per service,
# and the pgvector extension in ai_matching only (microservices-foundation 9.2).
#
# Run by the postgres image's entrypoint on first startup with an empty data
# volume, as POSTGRES_USER. Production provisioning belongs to infra-baseline.
#
# Every role gets the same local-only password, matching the services'
# .env.example files. Override with SERVICE_DB_PASSWORD on the db container.
set -Eeuo pipefail

SERVICE_DB_PASSWORD="${SERVICE_DB_PASSWORD:-changeme}"
DATABASES=(identity candidate job application ai_matching)

log() { echo "[service-bootstrap] $*"; }

current_step="starting"
trap 'log "FAILED: ${current_step}"' ERR

step() {
  current_step="$1"
  shift
  "$@"
  log "OK: ${current_step}"
}

psql_admin() {
  psql -v ON_ERROR_STOP=1 --no-psqlrc --quiet \
    --username "$POSTGRES_USER" --dbname "${1}" \
    --set=pw="$SERVICE_DB_PASSWORD" "${@:2}"
}

create_role() {
  local role="$1"
  # NOSUPERUSER/NOCREATEDB/NOCREATEROLE: the role can only work inside the
  # database it owns.
  psql_admin "$POSTGRES_DB" --set=role="$role" <<-'SQL'
	CREATE ROLE :"role" LOGIN PASSWORD :'pw' NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT;
	SQL
}

create_database() {
  local db="$1" role="$2"
  # The role owns its database so it can create tables in the public schema
  # (PostgreSQL 15+ grants CREATE on public only to the database owner).
  psql_admin "$POSTGRES_DB" --set=db="$db" --set=role="$role" <<-'SQL'
	CREATE DATABASE :"db" OWNER :"role";
	SQL
}

restrict_connect() {
  local db="$1" role="$2"
  psql_admin "$POSTGRES_DB" --set=db="$db" --set=role="$role" <<-'SQL'
	REVOKE CONNECT ON DATABASE :"db" FROM PUBLIC;
	GRANT CONNECT ON DATABASE :"db" TO :"role";
	SQL
  # Belt and braces: explicitly revoke from every other service role.
  local other
  for other in "${DATABASES[@]}"; do
    [[ "$other" == "$db" ]] && continue
    psql_admin "$POSTGRES_DB" --set=db="$db" --set=role="${other}_svc" <<-'SQL'
	REVOKE CONNECT ON DATABASE :"db" FROM :"role";
	SQL
  done
}

create_vector_extension() {
  psql_admin ai_matching <<-'SQL'
	CREATE EXTENSION IF NOT EXISTS vector;
	SQL
}

log "provisioning ${#DATABASES[@]} service databases"

for db in "${DATABASES[@]}"; do
  step "create role ${db}_svc" create_role "${db}_svc"
done

for db in "${DATABASES[@]}"; do
  step "create database ${db} owned by ${db}_svc" create_database "$db" "${db}_svc"
  step "restrict CONNECT on ${db} to ${db}_svc" restrict_connect "$db" "${db}_svc"
done

step "create extension vector in ai_matching" create_vector_extension

log "done"
