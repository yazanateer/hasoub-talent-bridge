# Design Document

**Status:** approved (2026-11-26)

## Overview

Google_Sign_In adds a second way to prove who you are, next to email and password, without
changing what an Account is. `identity-service` stays the only owner of Accounts, Roles,
Sessions and the Audit_Log; the Frontend only starts the flow and shows its result. Google is
reached through a new narrow interface, `GoogleIdentityProvider`, with three implementations
chosen by configuration: a local fake (development and every test), Google itself (OpenID
Connect, works on `localhost` too), and later the Cognito user pool's Google federation
(`infra-baseline`).

The flow is the OpenID Connect authorization-code flow with PKCE, completed by
`identity-service`, never by the browser. The browser only carries Google's one-time `code`
back to the Platform. Every check that decides which Account is reached (who started the
attempt, whether it is fresh and unused, whether Google issued the identity for this Platform,
whether the email is verified) runs on the server (requirement 6). Google's own tokens are used
once to read the identity and are then discarded (5.3).

After a successful attempt the Platform issues exactly the Session a password sign-in issues
(`TokenResponse`, same lifetimes, refresh, logout and RBAC), so nothing downstream changes:
route guards, landing paths, the candidate registration and review, the referrer approval.

Owning service: **identity-service** (Accounts, Linked_Identity, attempts, audit, the notice
email). **Frontend**: buttons, the callback page, the Role choice, the sign-in methods section
on the account page. No other service changes; no other service learns how a person signed in.

### Open Question defaults

| #   | Question            | Default in this design                                                     | How to change                               |
| --- | ------------------- | -------------------------------------------------------------------------- | ------------------------------------------- |
| 1   | Automatic linking   | Link to an `Active` Account by Verified_Google_Email and email the owner    | One setting: `GOOGLE_AUTO_LINK=false` makes linking possible only from the account page while signed in |
| 2   | Google client owner | Local work uses the fake provider; a real client is optional per developer  | Set `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` |
| 3   | Admins              | An existing HL_Admin may sign in with Google; none is ever created          | `GOOGLE_ADMIN_ALLOWED=false` refuses Google for HL_Admin Accounts |
| 4   | Other providers     | None                                                                       | A later slice adds an implementation of the same interface |

## Architecture

```
Browser (SPA)                         identity-service                         Google (or fake)
─────────────                         ────────────────                         ────────────────
1 POST /auth/google/start  ─────────► create GoogleAttempt
  { intent, role?, return_to? }         state, nonce, PKCE verifier,
                                        binding (HttpOnly cookie)
  ◄──── { authorization_url } + Set-Cookie hl_google_binding
2 window.location = authorization_url ─────────────────────────────────────► consent (openid email profile)
3 /auth/google/callback?code&state ◄──────────────────────────────────────── redirect to the SPA
4 POST /auth/google/complete ───────► attempt by state + cookie binding,
  { code, state }  (cookie sent)        fresh, unused → mark used
                                        provider.exchange(code, verifier) ───► token endpoint
                                        verify ID token (iss, aud, exp, nonce)◄─ id_token
                                        discard Google tokens
                                        GoogleSignInService.resolve(identity)
  ◄──── outcome: session | choose_role | refused
5 (choose_role) POST /auth/google/role { ticket, role } ► create Account → session
```

The SPA talks to `identity-service` through the existing single origin (`/api/identity`, the
Vite proxy locally, the ingress in the cloud), so the binding cookie is first-party and sent
automatically on step 4.

## Components and Interfaces

### identity-service

#### `GoogleIdentityProvider` (`app/services/auth_provider/google.py`)

The interface and its providers live in the existing `auth_provider` package, the one place
identity-service may import provider SDKs such as PyJWT (a boundary test from `auth-and-roles`
enforces it). The attempt store and the decision service below have no SDK imports and live in
`app/services/google/`.

```python
@dataclass(frozen=True)
class GoogleIdentity:
    subject: str            # Google's stable account id ("sub")
    email: str
    email_verified: bool
    name: str | None

class GoogleIdentityProvider(Protocol):
    name: str
    def authorization_url(
        self, *, state: str, nonce: str, code_challenge: str, redirect_uri: str
    ) -> str: ...
    async def exchange(
        self, *, code: str, code_verifier: str, redirect_uri: str, nonce: str
    ) -> GoogleIdentity:
        """Exchange the code and return the verified identity, or raise GoogleRefused."""
```

- **`FakeGoogleProvider`** (`google_fake.py`, `GOOGLE_PROVIDER=fake`): the authorization URL points to
  `GET /auth/google/fake/authorize` on identity-service, a small HTML form (email, name,
  "email verified" checkbox) that redirects to the callback with a `code` that is a short-lived
  token signed with the service's JWT secret and carrying the identity, the nonce and the code
  challenge. `exchange` checks the signature, expiry, nonce and that `code_verifier` matches the
  challenge, exactly as Google would. Tests skip the form and mint codes directly. The fake
  routes exist only while `GOOGLE_PROVIDER=fake`; startup refuses `fake` unless
  `APP_ENV=dev`, the service's existing environment switch (9.3).
- **`OidcGoogleProvider`** (`google_oidc.py`, `GOOGLE_PROVIDER=google`): Google's published endpoints;
  `exchange` posts the code and verifier to the token endpoint with `httpx`, then verifies the
  ID token with `PyJWT` against Google's JWKS (fetched with the same `httpx` client, so tests can
  serve it from `httpx.MockTransport`; cached for an hour, refreshed once for an unknown key id): issuer
  `https://accounts.google.com`, audience `GOOGLE_CLIENT_ID`, expiry, and nonce. Scopes are
  exactly `openid email profile` (5.1, 5.2). The access token in the response is never read or
  stored (5.3). A timeout of `GOOGLE_HTTP_TIMEOUT_SECONDS` applies; a failure raises
  `GoogleUnavailable` (7.2).
- **`CognitoGoogleProvider`** (`infra-baseline`, not in this slice): the same interface over the
  Cognito hosted UI with `identity_provider=Google`; the subject comes from the `identities`
  claim. Listed so the interface is checked against it now (9.2).

Both libraries are existing dependencies of identity-service: `httpx` moves from the dev group
to the main dependencies, and `pyjwt` gains its `crypto` extra (the `cryptography` package,
permissive licence), which RS256 verification of Google's ID tokens needs.

#### `GoogleAttempt` store (`app/services/google/attempts.py`)

- `start(intent, role, return_to, account_id) -> (attempt, state, binding, verifier)`: random
  `state`, `nonce`, PKCE `code_verifier` (S256 challenge) and `binding` (32 bytes each). Only
  hashes of `state` and `binding` are stored; the verifier and nonce are stored until the
  attempt ends.
- `claim(state, binding) -> GoogleAttempt`: `SELECT … FOR UPDATE` by `state_hash`; refuses when
  the binding hash differs (6.1), `used_at` is set (6.2) or `expires_at` has passed (6.3); sets
  `used_at` in the same transaction.
- After `complete` the verifier and nonce are cleared. A `choose_role` outcome keeps only the
  Google subject, email and name on the attempt until the Role is chosen or the attempt
  expires. identity-service has no reconciler, so `start` deletes attempts older than one hour
  (indexed on `created_at`) before it creates a new one.

#### `GoogleSignInService` (`app/services/google/sign_in.py`)

Pure decision over the verified `GoogleIdentity`; no HTTP, no FastAPI.

```
resolve(identity, attempt) -> Outcome
  if not identity.email_verified            → Refused("email_not_verified")          (6.5)
  link = linked_identity by (google, subject)
  if attempt.intent == link:                                                         (4.6)
      if link and link.account_id != attempt.account_id → Refused("linked_elsewhere")
      create link for attempt.account_id; notice email; audit GOOGLE_LINKED
      → Linked
  if link:
      account = link.account                                                          (2.1)
  else:
      account = account by email_normalized(identity.email)
      if account and account.state == Unverified:                                    (2.6, 2.7)
          account.state = Active; account.hashed_password = UNUSABLE
          revoke refresh tokens; audit ACCOUNT_VERIFIED{method: google}, PASSWORD_INVALIDATED
      if account (Active or just activated) and auto_link: create link; notice email  (2.3, 2.5)
      if account and not auto_link            → Refused("link_required")
  if account:
      if account.state == Disabled             → Refused("disabled")                 (2.8)
      if account.role == HL_Admin and not admin_allowed → Refused("admin_not_allowed")
      → Session(account)                                                               (2.2, 2.4)
  # no Account for this person
  if attempt.intent == sign_up and attempt.role in {Candidate, Referrer}:
      create Account(role, Active, UNUSABLE password); link; audit ACCOUNT_CREATED{method: google}
      → Session(account, new=True)                                                     (3.1, 3.8)
  → ChooseRole(ticket)                                                                 (3.2)
```

- The Role is never read from Google; the only Role inputs are the stored `attempt.role` and the
  Role choice in step 5, both limited to `Candidate`/`Referrer` (2.9, 3.3, 3.4).
- `choose_role(ticket, role)`: the ticket is a random one-time secret, stored only as a hash on
  the attempt and returned only in the `choose_role` outcome; it is valid until the attempt's
  expiry and once. Every refusal of the store is `GoogleSignInFailed` with a reason kept for the
  Audit_Log only. Creates the
  Account as above.
- `unlink(account)`: refuses with `password_required` when the Account has no usable password
  (4.5); otherwise deletes the Linked_Identity and audits `GOOGLE_UNLINKED` (4.4, 3.9).
- Concurrency: the Account insert relies on the existing unique `email_normalized`; the link
  insert on a unique `(provider, subject)` and a unique `(account_id, provider)`. An integrity
  error is a refusal, never a second Account.

#### Passwords: `UNUSABLE_PASSWORD`

`Account.hashed_password` stays non-null. An Account created through Google, or whose earlier
password was invalidated (2.7), stores the sentinel `"!"`, which no hash function produces.
`AuthService.authenticate` treats it like a wrong password (it still spends a dummy hash, so
timing does not reveal it) (4.1). The existing password reset replaces it with a real hash, so
"add a password" is the reset flow (4.2). `has_password` is `hashed_password != "!"`.

#### API (`app/api/google_auth.py`, under `/auth/google`)

| Method and path                  | Auth          | Body / response                                                                                              |
| -------------------------------- | ------------- | ------------------------------------------------------------------------------------------------------------ |
| `GET /auth/options`              | none          | `{ google: bool }` (1.1 to 1.3)                                                                              |
| `POST /auth/google/start`        | none or Bearer | in `{ intent: "sign_in" \| "sign_up" \| "link", role?: "Candidate" \| "Referrer", return_to?: str }`; out `{ authorization_url }` and `Set-Cookie` |
| `POST /auth/google/complete`     | none or Bearer | in `{ code, state }`; out `{ outcome: "session", token: TokenResponse, new_account: bool, return_to }` \| `{ outcome: "choose_role", ticket, name }` \| `{ outcome: "linked" }` |
| `POST /auth/google/role`         | none          | in `{ ticket, role }`; out `{ outcome: "session", token, new_account: true }`                                |
| `DELETE /auth/google/link`       | Bearer        | 204; `409 password_required` (4.5)                                                                           |
| `GET /auth/sign-in-methods`      | Bearer        | `{ email: bool, google: bool }` for the account page (4.3)                                                    |
| `GET /auth/google/fake/authorize`| none          | fake form; only with `GOOGLE_PROVIDER=fake`                                                                  |

- `intent: "link"` requires a Bearer token; its Account id is stored on the attempt.
- `role` with `intent: "sign_up"` must be `Candidate` or `Referrer`; anything else is
  `403 role_not_allowed` before any attempt is created (3.3).
- `return_to` is sanitized with the same rule the SPA already applies; the server keeps only a
  same-origin path.
- The binding cookie: `hl_google_binding`, `HttpOnly`, `Secure` outside local development,
  `SameSite=Lax` (Google returns to the SPA by a top-level navigation, and the follow-up POST is
  same-origin), `Path=/api/identity/auth/google`, `Max-Age` = attempt lifetime. Cleared on
  `complete`.
- Every refusal from requirement 6 returns `400 google_sign_in_failed` with no further detail
  (7.3, 7.5). `GoogleUnavailable` returns `503 google_unavailable` (7.2). A cancelled consent
  arrives at the callback as `error=access_denied` and never reaches the server (7.1).
- The account page reads `GET /auth/sign-in-methods` (4.3). `AccountRead` and `GET /auth/me` are
  unchanged: `/me` is a published contract (job-service reads it), and the registration response
  is guarded against any field named after a password.

#### Notice email

A new template `sign_in_method_added` in `backend/shared/shared/email/templates/` in English,
Arabic and Hebrew: "Google sign-in was added to your Hasoub Talent Bridge account on {time}. If
this was not you, reset your password and contact HasoubLabs." Sent through the existing
`DeliveryEngine` by a new `EmailTokenNotifier.send_sign_in_method_added`, after commit, with the
idempotency key `google-linked:{account_id}:{link_id}` (2.5). Locally it lands in the console
sink like every other email.

#### Audit and logs

New Audit_Log actions: `GOOGLE_LINKED`, `GOOGLE_UNLINKED`, `PASSWORD_INVALIDATED`; existing
`ACCOUNT_CREATED` and `ACCOUNT_VERIFIED` gain `after.method = "google"`; `LOGIN_FAILED` gains
reasons `google_refused`, `google_disabled`, `google_admin_not_allowed` with no email and no
subject in `after` (3.8, 3.9, 5.7). Application log lines name the attempt id only (5.7).

#### Configuration (`app/core/config.py`, `.env.example`)

| Setting                        | Default                                   | Notes                                     |
| ------------------------------ | ----------------------------------------- | ----------------------------------------- |
| `GOOGLE_SIGN_IN_ENABLED`       | `false`                                   | hides the buttons and refuses `/start`    |
| `GOOGLE_PROVIDER`              | `fake`                                    | `fake` \| `google`                        |
| `GOOGLE_CLIENT_ID`             | empty                                     | required when `google`                    |
| `GOOGLE_CLIENT_SECRET`         | empty                                     | required when `google`; never logged      |
| `GOOGLE_REDIRECT_URI`          | `{FRONTEND_BASE_URL}/auth/google/callback` | registered in the Google client           |
| `GOOGLE_ATTEMPT_TTL_SECONDS`   | `600`                                     | 6.3                                       |
| `GOOGLE_HTTP_TIMEOUT_SECONDS`  | `5`                                       | 7.2                                       |
| `GOOGLE_AUTO_LINK`             | `true`                                    | Open Question 1                           |
| `GOOGLE_ADMIN_ALLOWED`         | `true`                                    | Open Question 3                           |

Startup fails when the feature is enabled with `google` and no client id or secret (the
`replace-with-` placeholders of `.env.example` count as missing), and when `fake` is configured
outside `APP_ENV=dev` (9.1 to 9.5). The demo script turns the
feature on with the fake provider.

### Frontend

- **`useAuthOptions`** (`lib/auth/authOptions.ts`): `GET /api/identity/auth/options`, cached for
  the session.
- **`GoogleSignInButton`** (`components/auth/GoogleSignInButton.tsx`): follows Google's
  sign-in button guidelines (the multicolour "G" mark as a static asset, white or neutral
  surface, the label "Sign in with Google" / "Sign up with Google" from i18n). Calls
  `/auth/google/start` and then sets `window.location`. Pending state while starting; errors map
  to `auth.google.*` messages (1.6, 1.7, 7.4).
- **`SignInPage`**: the button above the existing form with a divider ("or"); `intent: sign_in`
  (1.1, 1.5).
- **`RegisterPage`**: the existing page has one Role field for Candidate and Referrer. The
  button uses the Role selected in that field (`intent: sign_up`); with no Role selected it
  shows the field's existing "choose a role" error instead of starting (1.2, 3.1).
- **`GoogleCallbackPage`** (`/auth/google/callback`, public route): reads `code`, `state` or
  `error`; `error=access_denied` returns to the starting page with `auth.google.cancelled`
  (7.1); otherwise posts `complete` and then: `session` → `setTokens` and
  `postSignInDestination(return_to)`; `choose_role` → `GoogleRolePage`; `linked` → the account
  page with a confirmation; failure → the starting page with the general message. The URL's
  `code` is removed from history with `history.replaceState` before the request.
- **`GoogleRolePage`** (`/auth/google/role`, public route, reached only with a ticket in router
  state): the same Role radio group as `RegisterPage` (never HL_Admin) and a continue button
  (3.2).
- **`AccountPage`**: a "Sign-in methods" section: password set or not, Google linked or not,
  "Link Google" (`intent: link`) and "Remove Google" (disabled with an explanation when
  `has_password` is false) (4.3 to 4.5).
- **Name prefill**: after a new Google Account, the Candidate registration form receives the
  display name from the `complete` response through router state (3.7). Nothing else is
  prefilled.
- **i18n**: keys under `auth.google.*` in `en.json`, `ar.json`, `he.json`; layout uses logical
  properties so the button and the Role choice mirror in right-to-left (8.1, 8.2).

## Data Models

```sql
-- identity-service, one Alembic revision
CREATE TABLE linked_identity (
  id          uuid PRIMARY KEY,
  account_id  uuid NOT NULL REFERENCES account(id) ON DELETE CASCADE,
  provider    varchar(16) NOT NULL CHECK (provider IN ('google')),
  subject     varchar(255) NOT NULL,
  linked_at   timestamptz NOT NULL DEFAULT now(),
  UNIQUE (provider, subject),
  UNIQUE (account_id, provider)
);

CREATE TABLE google_attempt (
  id               uuid PRIMARY KEY,
  state_hash       char(64) NOT NULL UNIQUE,
  binding_hash     char(64) NOT NULL,
  ticket_hash      char(64),              -- set only for a choose_role outcome
  nonce            varchar(64),           -- cleared when the attempt ends
  code_verifier    varchar(128),          -- cleared when the attempt ends
  intent           varchar(8) NOT NULL CHECK (intent IN ('sign_in','sign_up','link')),
  role             account_role,          -- Candidate or Referrer, sign_up only
  account_id       uuid REFERENCES account(id) ON DELETE CASCADE,  -- link only
  return_to        varchar(2048),
  pending_subject  varchar(255),          -- choose_role only, until the Role is chosen
  pending_email    varchar(254),
  pending_name     varchar(200),
  created_at       timestamptz NOT NULL DEFAULT now(),
  expires_at       timestamptz NOT NULL,
  used_at          timestamptz
);
```

- `ON DELETE CASCADE` from `account` makes data deletion remove the Linked_Identity (5.6); the
  existing erasure path deletes the Account row.
- `linked_identity` stores the subject, the Account and the time only (5.4). No photo, no
  Google token anywhere (5.3, 5.5).
- `demo-purge` deletes the Linked_Identity and the attempts of demo Accounts with them (cascade),
  and the attempts that stopped at the Role choice for a demo address.

## Error Handling

| Situation                                              | Server                                      | Frontend message key           |
| ------------------------------------------------------ | ------------------------------------------- | ------------------------------ |
| Feature off                                            | `/start` → `404 google_disabled`            | button not shown               |
| Consent cancelled at Google                            | never called                                | `auth.google.cancelled`        |
| Google unreachable, timeout, 5xx                       | `503 google_unavailable`                    | `auth.google.unavailable`      |
| Wrong browser, replay, late, foreign token, bad nonce  | `400 google_sign_in_failed`                 | `auth.google.failed`           |
| Email not verified by Google                           | `400 google_sign_in_failed`                 | `auth.google.failed`           |
| Account Disabled, admin not allowed, link elsewhere    | `400 google_sign_in_failed`                 | `auth.google.failed`           |
| Auto-link off and an Account exists                    | `409 link_required`                         | `auth.google.linkRequired` (sign in with your password, then link Google from your account) |
| Role not allowed on `/start` or `/role`                | `403 role_not_allowed`                      | `auth.register.roleNotAllowed` |
| Ticket expired or used                                 | `400 google_sign_in_failed`                 | `auth.google.failed`           |
| Remove Google without a password                       | `409 password_required`                     | `auth.google.passwordRequired` |
| Notice email fails                                     | logged, swallowed (as for verification)     | none                           |

Every refusal is audited as `LOGIN_FAILED` with a reason and no email, and none of them reveals
whether an Account exists (7.5). `link_required` is the one exception that says an Account
exists; it is reachable only when HasoubLabs turns automatic linking off, and then only after
Google has proven the email.

## Testing Strategy

Backend (identity-service, pytest; database tests marked as today):

1. **Provider contract**: `FakeGoogleProvider` and `OidcGoogleProvider` pass one shared contract
   test: a good code returns the identity; a wrong verifier, wrong nonce, expired code, foreign
   audience or issuer raises `GoogleRefused`. The OIDC one runs against a local JWKS and token
   endpoint served by `httpx.MockTransport`, no network.
2. **Attempts**: binding mismatch, replay, expiry and the cleared verifier (6.1 to 6.3).
3. **Decision table** for `GoogleSignInService.resolve`: linked subject; Active Account by email
   (link and notice); Unverified Account (activated, password invalidated, refresh tokens
   revoked); Disabled; admin allowed and not; unverified email; sign-up Candidate and Referrer;
   sign-in with no Account → choose role; HL_Admin or unknown Role refused; auto-link off; link
   intent to a subject linked elsewhere (2.x, 3.x, 4.6, 6.5).
4. **Property**: for any sequence of starts, completes and role choices with arbitrary inputs,
   no Account ever gets Role HL_Admin through these endpoints, and at most one Account exists
   per normalized email (3.4, 10.2).
5. **API**: `/start` sets the cookie and refuses HL_Admin; `/complete` returns the same token
   shape as `/login`; `DELETE /link` with and without a password; `GET /auth/sign-in-methods`.
6. **Password**: a Google-only Account cannot sign in with any password; after a reset it can;
   after linking to an Unverified Account the old password fails (4.1, 4.2, 10.3).
7. **No secrets kept**: after `complete`, the attempt row has no verifier or nonce, no table has
   a Google token column, and captured log records contain no email, subject or code (5.3, 5.7,
   10.5).
8. **Migration** test for the new revision, and `demo-purge` removes attempts.

Frontend (Vitest + Testing Library):

9. Buttons shown only when `google: true`; RTL rendering; keyboard activation; accessible name.
10. `GoogleCallbackPage`: session, choose-role, linked, cancelled and failure branches; the
    `code` is removed from the URL.
11. `GoogleRolePage` offers Candidate and Referrer only; `AccountPage` sign-in methods section,
    including the disabled remove action without a password.

End to end (`backend/tests/e2e`, local stack with `GOOGLE_PROVIDER=fake`):

12. Sign up as a Candidate with Google, land on the registration form with the name filled;
    sign out; sign in with Google; reach the same Account. Then a replayed callback is refused
    (10.1, 10.4, 10.6).

## Requirements Traceability

| Requirement                   | Criteria  | Design element                                                                  | Tests  |
| ----------------------------- | --------- | ------------------------------------------------------------------------------- | ------ |
| 1 Offer sign-in with Google   | 1.1–1.7   | `/auth/options`, `GoogleSignInButton`, SignInPage, RegisterPage                  | 9      |
| 2 Existing Account            | 2.1–2.9   | `resolve` (linked subject, auto-link, Unverified, Disabled), notice email, Session as `/login` | 3, 5, 6 |
| 3 Sign up with Google         | 3.1–3.9   | `resolve` sign-up branch, `/auth/google/role`, GoogleRolePage, name prefill, audit | 3, 4, 11, 12 |
| 4 Password and Google         | 4.1–4.6   | `UNUSABLE_PASSWORD`, reset flow, AccountPage section, `DELETE /link`, unique link | 3, 5, 6, 11 |
| 5 Only who the person is      | 5.1–5.7   | scopes, no token storage, `linked_identity` columns, cascade, log rules          | 1, 7   |
| 6 Cannot be forged            | 6.1–6.6   | binding cookie, `claim`, ID-token checks, server-side resolution                 | 1, 2, 3 |
| 7 Failures                    | 7.1–7.5   | callback error branch, error table, generic refusals                             | 5, 10  |
| 8 Languages and layout        | 8.1, 8.2  | `auth.google.*` keys, logical properties                                         | 9      |
| 9 Configuration and local     | 9.1–9.5   | settings table, provider factory, fake provider, startup checks                  | 1, 12  |
| 10 Verification               | 10.1–10.6 | the tests above                                                                  | 1–12   |

Requirement 1.2 speaks of a Candidate sign-up page and a Referrer sign-up page. The Platform has
one sign-up page with a Role field (`RegisterPage`, from spec 10a); this design places one
"Sign up with Google" control there, using the selected Role, which meets the criterion's
intent. `requirements.md` 1.2 is reworded to say so in this pull request.
