-- One database and one restricted role per Service (infra-baseline 3.3;
-- requirements 3.1 to 3.4, NFR 1.1). Idempotent: safe to run again, for example
-- after a restore, and a second run sets each role's password to the value given.
--
-- Run by a Platform_Maintainer as the RDS master user, connected to the "postgres"
-- database over TLS, with each Service's password as a psql variable (the same
-- password that goes into that Service's DATABASE_URL in SSM):
--
--   PGPASSWORD=<master password> psql "host=<address> dbname=postgres user=hasoub_admin sslmode=verify-full sslrootcert=<rds bundle>" \
--     -v identity_password=... -v candidate_password=... -v job_password=... \
--     -v application_password=... -v ai_matching_password=... \
--     -f infra/scripts/db-bootstrap.sql
--
-- The master owns each database; the Service role owns the tables it creates in the
-- public schema. A database owner may create "trusted" extensions (pgcrypto, citext,
-- hstore ...), so a Service role that owned its database could create extensions,
-- which requirement 3.4 forbids. The master creates the one extension a Service needs
-- (vector, in ai_matching).

\set ON_ERROR_STOP on
\set QUIET on

\if :{?identity_password}
\else
  DO $$ BEGIN RAISE EXCEPTION 'identity_password is not set: pass -v identity_password=...'; END $$;
\endif
\if :{?candidate_password}
\else
  DO $$ BEGIN RAISE EXCEPTION 'candidate_password is not set: pass -v candidate_password=...'; END $$;
\endif
\if :{?job_password}
\else
  DO $$ BEGIN RAISE EXCEPTION 'job_password is not set: pass -v job_password=...'; END $$;
\endif
\if :{?application_password}
\else
  DO $$ BEGIN RAISE EXCEPTION 'application_password is not set: pass -v application_password=...'; END $$;
\endif
\if :{?ai_matching_password}
\else
  DO $$ BEGIN RAISE EXCEPTION 'ai_matching_password is not set: pass -v ai_matching_password=...'; END $$;
\endif

CREATE TEMPORARY TABLE bootstrap_service (db text PRIMARY KEY, role text NOT NULL, password text NOT NULL);
INSERT INTO bootstrap_service VALUES
  ('identity', 'identity_svc', :'identity_password'),
  ('candidate', 'candidate_svc', :'candidate_password'),
  ('job', 'job_svc', :'job_password'),
  ('application', 'application_svc', :'application_password'),
  ('ai_matching', 'ai_matching_svc', :'ai_matching_password');

DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM bootstrap_service WHERE length(password) < 16) THEN
    RAISE EXCEPTION 'every Service password must be at least 16 characters';
  END IF;
  IF EXISTS (
    SELECT 1 FROM pg_roles r JOIN bootstrap_service s ON s.role = r.rolname
    WHERE r.rolsuper OR r.rolcreatedb OR r.rolcreaterole OR r.rolreplication OR r.rolbypassrls
  ) THEN
    RAISE EXCEPTION 'a Service role already exists with a privileged attribute; fix it by hand';
  END IF;
END
$$;

-- Roles (3.4): login only, no superuser, no CREATEDB, no CREATEROLE.
SELECT format('CREATE ROLE %I LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT', role)
FROM bootstrap_service
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = role)
\gexec

SELECT format('ALTER ROLE %I WITH LOGIN NOCREATEDB NOCREATEROLE NOINHERIT PASSWORD %L', role, password)
FROM bootstrap_service
\gexec

-- Databases (3.1), owned by the master.
SELECT format('CREATE DATABASE %I', db)
FROM bootstrap_service
WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = db)
\gexec

-- Only the Service's own role may connect (3.1, 3.2).
SELECT format('REVOKE ALL ON DATABASE %I FROM PUBLIC', db) FROM bootstrap_service
\gexec

SELECT format('GRANT CONNECT, TEMPORARY ON DATABASE %I TO %I', db, role) FROM bootstrap_service
\gexec

-- Inside each database: the Service role may create its tables in public.
\connect identity
GRANT USAGE, CREATE ON SCHEMA public TO identity_svc;

\connect candidate
GRANT USAGE, CREATE ON SCHEMA public TO candidate_svc;

\connect job
GRANT USAGE, CREATE ON SCHEMA public TO job_svc;

\connect application
GRANT USAGE, CREATE ON SCHEMA public TO application_svc;

\connect ai_matching
GRANT USAGE, CREATE ON SCHEMA public TO ai_matching_svc;
-- pgvector, created by the master (3.3); the Service role cannot (3.4).
CREATE EXTENSION IF NOT EXISTS vector;

\echo 'db-bootstrap: five databases and roles are in place'
