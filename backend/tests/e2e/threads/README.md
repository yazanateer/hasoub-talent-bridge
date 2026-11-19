# Threads end-to-end tests

Black-box tests of the PRD §17 A8 flow and the Referrer flow (threads spec,
Requirements 25.6 and 25.7). The harness in `conftest.py` imports no service
code: it starts a stdlib SMTP catcher as the Local_Email_Sink's `smtp` target,
migrates and starts identity-service, candidate-service and job-service with
`uv run uvicorn` on free ports, and drives them over HTTP. No AWS, no SQS.

## Run

```sh
docker compose up -d   # from the repo root
# once: empty databases owned by each service role
docker exec hasoub-db psql -U hasoub -c "CREATE DATABASE identity_e2e OWNER identity_svc"
docker exec hasoub-db psql -U hasoub -c "CREATE DATABASE candidate_e2e OWNER candidate_svc"
docker exec hasoub-db psql -U hasoub -c "CREATE DATABASE job_e2e OWNER job_svc"

cd backend/services/job-service
DATABASE_URL=1 uv run pytest ../../tests/e2e/threads -m e2e
```

`DATABASE_URL` only switches the suite on; each service's database comes from
`E2E_<SERVICE>_DATABASE_URL`, defaulting to the `*_e2e` databases above (dedicated: the suite commits real data). The
tests skip when `DATABASE_URL` is unset, Postgres is unreachable or `uv` is
missing.
