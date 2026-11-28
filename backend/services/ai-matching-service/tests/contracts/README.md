# Contract fixtures (ai-help-assistant)

| File | Owner | Role here |
|------|-------|-----------|
| `assistant_candidate_service_v1.json` | candidate-service | 200 response schemas of the nine endpoints `CandidateSources` reads, with the components they reference. |
| `assistant_job_service_v1.json` | job-service | The four endpoints `JobSources` reads. |
| `assistant_application_service_v1.json` | application-service | The two endpoints `ApplicationSources` reads. |
| `assistant_identity_service_v1.json` | identity-service | The two endpoints `IdentitySources` reads. |

`test_assistant_contracts.py` generates an example response from each schema,
reads it into the Assistant's projection, and checks that every projected field
still exists upstream.

These are copies of each service's published OpenAPI document, never written by
hand. When one of these endpoints changes, re-copy them all:

```bash
uv run python tests/contracts/refresh_assistant_contracts.py
```

The script runs each service in its own project (`uv run --project`) and asks
FastAPI for its OpenAPI document; services never import each other.

## Contract fixtures (job-alerts)

| File | Owner | Role here |
|------|-------|-----------|
| `applied_jobs_v1.json` | application-service | Copy of `backend/services/application-service/tests/contracts/applied_jobs_v1.json`, guarded there by `tests/services/test_applied_jobs.py`; the mock body in `tests/clients/test_applications.py`. |

Never edit the copy by hand: change application-service's file (and its provider
guard test) first, then re-copy.
