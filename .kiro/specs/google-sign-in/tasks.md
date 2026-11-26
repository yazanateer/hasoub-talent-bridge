# Implementation Plan

**Status:** approved (2026-11-26)

## Overview

Tasks follow `design.md` (approved 2026-11-26). Requirement ids are `<n>.<m>` as in
`requirements.md`. Order: settings and the Google provider behind its interface, then the two
tables and the attempt store, then the decision service and passwords, then the API, then the
Frontend, then the demo wiring and the end-to-end test. Task 6.2 is optional and needs a real
Google OAuth client.

Conventions for every task:

- Backend work is in `backend/services/identity-service/` only, plus one email template in
  `backend/shared/shared/email/templates/`. No other service changes.
- A backend task is done when `uv run ruff check .`, `uv run ruff format --check .`,
  `uv run mypy .` and `uv run pytest` pass in identity-service (and in `backend/shared` when the
  template changes). A Frontend task is done when
  `npm run lint && npm run format:check && npm run typecheck && npm run test && npm run build`
  pass in `frontend/`.
- Tests use the fake provider or `httpx.MockTransport`; no test reaches Google or the network.
- No Google credential, code, token, subject or email is written to an application log line
  (5.7). No Google access or refresh token is stored anywhere (5.3).
- The Role is never read from Google (2.9). No path creates an HL_Admin (3.4).
- Every user-facing string goes through i18n keys with English, Arabic and Hebrew entries.

## Tasks

- [x] 1. Settings and the Google provider
  - [x] 1.1 Add the settings, the interface and the fake provider
    - `app/core/config.py` and `.env.example`: `GOOGLE_SIGN_IN_ENABLED`, `GOOGLE_PROVIDER`, `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REDIRECT_URI`, `GOOGLE_ATTEMPT_TTL_SECONDS`, `GOOGLE_HTTP_TIMEOUT_SECONDS`, `GOOGLE_AUTO_LINK`, `GOOGLE_ADMIN_ALLOWED` with the design's defaults; startup refuses `google` without a client id or secret and `fake` in production.
    - `app/services/auth_provider/google.py`: `GoogleIdentity`, `GoogleIdentityProvider`, `GoogleRefused`, `GoogleUnavailable`, and a factory selected by `GOOGLE_PROVIDER`.
    - `app/services/auth_provider/google_fake.py`: `FakeGoogleProvider` with signed short-lived codes that carry the identity, nonce and code challenge.
    - _Requirements: 9.1, 9.2, 9.3, 9.5, 5.1, 5.2_
  - [x] 1.2 Add the Google OpenID Connect provider
    - `app/services/auth_provider/google_oidc.py`: authorization URL with scopes `openid email profile`, PKCE S256, `state` and `nonce`; `exchange` posts to the token endpoint with `httpx` (timeout from settings) and verifies the ID token with `PyJWT` against Google's keys, fetched with the same `httpx` client and cached (issuer, audience, expiry, nonce). The access token in the response is never read or kept.
    - Move `httpx` from the dev group to the main dependencies of identity-service; add PyJWT's `crypto` extra for RS256.
    - _Requirements: 5.1, 5.2, 5.3, 6.4, 7.2, 9.4_
  - [x] 1.3 Test the provider contract
    - One contract test run against both providers (OIDC through a local JWKS and token endpoint on `httpx.MockTransport`): a good code returns the identity; a wrong verifier, wrong nonce, expired code, foreign audience or foreign issuer raises `GoogleRefused`; a timeout or 5xx raises `GoogleUnavailable`. Settings validation tests for the startup checks.
    - _Requirements: 6.4, 7.2, 9.3, 9.5, 10.4_

- [x] 2. Tables and the attempt store
  - [x] 2.1 Add `linked_identity` and `google_attempt`
    - SQLAlchemy models and one Alembic revision as in design, "Data Models" (unique `(provider, subject)`, unique `(account_id, provider)`, cascade from `account`).
    - `demo-purge` removes the attempts of demo Accounts (cascade) and those that stopped at the Role choice for a demo address. identity-service has no reconciler, so attempts older than one hour are deleted by the attempt store when a new attempt starts (task 2.2).
    - _Requirements: 5.4, 5.5, 5.6_
  - [x] 2.2 Add the attempt store
    - `app/services/google/attempts.py`: `start` (random `state`, `nonce`, verifier, binding; stores hashes of `state` and binding; deletes attempts older than one hour), `claim` (row lock by `state_hash`; refuses a binding mismatch, a used or an expired attempt; marks it used), clearing of the verifier and nonce when the attempt ends, and the one-time role ticket.
    - _Requirements: 6.1, 6.2, 6.3_
  - [x] 2.3 Test the tables and the store
    - Migration test for the new revision; binding mismatch, replay, expiry, cleared secrets, ticket used once; cascade on Account deletion; `demo-purge` removes attempts.
    - _Requirements: 5.6, 6.1, 6.2, 6.3, 10.4_

- [x] 3. Decision, passwords and the notice email
  - [x] 3.1 Support Accounts without a usable password
    - `UNUSABLE_PASSWORD = "!"` and `has_password`; `AuthService.authenticate` refuses it like a wrong password and still spends a dummy hash; the existing reset replaces it.
    - _Requirements: 4.1, 4.2, 2.7_
  - [x] 3.2 Add `GoogleSignInService`
    - `app/services/google/sign_in.py`: `resolve` (linked subject, automatic link to an `Active` Account, activation of an `Unverified` Account with the old password invalidated and refresh tokens revoked, Disabled, admin setting, unverified email, sign-up for Candidate or Referrer only, choose-role outcome, `GOOGLE_AUTO_LINK=false`, link intent and a subject linked elsewhere), `choose_role`, `unlink`.
    - Audit actions `GOOGLE_LINKED`, `GOOGLE_UNLINKED`, `PASSWORD_INVALIDATED`; `method: "google"` on `ACCOUNT_CREATED` and `ACCOUNT_VERIFIED`; `LOGIN_FAILED` reasons without email or subject.
    - _Requirements: 2.1, 2.3, 2.4, 2.6, 2.7, 2.8, 2.9, 3.1, 3.3, 3.4, 3.6, 3.8, 3.9, 4.4, 4.5, 4.6, 6.5, 6.6_
  - [x] 3.3 Add the "sign-in method added" email
    - Template `sign_in_method_added` in English, Arabic and Hebrew in `backend/shared/shared/email/templates/`; `EmailTokenNotifier.send_sign_in_method_added` (and the logging notifier) with the idempotency key from the design; sent after commit whenever a Linked_Identity is created for an existing Account.
    - _Requirements: 2.5_
  - [x] 3.4 Test the decision and passwords
    - The decision table from the design's Testing Strategy, item 3; a property over random sequences of starts, completes and Role choices: no Account gets HL_Admin and at most one Account exists per normalized email; Google-only Accounts refuse every password until a reset; the old password of an activated `Unverified` Account fails; the notice email is queued once per link.
    - _Requirements: 2.1, 2.3, 2.5, 2.6, 2.7, 2.8, 3.1, 3.3, 3.4, 4.1, 4.2, 4.6, 6.5, 10.2, 10.3_

- [x] 4. API
  - [x] 4.1 Add the endpoints
    - `app/api/google_auth.py`: `GET /auth/options`, `POST /auth/google/start` (binding cookie, Role check before any attempt, `return_to` sanitized), `POST /auth/google/complete` (same token shape as `/login`), `POST /auth/google/role`, `DELETE /auth/google/link`, and `GET /auth/google/fake/authorize` only with the fake provider. Error codes as in design, "Error Handling"; every refusal from requirement 6 is the same `google_sign_in_failed`.
    - `GET /auth/sign-in-methods` returns `{ email, google }` for the account page; `AccountRead` and `/auth/me` stay unchanged (published contract).
    - _Requirements: 1.1, 1.3, 1.4, 2.2, 3.2, 3.3, 4.3, 4.5, 6.1, 7.2, 7.3, 7.5_
  - [x] 4.2 Test the API and that nothing secret is kept
    - Cookie attributes; HL_Admin and unknown Roles refused on `/start` and `/role`; the `complete` token works on a protected endpoint; refusals do not differ by whether an Account exists; `DELETE /link` with and without a password; after `complete` the attempt has no verifier or nonce, no Google token is stored, and captured log records contain no email, subject or code.
    - _Requirements: 2.2, 3.3, 4.5, 5.3, 5.7, 7.3, 7.5, 10.5_

- [x] 5. Frontend
  - [x] 5.1 Add the API client, options hook and translations
    - `lib/auth/authOptions.ts` (`useAuthOptions`), Google functions and the error mapping to `auth.google.*` in `lib/auth/googleApi.ts`, and the keys in `en.json`, `ar.json`, `he.json`.
    - _Requirements: 1.3, 7.4, 8.1_
  - [x] 5.2 Add the Google button to sign-in and sign-up
    - `components/auth/GoogleSignInButton.tsx` following Google's button guidelines (static "G" mark asset, i18n label, accessible name, pending state); on `SignInPage` above the form with an "or" divider; on `RegisterPage` using the selected Role, showing the existing Role error when none is selected. Hidden when `google` is false.
    - _Requirements: 1.1, 1.2, 1.3, 1.5, 1.6, 1.7, 3.1, 8.2_
  - [x] 5.3 Add the callback and the Role choice
    - `GoogleCallbackPage` at `/auth/google/callback` (removes `code` from history first; session, choose-role, linked, cancelled and failure branches) and `GoogleRolePage` at `/auth/google/role` (Candidate and Referrer only); both public routes. The Google display name prefills the Candidate registration form.
    - _Requirements: 3.2, 3.5, 3.7, 7.1, 7.2, 7.3, 7.4_
  - [x] 5.4 Add the sign-in methods section
    - `AccountPage`: whether a password is set and whether Google is linked (from `GET /auth/sign-in-methods`); "Link Google" (`intent: link`) and "Remove Google", disabled with an explanation when there is no password.
    - _Requirements: 4.3, 4.4, 4.5_
  - [x] 5.5 Test the Frontend
    - Buttons only when enabled; keyboard and accessible name; right-to-left rendering; every callback branch; the Role page offers no HL_Admin; the account page section including the disabled remove action.
    - _Requirements: 1.1, 1.3, 1.7, 3.2, 4.3, 4.5, 7.1, 7.4, 8.2_

- [x] 6. Wiring and end to end
  - [x] 6.1 Turn it on in the demo and add the end-to-end test
    - Local demo and README: `GOOGLE_SIGN_IN_ENABLED=true` with the fake provider. `backend/tests/e2e`: sign up as a Candidate with Google, land on the registration form with the name filled, sign out, sign in with Google to the same Account, then replay the callback and see it refused.
    - _Requirements: 9.3, 10.1, 10.4, 10.6_
  - [x]* 6.2 Check real Google on localhost (only with a Google OAuth client)
    - With a client id and secret in the local `.env` (never committed), sign up and sign in with a real Google account on `http://localhost:5173`, and record the result in the pull request.
    - _Requirements: 9.4_

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1"] },
    { "id": 1, "tasks": ["1.2", "2.1", "3.1", "5.1"] },
    { "id": 2, "tasks": ["1.3", "2.2", "3.3", "5.2"] },
    { "id": 3, "tasks": ["2.3", "3.2"] },
    { "id": 4, "tasks": ["3.4", "4.1"] },
    { "id": 5, "tasks": ["4.2", "5.3", "5.4"] },
    { "id": 6, "tasks": ["5.5", "6.1"] },
    { "id": 7, "tasks": ["6.2"] }
  ]
}
```
