# Contract fixtures owned by candidate-service

Golden JSON for the internal contracts this service serves to
application-service (applications-external-flow). The provider guard tests in
`tests/api/test_internal_applications.py` fail when the real responses differ
from these files (a field added, removed or retyped).

| File | Contract | Consumer copy |
|------|----------|---------------|
| `applications_lookup_v1.json` | `POST /internal/v1/applications/candidates/lookup` | `backend/services/application-service/tests/contracts/applications_lookup_v1.json` |
| `applications_placement_v1.json` | `POST /internal/v1/applications/placements` | `backend/services/application-service/tests/contracts/applications_placement_v1.json` |

Change a contract here first, then re-copy the file to the consumer. The two
copies must stay identical.

## Vendored from identity-service (consumer copies)

| File | Contract | Provider original |
|------|----------|-------------------|
| `hl_recipients.v1.example.json` | `GET /internal/v1/hl-recipients` (threads) | `backend/services/identity-service/tests/contract/hl_recipients.v1.example.json` |
| `hl_recipients.v1.unauthorized.json` | the same, without a valid key | `backend/services/identity-service/tests/contract/hl_recipients.v1.unauthorized.json` |

Re-copy these when identity-service changes the contract.

## Copies of contracts other services own

| File | Contract | Owner's file |
|------|----------|--------------|
| `candidate_activity_v1.json` | `POST /internal/v1/candidate-activity` (admin-dashboard-and-analytics) | `backend/services/application-service/tests/contracts/candidate_activity_v1.json` |

Never edit a copy by hand: change the owner's file first, then re-copy.
