# Requirements Document

**Status:** approved (2026-11-14)

## Introduction

This feature adds referrers and jobs to Hasoub Talent Bridge. A Referrer (a
senior engineer willing to refer candidates at their employer) registers,
submits a referrer profile, and is approved or declined by HasoubLabs (HL).
Only an approved Referrer may post a **referral job**: a job carrying the
Referrer's personal referral link. HL_Admins post **HL-posted jobs** carrying
the company's application URL. Approved Candidates browse open jobs. Every job
is external: the platform holds no application form and forwards no CV
(PRD §7, D-6). Companies are not users; a company is text on a job (D-1). A
Referrer's whole contribution is the referral job, and the Referrer sees only
a count of candidates who used the link, never the candidate pool (D-7, PRD
§4.1).

Two services own this feature, split along data ownership:

- `identity-service` owns the Referrer's identity-side data: the
  Referrer_Profile, the Approval_State, the approve/decline decision and its
  audit trail, and the Referrer role integration with the existing RBAC from
  `auth-and-roles` (spec 1, done). Account creation, email verification, login
  and the `Referrer` role already exist; this spec adds the HL approval layer
  on top of them.
- `job-service` owns the Job model, the HL-posted and referral job flows, the
  job lifecycle (status, expiry, transition history), the admin jobs view and
  candidate job browsing. `job-service` currently has only a foundation
  skeleton (health endpoints), so this spec introduces its first domain
  models, migrations and API.

The two services never share tables or code. `job-service` learns who is
calling, and whether a Referrer is approved, only through typed clients in its
`app/clients/` consuming `identity-service`'s published contract. It learns
whether a Candidate may browse jobs only through `candidate-service`'s
published contract. This spec also defines the observable **Job_Read_Contract**
that `applications-external-flow` (spec 8), `matching-and-scoring` (spec 10)
and `admin-dashboard-and-analytics` (spec 11) will consume.

Authorization is enforced server-side in every case, as a router-level Role
dependency plus a service-layer row-level rule, never only in the UI. Every
Referrer approval-state transition and every Job status transition is
recorded with the acting actor and a timestamp.

### Scope boundaries

In scope:

- Referrer profile submission after registration, the Referrer Approval_State
  machine, and the HL_Admin approval queue with approve and decline actions
  (`identity-service`).
- Enforcement that only an approved Referrer can create or change referral
  jobs, checked server-side by `job-service` through the identity contract.
- The Job model per PRD §7, HL-posted jobs, referral jobs with the referral
  link, job edit, the job status lifecycle (Open, Paused, Closed) as a
  transition table, expiry, and the append-only Job_Status_History
  (`job-service`).
- Role-based job access for HL_Admin, Referrer and Candidate, including the
  Referrer's own-jobs view and the HL_Admin all-jobs view.
- Candidate job browsing of open jobs, available only to Candidates the
  `candidate-service` contract reports as Approved_Active.
- The Referral_Count display slot on a Referrer's own job and its source
  contract, without inventing application behavior.
- The Job_Read_Contract exposed to other services.
- Frontend pages for the above, in English, Arabic and Hebrew with RTL.
- Automated tests for RBAC, the job lifecycle, the APIs and the cross-service
  contracts.

Out of scope (explicitly deferred or owned elsewhere):

- **Applications and the external application flow** (Apply action, Interested
  and Submitted recording, stages, nudges, staleness, and the computation of
  the Referral_Count) belong to `applications-external-flow` (spec 8). This
  spec never stores, computes or infers applications.
- **Suitability scores, bands, rankings and "recommended for a job" actions**
  belong to `matching-and-scoring` (spec 10). Browsing in this spec shows no
  score.
- **Threads** (Referrer↔HL and job threads) belong to `threads` (spec 9).
- **Admin dashboard queues, needs-attention rules, per-job Interested and
  Submitted counts, pipeline and analytics** belong to
  `admin-dashboard-and-analytics` (spec 11). The admin jobs view in this spec
  is the job management list; it carries no application counts.
- **Authentication, accounts, email verification, password reset, role
  assignment and the seed admin** remain owned by `auth-and-roles` (spec 1).
- **Email delivery mechanics, templates and batching** belong to
  `transactional-email` (spec 3). This spec specifies only that the approval
  decision issues a Notification.
- **Job scraping, deduplication and review queues, company records or
  accounts, and in-platform application forms** are Phase 2 or not in V1.
- **AWS infrastructure** is deferred to `infra-baseline` (spec 12). This spec
  requires no AWS resource and no cloud-only configuration for local
  development.

### Stated assumptions

These are decisions this document takes where the PRD is silent or loose.
Each is also listed in Open Questions for confirmation.

- **A1. The referral link is the Application_Link.** PRD §7 gives a job one
  required application link; a referral job's link is the Referrer's personal
  referral link. There is no second link field.
- **A2. Referrer_Profile fields.** PRD §4 says only "HL verifies". The profile
  collects the minimum HL needs to verify a Referrer: full name, employer
  company name (text), job title, and an optional professional profile URL.
- **A3. Approval_State.** The states are `Pending_Approval`, `Approved` and
  `Declined`, matching PRD §4.1 "Approve/decline candidates and referrers".
  `Declined` is terminal in this spec. A decline carries a Decline_Message
  shown to the Referrer, mirroring the candidate decline in spec 2.
- **A4. Revoking an Approved Referrer** is done with the existing account
  `Disabled` state from spec 1; this spec adds no separate revoke transition.
- **A5. Jobs are published immediately.** A job is created in status `Open`.
  The PRD defines no review step for referral jobs; HL can pause or close any
  job.
- **A6. Closed is terminal.** PRD §8 states a closed job re-posted is a new
  job, so there is no Closed→Open transition.
- **A7. Expiry date is required**, is a calendar date, and the job expires at
  the end of that date in UTC. Expiry closes the job; it is not a separate
  status.
- **A8. Browsing eligibility.** Only Candidates whose lifecycle state is
  `Approved_Active` may browse. PRD §5.2 says Registered Candidates cannot
  browse; `Placed` is treated as not browsing because placement ends the
  search.
- **A9. Candidates see no Referrer identity.** The candidate representation of
  a referral job shows the "Referral available" marker and nothing about the
  Referrer.
- **A10. Employment type, seniority and work arrangement** use the fixed value
  sets in the Glossary, since the PRD names the fields without values.
- **A11. Salary amounts** are annual amounts in one stated currency.
- **A12. The Apply action is not part of this spec.** The candidate job
  representation carries the Application_Link so spec 8 can open it, but this
  spec's candidate UI does not render an Apply control, because opening the
  link must record Interested (PRD §8 step 2), which is spec 8.

## Glossary

- **Platform**: The Hasoub Talent Bridge system as a whole.
- **Identity_Service**: The `identity-service` backend application; source of
  truth for Accounts, Roles, sessions, and (from this spec) the
  Referrer_Profile and Approval_State.
- **Job_Service**: The `job-service` backend application; source of truth for
  Jobs, the job lifecycle and Job_Status_History.
- **Candidate_Service**: The `candidate-service` backend application; source
  of truth for the candidate lifecycle state. Consumed here only to confirm
  browsing eligibility.
- **Application_Service**: The future `application-service` (spec 8). Referred
  to here only as the future supplier of the Referral_Count.
- **Frontend**: The React single-page application that talks to the Platform
  through a single public API origin.
- **Role**: One of exactly three values defined by Identity_Service:
  `HL_Admin`, `Candidate`, `Referrer`.
- **HL_Admin**, **Candidate**, **Referrer**: Accounts holding the respective
  Role.
- **Session**: An authenticated context carrying the Account_Identifier and
  the Role of the acting Account.
- **Account_Identifier**: The stable identifier issued by Identity_Service for
  an Account.
- **Audit_Log**: The append-only record in Identity_Service of account-state,
  role and (from this spec) approval-state transitions, each carrying the
  acting actor identifier and a timestamp.
- **Referrer_Profile**: The Identity_Service record linked one-to-one to a
  Referrer Account by Account_Identifier, holding full name, employer company
  name, job title, an optional professional profile URL, the Approval_State and
  the Decline_Message when declined.
- **Approval_State**: One of `Pending_Approval`, `Approved`, `Declined`.
- **Approval_Queue**: The set of Referrer_Profiles whose Approval_State is
  `Pending_Approval`, presented to HL_Admins.
- **Decline_Message**: The message an HL_Admin gives when declining a
  Referrer_Profile, visible to that Referrer.
- **Referrer_Standing**: The read-only fact set Identity_Service exposes about
  a Referrer through its published contract: Account_Identifier, Role,
  Approval_State, full name and employer company name.
- **Job**: An open or past position record owned by Job_Service, with the
  fields in Job_Fields.
- **Job_Fields**: title; company name (text); location; remote indicator;
  Employment_Type; Seniority; description; required skills; nice-to-have
  skills; optional salary range (minimum, maximum, currency);
  Application_Link; Source; posted-by Account_Identifier; expiry date; status.
- **Source**: One of `HL_Posted` or `Referral`. Fixed at creation.
- **HL_Posted_Job**: A Job with Source `HL_Posted`, created by an HL_Admin.
- **Referral_Job**: A Job with Source `Referral`, created by an approved
  Referrer. Marked "Referral available" to Candidates.
- **Application_Link**: The required external URL where a Candidate applies on
  the company's site. For a Referral_Job it is the Referrer's personal
  referral link (A1).
- **Employment_Type**: One of `Full_Time`, `Part_Time`, `Contract`,
  `Internship`.
- **Seniority**: One of `Junior`, `Mid`, `Senior`, `Lead`.
- **Skill_Entry**: One structured skill name on a Job, non-empty after
  trimming and at most 60 characters.
- **Job_Status**: One of `Open`, `Paused`, `Closed`.
- **Job_Transition_Table**: The data table of permitted
  (from-status, to-status) pairs and the Roles allowed to apply each (see
  Requirement 8).
- **Job_Status_History**: The append-only record of Job status transitions in
  Job_Service, each entry carrying the Job identifier, the originating status
  (absent at creation), the resulting status, the acting actor, a reason code
  and a timestamp.
- **System_Actor**: The reserved actor identifier Job_Service records for
  transitions it applies itself, such as expiry.
- **Expiry_Date**: The calendar date after whose end (UTC) a Job is expired.
- **Is_Open**: A derived boolean on a Job, true only when Job_Status is `Open`
  and the Expiry_Date has not passed.
- **Revision**: A positive integer on a Job that increases by one on every
  accepted edit or status change, so consumers can detect that a Job changed.
- **Referral_Count**: A single non-negative integer: the number of Candidates
  who reached Submitted through one Referral_Job (PRD §8.1). Computed by
  Application_Service in spec 8, never by this spec.
- **Referral_Count_Source**: The typed client interface in Job_Service through
  which a Referral_Count is obtained. Until spec 8 supplies an implementation,
  the configured implementation reports the count as unavailable.
- **Job_Read_Contract**: The service-to-service read API of Job_Service
  defined in Requirement 12.
- **Internal_Api_Key**: The shared secret a calling service presents to reach
  an internal contract, following the existing internal-contract convention in
  the Platform.
- **Browsing_Eligibility**: The fact, obtained from Candidate_Service, that
  the calling Candidate's lifecycle state is `Approved_Active`.
- **Dependency_Unavailable**: The result Job_Service or Identity_Service
  returns when a required cross-service contract times out, is unreachable or
  errors.

## Requirements

### Requirement 1: Referrer profile submission

**User Story:** As a Referrer with a verified account, I want to submit my
referrer profile, so that HasoubLabs can verify me and approve me to post
jobs.

#### Acceptance Criteria

1. WHEN a profile submission is received through a Session whose Role is `Referrer` and whose Account_Identifier has no existing Referrer_Profile, and all required fields are present and valid, THE Identity_Service SHALL create exactly one Referrer_Profile linked to that Account_Identifier with Approval_State `Pending_Approval`.
2. THE Identity_Service SHALL require the following Referrer_Profile fields and validate each as specified: full name (non-empty after trimming, at most 200 characters); employer company name (non-empty after trimming, at most 200 characters); and job title (non-empty after trimming, at most 150 characters).
3. THE Identity_Service SHALL accept an optional professional profile URL and, WHERE provided, validate it as a syntactically valid `http` or `https` URL of at most 2048 characters.
4. IF a profile submission omits any required field or provides any field value that violates the bounds or format in criteria 2 and 3, THEN THE Identity_Service SHALL reject the submission with a validation error identifying each offending field and SHALL NOT create a Referrer_Profile.
5. IF a profile submission is received for an Account_Identifier that already has a Referrer_Profile, THEN THE Identity_Service SHALL reject the submission with a conflict result and SHALL NOT create a second Referrer_Profile.
6. IF a profile submission is received through a Session whose Role is not `Referrer`, THEN THE Identity_Service SHALL reject the submission with a forbidden result and SHALL NOT create a Referrer_Profile.
7. WHEN a Referrer_Profile is created, THE Identity_Service SHALL atomically persist the Referrer_Profile together with exactly one Audit_Log entry capturing the creation and the resulting Approval_State `Pending_Approval`, the acting actor identifier and the timestamp, such that either both are persisted or neither is.
8. THE Identity_Service SHALL use the Account's email as the Referrer's contact address and SHALL NOT store a second copy of it in the Referrer_Profile.

### Requirement 2: Referrer views and edits own profile

**User Story:** As a Referrer, I want to see my approval status and correct my
details while I wait, so that HasoubLabs verifies accurate information.

#### Acceptance Criteria

1. WHEN a Referrer requests their own Referrer_Profile through a Session whose Account_Identifier is linked to it, THE Identity_Service SHALL return the profile fields, the Approval_State and, WHERE the Approval_State is `Declined`, the Decline_Message.
2. IF a Referrer requests a Referrer_Profile linked to a different Account_Identifier, THEN THE Identity_Service SHALL respond with a not-found result and SHALL NOT return that Referrer_Profile.
3. WHEN a Referrer submits a valid update to the Referrer_Profile linked to the Session's Account_Identifier WHILE its Approval_State is `Pending_Approval`, THE Identity_Service SHALL apply the update and SHALL append an Audit_Log entry carrying the acting actor identifier and the timestamp.
4. IF a Referrer submits a profile update WHILE the Approval_State is `Approved` or `Declined`, THEN THE Identity_Service SHALL reject the update with a result indicating the profile is not editable in the current Approval_State and SHALL leave the Referrer_Profile unchanged.
5. IF a Referrer submits a profile update that violates the field rules in Requirement 1, THEN THE Identity_Service SHALL reject the update with a validation error identifying each offending field and SHALL leave the Referrer_Profile unchanged.
6. IF a Referrer has no Referrer_Profile, THEN THE Identity_Service SHALL respond to a request for the own profile with a not-found result so the Frontend can present the profile form.

### Requirement 3: Approval_State machine

**User Story:** As HasoubLabs, I want each referrer to follow one defined
approval path, so that no referrer posts jobs without HL's verification.

#### Acceptance Criteria

1. THE Identity_Service SHALL represent each Referrer_Profile's Approval_State as exactly one of `Pending_Approval`, `Approved`, `Declined`.
2. THE Identity_Service SHALL permit exactly two transitions: `Pending_Approval` to `Approved`, and `Pending_Approval` to `Declined`, and SHALL hold this set as data rather than as scattered conditionals.
3. IF a transition is requested whose originating and resulting Approval_State pair is not among the permitted transitions, THEN THE Identity_Service SHALL reject it with a conflict result indicating the current Approval_State, SHALL leave the Approval_State unchanged and SHALL NOT append an Audit_Log entry.
4. THE Identity_Service SHALL treat `Approved` and `Declined` as terminal, so that any transition requested from either is rejected under criterion 3.
5. THE Identity_Service SHALL apply a transition to `Approved` or `Declined` only through an explicit HL_Admin action, so that no referrer is approved or declined automatically.
6. WHEN any Approval_State transition is applied, THE Identity_Service SHALL append exactly one Audit_Log entry capturing the originating Approval_State, the resulting Approval_State, the acting actor identifier and the timestamp.
7. IF two or more transitions are requested concurrently for the same Referrer_Profile, THEN THE Identity_Service SHALL apply at most one and SHALL reject every other under criterion 3, so that the Referrer_Profile retains exactly one Approval_State.

### Requirement 4: HL_Admin referrer approval queue and decisions

**User Story:** As an HL Admin, I want to see referrers awaiting approval and
approve or decline each, so that only verified senior engineers can post
referral jobs.

#### Acceptance Criteria

1. WHEN an HL_Admin requests the Approval_Queue, THE Identity_Service SHALL return every Referrer_Profile whose Approval_State is `Pending_Approval`, ordered by the time each entered `Pending_Approval` ascending with a stable tie-break by Account_Identifier, and SHALL return an empty set WHEN none exist.
2. WHEN an HL_Admin requests a Referrer_Profile by its Account_Identifier, THE Identity_Service SHALL return that Referrer_Profile regardless of its Approval_State.
3. IF an HL_Admin requests a Referrer_Profile that does not exist, THEN THE Identity_Service SHALL respond with a not-found result.
4. WHEN an HL_Admin approves a Referrer_Profile whose Approval_State is `Pending_Approval`, THE Identity_Service SHALL set the Approval_State to `Approved`.
5. WHEN an HL_Admin declines a Referrer_Profile whose Approval_State is `Pending_Approval` with a Decline_Message that, after trimming, is between 1 and 2000 characters, THE Identity_Service SHALL set the Approval_State to `Declined` and SHALL store the Decline_Message.
6. IF a decline action carries a Decline_Message that, after trimming, is empty or exceeds 2000 characters, THEN THE Identity_Service SHALL reject the action with a validation error identifying the message field and SHALL leave the Approval_State unchanged.
7. WHEN a Referrer_Profile transitions to `Approved` or `Declined`, THE Identity_Service SHALL issue a Notification to that Referrer in the Referrer's preferred locale, and, for a decline, the Notification SHALL carry the Decline_Message.
8. IF issuing the Notification in criterion 7 fails, THEN THE Identity_Service SHALL retain the new Approval_State, the stored Decline_Message and the Audit_Log entry.
9. IF a queue, read, approve or decline request is received through a Session whose Role is not `HL_Admin`, THEN THE Identity_Service SHALL reject it with a forbidden result and SHALL NOT return any Referrer_Profile or change any Approval_State.
10. WHILE a Referrer's Account_State is `Unverified` or `Disabled`, THE Identity_Service SHALL NOT permit that Referrer to submit or edit a Referrer_Profile, because the Session cannot be established under spec 1.

### Requirement 5: Referrer integration with the existing RBAC

**User Story:** As HasoubLabs, I want referrer approval layered on the
existing role model, so that identity stays single-sourced and no fourth role
appears.

#### Acceptance Criteria

1. THE Identity_Service SHALL keep exactly three Roles and SHALL NOT introduce a Role or Role value to represent a pending, approved or declined Referrer; approval status is carried only by the Approval_State.
2. THE Identity_Service SHALL expose the Referrer_Standing for a Referrer Account through an authenticated service-to-service contract that requires the Internal_Api_Key and is not routed publicly.
3. WHEN a service presents a valid Internal_Api_Key and an Account_Identifier belonging to a Referrer with a Referrer_Profile, THE Identity_Service SHALL return that Referrer's Referrer_Standing.
4. WHEN a service presents a valid Internal_Api_Key and an Account_Identifier belonging to a Referrer with no Referrer_Profile, THE Identity_Service SHALL return a Referrer_Standing with no Approval_State, so that the caller can treat the Referrer as not approved.
5. IF the presented Account_Identifier does not exist or belongs to an Account whose Role is not `Referrer`, THEN THE Identity_Service SHALL respond with a not-found result.
6. IF the Internal_Api_Key is missing or incorrect, THEN THE Identity_Service SHALL reject the request with an unauthenticated result before executing any lookup.
7. THE Identity_Service SHALL NOT include credentials, tokens, or the Decline_Message in the Referrer_Standing.
8. WHEN an HL_Admin changes a Referrer Account's Role away from `Referrer` or sets its Account_State to `Disabled`, THE Identity_Service SHALL leave the Referrer_Profile and its Approval_State unchanged, and Job_Service SHALL block that Account's writes under Requirement 6.

### Requirement 6: Server-side enforcement that unapproved Referrers cannot post jobs

**User Story:** As HasoubLabs, I want referral job writes rejected for any
referrer who is not approved, so that HL's verification cannot be bypassed.

#### Acceptance Criteria

1. WHEN a Referral_Job create, edit or status-change request is received, THE Job_Service SHALL obtain the caller's Session and the caller's Referrer_Standing from Identity_Service through its typed client before executing the request, and SHALL NOT rely on any Role or Approval_State value supplied by the client.
2. IF the caller's Referrer_Standing Approval_State is anything other than `Approved`, including absent, `Pending_Approval` and `Declined`, THEN THE Job_Service SHALL reject the request with a forbidden result that identifies the Referrer as not approved, and SHALL NOT create or change any Job or append any Job_Status_History entry.
3. IF the Identity_Service contract does not respond within a configured timeout not exceeding 10 seconds, is unreachable, or returns an unexpected response, THEN THE Job_Service SHALL reject the request with a Dependency_Unavailable result and SHALL NOT create or change any Job.
4. THE Job_Service SHALL evaluate the Referrer_Standing on every referral write and SHALL NOT cache an `Approved` result across requests as canonical data.
5. IF a Session's Account is `Disabled` or its token is invalid or expired, THEN THE Job_Service SHALL reject the request with an unauthenticated result before any Role or approval check.
6. THE Job_Service SHALL apply the approval check in the service layer in addition to the router-level Role check, so that a code path that bypasses the router still cannot post a Referral_Job for an unapproved Referrer.
7. THE Job_Service SHALL NOT read or write any Identity_Service table, and SHALL obtain the address of the Identity_Service contract from configuration without exposing it in any response.

### Requirement 7: Job model and field validation

**User Story:** As an HL Admin or approved Referrer, I want a job record with
the fields HasoubLabs needs, so that candidates can understand and later be
matched to it.

#### Acceptance Criteria

1. THE Job_Service SHALL store each Job with the Job_Fields, a Job identifier, a Revision, a created timestamp and a last-updated timestamp.
2. THE Job_Service SHALL validate each Job field on create and edit as follows: title non-empty after trimming and at most 200 characters; company name non-empty after trimming and at most 200 characters; location at most 200 characters; description non-empty after trimming and at most 10000 characters; Employment_Type and Seniority each one of their defined values; required skills at most 50 Skill_Entry values; nice-to-have skills at most 50 Skill_Entry values.
3. THE Job_Service SHALL require at least one of a non-empty location or a remote indicator of true.
4. IF the same Skill_Entry, compared case-insensitively after trimming, appears more than once within the required skills, within the nice-to-have skills, or in both lists, THEN THE Job_Service SHALL reject the request with a validation error identifying the skills field.
5. THE Job_Service SHALL require the Application_Link to be a syntactically valid URL with scheme `http` or `https` and at most 2048 characters, and SHALL reject any other scheme, including `javascript`, `data` and `file`.
6. WHERE a salary range is provided, THE Job_Service SHALL require a minimum, a maximum and a three-letter currency code, with minimum and maximum non-negative integers and minimum less than or equal to maximum.
7. THE Job_Service SHALL require an Expiry_Date that is on or after the current UTC date at the time of creation.
8. IF any Job field violates criteria 2 to 7, THEN THE Job_Service SHALL reject the request with a validation error identifying each offending field and SHALL NOT create or change a Job.
9. THE Job_Service SHALL store job text exactly as entered, in any of English, Arabic or Hebrew, and SHALL NOT translate or alter it.
10. THE Job_Service SHALL set Source and the posted-by Account_Identifier at creation from the Session, and SHALL reject any attempt to change either on edit.
11. FOR ALL valid Job field sets, creating a Job and then reading it SHALL return field values equal to the submitted values after trimming (round-trip property).

### Requirement 8: Job status lifecycle

**User Story:** As an HL Admin or referrer, I want a job to move through
defined statuses, so that candidates see only jobs that are really open.

#### Acceptance Criteria

1. THE Job_Service SHALL represent each Job's status as exactly one of `Open`, `Paused`, `Closed`.
2. WHEN a Job is created, THE Job_Service SHALL set its status to `Open` and SHALL append a Job_Status_History entry with no originating status, the resulting status `Open`, the acting actor, reason `Created` and the timestamp, atomically with the Job record.
3. THE Job_Service SHALL permit exactly these transitions, held as the Job_Transition_Table data: `Open` to `Paused`, `Paused` to `Open`, `Open` to `Closed`, `Paused` to `Closed`.
4. THE Job_Service SHALL treat `Closed` as terminal, so that any transition requested from `Closed` is rejected.
5. IF a status change is requested whose originating and resulting status pair is not in the Job_Transition_Table, THEN THE Job_Service SHALL reject it with a conflict result indicating the current status, SHALL leave the status unchanged and SHALL NOT append a Job_Status_History entry.
6. WHEN any transition is applied, THE Job_Service SHALL append exactly one Job_Status_History entry capturing the originating status, the resulting status, the acting actor identifier, a reason code and the timestamp, atomically with the status change.
7. THE Job_Service SHALL allow an HL_Admin to apply any transition in the Job_Transition_Table to any Job.
8. THE Job_Service SHALL allow a Referrer whose Referrer_Standing is `Approved` to apply any transition in the Job_Transition_Table only to a Referral_Job whose posted-by Account_Identifier equals the Session's Account_Identifier.
9. IF two or more status changes are requested concurrently for the same Job, THEN THE Job_Service SHALL apply at most one and SHALL reject every other under criterion 5, so that the Job retains exactly one status.
10. THE Job_Service SHALL increment the Revision by one on every applied transition.
11. THE Job_Service SHALL treat the Job_Status_History as append-only, so that an existing entry cannot be modified or removed, and SHALL reject any request attempting to do so.
12. WHEN an HL_Admin requests the Job_Status_History of a Job, THE Job_Service SHALL return all entries in ascending timestamp order with a stable tie-break by append order.
13. WHEN a Referrer requests the Job_Status_History of a Job they posted, THE Job_Service SHALL return its entries, and IF the Job was posted by another Account, THEN THE Job_Service SHALL respond with a not-found result.

### Requirement 9: Job expiry

**User Story:** As HasoubLabs, I want jobs to stop being offered once they
expire, so that candidates do not chase dead listings.

#### Acceptance Criteria

1. THE Job_Service SHALL compute Is_Open for every Job at read time, as true only when the status is `Open` and the current UTC date is on or before the Expiry_Date.
2. WHEN the current UTC date is after a Job's Expiry_Date and the Job's status is `Open` or `Paused`, THE Job_Service SHALL transition the Job to `Closed` with the System_Actor as actor and reason `Expired`, within a configured maximum delay that defaults to 15 minutes after the end of the Expiry_Date.
3. WHILE a Job is past its Expiry_Date and not yet transitioned to `Closed`, THE Job_Service SHALL report Is_Open as false and SHALL exclude the Job from candidate browsing and from Is_Open-filtered contract reads.
4. WHEN the expiry transition in criterion 2 is applied, THE Job_Service SHALL append exactly one Job_Status_History entry and SHALL increment the Revision.
5. WHEN an HL_Admin or the owning Referrer edits the Expiry_Date of a Job whose status is `Open` or `Paused` to a date on or after the current UTC date, THE Job_Service SHALL apply the new Expiry_Date.
6. IF an edit sets the Expiry_Date earlier than the current UTC date, THEN THE Job_Service SHALL reject the edit with a validation error identifying the expiry field.
7. WHEN the expiry transition is applied to a Job that is already `Closed`, THE Job_Service SHALL leave the Job and its history unchanged (idempotent).
8. THE Job_Service SHALL obtain the current time from an injectable clock so that expiry behavior is testable without waiting.

### Requirement 10: HL-posted jobs and job edits

**User Story:** As an HL Admin, I want to post jobs with the company's
application URL and edit any job, so that HL can offer roles it sources
itself.

#### Acceptance Criteria

1. WHEN an HL_Admin submits a valid job through a Session whose Role is `HL_Admin`, THE Job_Service SHALL create an HL_Posted_Job with Source `HL_Posted` and the HL_Admin's Account_Identifier as posted-by.
2. IF a request to create an HL_Posted_Job is received through a Session whose Role is not `HL_Admin`, THEN THE Job_Service SHALL reject it with a forbidden result and SHALL NOT create a Job.
3. WHEN an HL_Admin submits a valid edit to a Job whose status is `Open` or `Paused`, THE Job_Service SHALL apply the edit to the editable Job_Fields, increment the Revision and update the last-updated timestamp.
4. IF an edit targets a Job whose status is `Closed`, THEN THE Job_Service SHALL reject it with a conflict result and SHALL leave the Job unchanged.
5. WHEN an edit is applied, THE Job_Service SHALL record an audit entry naming the changed fields, the acting actor identifier and the timestamp, and SHALL NOT record the changed values of the description in the audit entry.
6. IF an edit or create request carries an unrecognized field, THEN THE Job_Service SHALL reject it with a validation error rather than ignore the field.
7. IF an edit targets a Job that does not exist, THEN THE Job_Service SHALL respond with a not-found result.

### Requirement 11: Referral jobs and referral links

**User Story:** As an approved Referrer, I want to post a job with my personal
referral link and manage it, so that candidates can be referred at my company.

#### Acceptance Criteria

1. WHEN an approved Referrer submits a valid job through a Session whose Role is `Referrer`, THE Job_Service SHALL create a Referral_Job with Source `Referral`, the Referrer's Account_Identifier as posted-by, and the submitted Application_Link stored as the referral link.
2. IF a request to create a Referral_Job is received through a Session whose Role is not `Referrer`, THEN THE Job_Service SHALL reject it with a forbidden result and SHALL NOT create a Job.
3. WHEN an approved Referrer submits a valid edit to a Referral_Job they posted whose status is `Open` or `Paused`, THE Job_Service SHALL apply the edit under the same field rules and Revision behavior as Requirement 10.
4. IF a Referrer requests an edit or status change on a Job posted by another Account, or on any HL_Posted_Job, THEN THE Job_Service SHALL respond with a not-found result and SHALL NOT change the Job.
5. THE Job_Service SHALL NOT expose the existence of another Account's jobs to a Referrer in any response, including list totals and error messages.
6. WHEN an approved Referrer lists jobs, THE Job_Service SHALL return only Referral_Jobs whose posted-by equals the Session's Account_Identifier, in every status, ordered by created timestamp descending with a stable tie-break by Job identifier.
7. THE Job_Service SHALL return to a Referrer, for each of their own Referral_Jobs, the Job_Fields, status, Expiry_Date, Is_Open, Revision and the Referral_Count slot defined in Requirement 13, and SHALL NOT return any Candidate identifier, name, contact detail, score or application detail.
8. THE Job_Service SHALL NOT provide any Referrer-accessible endpoint that lists, searches or reads Candidates.

### Requirement 12: Job read contract for other services

**User Story:** As an engineer building applications, matching and the admin
dashboard, I want a stable job read contract and clear status semantics, so
that those features integrate without reaching into job-service data.

#### Acceptance Criteria

1. THE Job_Service SHALL expose a Job_Read_Contract that requires the Internal_Api_Key, is not routed publicly, and rejects a missing or incorrect key with an unauthenticated result before executing any read.
2. WHEN a service requests one Job by identifier through the Job_Read_Contract, THE Job_Service SHALL return the Job identifier, title, company name, location, remote indicator, Employment_Type, Seniority, description, required skills, nice-to-have skills, salary range when present, Application_Link, Source, posted-by Account_Identifier, status, Expiry_Date, Is_Open, Revision, created timestamp, last-updated timestamp, and the closure reason code and timestamp WHEN the status is `Closed`.
3. WHEN a service requests several Jobs by a list of up to 100 identifiers, THE Job_Service SHALL return the matching Jobs in the same shape as criterion 2 and SHALL list identifiers that do not exist separately as not found.
4. WHEN a service lists Jobs through the Job_Read_Contract, THE Job_Service SHALL support filtering by status, by Source, by Is_Open, and by posted-by Account_Identifier, and SHALL return results in pages of at most 100 ordered by created timestamp descending with a stable tie-break by Job identifier.
5. THE Job_Service SHALL return a Job in the Job_Read_Contract in every status, including `Paused` and `Closed`, so that a consumer holding a reference to a Job can always read it.
6. THE Job_Service SHALL document the status semantics of the Job_Read_Contract as follows: a Job accepts new Candidate activity only WHILE Is_Open is true; `Paused` and `Closed` Jobs do not; `Closed` is terminal; a re-posted job is a new Job with a new identifier.
7. THE Job_Service SHALL change the Revision whenever any Job_Read_Contract field other than the last-updated timestamp changes, so that a consumer can detect a changed Job by comparing Revision values.
8. THE Job_Service SHALL NOT include in the Job_Read_Contract any Referrer name, email, employer detail or Approval_State, and SHALL return posted-by only as an Account_Identifier.
9. THE Job_Service SHALL publish the Job_Read_Contract through its OpenAPI schema, and Job_Read_Contract response shapes SHALL be separate schemas from the HL_Admin, Referrer and Candidate representations.
10. THE Job_Service SHALL NOT call Application_Service, Candidate_Service-owned data stores, or AI-Matching-Service to answer a Job_Read_Contract request.

### Requirement 13: Referral count display slot

**User Story:** As an approved Referrer, I want to see how many candidates used
my referral link and nothing else, so that I know my referral is useful
without seeing the candidate pool.

#### Acceptance Criteria

1. THE Job_Service SHALL obtain the Referral_Count for a Referral_Job only through the Referral_Count_Source, a typed client interface in `app/clients/`, and SHALL NOT compute, store or infer a count from any other data.
2. WHERE no Application_Service implementation of the Referral_Count_Source is configured, THE Job_Service SHALL report the Referral_Count of every Referral_Job as `unavailable` rather than as zero.
3. WHEN the Referral_Count_Source returns a non-negative integer for a Referral_Job, THE Job_Service SHALL include that integer, and only that integer, as the Referral_Count of that Referral_Job in the representation returned to its owning Referrer.
4. IF the Referral_Count_Source times out, is unreachable or errors, THEN THE Job_Service SHALL return the Referrer's job representation with the Referral_Count reported as `unavailable` and SHALL NOT fail the request.
5. THE Job_Service SHALL request the Referral_Count only for a Referral_Job that belongs to the requesting Referrer's Session, and SHALL NOT include a Referral_Count in any representation for a Candidate.
6. WHEN the Frontend renders a Referrer's own job, THE Frontend SHALL show the Referral_Count as a number WHEN available and a localized "not available yet" message WHEN `unavailable`, and SHALL show no Candidate-level data.
7. WHEN an HL_Admin requests the HL_Admin representation of a Job, THE Job_Service SHALL NOT include the Referral_Count, because per-job application counts for HL belong to specs 8 and 11.

### Requirement 14: Admin jobs view

**User Story:** As an HL Admin, I want one list of all jobs with their source,
status, owner and expiry, so that I can manage the whole job catalogue.

#### Acceptance Criteria

1. WHEN an HL_Admin lists jobs, THE Job_Service SHALL return every Job in every status, with title, company name, Source, status, Is_Open, posted-by Account_Identifier, Expiry_Date, created timestamp and Revision.
2. WHEN an HL_Admin lists jobs, THE Job_Service SHALL support filtering by Source and by status, and a text filter matching title or company name case-insensitively, and SHALL return results in pages of at most 100 with a default page size of 20.
3. THE Job_Service SHALL order the HL_Admin list by created timestamp descending with a stable tie-break by Job identifier, identically across repeated requests with the same data.
4. WHEN an HL_Admin lists jobs, THE Job_Service SHALL resolve the display name and employer company name of the posting Referrer for each Referral_Job through the Identity_Service contract, and WHERE that contract is unavailable, SHALL return the list without those names and SHALL NOT fail the request.
5. WHEN an HL_Admin requests one Job, THE Job_Service SHALL return all Job_Fields, status, Is_Open, Revision and the Job_Status_History.
6. IF a list or read request on the HL_Admin representation is received through a Session whose Role is not `HL_Admin`, THEN THE Job_Service SHALL reject it with a forbidden result and SHALL NOT return any Job.
7. THE Job_Service SHALL NOT include application counts, Candidate data or scores in the HL_Admin representation.

### Requirement 15: Candidate job browsing

**User Story:** As an approved Candidate, I want to browse open jobs, so that I
can find roles worth pursuing.

#### Acceptance Criteria

1. WHEN a Candidate requests the job list through a Session whose Role is `Candidate`, THE Job_Service SHALL obtain the Candidate's Browsing_Eligibility from Candidate_Service through its typed client, using the caller's own credential, before returning any Job.
2. WHEN the Candidate's lifecycle state is `Approved_Active`, THE Job_Service SHALL return Jobs whose Is_Open is true, in pages of at most 100 with a default page size of 20, ordered by created timestamp descending with a stable tie-break by Job identifier.
3. IF the Candidate's lifecycle state is anything other than `Approved_Active`, or the Candidate has no Candidate_Record, THEN THE Job_Service SHALL reject the request with a forbidden result that indicates browsing is not yet available, and SHALL NOT return any Job.
4. IF the Candidate_Service contract does not respond within a configured timeout not exceeding 10 seconds, is unreachable or errors, THEN THE Job_Service SHALL reject the request with a Dependency_Unavailable result and SHALL NOT return any Job, so that browsing fails closed.
5. THE Job_Service SHALL support filtering the Candidate job list by Source, Employment_Type, Seniority, remote indicator, and a text filter matching title, company name or any Skill_Entry case-insensitively.
6. WHEN a Candidate requests one Job by identifier, THE Job_Service SHALL return it only WHEN Is_Open is true and Browsing_Eligibility holds, and otherwise SHALL respond with a not-found result for a non-open Job and a forbidden result for ineligible Browsing_Eligibility.
7. THE Job_Service SHALL return in the Candidate representation the title, company name, location, remote indicator, Employment_Type, Seniority, description, required skills, nice-to-have skills, salary range when present, Application_Link, Source, Expiry_Date and, for a Referral_Job, the marker "Referral available".
8. THE Job_Service SHALL NOT include in the Candidate representation the posted-by Account_Identifier, any Referrer name, email or employer detail, the Job_Status_History, the Referral_Count, or any audit entry.
9. IF a request on the Candidate job list or read is received through a Session whose Role is not `Candidate`, THEN THE Job_Service SHALL reject it with a forbidden result and SHALL NOT return any Job.
10. THE Job_Service SHALL NOT include a suitability score, band or explanation in the Candidate representation in this spec.

### Requirement 16: Authorization matrix and row-level rules

**User Story:** As HasoubLabs, I want job and referrer access rules enforced
on the server for every role, so that no client can see or change more than
the PRD permits.

#### Acceptance Criteria

1. THE Job_Service SHALL enforce each endpoint's allowed Roles as a router-level dependency and SHALL additionally apply a service-layer row-level rule, independently of one another and of any Frontend enforcement.
2. THE Job_Service SHALL permit the following by Role: `HL_Admin` creates HL_Posted_Jobs, reads, edits and changes the status of any Job, and reads Job_Status_History of any Job; `Referrer` (approved) creates Referral_Jobs, reads, edits and changes the status of only their own Referral_Jobs; `Candidate` (Approved_Active) reads open Jobs only.
3. THE Job_Service SHALL reject a request carrying no valid Session with an unauthenticated result, evaluated before any Role or row-level check, and SHALL reject a valid Session whose Role is not permitted for the endpoint with a forbidden result.
4. WHERE an endpoint returns Jobs, WHILE the Session Role is `Referrer`, THE Job_Service SHALL return only Jobs whose posted-by equals the Session's Account_Identifier, regardless of any filter parameter supplied.
5. WHERE an endpoint returns Jobs, WHILE the Session Role is `Candidate`, THE Job_Service SHALL return only Jobs with Is_Open true, regardless of any filter parameter supplied.
6. THE Identity_Service SHALL permit the following by Role for referrer approval: `Referrer` submits, reads and edits only their own Referrer_Profile; `HL_Admin` reads the Approval_Queue and any Referrer_Profile and approves or declines; `Candidate` has no access to any Referrer_Profile endpoint.
7. IF a request to any Identity_Service referrer approval endpoint or Job_Service endpoint is received through a Session whose Role is not one of the three recognized Roles, THEN THE service SHALL reject it with a forbidden result.
8. THE Job_Service SHALL use distinct Pydantic response schemas for the HL_Admin, Referrer, Candidate and Job_Read_Contract representations rather than one schema with fields blanked out.
9. THE Job_Service SHALL NOT return any Candidate data in any response, and SHALL NOT return Referrer personal data to a Candidate.

### Requirement 17: Cross-service contracts and data ownership

**User Story:** As an engineer, I want job-service and identity-service
decoupled behind typed clients and published contracts, so that each service
stays independently deployable.

#### Acceptance Criteria

1. THE Job_Service SHALL perform every outbound call to Identity_Service and Candidate_Service through a typed client in its `app/clients/` package, and SHALL NOT place outbound HTTP calls in routers or business logic.
2. THE Job_Service SHALL NOT import any ORM model, repository, service-layer module or internal schema of another service, and SHALL NOT read or write another service's database or schema.
3. THE Identity_Service SHALL own the Referrer_Profile and Approval_State, THE Job_Service SHALL own every Job, Job_Status_History and job audit entry, and neither service SHALL store a copy of the other's data as canonical data.
4. THE Job_Service SHALL store the posted-by Account_Identifier as an opaque reference and SHALL NOT store Referrer names or Approval_State.
5. THE Job_Service SHALL resolve the caller's Session through the Identity_Service published contract that already returns the caller's Account_Identifier and Role, and SHALL treat an unauthenticated response as an unauthenticated result.
6. THE Job_Service SHALL obtain Browsing_Eligibility through Candidate_Service's published contract that returns the caller's own lifecycle state, and SHALL NOT read any other Candidate data.
7. THE Job_Service SHALL obtain each peer service's address and the Internal_Api_Key values from environment variables, each documented with a non-secret placeholder in the service's `.env.example`.
8. THE Job_Service SHALL start and pass its own tests with no peer service running, using substitutable clients selected by configuration.
9. WHEN a peer contract response contains a Role value outside the three recognized values, THE Job_Service SHALL treat the Session as forbidden.
10. THE Platform SHALL keep Job_Service and Identity_Service independently buildable, migratable and deployable, each with its own Alembic revision history; Job_Service SHALL ship the revision creating its tables and Identity_Service SHALL ship the revision creating the Referrer_Profile table.

### Requirement 18: Frontend pages, i18n and RTL

**User Story:** As a Referrer, HL Admin or Candidate, I want pages for my part
of the referrer and job flows in my language, so that I can use the Platform
in English, Arabic or Hebrew.

#### Acceptance Criteria

1. WHEN a signed-in Referrer without a Referrer_Profile opens the Referrer area, THE Frontend SHALL present the Referrer_Profile form, and WHEN a profile exists, SHALL present the Approval_State and, WHERE declined, the Decline_Message.
2. WHILE a Referrer's Approval_State is `Pending_Approval` or `Declined`, THE Frontend SHALL hide the job-posting controls and SHALL show a message explaining why posting is not available.
3. WHILE a Referrer's Approval_State is `Approved`, THE Frontend SHALL present the Referrer's own jobs list, the job create form, the job edit form, the status controls permitted by the Job_Transition_Table, and each job's Referral_Count slot.
4. THE Frontend SHALL present HL_Admins with the Approval_Queue with approve and decline controls (the decline control requiring a Decline_Message), the admin jobs view, the HL-posted job create and edit forms, and the status controls.
5. THE Frontend SHALL present approved Candidates with the open job list with its filters and a job detail view showing the "Referral available" marker for Referral_Jobs, and SHALL present a not-yet-available message to Candidates who are not Approved_Active.
6. THE Frontend SHALL show only the status controls whose transition exists in the Job_Transition_Table for the Job's current status, and SHALL treat the server as the authority when it rejects a transition.
7. THE Frontend SHALL render every user-facing string through i18n keys with English, Arabic and Hebrew entries, including field labels, validation messages, status names, Approval_State names, Source and marker labels, empty states and error states, and SHALL NOT hard-code a display string.
8. THE Frontend SHALL render every new page correctly in right-to-left layout for Arabic and Hebrew, and SHALL render user-entered job text with automatic text direction so that mixed-script text displays correctly.
9. THE Frontend SHALL protect each new route with the Protected_Route role guard from spec 1, so that a Referrer cannot open an admin or Candidate route, a Candidate cannot open an admin or Referrer route, and an unauthenticated user is redirected to sign-in.
10. THE Frontend SHALL send every request to the single public API origin and SHALL NOT reference any internal service address or the Internal_Api_Key.
11. WHEN the Frontend receives an unauthenticated result, it SHALL clear the Session and redirect to sign-in, and WHEN it receives a forbidden result, it SHALL present the not-authorized view without clearing the Session.

### Requirement 19: Local-first operation and test coverage

**User Story:** As an engineer, I want the feature to run and be tested fully
locally, so that the team can build it without any AWS account.

#### Acceptance Criteria

1. THE Platform SHALL satisfy every requirement in this spec using local Docker Compose Postgres and local configuration only, and SHALL NOT require, create or contact any AWS resource.
2. THE Job_Service SHALL keep a documented `.env.example` listing every setting it reads, including its database URL, the Identity_Service and Candidate_Service addresses, the Internal_Api_Key values, the request timeouts, the expiry maximum delay and the expiry sweep interval.
3. THE Platform SHALL ship automated RBAC tests covering, for every Job_Service and referrer-approval endpoint, the outcome for each of `HL_Admin`, `Referrer` (pending, approved and declined), `Candidate` (approved and not approved) and an unauthenticated caller.
4. THE Platform SHALL ship automated tests that apply every pair of Job_Status values to the Job_Transition_Table and verify that exactly the permitted pairs succeed, that each success appends one Job_Status_History entry, and that each rejection appends none.
5. THE Platform SHALL ship automated tests for the Approval_State machine verifying that exactly the two permitted transitions succeed and each appends one Audit_Log entry.
6. THE Platform SHALL ship automated API tests for each new endpoint covering success, validation error, unauthenticated, forbidden and not-found results.
7. THE Platform SHALL ship automated contract tests for each cross-service contract: Identity_Service's Session and Referrer_Standing contracts as consumed by Job_Service, Candidate_Service's own-lifecycle contract as consumed by Job_Service, and the Job_Read_Contract's response shape as a schema fixture that spec 8, spec 10 and spec 11 can reuse.
8. THE Platform SHALL ship automated tests of the failure behavior in Requirements 6, 13, 14 and 15 for timeout, unreachable and unexpected-response cases of each peer contract.
9. THE Platform SHALL ship automated tests of expiry using an injectable clock, including the day boundary, the idempotent re-run and the exclusion of a past-expiry Job from candidate browsing before the sweep runs.
10. THE Platform SHALL ship automated tests verifying that Candidate and Referrer representations omit the fields Requirements 11, 12 and 15 exclude.
11. THE Platform SHALL ship a Frontend test verifying that the English, Arabic and Hebrew locale files contain the same keys for every key this spec adds.
12. THE Platform SHALL run these tests with no AWS credentials and with no peer service running.

## Out of Scope

- Applications, the Apply action, Interested and Submitted recording, stages,
  nudges, staleness and the Referral_Count computation (owned by
  `applications-external-flow`, spec 8).
- Suitability scores, bands, rankings, recommendations and CV guidance (owned
  by `matching-and-scoring`, spec 10).
- Threads between Referrers and HL or attached to jobs (owned by `threads`,
  spec 9).
- Admin dashboard queues, needs-attention rules, per-job application counts,
  pipeline and analytics (owned by `admin-dashboard-and-analytics`, spec 11).
- Authentication, account creation, verification, password reset, role
  assignment and the seed admin (owned by `auth-and-roles`, spec 1).
- Email templates, batching and delivery mechanics (owned by
  `transactional-email`, spec 3).
- Job scraping, deduplication and the review queue; company records or
  accounts; in-platform application forms; candidate↔referrer threads (Phase 2
  or not in V1).
- AWS infrastructure, Cognito, SQS and any cloud implementation (owned by
  `infra-baseline`, spec 12).

## Open Questions

1. **Referrer_Profile fields (A2).** Are full name, employer, job title and an
   optional profile URL enough for HL to verify a Referrer, or should the
   profile URL be required, or should HL see more (for example a work email at
   the employer)?
2. **Declined and re-registration (A3).** A declined Referrer is terminal here.
   Does HL want a cooling period and re-registration like Candidates, or a way
   to reverse a decline? The PRD defines this only for Candidates.
3. **Approved Referrer who changes employer.** The profile is not editable
   after a decision (Requirement 2.4). Should an approved Referrer be able to
   update employer and title, and should that require HL re-approval?
4. **Revoking a Referrer (A4).** Disabling the account blocks new writes but
   leaves that Referrer's Open jobs visible to Candidates. Should HL be
   prompted to close them, or should disabling a Referrer close their jobs
   automatically? The PRD is silent.
5. **Immediate publication (A5).** Referral jobs go live as soon as an approved
   Referrer posts them. Does HL want a review step for the first job or for
   every job, or is pause and close after the fact enough?
6. **Expiry rules (A7).** Is the expiry date required, is end-of-day UTC the
   right cut-off for an organisation in Israel and the region, and should
   there be a maximum horizon or a default?
7. **Re-posting.** PRD §8 says a closed job re-posted is a new job. Does HL
   want a "copy as new job" convenience, or is entering the job again enough?
   This spec offers none.
8. **Browsing eligibility (A8).** Should `Placed` Candidates keep browsing? Also
   confirm that a Candidate who already has an application on a job that later
   closes can still read that job from their own application history; that
   read belongs to spec 8 and the Job_Read_Contract already returns closed
   jobs.
9. **Field value sets (A10, A11).** Confirm the Employment_Type and Seniority
   values, whether Hybrid needs its own work-arrangement value instead of the
   remote indicator, and that salary is annual.
10. **Referral_Count composition (Requirement 13).** Who assembles the count
    onto the Referrer's job view: Job_Service calling Application_Service
    through the Referral_Count_Source (as written), or the Frontend calling an
    Application_Service endpoint directly? Spec 8's owner should confirm, and
    confirm that it counts only candidates who reached Submitted through the
    job (PRD §8.1).
11. **Candidate access to the Application_Link (A12).** The candidate
    representation carries the link so spec 8 can open it, but the link is
    visible to anyone calling the API. Is that acceptable, or should the link
    be released only through the spec 8 Apply action?
12. **Job change notification for consumers.** The Revision lets matching
    (PRD §15 "on job edit") and the dashboard detect edits by polling the
    Job_Read_Contract. Does spec 10 need a push signal when a Job changes? If
    so, it needs an approved asynchronous mechanism and a spec that introduces
    it; this spec adds none.
13. **Spec 11 alignment.** Spec 11's Jobs_View marks a Job "expired while still
    Open". This spec closes expired Jobs (Requirement 9) and reports Is_Open
    false in between. Spec 11's wording should be reconciled when its design
    starts.
14. **Expiry mechanism.** Requirement 9.2 states an observable deadline, not a
    mechanism. The design must pick how the sweep runs locally (for example a
    job-service-owned scheduled task) and confirm that it needs no new
    service.
