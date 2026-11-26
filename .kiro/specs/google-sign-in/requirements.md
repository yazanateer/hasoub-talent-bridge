# Requirements Document

**Status:** approved (2026-11-26)

## Introduction

Today every user of Hasoub Talent Bridge signs up with an email address and a password, then
waits for a verification email before they can sign in. Many Candidates and Referrers already
have a Google account, and the verification step is where people get stuck.

This feature adds "Sign in with Google" next to email and password. A person can sign up or
sign in with their Google account; Google proves that they own the email address, so no
verification email is needed. Everything after sign-in stays as it is: the Role comes from the
Platform, never from Google; a new Candidate still fills in the registration form and waits for
HasoubLabs' review; a new Referrer still waits for approval; an HL_Admin account is never created
this way.

It asks Google only for who the person is (an account identifier, the email address, whether
Google verified it, and the name). It never asks for access to Gmail, contacts, calendar, files
or any other Google data, and keeps no Google access after sign-in.

### Scope boundaries

In scope:

- A "Sign in with Google" control on the sign-in and sign-up pages.
- Signing in to an existing Account with Google, and linking Google to it.
- Creating a Candidate or Referrer Account with Google.
- Password and Google side by side on one Account.
- Failure handling, privacy limits, and a local implementation that needs no Google account.

Out of scope: see the end of this document.

### Dependencies and sequencing

Extends `auth-and-roles` (1): the Account, Role, Account_State, Session and Audit_Log defined
there are used unchanged, and the new identity source sits behind the same
Auth_Provider_Interface. Uses the sign-in and sign-up pages of
`ui-integration-and-demo-readiness` (10a). The onboarding after sign-up is the one of
`candidate-registration-and-review` (2) and `referrers-and-jobs` (7), unchanged. It is slice
11e in `docs/roadmap.md`. Locally it runs against a local fake Google provider; with real Google
credentials it also runs on the local Frontend address. In the cloud, the Cognito user pool's
Google federation is wired in during `infra-baseline` (12) as a configuration change.

## Glossary

- **Platform**: Hasoub Talent Bridge, its services and its Frontend.
- **Identity_Service**: The `identity-service` backend, as in `auth-and-roles`.
- **Frontend**: The React single-page application.
- **Account, Role, Account_State, Session, Access_Token, Refresh_Token, Audit_Log,
  Auth_Provider_Interface**: As defined in `auth-and-roles`.
- **Google_Sign_In**: The feature this document describes.
- **Google_Identity**: What Google returns about a person after they agree: a stable Google
  account identifier, an email address, whether Google has verified that email, and a display
  name.
- **Verified_Google_Email**: The email of a Google_Identity that Google reports as verified.
- **Linked_Identity**: The record that ties one Google account identifier to one Account.
- **Google_Attempt**: One sign-in with Google, from the moment the Frontend sends the person to
  Google until the Platform accepts or refuses what Google returns.
- **Sign_Up_Role**: The Role a person chose on a sign-up page, `Candidate` or `Referrer`.

## Requirements

### Requirement 1: Offer sign-in with Google

**User Story:** As a Candidate or Referrer, I want a "Sign in with Google" button, so that I can
start without making up and remembering another password.

#### Acceptance Criteria

1. WHERE Google_Sign_In is enabled by configuration, THE Frontend SHALL show a "Sign in with
   Google" control on the sign-in page.
2. WHERE Google_Sign_In is enabled by configuration, THE Frontend SHALL show a "Sign up with
   Google" control on the sign-up page, for both the Candidate and the Referrer Role.
   (Reworded during design: the Platform has one sign-up page with a Role field.)
3. WHERE Google_Sign_In is not enabled, THE Frontend SHALL not show any Google control.
4. WHERE Google_Sign_In is not enabled, THE Platform SHALL keep email-and-password sign-up and
   sign-in working as before.
5. THE Frontend SHALL keep the email-and-password form on every page where it shows a Google
   control.
6. THE Google control SHALL follow Google's published branding rules for sign-in buttons.
7. THE Google control SHALL be reachable and operable by keyboard and SHALL have an accessible
   name in the selected language.

### Requirement 2: Sign in to an existing Account

**User Story:** As someone who already has an Account, I want to sign in with Google, so that I
get into my own Account with my own Role.

#### Acceptance Criteria

1. WHEN a Google_Attempt returns a Google_Identity whose account identifier has a
   Linked_Identity, THE Identity_Service SHALL establish a Session for the linked Account.
2. THE Identity_Service SHALL give a Session established through Google_Sign_In the Account's
   own Role, the configured token lifetimes, refresh and logout exactly as for a password
   sign-in.
3. WHEN a Google_Attempt returns a Verified_Google_Email equal, compared case-insensitively, to
   the email of an Account in Account_State `Active` that has no Linked_Identity, THE
   Identity_Service SHALL create a Linked_Identity for that Account.
4. WHEN the Identity_Service creates a Linked_Identity for an existing Account, THE
   Identity_Service SHALL establish a Session for that Account.
5. WHEN the Identity_Service links Google to an existing Account, THE Platform SHALL send that
   Account's email address a message saying Google sign-in was added, with the time.
6. WHEN a Google_Attempt returns a Verified_Google_Email equal to the email of an Account in
   Account_State `Unverified`, THE Identity_Service SHALL set that Account's Account_State to
   `Active`.
7. WHEN the Identity_Service activates an `Unverified` Account through Google_Sign_In, THE
   Identity_Service SHALL invalidate that Account's existing password, so that a password
   chosen before the email was proven cannot be used to sign in.
8. IF a Google_Attempt matches an Account in Account_State `Disabled`, THEN THE
   Identity_Service SHALL refuse the sign-in and SHALL NOT establish a Session.
9. THE Identity_Service SHALL NOT change an Account's Role because of anything Google returns.

### Requirement 3: Sign up with Google

**User Story:** As a new Candidate or Referrer, I want to create my Account with Google, so that
I can skip the verification email and go straight to my registration.

#### Acceptance Criteria

1. WHEN a Google_Attempt started from a sign-up page returns a Verified_Google_Email that
   belongs to no Account, THE Identity_Service SHALL create exactly one Account with the
   Sign_Up_Role, in Account_State `Active`, with a Linked_Identity and no password.
2. WHEN a Google_Attempt started from the sign-in page returns a Verified_Google_Email that
   belongs to no Account, THE Frontend SHALL ask the person to choose `Candidate` or `Referrer`
   before any Account is created.
3. IF a Google sign-up asks for the Role `HL_Admin`, or for any Role other than `Candidate` or
   `Referrer`, THEN THE Identity_Service SHALL refuse it and SHALL NOT create an Account.
4. THE Identity_Service SHALL NOT create an HL_Admin Account through Google_Sign_In.
5. WHEN an Account is created through Google_Sign_In, THE Platform SHALL take the person to the
   same next step as after a verified email-and-password sign-up for that Role.
6. THE Platform SHALL apply the Candidate registration, review and cooling-period rules, and
   the Referrer approval rules, to an Account created through Google_Sign_In exactly as to any
   other Account of that Role.
7. WHERE the registration form of the Role has a name field, THE Frontend SHALL fill it with the
   Google display name and SHALL let the person change it before submitting.
8. WHEN an Account is created through Google_Sign_In, THE Identity_Service SHALL record an
   Audit_Log entry for the account creation, naming Google as the method, the Account as the
   actor and the timestamp.
9. WHEN a Linked_Identity is created or removed, THE Identity_Service SHALL record an
   Audit_Log entry with the actor and the timestamp.

### Requirement 4: Password and Google on one Account

**User Story:** As a user, I want to keep or add a password next to Google, so that I can still
sign in if I lose access to my Google account.

#### Acceptance Criteria

1. WHILE an Account has both a password and a Linked_Identity, THE Identity_Service SHALL accept
   either way of signing in.
2. WHEN the holder of an Account without a password asks for a password reset, THE Platform
   SHALL let them set a password through the existing password-reset flow.
3. THE Frontend SHALL show a signed-in user whether Google sign-in is linked to their Account.
4. WHEN a signed-in user who has a password asks to remove the Google link, THE Identity_Service
   SHALL remove the Linked_Identity.
5. IF a signed-in user without a password asks to remove the Google link, THEN THE
   Identity_Service SHALL refuse it and THE Frontend SHALL explain that a password is needed
   first.
6. IF a Google_Attempt returns an account identifier that already has a Linked_Identity to a
   different Account than the one being linked, THEN THE Identity_Service SHALL refuse the link.

### Requirement 5: Only who the person is

**User Story:** As HasoubLabs, I want the Platform to take nothing from Google beyond identity,
so that users can trust the button and we hold no data we do not need.

#### Acceptance Criteria

1. THE Platform SHALL ask Google only for the account identifier, the email address, the
   email-verified flag and the display name.
2. THE Platform SHALL NOT ask Google for access to Gmail, contacts, calendar, files or any other
   Google data or service.
3. THE Identity_Service SHALL NOT keep any Google access or refresh credential after a
   Google_Attempt ends.
4. THE Identity_Service SHALL store, for a Linked_Identity, only the Google account identifier,
   the linked Account and the time of linking.
5. THE Platform SHALL NOT store the Google profile photo.
6. WHEN an Account's data is deleted on request, THE Identity_Service SHALL delete its
   Linked_Identity with it.
7. THE Platform SHALL NOT write any Google credential, Google account identifier or email
   address into an application log line.

### Requirement 6: A sign-in that cannot be forged

**User Story:** As HasoubLabs, I want a Google sign-in to be accepted only when it is genuine, so
that no one can enter someone else's Account through it.

#### Acceptance Criteria

1. THE Identity_Service SHALL accept the result of a Google_Attempt only when it belongs to a
   Google_Attempt that the same browser started.
2. THE Identity_Service SHALL accept the result of a Google_Attempt at most once.
3. IF the result of a Google_Attempt arrives after the configured attempt time limit, THEN THE
   Identity_Service SHALL refuse it.
4. THE Identity_Service SHALL accept a Google_Identity only when it was issued by Google for this
   Platform and has not expired.
5. IF Google reports the email of a Google_Identity as not verified, THEN THE Identity_Service
   SHALL refuse the sign-in, SHALL NOT create an Account and SHALL NOT link one.
6. THE Identity_Service SHALL decide which Account a Google_Attempt reaches only from the Google
   account identifier and the Verified_Google_Email, never from a value the browser supplies.

### Requirement 7: Failures

**User Story:** As a user, I want a clear message when Google sign-in does not work, so that I
know what to do next.

#### Acceptance Criteria

1. IF the person cancels at Google or does not give consent, THEN THE Frontend SHALL return them
   to the page they started from with a message, and THE Platform SHALL create no Account.
2. IF Google cannot be reached or returns an error, THEN THE Frontend SHALL show a message and
   SHALL keep email-and-password sign-in available.
3. IF a Google_Attempt is refused for any reason in requirement 6, THEN THE Frontend SHALL show
   a general failure message that does not say which check failed.
4. THE Frontend SHALL show every Google_Sign_In message in the selected language, without
   technical text or error codes.
5. IF a Google_Attempt is refused, THEN THE Identity_Service SHALL NOT disclose whether an
   Account exists for the email.

### Requirement 8: Languages and layout

**User Story:** As an Arabic or Hebrew speaker, I want the Google option in my language and
layout, so that it feels like the rest of the Platform.

#### Acceptance Criteria

1. THE Frontend SHALL take every Google_Sign_In label and message from translation keys in
   English, Arabic and Hebrew.
2. WHILE the selected language is written right-to-left, THE Frontend SHALL lay out the Google
   control and the Role choice right-to-left.

### Requirement 9: Configuration and local operation

**User Story:** As a developer, I want Google sign-in to work locally without a Google account,
so that it is built and tested like every other feature.

#### Acceptance Criteria

1. THE Platform SHALL switch Google_Sign_In on or off by configuration, not by a code change.
2. THE Platform SHALL choose between the local fake Google provider and real Google by
   configuration, not by a code change.
3. THE Platform SHALL run the whole Google_Sign_In flow in local development and in automated
   tests through a local fake Google provider, with no Google account and no network.
4. WHERE real Google credentials are configured, THE Platform SHALL complete Google_Sign_In on
   the local Frontend address.
5. THE Platform SHALL read every Google credential from configuration, document every setting in
   `.env.example`, and keep no credential in the repository.

### Requirement 10: Verification

**User Story:** As the team, I want the security rules of Google sign-in tested, so that a later
change cannot quietly open an Account to the wrong person.

#### Acceptance Criteria

1. THE Platform SHALL include automated tests showing that a new Candidate and a new Referrer
   can sign up with Google and land on their Role's next step.
2. THE Platform SHALL include automated tests showing that no HL_Admin Account can be created
   through Google_Sign_In.
3. THE Platform SHALL include automated tests showing that linking to an `Unverified` Account
   invalidates its earlier password.
4. THE Platform SHALL include automated tests showing that a replayed, late, foreign or
   unverified-email Google result is refused.
5. THE Platform SHALL include automated tests showing that no Google credential is stored after
   a Google_Attempt.
6. THE Platform SHALL include an end-to-end test of sign-up and sign-in with Google through the
   local fake provider.

## Open Questions

1. **Automatic linking.** The default links Google to an existing `Active` Account with the same
   email and emails the owner (2.3 to 2.5). Should HasoubLabs require the person to sign in
   with their password once before linking instead?
2. **Who owns the Google client.** The Google Cloud project and its OAuth client should belong
   to HasoubLabs. Until they create one, development uses a client in a team member's own
   project. Who creates it, and under which Google account?
3. **Admins.** Should HL_Admins be allowed to use Google at all (default: yes, for an existing
   admin Account only), or only accounts of a HasoubLabs Google Workspace domain?
4. **Other providers.** Microsoft, Apple or LinkedIn sign-in would use the same interface. Not in
   this slice; does anyone need them?

## Out of Scope

- Reading or sending email through Gmail, and any other Google API beyond identity.
- Using an MCP server for sign-in. MCP connects AI tools to services; it is not a sign-in
  method for users of the Platform.
- Other identity providers (Microsoft, Apple, LinkedIn, GitHub).
- Google One Tap and automatic sign-in prompts.
- Importing a profile, CV or photo from Google or LinkedIn.
- Creating the Google Cloud project, OAuth client or Cognito federation (`infra-baseline`).
- Any change to the candidate review, the referrer approval or the permission matrix.
