# Requirements Document

**Status:** approved (2026-10-17)

## Introduction

This feature establishes authentication and authorization for Hasoub Talent
Bridge across the three current platform roles: HL Admin, Candidate and
Referrer. It covers account creation (registration with email verification),
login, logout, session behavior, password reset, role assignment, and
role-based access control (RBAC) enforced on the backend and reflected in the
frontend.

The owning backend service is `identity-service`, which is the source of truth
for application user identity, account metadata and roles, and which integrates
with an authentication provider. Per the roadmap's local-first delivery
strategy, authentication is built against a **local auth provider** selected by
configuration and reached through a narrow Auth Identity Provider interface. The
same business logic must remain compatible with an AWS Cognito user pool (with
groups mapped to roles) and Amplify UI being wired in later as the cloud
implementation during `infra-baseline` (spec 12) — switching between
implementations is a configuration change, not a change to business logic.

Authorization is enforced server-side in every case; the frontend route guards
are a usability aid, never the security boundary. Every account-state and
role-state transition is recorded with the acting actor and a timestamp.

### Scope boundaries

In scope:

- Registration, email verification, login, logout and session behavior for the
  three roles, using email and password.
- `identity-service` responsibilities: user identity integration, account
  metadata, roles, and auth-provider integration behind the Auth Identity
  Provider interface.
- Three role groups, a seed admin created at system setup, role assignment, and
  server-side RBAC.
- Protected backend endpoints (RBAC as a router dependency plus a service-layer
  row-level rule) and protected frontend routes (route guards) via a single
  public API origin.
- Unauthenticated (401) and forbidden (403) access handling.
- Password reset.
- A local auth-provider implementation for development (local token issuance
  and verification), behind a configurable interface, architected to remain
  compatible with Cognito + Amplify as a later cloud implementation.

Out of scope (explicitly deferred or owned elsewhere):

- **AWS infrastructure is deferred.** This spec does NOT provision or require
  Cognito, Terraform, ECS, S3, SQS, CloudFront or any AWS resource. The Cognito
  user pool with role groups and Amplify UI are the future cloud implementation
  of the Auth Identity Provider interface, wired in during `infra-baseline`
  (spec 12), not here. Requirements express only observable, configurable
  behavior so the local implementation can be swapped for the cloud one by
  configuration.
- **Product-domain functionality is excluded.** No candidate, job, application,
  matching, scheduling, notes, timeline or threads behavior is specified here.
- **Candidate self-registration business flow and lifecycle** (review queue,
  decline with message, cooling period, lifecycle state machine) belong to
  `candidate-registration-and-review` (spec 2). This spec covers only the
  auth-account creation and role-assignment aspects of a candidate account, not
  the candidate review or lifecycle process.
- **Referrer approval/verification business flow** belongs to
  `referrers-and-jobs` (spec 7). Only the auth-account and role-assignment
  aspects of a referrer account are in scope here.
- Transactional email delivery mechanics are owned by `transactional-email`
  (spec 3); this spec specifies only that verification and reset messages are
  issued and what they must enable, behind the same local-first interface
  philosophy.

## Glossary

- **Platform**: The Hasoub Talent Bridge system as a whole.
- **Identity_Service**: The `identity-service` backend application; the source
  of truth for user identity, account metadata and roles, and the owner of the
  Auth Identity Provider integration.
- **Frontend**: The React single-page application that talks to the Platform
  through a single public API origin.
- **Auth_Provider**: The authentication provider reached through the Auth
  Identity Provider interface. A local implementation is used in development;
  an AWS Cognito implementation is the future cloud implementation.
- **Auth_Provider_Interface**: The narrow, configuration-selected interface
  through which the Identity_Service performs account creation, credential
  verification, token issuance, token verification and password-reset
  operations, independent of whether the local or cloud Auth_Provider is active.
- **Role**: One of exactly three values: `HL_Admin`, `Candidate`, `Referrer`.
- **HL_Admin**: A Hasoub staff account with administrative privileges.
- **Candidate**: A community member account seeking a tech job.
- **Referrer**: A senior-engineer account able to post referral jobs.
- **Seed_Admin**: The initial `HL_Admin` account provisioned at system setup.
- **Account**: A Platform user record owning identity, credentials reference,
  account metadata, role and account state.
- **Account_State**: The lifecycle state of an Account for authentication
  purposes: one of `Unverified`, `Active`, `Disabled`.
- **Session**: An authenticated context established after login, represented by
  an Access_Token (and a Refresh_Token where configured).
- **Access_Token**: A short-lived credential proving an authenticated Session
  and carrying the Account identifier and Role.
- **Refresh_Token**: A longer-lived credential used to obtain a new
  Access_Token without re-entering credentials.
- **Verification_Token**: A single-use, time-limited token that confirms
  ownership of an email address.
- **Reset_Token**: A single-use, time-limited token that authorizes setting a
  new password.
- **Audit_Log**: The append-only record of account-state and role-state
  transitions, each entry carrying the acting actor identifier and a timestamp.
- **Protected_Endpoint**: A backend API endpoint that requires a valid Session
  and may additionally require a specific Role.
- **Protected_Route**: A Frontend route that requires an authenticated Session
  and may additionally require a specific Role to render.

## Requirements

### Requirement 1: Email-and-password registration

**User Story:** As a prospective Candidate or Referrer, I want to register with
my email and a password, so that I can create an account on the Platform.

#### Acceptance Criteria

1. WHEN a registration request is submitted with a syntactically valid email address, a password meeting the configured password policy, and a requested Role of `Candidate` or `Referrer`, THE Identity_Service SHALL create exactly one Account with Account_State `Unverified` and the requested Role.
2. IF a registration request specifies a Role of `HL_Admin`, THEN THE Identity_Service SHALL reject the request with a forbidden result, SHALL NOT create an Account, and the response SHALL NOT disclose whether the submitted email is already registered.
3. IF a registration request specifies a Role value that is not one of `HL_Admin`, `Candidate` or `Referrer`, or omits the Role, THEN THE Identity_Service SHALL reject the request with a validation error identifying the role field and SHALL NOT create an Account.
4. IF a registration request specifies an email address that already belongs to an existing Account, compared case-insensitively on the full email address, THEN THE Identity_Service SHALL reject the request with a conflict result and SHALL NOT create a second Account for that email address.
5. IF a registration request contains an email address that is not a syntactically valid email, or is empty, or exceeds 254 characters, THEN THE Identity_Service SHALL reject the request with a validation error identifying the email field and SHALL NOT create an Account.
6. IF a registration request contains a password that does not meet the configured password policy, or is empty, THEN THE Identity_Service SHALL reject the request with a validation error identifying the password field and SHALL NOT create an Account.
7. WHEN an Account is created by registration, THE Identity_Service SHALL store only a non-reversible transformation of the password and SHALL NOT store or return the password in plaintext in any response or Audit_Log entry.
8. WHEN an Account is created by registration, THE Identity_Service SHALL issue a single-use Verification_Token for the Account's email address whose validity is set to the configured verification-token lifetime, after which the token SHALL be treated as expired.
9. WHEN an Account is created by registration, THE Identity_Service SHALL record an entry in the Audit_Log capturing the account-creation transition, the acting actor identifier, and the timestamp, WHERE the acting actor for self-registration is the created Account itself.

### Requirement 2: Email verification

**User Story:** As a newly registered user, I want to verify my email address,
so that my account becomes active and I can sign in.

#### Acceptance Criteria

1. WHEN a valid, unexpired Verification_Token is presented for an Account in Account_State `Unverified`, THE Identity_Service SHALL set that Account's Account_State to `Active`.
2. IF a presented Verification_Token is expired, THEN THE Identity_Service SHALL reject the verification request and SHALL leave the Account's Account_State unchanged.
3. IF a presented Verification_Token is unrecognized or already consumed, THEN THE Identity_Service SHALL reject the verification request and SHALL leave the Account's Account_State unchanged.
4. WHEN a Verification_Token is successfully consumed, THE Identity_Service SHALL invalidate that Verification_Token so it cannot be reused.
5. WHEN an Account transitions to Account_State `Active` through verification, THE Identity_Service SHALL record an entry in the Audit_Log capturing the state transition, the acting actor and the timestamp.
6. WHILE an Account is in Account_State `Unverified`, THE Identity_Service SHALL deny login for that Account and SHALL return a result indicating that verification is required.
7. WHEN a resend-verification request is submitted for an Account in Account_State `Unverified`, THE Identity_Service SHALL issue a new Verification_Token and SHALL invalidate any previously issued, unconsumed Verification_Token for that Account.

### Requirement 3: Login and session establishment

**User Story:** As a registered user, I want to log in with my email and
password, so that I can access the features permitted to my role.

#### Acceptance Criteria

1. WHEN a login request presents an email and password matching an Account in Account_State `Active`, THE Identity_Service SHALL establish a Session and SHALL return an Access_Token that carries the Account identifier and the Account's Role.
2. IF a login request presents an email with no matching Account, THEN THE Identity_Service SHALL reject the request with an authentication-failure result that does not disclose whether the email is registered.
3. IF a login request presents a password that does not match the stored credential for the email, THEN THE Identity_Service SHALL reject the request with an authentication-failure result that does not disclose whether the email is registered.
4. WHILE an Account is in Account_State `Disabled`, THE Identity_Service SHALL deny login for that Account.
5. WHERE Refresh_Token issuance is enabled by configuration, THE Identity_Service SHALL issue a Refresh_Token alongside the Access_Token at login.
6. WHEN an Access_Token is issued, THE Identity_Service SHALL set its validity to the configured access-token lifetime.
7. WHEN a login attempt fails authentication, THE Identity_Service SHALL record the failed attempt with the submitted email reference, the acting source and the timestamp.

### Requirement 4: Session refresh and logout

**User Story:** As a logged-in user, I want my session to refresh and to be
able to log out, so that I stay signed in while active and can end my session
deliberately.

#### Acceptance Criteria

1. WHERE Refresh_Token issuance is enabled, WHEN a valid, unexpired Refresh_Token is presented, THE Identity_Service SHALL issue a new Access_Token for the associated Account without requiring the password.
2. IF a presented Refresh_Token is expired or unrecognized, THEN THE Identity_Service SHALL reject the refresh request with an authentication-failure result.
3. WHEN a logout request is submitted for an active Session, THE Identity_Service SHALL end that Session such that the associated Refresh_Token can no longer be used to obtain a new Access_Token.
4. WHEN an Access_Token is presented after its configured lifetime has elapsed, THE Identity_Service SHALL treat the request as unauthenticated.
5. WHEN a logout completes, THE Frontend SHALL clear the stored Session credentials and SHALL present the Platform in an unauthenticated state.

### Requirement 5: Password reset

**User Story:** As a user who forgot my password, I want to reset it by email,
so that I can regain access to my account.

#### Acceptance Criteria

1. WHEN a password-reset request is submitted for an email address matching an existing Account, THE Identity_Service SHALL issue a single-use, time-limited Reset_Token for that Account.
2. WHEN a password-reset request is submitted for an email address with no matching Account, THE Identity_Service SHALL return the same acknowledgement result as for a matching Account so that registration status is not disclosed.
3. WHEN a valid, unexpired Reset_Token is presented together with a new password that meets the configured password policy, THE Identity_Service SHALL update the Account's stored credential to the new password and SHALL invalidate the Reset_Token.
4. IF a presented Reset_Token is expired, unrecognized or already consumed, THEN THE Identity_Service SHALL reject the reset request and SHALL leave the stored credential unchanged.
5. IF the new password supplied with a valid Reset_Token does not meet the configured password policy, THEN THE Identity_Service SHALL reject the reset request with a validation error identifying the password field and SHALL leave the stored credential unchanged.
6. WHEN a password is successfully reset, THE Identity_Service SHALL invalidate existing Refresh_Tokens for that Account so that previously established Sessions cannot be refreshed.

### Requirement 6: Three roles and seed admin

**User Story:** As HasoubLabs, I want exactly three roles and an initial admin
provisioned at setup, so that administration can begin and no undefined roles
exist.

#### Acceptance Criteria

1. THE Identity_Service SHALL recognize exactly three Roles: `HL_Admin`, `Candidate` and `Referrer`.
2. IF a request attempts to assign a Role value other than `HL_Admin`, `Candidate` or `Referrer`, THEN THE Identity_Service SHALL reject the request.
3. WHEN the Platform is initialized at setup, THE Identity_Service SHALL provision a Seed_Admin Account with Role `HL_Admin` and Account_State `Active` using credentials supplied through configuration.
4. WHEN a Seed_Admin Account already exists at initialization, THE Identity_Service SHALL NOT create a duplicate Seed_Admin Account.
5. WHEN a Seed_Admin Account is provisioned, THE Identity_Service SHALL record an entry in the Audit_Log capturing the account creation, the acting actor and the timestamp.
6. THE Identity_Service SHALL assign every Account exactly one Role.

### Requirement 7: Role assignment and administration

**User Story:** As an HL Admin, I want to create admin accounts and change an
account's role, so that the team and user roles stay correct.

#### Acceptance Criteria

1. WHEN an `HL_Admin` submits a request to create an Account with Role `HL_Admin`, THE Identity_Service SHALL create the Account with Role `HL_Admin`.
2. IF a request to create an `HL_Admin` Account is made by an actor whose Session Role is not `HL_Admin`, THEN THE Identity_Service SHALL deny the request with a forbidden result.
3. WHEN an `HL_Admin` submits a request to change an Account's Role to a value among the three recognized Roles, THE Identity_Service SHALL update that Account's Role to the requested value.
4. IF an actor whose Session Role is not `HL_Admin` submits a request to change any Account's Role, THEN THE Identity_Service SHALL deny the request with a forbidden result and SHALL leave the Role unchanged.
5. WHEN an Account's Role is changed, THE Identity_Service SHALL record an entry in the Audit_Log capturing the previous Role, the new Role, the acting actor and the timestamp.
6. WHEN an `HL_Admin` sets an Account's Account_State to `Disabled` or `Active`, THE Identity_Service SHALL record an entry in the Audit_Log capturing the state transition, the acting actor and the timestamp.

### Requirement 8: Server-side authorization on protected endpoints

**User Story:** As HasoubLabs, I want every protected endpoint to enforce
authentication and role authorization on the server, so that access rules
cannot be bypassed from the client.

#### Acceptance Criteria

1. WHEN a request to a Protected_Endpoint presents no Access_Token, THE Identity_Service SHALL reject the request with an unauthenticated (HTTP 401) result and SHALL NOT execute the endpoint's protected logic.
2. IF a request to a Protected_Endpoint presents an Access_Token that is expired, syntactically malformed, fails signature or issuer verification through the Auth_Provider_Interface, or references an Account that does not exist, THEN THE Identity_Service SHALL reject the request with an unauthenticated (HTTP 401) result, SHALL NOT execute the endpoint's protected logic, and SHALL return an error indication distinguishable from a forbidden (HTTP 403) result.
3. IF a request to a Protected_Endpoint presents an Access_Token that is otherwise valid but whose Account is in Account_State `Disabled`, THEN THE Identity_Service SHALL reject the request with an unauthenticated (HTTP 401) result and SHALL NOT execute the endpoint's protected logic.
4. THE Identity_Service SHALL evaluate the authentication check before the Role authorization check for every Protected_Endpoint, so that a request lacking a valid Session receives an unauthenticated (HTTP 401) result rather than a forbidden (HTTP 403) result.
5. WHEN a request presents a valid Access_Token to a Protected_Endpoint whose required Role matches the Session Role, THE Identity_Service SHALL allow the request to proceed.
6. IF a request presents a valid Access_Token to a Protected_Endpoint whose required Role does not match the Session Role, THEN THE Identity_Service SHALL reject the request with a forbidden (HTTP 403) result and SHALL NOT execute the endpoint's protected logic.
7. WHERE an endpoint returns records scoped to a specific Account, WHILE the Session Role is `HL_Admin`, THE Identity_Service SHALL return all records matching the request regardless of owning Account.
8. WHERE an endpoint returns records scoped to a specific Account, WHILE the Session Role is not `HL_Admin`, THE Identity_Service SHALL apply a row-level authorization rule in the service layer that returns only records owned by the Session's Account and excludes all records owned by any other Account, independently of whether the router-level Role check passed.
9. THE Identity_Service SHALL enforce the Role check as a router-level dependency and the row-level rule in the service layer for every Protected_Endpoint, independently of any Frontend enforcement.

### Requirement 9: Protected frontend routes and single API origin

**User Story:** As a user, I want the app to guide me to sign in and only show
me pages I'm allowed to see, so that navigation reflects my access.

#### Acceptance Criteria

1. WHILE no authenticated Session exists, WHEN a user navigates to a Protected_Route, THE Frontend SHALL redirect the user to the sign-in view.
2. WHILE an authenticated Session exists whose Role is not permitted for a Protected_Route, WHEN the user navigates to that route, THE Frontend SHALL present a not-authorized view and SHALL NOT render the route's protected content.
3. WHEN the Frontend receives an unauthenticated (HTTP 401) result from the Platform, THE Frontend SHALL clear the stored Session and SHALL redirect the user to the sign-in view.
4. WHEN the Frontend receives a forbidden (HTTP 403) result from the Platform, THE Frontend SHALL present a not-authorized view without clearing the Session.
5. THE Frontend SHALL send all Platform requests to a single public API origin and SHALL NOT reference any internal service address.
6. WHEN the Frontend holds an Access_Token, THE Frontend SHALL attach that Access_Token to Platform requests as the authentication credential.

### Requirement 10: Configurable auth provider with local and cloud implementations

**User Story:** As an engineer, I want authentication to run against a local
provider in development and remain swappable for the cloud provider later, so
that the team builds and tests locally now and deploys to AWS later without
rewriting business logic.

#### Acceptance Criteria

1. THE Identity_Service SHALL perform account creation, credential verification, token issuance, token verification and password-reset operations exclusively through the Auth_Provider_Interface, and SHALL contain no direct call to any specific provider SDK or endpoint in its API or service layers.
2. WHERE the active Auth_Provider is selected by a single configuration value resolved at startup, THE Identity_Service SHALL instantiate exactly one Auth_Provider implementation for the process lifetime.
3. WHERE the configuration value selects the local Auth_Provider, THE Identity_Service SHALL perform all account creation, credential verification, local Access_Token issuance, token verification and password-reset operations entirely in-process without opening any network connection to an AWS endpoint.
4. IF the configuration value selecting the active Auth_Provider is absent or does not match a known implementation, THEN THE Identity_Service SHALL fail to start and SHALL emit a startup error identifying the missing or invalid configuration value, leaving no Auth_Provider_Interface operation reachable.
5. WHEN the configured Auth_Provider value is changed to any other known implementation and the service is restarted, THE Identity_Service SHALL route all Auth_Provider_Interface operations to the newly configured implementation while every authorization business-logic code path, Role check and endpoint contract remains unchanged.
6. THE Identity_Service SHALL represent each Role as mapping to exactly one Auth_Provider group identifier, such that substituting a provider that offers role groups (such as a Cognito user pool) requires only configuration and no change to Role definitions or authorization logic.
7. THE Identity_Service SHALL NOT require, provision, create, or open a connection to any AWS resource to satisfy any requirement in this spec, and SHALL expose no configuration key whose absence blocks local development.
8. THE Identity_Service SHALL obtain all Auth_Provider credentials and settings from environment variables, each documented with a non-secret placeholder in the service's `.env.example`, with no secret value committed to the repository.
9. WHEN the automated authentication and authorization test suite runs with no AWS credentials or AWS environment configuration present, THE tests SHALL exercise the Auth_Provider_Interface against the local implementation and SHALL complete with a pass result.
