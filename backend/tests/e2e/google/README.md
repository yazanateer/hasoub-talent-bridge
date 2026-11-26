# Google sign-in end-to-end test

Black-box test of signing up and signing in with Google through the fake
provider (google-sign-in task 6.1, requirements 9.3, 10.1, 10.4, 10.6). The
shared harness starts identity-service and candidate-service with `uv run
uvicorn` on free ports, with `GOOGLE_SIGN_IN_ENABLED=true` and
`GOOGLE_PROVIDER=fake`, and drives them over HTTP. No Google account, no network.

## Run

```sh
docker compose up -d   # from the repo root
# once: empty databases owned by each service role
docker exec hasoub-db psql -U hasoub -c "CREATE DATABASE identity_e2e OWNER identity_svc"
docker exec hasoub-db psql -U hasoub -c "CREATE DATABASE candidate_e2e OWNER candidate_svc"

cd backend/services/identity-service
DATABASE_URL=1 uv run pytest ../../tests/e2e/google -m e2e
```

`DATABASE_URL` only switches the suite on; each service's database comes from
`E2E_<SERVICE>_DATABASE_URL`, defaulting to the `*_e2e` databases above.
