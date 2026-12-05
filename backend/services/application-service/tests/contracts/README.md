# Contract fixtures

| File | Owner | Role here |
|------|-------|-----------|
| `referral_counts_v1.json` | application-service (this service) | Golden shape of the Referral_Count_Contract v1; guarded by `tests/services/test_referral_counts.py`. job-service keeps a copy for its client tests. |
| `applied_jobs_v1.json` | application-service (this service) | Golden shape of the Applied_Jobs_Contract v1 (job-alerts); guarded by `tests/services/test_applied_jobs.py`. ai-matching-service will keep a copy for its client tests. |
| `job_application_counts_v1.json` | application-service (this service) | Golden shape of the Job_Application_Count_Contract v1 (admin-dashboard-and-analytics); guarded by `tests/services/test_dashboard_contracts.py`. job-service keeps a copy for its client tests. |
| `candidate_activity_v1.json` | application-service (this service) | Golden shape of the Candidate_Activity_Contract v1 (admin-dashboard-and-analytics); guarded by `tests/services/test_dashboard_contracts.py`. candidate-service keeps a copy for its client tests. |
| `job_read_contract_v1.json` | job-service | Copy of `backend/services/job-service/tests/contract/fixtures/job_read_contract.v1.batch.example.json`; the mock body in `tests/clients/test_job_client.py`. |
| `applications_lookup_v1.json` | candidate-service | Copy of `backend/services/candidate-service/tests/contracts/applications_lookup_v1.json`; the mock body in `tests/clients/test_candidate_client.py`. |
| `hl_recipients.v1.example.json`, `hl_recipients.v1.unauthorized.json` | identity-service | Copies of `backend/services/identity-service/tests/contract/hl_recipients.v1.*.json` (HL_Notification_Recipients v1); the mock bodies in `tests/clients/test_referral_contracts.py` (referral-requests 9.1). |
| `applications_placement_v1.json` | candidate-service | Copy of `backend/services/candidate-service/tests/contracts/applications_placement_v1.json`; the mock body in `tests/clients/test_candidate_client.py`. |

Never edit a copy by hand: change the owning service's file (and its provider
guard test) first, then re-copy. Services never import each other; the shared
JSON is how a breaking change shows up on both sides.
