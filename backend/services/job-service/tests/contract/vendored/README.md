# Vendored provider fixtures (consumer side)

Copies of contract fixtures **owned by other services**. job-service consumes
these contracts through its typed clients in `app/clients/`; the copies let its
consumer tests run with no peer service running (referrers-and-jobs 17.8, 19.7).
Never edit a copy here by hand: change the owning service's fixture (and its
provider test) first, then re-copy.

| File | Owning service | Source | Consumed by |
|------|----------------|--------|-------------|
| `identity_me.v1.example.json` | identity-service | `backend/services/identity-service/tests/contract/identity_me.v1.example.json` | `HttpIdentityClient.resolve_session` (`GET /auth/me`; reads `id` and `role` only) |
| `referrer_standing.v1.schema.json` | identity-service | `backend/services/identity-service/tests/contract/referrer_standing.v1.schema.json` | `HttpIdentityClient.get_standing` |
| `referrer_standing.v1.batch.schema.json` | identity-service | `backend/services/identity-service/tests/contract/referrer_standing.v1.batch.schema.json` | `HttpIdentityClient.get_standings` |
| `referrer_standing.v1.single.json` | identity-service | `backend/services/identity-service/tests/contract/referrer_standing.v1.single.json` | `GET /internal/v1/referrers/{id}/standing` (200) |
| `referrer_standing.v1.no_profile.json` | identity-service | `backend/services/identity-service/tests/contract/referrer_standing.v1.no_profile.json` | standing of a Referrer with no profile (200, null state) |
| `referrer_standing.v1.batch.json` | identity-service | `backend/services/identity-service/tests/contract/referrer_standing.v1.batch.json` | `POST /internal/v1/referrers/standings` (200) |
| `referrer_standing.v1.not_found.json` | identity-service | `backend/services/identity-service/tests/contract/referrer_standing.v1.not_found.json` | unknown or non-Referrer account (404) |
| `candidate_me.subset.json` | candidate-service | subset of `GET /candidates/me` (`CandidateRecordSelf`), pinned by `backend/services/candidate-service/tests/api/test_own_lifecycle_contract.py` | `HttpCandidateClient.get_own_lifecycle` (reads `lifecycle_state` only; 404 means no record) |
| `referral_counts.v1.json` | application-service | `backend/services/application-service/tests/contracts/referral_counts_v1.json` | `HttpReferralCountSource.get_counts` (`POST /internal/v1/referral-counts`, Referral_Count_Contract v1) |
| `job_application_counts.v1.json` | application-service | `backend/services/application-service/tests/contracts/job_application_counts_v1.json` | `app/clients/job_application_counts.py` (admin-dashboard-and-analytics) |
| `hl_recipients.v1.example.json` | identity-service | `backend/services/identity-service/tests/contract/hl_recipients.v1.example.json` | `HttpIdentityClient.list_hl_recipients` (`GET /internal/v1/hl-recipients`, threads) |
| `hl_recipients.v1.unauthorized.json` | identity-service | `backend/services/identity-service/tests/contract/hl_recipients.v1.unauthorized.json` | the same contract without a valid key (401) |

job-service's own published contract (Job_Read_Contract) lives in
`../fixtures/` and is owned here.
