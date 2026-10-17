# Design Document

**Status:** approved (2026-10-17)

## Overview

This design implements authentication and authorization for Hasoub Talent
Bridge across the three platform roles (`HL_Admin`, `Candidate`, `Referrer`),
entirely inside `identity-service`. It covers registration with email
verification, login, session refresh and logout, password reset, the seed
admin, role and account-state administration, server-side RBAC on protected
endpoints, and the frontend route guards and token plumbing that reflect — but
never enforce — those rules.

The central design decision, driven by Requirement 10, is that all
provider-specific operations (account creation, credential verification, token
issuance, token verification, password-reset token issuance) go through a
single narrow abstraction — the **Auth Provider Interface** — resolved from one
configuration value at startup. Development runs against an in-process
**LocalAuthProvider** that issues and verifies signed JWT access tokens and
manages opaque server-side refresh tokens. The same business logic is designed
to accept a future `CognitoAuthProvider` (JWKS-based verification, Cognito
groups mapped to roles) as a drop-in, selected purely by configuration. **No
AWS resource is designed, required, provisioned or contacted here.** AWS,
Cognito and Amplify UI are explicitly out of scope and are the future cloud
implementation wired in during `infra-baseline` (spec 12).

Key decisions made between alternatives:

- **Signed JWT access tokens + opaque, revocable refresh tokens** rather than
  opaque access tokens or stateless refresh tokens. Short-lived JWTs let a
  protected endpoint verify a session with no database round-trip (matching how
  Cognito-issued JWTs would later be verified via JWKS), while refresh tokens
  are stored server-side so logout and password reset can revoke them
  (Requirements 4.3, 5.6) — something a stateless JWT refresh token cannot do.
- **Two-layer authorization (router dependency + service-layer row rule)**,
  never one or the other, per `structure.md` and Requirement 8.9.
- **Non-disclosure by uniform responses** for registration, login and reset, so
  no path leaks whether an email is registered (Requirements 1.2, 3.2, 3.3,
  5.2).
- **The Account table is the source of truth for role and account state**; the
  provider interface never owns role data. A role maps to exactly one provider
  group identifier through a config-swappable mapping (Requirement 10.6), so a
  group-based provider such as Cognito needs only configuration, not logic
  changes.

New dependencies (all permissive-licensed, no AGPL) that this design adds to
`backend/services/identity-service/pyproject.toml`:

- **PyJWT** (MIT) — signing and verifying local JWT access tokens. Chosen over
  `python-jose` because it is actively maintained, minimal, and its verification
  API maps cleanly onto later JWKS verification of Cognito tokens.
- **passlib[bcrypt]** (BSD) — non-reversible password hashing with bcrypt. The
  `CryptContext` abstraction lets the hashing scheme evolve without touching
  call sites. (`bcrypt` is Apache-2.0.)
- **email-validator** (via `pydantic[email]`, both permissive) — RFC-compliant
  email syntax validation for the `EmailStr` type used in request schemas.

No other service is modified. This is a single-service design; there are no
cross-service calls and no new microservice.

## Architecture

`identity-service` keeps its existing layered layout
(`app/api` → `app/services` → `app/models`/`app/db`), with the provider
abstraction living in `app/services` and wired once at startup from
`app/core/config.py`. Routers stay thin; all business rules live in the service
layer; the provider interface is the only place token/credential mechanics
live.

```mermaid
graph TD
    FE[Frontend SPA<br/>single public API origin] -->|Access_Token in<br/>Authorization header| API

    subgraph identity-service
        API[app/api routers<br/>thin + RBAC deps]
        DEP[app/api/deps.py<br/>get_current_session / require_role]
        SVC[app/services<br/>AccountService, AuthService,<br/>TokenService, AuditService]
        API --> DEP
        DEP --> IFACE
        API --> SVC
        SVC --> IFACE{{AuthProvider<br/>Interface}}
        IFACE -.selected at startup.-> LOCAL[LocalAuthProvider<br/>in-process JWT + bcrypt]
        IFACE -.future, config-only.-> COGNITO[CognitoAuthProvider<br/>JWKS + groups → roles]
        SVC --> MODELS[app/models<br/>Account, RefreshToken,<br/>VerificationToken, ResetToken, AuditLog]
        MODELS --> DB[(identity DB<br/>own schema + Alembic)]
    end

    COGNITO -.NOT built here.-> X[AWS Cognito<br/>out of scope]
    style COGNITO stroke-dasharray: 5 5
    style X stroke-dasharray: 5 5
```

Provider selection (Requirement 10.2, 10.4): `get_settings()` exposes
`auth_provider` (default `"local"`). A factory `build_auth_provider(settings)`
in `app/services/auth_provider/__init__.py` returns exactly one instance for the
process. An unknown or absent-but-invalid value raises at startup inside
`create_app()` (via a lifespan/startup hook) with a message naming the offending
key, leaving no interface operation reachable. Because `local` is the default
and requires no AWS key, local development is never blocked by a missing
configuration value (Requirements 10.4, 10.7).

## Components and Interfaces

### AuthProvider interface

- **Responsibility:** The single abstraction for credential verification, token
  issuance/verification and reset-token issuance; no business or authorization
  logic lives here.
- **Location:** `app/services/auth_provider/base.py`
- **Interface:**

```python
class TokenClaims(Protocol):
    sub: str          # Account id
    role: str         # one of the three Role values
    iss: str
    exp: int

class AuthProvider(Protocol):
    name: str
    def hash_password(self, plaintext: str) -> str: ...
    def verify_password(self, plaintext: str, hashed: str) -> bool: ...
    def issue_access_token(self, *, account_id: str, role: str) -> str: ...
    def verify_access_token(self, token: str) -> TokenClaims: ...   # raises InvalidTokenError
    def role_to_group(self, role: str) -> str: ...                  # config-driven mapping
    def group_to_role(self, group: str) -> str: ...
```

- **Depends on:** `app/core/config.py` for lifetimes, issuer, signing secret
  and the role→group mapping.

### LocalAuthProvider

- **Responsibility:** In-process implementation: bcrypt via passlib for
  passwords; PyJWT HS256 for access tokens; role↔group mapping from config. No
  network connection to any AWS endpoint (Requirement 10.3).
- **Location:** `app/services/auth_provider/local.py`
- **Interface:** implements `AuthProvider`. Access tokens carry claims
  `sub` (account id), `role`, `iss` (configured issuer), `exp`
  (`now + access_token_ttl_seconds`). Verification checks signature, issuer and
  expiry and raises `InvalidTokenError` on any failure.
- **Depends on:** PyJWT, passlib[bcrypt], settings.

### CognitoAuthProvider (future, not implemented here)

- **Responsibility:** Documented slot only. Would verify Cognito-issued JWTs
  against the pool's JWKS, map Cognito group claims to roles via the same
  `group_to_role` mapping, and delegate credential operations to the pool.
- **Location:** `app/services/auth_provider/cognito.py` (created in spec 12).
- **Why the interface stays stable:** callers only use the `AuthProvider`
  methods above. Swapping `LocalAuthProvider` for `CognitoAuthProvider` is a
  config change (`AUTH_PROVIDER=cognito`); the claim shape (`sub`, `role`,
  `iss`, `exp`) and the role↔group mapping are identical, so `TokenService`,
  RBAC dependencies and every router contract are unchanged (Requirements 10.1,
  10.5, 10.6).

### TokenService (refresh tokens, verification & reset tokens)

- **Responsibility:** Server-side lifecycle of the opaque, revocable tokens the
  provider interface does not own: issue/rotate/revoke refresh tokens, issue and
  consume single-use verification and reset tokens. Refresh-token issuance is
  gated by `refresh_token_enabled` (Requirements 3.5, 4.1).
- **Location:** `app/services/tokens.py`
- **Interface:**

```python
async def issue_refresh_token(self, account_id: UUID) -> str          # opaque, stored hashed
async def rotate_refresh_token(self, presented: str) -> tuple[str, Account]  # raises AuthError
async def revoke_refresh_tokens(self, account_id: UUID) -> None       # logout + reset
async def issue_verification_token(self, account_id: UUID) -> str     # invalidates prior unconsumed
async def consume_verification_token(self, presented: str) -> Account # single-use; raises
async def issue_reset_token(self, account_id: UUID) -> str
async def consume_reset_token(self, presented: str) -> Account        # single-use; raises
```

Opaque tokens are generated with `secrets.token_urlsafe`, stored as a SHA-256
hash (never plaintext), carry an `expires_at` and a `consumed_at`/`revoked_at`
marker, and are matched by hash on presentation.

- **Depends on:** models, `AuditService`, settings.

### AccountService / AuthService

- **Responsibility:** All account business rules: registration, verification
  state transition, login, role assignment, state changes, password reset,
  row-level ownership filtering, and emitting an `AuditLog` entry on every
  account-state and role transition.
- **Location:** `app/services/accounts.py`, `app/services/auth.py`
- **Interface (selected):**

```python
async def register(self, *, email: str, password: str, role: Role) -> Account
async def verify_email(self, token: str) -> Account
async def authenticate(self, *, email: str, password: str) -> Session
async def refresh(self, *, refresh_token: str) -> Session
async def logout(self, *, refresh_token: str) -> None
async def request_password_reset(self, email: str) -> None   # uniform ack
async def reset_password(self, *, token: str, new_password: str) -> None
async def admin_create_account(self, *, actor: Session, email: str,
                               password: str, role: Role) -> Account
async def change_role(self, *, actor: Session, target: UUID, role: Role) -> Account
async def set_account_state(self, *, actor: Session, target: UUID,
                            state: AccountState) -> Account
def visible_accounts(self, *, actor: Session, query): ...    # row-level rule
```

`register` rejects `HL_Admin` with a forbidden result and a non-disclosing body
(Requirement 1.2). `admin_create_account`, `change_role` and `set_account_state`
require `actor.role == HL_Admin` at the service layer in addition to the router
dependency (Requirements 7.2, 7.4, 8.9).

- **Depends on:** `AuthProvider`, `TokenService`, `AuditService`, models.

### RBAC dependencies

- **Responsibility:** Authentication before authorization for every protected
  endpoint; authentication yields the current `Session`; `require_role`
  enforces router-level role checks.
- **Location:** `app/api/deps.py`
- **Interface:**

```python
async def get_current_session(
    authorization: str = Header(...),
    provider: AuthProvider = Depends(get_auth_provider),
    session_db: AsyncSession = Depends(get_session),
) -> Session: ...
# 401 on: missing/malformed header, bad signature/issuer, expired,
# account missing, or account Disabled.

def require_role(*allowed: Role) -> Callable[..., Awaitable[Session]]:
    # resolves get_current_session first (401), then checks role (403).
```

`get_current_session` runs first so an unauthenticated request can only ever
produce 401, never 403 (Requirements 8.1–8.4). `require_role` depends on
`get_current_session`, so the ordering holds structurally.

### Seed admin bootstrap

- **Responsibility:** Idempotently provision the `HL_Admin` seed account from
  config credentials at setup, writing one `AuditLog` entry and never
  duplicating.
- **Location:** `app/services/seed.py`, invoked by a CLI entry
  (`python -m app.cli seed-admin`) and optionally from the startup hook.
- **Behavior:** looks up the configured seed email case-insensitively; if an
  account exists, it is a no-op (no duplicate, no second audit entry —
  Requirement 6.4); otherwise it creates an `Active` `HL_Admin` with a hashed
  password and writes an `AuditLog` account-creation entry whose actor is the
  seed admin itself (Requirements 6.3, 6.5).

### Frontend auth module

- **Responsibility:** Attach the access token to requests to the single public
  API origin, expose session state, guard routes, and react to 401/403.
- **Location:** `frontend/src/lib/api.ts` (axios instance + interceptors),
  `frontend/src/lib/auth/useSession.ts` (TanStack Query hook),
  `frontend/src/components/RouteGuard.tsx`, `frontend/src/pages/SignInPage.tsx`,
  `frontend/src/pages/NotAuthorizedPage.tsx`, routes in `frontend/src/App.tsx`,
  strings in `frontend/src/i18n/{en,ar,he}.json`.
- **Interface (sketch):**

```ts
// lib/api.ts — one axios instance, baseURL = import.meta.env.VITE_API_ORIGIN
// request interceptor: attach Authorization: Bearer <accessToken>
// response interceptor: 401 -> clearSession() + redirect to /sign-in
//                       403 -> surface as NotAuthorized (no clear)

export function useSession(): { session?: Session; signIn; signOut; isLoading }
export function RouteGuard({ roles }: { roles?: Role[] }): JSX.Element // <Outlet/> guard
```

- **Depends on:** TanStack Query, axios, React Router v8 (declarative),
  react-i18next. Amplify UI for Cognito is **not** scaffolded now; it is future
  work tied to the Cognito provider.

## Data Models

All tables live in `identity-service`'s own database/schema, declared on the
existing `Base` in `app/db/base.py`, with one Alembic autogenerated revision per
schema-changing task in `identity-service/alembic/versions/`. Timestamps are
timezone-aware UTC.

```python
class Role(str, enum.Enum):
    HL_ADMIN = "HL_Admin"
    CANDIDATE = "Candidate"
    REFERRER = "Referrer"

class AccountState(str, enum.Enum):
    UNVERIFIED = "Unverified"
    ACTIVE = "Active"
    DISABLED = "Disabled"

# app/models/account.py
class Account(Base):
    id: Mapped[UUID]            # PK, server default uuid4
    email: Mapped[str]         # stored lowercased; UNIQUE index on lower(email)
    email_normalized: Mapped[str]  # lower(email); unique constraint target
    hashed_password: Mapped[str]   # bcrypt; never plaintext, never returned
    role: Mapped[Role]
    account_state: Mapped[AccountState]
    created_at: Mapped[datetime]
    updated_at: Mapped[datetime]
    # Invariant: exactly one role; email unique case-insensitively (R1.4, R6.6).

# app/models/refresh_token.py
class RefreshToken(Base):
    id: Mapped[UUID]
    account_id: Mapped[UUID]       # FK -> account.id
    token_hash: Mapped[str]        # SHA-256 of opaque token; unique
    expires_at: Mapped[datetime]
    revoked_at: Mapped[datetime | None]
    created_at: Mapped[datetime]
    # Usable iff revoked_at is NULL and expires_at > now (R4.1, R4.3, R5.6).

# app/models/verification_token.py
class VerificationToken(Base):
    id: Mapped[UUID]
    account_id: Mapped[UUID]       # FK
    token_hash: Mapped[str]        # unique
    expires_at: Mapped[datetime]
    consumed_at: Mapped[datetime | None]
    created_at: Mapped[datetime]
    # Single-use: valid iff consumed_at IS NULL and not expired (R1.8, R2.*).

# app/models/reset_token.py
class ResetToken(Base):
    id: Mapped[UUID]
    account_id: Mapped[UUID]       # FK
    token_hash: Mapped[str]        # unique
    expires_at: Mapped[datetime]
    consumed_at: Mapped[datetime | None]
    created_at: Mapped[datetime]
    # Single-use: valid iff consumed_at IS NULL and not expired (R5.*).

# app/models/audit_log.py
class AuditLog(Base):
    id: Mapped[UUID]
    actor_account_id: Mapped[UUID | None]  # NULL only for system bootstrap edge
    action: Mapped[str]            # e.g. account.created, account.verified,
                                   # role.changed, state.changed, login.failed
    target_account_id: Mapped[UUID | None]
    before: Mapped[dict | None]    # JSONB; e.g. {"role": "Candidate"}
    after: Mapped[dict | None]     # JSONB; e.g. {"role": "HL_Admin"}
    created_at: Mapped[datetime]
    # Append-only: no update/delete path. Never stores plaintext passwords (R1.7).
```

### Session (in-memory, not a table)

```python
@dataclass(frozen=True)
class Session:
    account_id: UUID
    role: Role
```

Built from verified access-token claims; carried through the service layer for
authorization decisions.

### Role → provider-group mapping

A config-driven dict keeps roles decoupled from any provider's group names, so
substituting a group-based provider (Cognito) is configuration-only
(Requirement 10.6):

```python
# default (local): identity mapping
ROLE_GROUP_MAP = {"HL_Admin": "HL_Admin", "Candidate": "Candidate", "Referrer": "Referrer"}
```

### New configuration keys (documented in `.env.example`)

| Key | Purpose | Local default / placeholder |
|-----|---------|-----------------------------|
| `AUTH_PROVIDER` | selects provider implementation | `local` |
| `AUTH_JWT_SECRET` | HS256 signing secret (local) | non-secret placeholder |
| `AUTH_JWT_ISSUER` | `iss` claim value | `identity-service` |
| `AUTH_ACCESS_TOKEN_TTL_SECONDS` | access-token lifetime | `900` |
| `AUTH_REFRESH_TOKEN_ENABLED` | gate refresh issuance | `true` |
| `AUTH_REFRESH_TOKEN_TTL_SECONDS` | refresh-token lifetime | `1209600` |
| `AUTH_VERIFICATION_TOKEN_TTL_SECONDS` | verification-token lifetime | `86400` |
| `AUTH_RESET_TOKEN_TTL_SECONDS` | reset-token lifetime | `3600` |
| `AUTH_PASSWORD_MIN_LENGTH` | password policy | `12` |
| `SEED_ADMIN_EMAIL` | seed admin credential | non-secret placeholder |
| `SEED_ADMIN_PASSWORD` | seed admin credential | non-secret placeholder |

No key's absence blocks local development: `AUTH_PROVIDER` defaults to `local`,
and no AWS key exists (Requirements 10.7, 10.8).

## Sequence / Data Flow

```mermaid
sequenceDiagram
    participant FE as Frontend
    participant API as Router (+RBAC dep)
    participant SVC as AuthService
    participant P as AuthProvider (local)
    participant DB as identity DB

    FE->>API: POST /auth/login {email,password}
    API->>SVC: authenticate(email,password)
    SVC->>DB: find account by lower(email)
    alt no account / bad password / not Active
        SVC->>DB: AuditLog login.failed
        SVC-->>API: AuthError (uniform)
        API-->>FE: 401 (no account-existence leak)
    else Active + match
        SVC->>P: issue_access_token(sub,role)
        SVC->>DB: store refresh token (if enabled)
        SVC-->>API: Session{access,refresh}
        API-->>FE: 200 {access_token, refresh_token?}
    end

    FE->>API: GET /protected (Bearer access)
    API->>P: verify_access_token
    API->>DB: load account; reject if missing/Disabled (401)
    API->>API: require_role -> 403 if role mismatch
    API->>SVC: handler; visible_accounts() row filter
    API-->>FE: 200 / 403
```


## Correctness Properties

*A property is a characteristic or behavior that should hold true across all
valid executions of a system — essentially, a formal statement about what the
system should do. Properties serve as the bridge between human-readable
specifications and machine-verifiable correctness guarantees.*

The properties below were derived from the acceptance-criteria prework and
consolidated to remove redundancy. They target the service layer, the
`AuthProvider` interface and the token lifecycle — the parts with meaningful
input variation. Frontend route-guard/interceptor behavior, provider-wiring
constraints, and "runs with no AWS" are covered by example, integration and
smoke tests in the Testing Strategy instead, since they do not express a
useful "for all inputs" statement.

### Property 1: Registration creates exactly one Unverified account with the requested role

*For any* syntactically valid email, policy-compliant password, and role in
{`Candidate`, `Referrer`}, registering creates exactly one Account with
Account_State `Unverified` and the requested Role.

**Validates: Requirements 1.1**

### Property 2: Case-insensitive email uniqueness

*For any* registered email and *any* case/normalization variant of that same
email, a second registration is rejected with a conflict and no second Account
is created for that email.

**Validates: Requirements 1.4**

### Property 3: Role values outside the three are always rejected

*For any* role value that is not exactly one of `HL_Admin`, `Candidate`,
`Referrer` (including omitted), every path that assigns a role rejects the
request with a validation error identifying the role field and assigns no role.

**Validates: Requirements 1.3, 6.2**

### Property 4: Invalid emails and non-compliant passwords are rejected with the offending field

*For any* email that is empty, malformed, or longer than 254 characters,
registration fails with a validation error naming the email field; and *for
any* password that is empty or fails the configured policy, registration (and
reset) fails with a validation error naming the password field. No Account is
created and no stored credential is changed.

**Validates: Requirements 1.5, 1.6, 5.5**

### Property 5: Passwords are stored non-reversibly and never exposed

*For any* password, the stored credential is not equal to the plaintext,
`verify_password(plaintext, stored)` is true, `verify_password(other, stored)`
is false for any different password, and no response body or Audit_Log entry
contains the plaintext.

**Validates: Requirements 1.7**

### Property 6: Access-token issue/verify round-trip with configured lifetime and expiry

*For any* Account, an access token issued through the `AuthProvider` verifies
back to claims whose `sub` equals the Account id and whose `role` equals the
Account's Role, with `exp == iat + configured access-token lifetime`; and once
that lifetime has elapsed, verification fails and the request is treated as
unauthenticated.

**Validates: Requirements 3.1, 3.6, 4.4**

### Property 7: Single-use and superseded tokens cannot be reused

*For any* verification or reset token, consuming it once succeeds (when valid)
and every subsequent presentation of the same token — or of a token that was
superseded by a resend — is rejected, leaving the Account state and stored
credential unchanged.

**Validates: Requirements 2.3, 2.4, 2.7, 5.4**

### Property 8: Verification transitions Unverified to Active only while valid

*For any* Account in Account_State `Unverified`, presenting a valid unexpired
Verification_Token sets the state to `Active`; presenting an expired, unknown,
or already-consumed token leaves the state unchanged.

**Validates: Requirements 2.1, 2.2**

### Property 9: Unverified and Disabled accounts cannot log in

*For any* Account whose state is `Unverified` or `Disabled`, a login with
otherwise-correct credentials is denied (Unverified returns a
verification-required result; Disabled is denied).

**Validates: Requirements 2.6, 3.4**

### Property 10: No account-existence disclosure

*For any* email, the failure/acknowledgement responses for registration against
an `HL_Admin` role request, for login (unknown email vs wrong password), and for
password-reset requests (existing vs non-existing email) are indistinguishable
in status and shape, so none reveals whether the email is registered.

**Validates: Requirements 1.2, 3.2, 3.3, 5.2**

### Property 11: Refresh round-trip issues new access tokens until revoked

*For any* Account, while refresh is enabled a valid unexpired Refresh_Token
yields a new access token for that Account without a password; and after logout,
after password reset, or once the Refresh_Token is expired/unknown, refresh is
rejected.

**Validates: Requirements 3.5, 4.1, 4.2, 4.3, 5.6**

### Property 12: Password reset round-trip updates the credential and invalidates the token

*For any* Account, resetting with a valid unexpired Reset_Token and a
policy-compliant new password makes the new password verify against the stored
credential, invalidates the Reset_Token, and lets a subsequent login with the
new password succeed.

**Validates: Requirements 5.1, 5.3**

### Property 13: Seed-admin provisioning is idempotent

*For any* number of seed invocations with the same configured credentials,
exactly one `HL_Admin` seed Account with Account_State `Active` exists
afterwards and exactly one account-creation Audit_Log entry was written for it.

**Validates: Requirements 6.4**

### Property 14: Every account has exactly one valid role

*For any* Account created through any path (registration, admin creation, seed),
its Role is exactly one of the three recognized values.

**Validates: Requirements 6.6**

### Property 15: Admin-only operations are allowed iff the actor is HL_Admin

*For any* actor Session, creating an `HL_Admin` account, changing any Account's
Role, and setting any Account's Account_State succeed when the actor's Role is
`HL_Admin` and are rejected with a forbidden result (leaving role/state
unchanged) when it is not.

**Validates: Requirements 7.1, 7.2, 7.3, 7.4**

### Property 16: Authentication is evaluated before authorization

*For any* Protected_Endpoint, a request that is missing an access token, or
presents an expired/malformed/bad-signature/bad-issuer token, or references a
missing or `Disabled` account, receives HTTP 401 (never 403) and the endpoint's
protected logic does not run.

**Validates: Requirements 8.1, 8.2, 8.3, 8.4**

### Property 17: RBAC allows a request iff the session role is permitted

*For any* Protected_Endpoint and valid access token, the request proceeds when
the Session Role is among the endpoint's permitted roles and is rejected with
HTTP 403 (protected logic not run) otherwise.

**Validates: Requirements 8.5, 8.6**

### Property 18: Row-level ownership rule

*For any* set of Account-scoped records, a query by an `HL_Admin` Session
returns all matching records regardless of owner, while a query by a non-admin
Session returns exactly the records owned by that Session's Account and excludes
every record owned by another Account — enforced in the service layer
independently of the router check.

**Validates: Requirements 8.7, 8.8**

### Property 19: Every state and role transition produces an audit entry

*For any* account creation, email verification, role change, account-state
change, seed provisioning, or failed login, exactly one append-only Audit_Log
entry is written capturing the acting actor, the transition (with previous/new
values where applicable), and a timestamp, and that entry never contains a
plaintext password.

**Validates: Requirements 1.9, 2.5, 3.7, 6.5, 7.5, 7.6**

### Property 20: Role-to-group mapping is a bijection stable under provider swap

*For any* Role, `group_to_role(role_to_group(role))` equals the original Role
under the configured mapping, so substituting a group-based provider is
configuration-only and leaves Role definitions and authorization logic
unchanged.

**Validates: Requirements 10.6**

### Property 21: Provider implementations satisfy the same interface contract

*For any* operation defined by the `AuthProvider` interface, every registered
implementation (currently `LocalAuthProvider`) produces the same observable
contract behavior, so changing the configured provider and restarting routes
operations to the new implementation without altering authorization logic or
endpoint contracts.

**Validates: Requirements 10.5**

## Error Handling

All API errors share one envelope so the frontend can branch consistently:

```json
{ "error": { "code": "string", "message": "i18n-safe string", "field": "optional" } }
```

- **401 vs 403.** 401 means "not authenticated" (no/invalid/expired token,
  unknown or `Disabled` account); 403 means "authenticated but not permitted"
  (role mismatch). The two are always distinguishable by status code.
- **Authentication before authorization.** `require_role` depends on
  `get_current_session`; the session is resolved (and 401 raised) before any
  role comparison, so an unauthenticated request can never surface as 403
  (Requirement 8.4).
- **Non-disclosure.** Registration (HL_Admin request), login, and reset return
  uniform results that never reveal whether an email exists.

| Situation | Detection | Response | Requirement |
|-----------|-----------|----------|-------------|
| Registration requests `HL_Admin` role | service check on requested role | 403 forbidden, no account, body does not disclose email existence | 1.2 |
| Invalid/omitted role | schema + service validation | 422 validation error, `field: role` | 1.3, 6.2 |
| Duplicate email (case-insensitive) | unique index on `email_normalized` | 409 conflict, no second account | 1.4 |
| Invalid/empty/too-long email | schema validation (`EmailStr`, length) | 422 validation error, `field: email` | 1.5 |
| Password fails policy / empty | password-policy check | 422 validation error, `field: password` | 1.6, 5.5 |
| Verification token expired | `expires_at <= now` | 400/410 rejected, state unchanged | 2.2 |
| Verification token unknown/consumed | hash lookup / `consumed_at` set | 400/410 rejected, state unchanged | 2.3, 2.4 |
| Login: unknown email | account lookup miss | 401 uniform auth failure (no disclosure) | 3.2 |
| Login: wrong password | `verify_password` false | 401 uniform auth failure (no disclosure) | 3.3 |
| Login: Unverified account | state check | 401/403 with verification-required indication | 2.6 |
| Login: Disabled account | state check | 401 denied | 3.4 |
| Refresh token expired/unknown/revoked | hash lookup + `expires_at`/`revoked_at` | 401 auth failure | 4.2, 4.3 |
| Access token expired/malformed/bad sig/issuer/missing account | provider `verify_access_token` + account load | 401, logic not run, distinct from 403 | 8.2 |
| Valid token, account Disabled | account state check in dependency | 401, logic not run | 8.3 |
| Protected endpoint, no token | missing `Authorization` header | 401, logic not run | 8.1 |
| Valid token, role not permitted | `require_role` mismatch | 403, logic not run | 8.6 |
| Reset request, unknown email | account lookup miss | 200 same acknowledgement as match | 5.2 |
| Reset token expired/unknown/consumed | hash lookup + markers | 400/410 rejected, credential unchanged | 5.4 |
| Non-admin attempts admin op | service-layer actor-role check (+ router dep) | 403, role/state unchanged | 7.2, 7.4 |
| Invalid/absent-invalid `AUTH_PROVIDER` | startup factory validation | process fails to start, error names the config key | 10.4 |

The frontend maps 401 → clear session + redirect to sign-in, and 403 →
not-authorized view without clearing the session (Requirements 9.3, 9.4).

## Testing Strategy

Per-service commands (run from
`backend/services/identity-service/`): `uv run ruff check .`,
`uv run ruff format --check .`, `uv run mypy .`, `uv run pytest`. Frontend
(from `frontend/`): `npm run lint && npm run format:check && npm run typecheck
&& npm run test && npm run build`.

**Unit tests (no database).**
- `AuthProvider`/`LocalAuthProvider`: password hashing (non-reversible, verify
  true/false), JWT issue/verify round-trip, claim contents, lifetime/expiry
  behavior, role↔group bijection, invalid-token rejection.
- Opaque token helpers: generation, hashing, single-use/expiry/revocation
  logic with an injected clock.
- RBAC: `get_current_session` outcomes and `require_role` allow/deny decisions
  using a fake provider and in-memory accounts (no DB).
- Password-policy and email validation.

**Property-based tests.** The library is **Hypothesis** (MPL-2.0, permissive).
Properties above are implemented one property-based test each, each configured
to run **at least 100 iterations** (`@settings(max_examples=100)`), using an
injected clock and (for DB-touching invariants) a transactional test database
so they are marked `integration` and skipped when `DATABASE_URL` is unset. Each
test carries a comment tag of the form
`# Feature: auth-and-roles, Property {n}: {property text}`. Pure properties
(5, 6, 7, 10, 14, 15, 17, 20, 21) run without a database; invariants that span
persistence (1, 2, 8, 9, 11, 12, 13, 16, 18, 19) run as marked integration
property tests.

**Integration tests (marked `integration`, skipped when `DATABASE_URL` unset),
following the existing `requires_db` pattern in `tests/conftest.py`.**
- End-to-end flows against the ASGI app via `httpx.AsyncClient`: register →
  verify → login → refresh → logout → reset, plus resend-verification and
  admin role/state administration.
- Endpoint RBAC: 401 vs 403 matrix across protected endpoints and roles,
  including the authentication-before-authorization ordering.
- Seed-admin idempotence against a real database.
- Local provider performs all operations in-process (Requirement 10.3): flows
  pass with no AWS environment present.

**Example / component tests (frontend, Vitest + Testing Library).** Route
guards (unauthenticated redirect, disallowed-role not-authorized view), axios
interceptors (attach token, 401 clears + redirects, 403 shows not-authorized
without clearing), single public API origin wiring, logout clearing session.
All user-facing strings go through i18n keys present in `en.json`, `ar.json`
and `he.json`, and layouts are verified under RTL (`dir="rtl"`).

**Smoke / structural tests.** Every `AUTH_*`/`SEED_*` key is documented in
`.env.example` with a non-secret placeholder and no secret is committed
(Requirement 10.8); no provider SDK is imported outside
`app/services/auth_provider/` (Requirement 10.1); `build_auth_provider` returns
a single instance for the process and fails fast on an invalid value
(Requirements 10.2, 10.4); the `Role` enum equals exactly the three values
(Requirement 6.1).

**No AWS present.** The entire auth/authz suite — unit, property and
integration — runs and passes against the local provider with no AWS
credentials or AWS environment configured (Requirements 10.7, 10.9), matching
the roadmap's local-first strategy. No AWS resource, Cognito pool, Terraform,
ECS, S3 or SQS is created or contacted by any test.

## Requirements Traceability

| Requirement | Design element(s) |
|-------------|-------------------|
| 1.1 | AuthService.register; Account model; Property 1 |
| 1.2 | register (HL_Admin rejection, non-disclosure); Error Handling; Property 10 |
| 1.3 | Request schema + role validation; Property 3 |
| 1.4 | `email_normalized` unique index; register; Property 2 |
| 1.5 | `EmailStr` + length validation; Property 4 |
| 1.6 | Password-policy check; Property 4 |
| 1.7 | LocalAuthProvider.hash_password; Account.hashed_password; AuditLog excludes plaintext; Property 5 |
| 1.8 | TokenService.issue_verification_token; VerificationToken model; Property 7/8 |
| 1.9 | AuditService on register; Property 19 |
| 2.1 | AuthService.verify_email; Property 8 |
| 2.2 | VerificationToken.expires_at; verify_email; Property 8 |
| 2.3 | consume_verification_token (unknown/consumed); Property 7 |
| 2.4 | consume_verification_token single-use; Property 7 |
| 2.5 | AuditService on verify; Property 19 |
| 2.6 | authenticate state check; Property 9 |
| 2.7 | issue_verification_token invalidates prior; Property 7 |
| 3.1 | authenticate; AuthProvider.issue_access_token; Property 6 |
| 3.2, 3.3 | authenticate uniform failure; Property 10 |
| 3.4 | authenticate Disabled check; Property 9 |
| 3.5 | TokenService.issue_refresh_token gated by `refresh_token_enabled`; Property 11 |
| 3.6 | access-token TTL config; Property 6 |
| 3.7 | AuditService login.failed; Property 19 |
| 4.1 | TokenService.rotate_refresh_token; Property 11 |
| 4.2 | rotate_refresh_token rejection; Property 11 |
| 4.3 | logout → revoke_refresh_tokens; Property 11 |
| 4.4 | AuthProvider.verify_access_token expiry; Property 6 |
| 4.5 | Frontend useSession.signOut; frontend example test |
| 5.1 | AuthService.request_password_reset; ResetToken model; Property 12 |
| 5.2 | request_password_reset uniform ack; Property 10 |
| 5.3 | reset_password; consume_reset_token; Property 12 |
| 5.4 | consume_reset_token rejection; Property 7 |
| 5.5 | Password-policy check on reset; Property 4 |
| 5.6 | reset_password → revoke_refresh_tokens; Property 11 |
| 6.1 | Role enum; structural test |
| 6.2 | Role validation on assignment; Property 3 |
| 6.3 | seed.py bootstrap; seed example test |
| 6.4 | seed.py idempotence; Property 13 |
| 6.5 | AuditService on seed; Property 19; seed example test |
| 6.6 | Account.role NOT NULL enum; Property 14 |
| 7.1 | admin_create_account; Property 15 |
| 7.2 | admin_create_account actor check + require_role; Property 15 |
| 7.3 | change_role; Property 15 |
| 7.4 | change_role actor check + require_role; Property 15 |
| 7.5 | AuditService role.changed (before/after); Property 19 |
| 7.6 | AuditService state.changed; Property 19 |
| 8.1 | get_current_session (missing token → 401); Property 16 |
| 8.2 | get_current_session (invalid token → 401, distinct from 403); Property 16 |
| 8.3 | get_current_session Disabled → 401; Property 16 |
| 8.4 | require_role depends on get_current_session (auth before authz); Property 16 |
| 8.5, 8.6 | require_role allow/deny; Property 17 |
| 8.7, 8.8 | AccountService.visible_accounts row rule; Property 18 |
| 8.9 | require_role (router) + visible_accounts (service) on every protected endpoint; wiring example test |
| 9.1 | RouteGuard unauthenticated redirect; frontend example test |
| 9.2 | RouteGuard role check / NotAuthorizedPage; frontend example test |
| 9.3 | axios 401 interceptor (clear + redirect); frontend example test |
| 9.4 | axios 403 interceptor (not-authorized, no clear); frontend example test |
| 9.5 | lib/api.ts single `VITE_API_ORIGIN` baseURL; frontend example test |
| 9.6 | axios request interceptor attaches token; frontend example test |
| 10.1 | AuthProvider interface; no SDK outside auth_provider/; structural test |
| 10.2 | build_auth_provider single instance at startup; example test |
| 10.3 | LocalAuthProvider in-process; integration (no-network) test |
| 10.4 | build_auth_provider fail-fast naming the key; example test |
| 10.5 | AuthProvider contract suite across implementations; Property 21 |
| 10.6 | ROLE_GROUP_MAP role↔group bijection; Property 20 |
| 10.7 | `local` default, no AWS key; full suite with no AWS; integration/smoke |
| 10.8 | `.env.example` keys, no committed secrets; smoke test |
| 10.9 | full auth/authz suite passes with no AWS env; integration |
