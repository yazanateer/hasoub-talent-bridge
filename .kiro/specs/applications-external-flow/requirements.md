# Requirements Document

**Status:** approved (2026-11-15)

## Introduction

Applications on Hasoub Talent Bridge happen on the company's own site. The
Platform never holds an application form and never forwards a CV (PRD §8,
invariant 6). What HasoubLabs (HL) needs is an honest record of each
candidate's journey after they leave: which jobs a candidate went after, which
stage each application has reached, and who has gone quiet. Today that lives in
WhatsApp threads and admins' memory.

This feature adds the external application flow. An approved Candidate clicks
**Apply** on an open job. The Platform opens the job's external link and
records the application as `Interested`. The Candidate returns, reports
"I submitted my application", and then self-reports each later stage. An
HL_Admin can override any stage, and every change is logged with its actor.
Silence is handled by nudges at 7, 14 and 30 days after `Submitted`, ending in
a `Stale` status that the Candidate can reactivate. When an application
reaches `Hired`, the Candidate becomes `Placed`. Each Referral job reports to
its Referrer a single number: how many Candidates reached `Submitted` through
it.

`application-service` owns this feature and its data. It consumes the
published contracts of three other services and never reads their data:

- `job-service` (`referrers-and-jobs`, done) is the source of truth for jobs.
  Its Job_Read_Contract decides whether a job accepts new Candidate activity.
- `candidate-service` is the source of truth for the candidate lifecycle. It
  confirms that a Candidate may apply, and it applies the `Approved_Active` to
  `Placed` lifecycle transition.
- `identity-service` verifies sessions and supplies a Candidate's email address
  and preferred locale for nudges.

Nudge emails reuse the transactional-email infrastructure
(`transactional-email`, done). Background work uses the local queue/worker
implementation; no AWS resource is required.

### Scope boundaries

In scope:

- Apply action that records `Interested` and returns the external link
  (`application-service`).
- The Application model, its status lifecycle as a transition table, and the
  append-only Application_Timeline (`application-service`).
- Candidate self-reporting: "I submitted", later stages, withdrawal,
  declining an offer, and reactivation from `Stale`.
- HL_Admin override of any status, and HL_Admin read views of applications.
- One application per Candidate per job, and refusal of new applications for
  jobs that are not open.
- Nudges at 7, 14 and 30 days, the Needs_Attention flag, the `Stale` status
  and the exclusion of `Stale` applications from active counts.
- Moving a Candidate to `Placed` when an application reaches `Hired`
  (`candidate-service` gains the internal contract this needs).
- The Referral_Count contract that `job-service` consumes, and the
  `job-service` configuration that switches the Referral_Count_Source from
  `unavailable` to this contract.
- Frontend: the Apply control, the Candidate's own applications view with
  status updates, and a minimal HL_Admin applications view with override.
  English, Arabic and Hebrew, with RTL.
- Automated tests for the lifecycle, authorization, cross-service contracts,
  nudges, staleness and the critical frontend flows.

Out of scope (owned elsewhere or deferred):

- **Admin dashboard queues, the "Needs attention" list UI, pipeline board,
  analytics and CSV export** belong to `admin-dashboard-and-analytics`
  (spec 11). This spec supplies the data and the HL_Admin read API those
  features consume, and nothing more.
- **Suitability scores, bands and the below-70 soft confirmation** belong to
  `matching-and-scoring` (spec 10). This spec shows no score and never gates an
  application by score (invariant 5).
- **Threads and message notifications** belong to `threads` (spec 9).
- **In-platform application forms, CV forwarding, company accounts, job
  scraping and calendar sync** are not in V1.
- **A UI to edit the nudge thresholds.** The thresholds are service
  configuration here (see assumption A4).
- **AWS resources.** No SQS queue, SES identity or other cloud resource is
  provisioned; `infra-baseline` (spec 12) wires the cloud implementations.

### Stated assumptions

Decisions this document takes where the PRD is silent or loose. Each is also
listed under Open Questions for confirmation.

- **A1. Candidate identity.** An application is tied to the Candidate's
  Account_Identifier. `candidate-service` confirms eligibility; this spec does
  not copy candidate profile data into `application-service`.
- **A2. Who may apply.** Only a Candidate whose lifecycle state is
  `Approved_Active` may create an application. Reading and updating an
  existing own application does not require a lifecycle check.
- **A3. Nudge scope.** The 7, 14 and 30 day rules apply only to applications in
  `Submitted`, following PRD §8.2 ("no update after Submitted"). Applications
  in `Interviewing` and `Offer` are not nudged or staled.
- **A4. Thresholds are configuration.** PRD §8.2 says "admin-adjustable".
  This spec makes the 7, 14 and 30 day values service configuration with those
  defaults, with no admin screen.
- **A5. One application is permanent per job.** Because a closed job that is
  re-posted is a new job (PRD §8, rule 5), the uniqueness rule is one
  application per Candidate per job identifier. A `Withdrawn`, `Rejected` or
  `Declined_By_Candidate` application stays the Candidate's one application for
  that job; it does not permit a second one.
- **A6. Existing applications survive job changes.** When a job is paused,
  closed or expires, existing applications on it stay readable and updatable.
  Only creating a new application requires the job to be open.
- **A7. Reactivation targets.** From `Stale`, the Candidate may report
  `Submitted`, `Interviewing`, `Offer`, `Rejected` or `Withdrawn`. Reporting
  `Submitted` restarts the nudge clock.
- **A8. Admin override reach.** An HL_Admin may set any status other than the
  current one, including from terminal statuses. Moving out of `Hired` does not
  reverse an already applied `Placed` lifecycle state.
- **A9. Referral_Count definition.** The count is the number of applications on
  the job that have ever reached `Submitted`, including those since moved to
  `Interviewing`, `Offer`, `Hired`, `Rejected`, `Withdrawn`, `Declined_By_Candidate`
  or `Stale`. A job with no such applications has a count of 0.
- **A10. Active statuses.** "Active" for counts means `Interested`, `Submitted`,
  `Interviewing` and `Offer`. `Stale` and every terminal status are excluded.
- **A11. No automatic outcomes.** `Placed` follows `Hired` as the roadmap
  requires, but the Platform never marks an application `Rejected` or `Hired`
  by itself.

## Glossary

- **Platform**: The Hasoub Talent Bridge system as a whole.
- **Application_Service**: The `application-service` backend application;
  source of truth for Applications, their lifecycle and the
  Application_Timeline.
- **Job_Service**: The `job-service` backend application; source of truth for
  Jobs. Consumed through the Job_Read_Contract.
- **Candidate_Service**: The `candidate-service` backend application; source of
  truth for the candidate lifecycle state.
- **Identity_Service**: The `identity-service` backend application; verifies
  Sessions and supplies contact details.
- **Frontend**: The React single-page application that talks to the Platform
  through a single public API origin.
- **Role**: One of `HL_Admin`, `Candidate`, `Referrer`.
- **Session**: An authenticated context carrying the Account_Identifier and the
  Role of the acting Account.
- **Account_Identifier**: The stable identifier issued by Identity_Service for
  an Account.
- **Job_Read_Contract**: The service-to-service read API of Job_Service, as
  defined by `referrers-and-jobs` Requirement 12. A job accepts new Candidate
  activity only WHILE its Is_Open value is true.
- **Application**: The record of one Candidate's pursuit of one Job, owned by
  Application_Service, holding the Candidate's Account_Identifier, the Job
  identifier, the Application_Status, a created timestamp and a last status
  change timestamp. It holds no copy of Job fields.
- **Application_Status**: One of `Interested`, `Submitted`, `Interviewing`,
  `Offer`, `Hired`, `Rejected`, `Withdrawn`, `Declined_By_Candidate`, `Stale`.
- **Terminal_Status**: One of `Hired`, `Rejected`, `Withdrawn`,
  `Declined_By_Candidate`.
- **Active_Status**: One of `Interested`, `Submitted`, `Interviewing`, `Offer`
  (assumption A10).
- **Application_Transition_Table**: The data table of permitted
  (from-status, to-status) pairs for Candidate-initiated changes, defined in
  Requirement 3.
- **Apply_Action**: The Candidate's click on Apply, which records `Interested`
  and yields the Application_Link.
- **Application_Link**: The external URL of the Job, taken from the
  Job_Read_Contract and never stored as canonical data in Application_Service.
- **Self_Report**: A Candidate-initiated status change on the Candidate's own
  Application.
- **Override**: An HL_Admin-initiated status change on any Application.
- **Application_Timeline**: The append-only record in Application_Service of
  every Application status transition, each entry carrying the Application
  identifier, the originating status (absent at creation), the resulting
  status, the acting actor identifier, the actor kind (`Candidate`,
  `HL_Admin` or `System`), whether it was an Override, and a timestamp.
- **System_Actor**: The reserved actor identifier Application_Service records
  for transitions it applies itself, such as the move to `Stale`.
- **Submission_Marker**: The timestamp on an Application of the first time it
  reached `Submitted`, or reached `Interviewing`, `Offer` or `Hired` without
  having been `Submitted`. Once set it is never cleared.
- **Nudge_Cycle**: One continuous period in which an Application is in
  `Submitted`. It starts at each entry into `Submitted` and ends when the
  Application leaves `Submitted`.
- **Nudge_Thresholds**: The three day counts (default 7, 14, 30) measured from
  the start of a Nudge_Cycle.
- **Email_Nudge**: The email to the Candidate sent at the first threshold.
- **Needs_Attention_Flag**: A boolean on an Application, true from the second
  threshold until the Application leaves `Submitted`.
- **Stale_Sweep**: The background process that evaluates Nudge_Thresholds and
  applies the Email_Nudge, the Needs_Attention_Flag and the move to `Stale`.
- **Referral_Job**: A Job whose Source is `Referral` in the Job_Read_Contract.
- **Referral_Count**: A non-negative integer for one Job, as defined by
  assumption A9.
- **Referral_Count_Contract**: The service-to-service read API of
  Application_Service that returns Referral_Count values to Job_Service.
- **Placement_Request**: The internal request from Application_Service to
  Candidate_Service to move a Candidate from `Approved_Active` to `Placed`.
- **Internal_Api_Key**: The shared secret a calling service presents to reach
  an internal contract, following the existing convention in the Platform.
- **Dependency_Unavailable**: The result Application_Service returns when a
  required cross-service contract times out, is unreachable or errors.
- **Clock**: The injectable source of the current time, so that time-based
  behavior is testable without waiting.

## Requirements

### Requirement 1: Apply and record Interested

**User Story:** As an approved Candidate, I want to click Apply on an open job
and be sent to the company's site, so that I can apply there while HL sees that
I am pursuing the job.

#### Acceptance Criteria

1. WHEN a Candidate whose lifecycle state is `Approved_Active` performs the Apply_Action on a Job whose Is_Open is true and who has no Application for that Job, THE Application_Service SHALL create exactly one Application with status `Interested` and SHALL return the Application together with the Job's Application_Link.
2. WHEN an Application is created, THE Application_Service SHALL append exactly one Application_Timeline entry with no originating status, the resulting status `Interested`, the Candidate as actor and the timestamp, atomically with the Application record.
3. WHEN the Frontend receives a successful Apply_Action result, THE Frontend SHALL open the Application_Link in a new browser tab and SHALL keep the Candidate on the Platform.
4. IF the Apply_Action is performed by a Candidate who already has an Application for that Job, THEN THE Application_Service SHALL return the existing Application and the Application_Link and SHALL NOT create a second Application or append an Application_Timeline entry.
5. IF the Apply_Action targets a Job whose Is_Open is false, including a `Paused`, `Closed` or expired Job, THEN THE Application_Service SHALL reject it with a conflict result indicating the Job is not open, and SHALL NOT create an Application.
6. IF the Apply_Action targets a Job identifier that Job_Service reports as not found, THEN THE Application_Service SHALL reject it with a not-found result and SHALL NOT create an Application.
7. IF the Apply_Action is performed by a Candidate whose lifecycle state is anything other than `Approved_Active`, or who has no candidate record, THEN THE Application_Service SHALL reject it with a forbidden result and SHALL NOT create an Application.
8. IF the Apply_Action fails for any reason, THEN THE Frontend SHALL NOT open the Application_Link and SHALL show a localized message for that failure.
9. THE Application_Service SHALL determine Is_Open and the Application_Link from the Job_Read_Contract on every Apply_Action and SHALL NOT use a client-supplied job state or link.
10. THE Application_Service SHALL NOT apply any suitability score, band or score threshold to the Apply_Action.

### Requirement 2: One application per Candidate per job

**User Story:** As HasoubLabs, I want each Candidate to have at most one
application per job, so that the pipeline is not inflated by duplicates.

#### Acceptance Criteria

1. THE Application_Service SHALL permit at most one Application for any given pair of Candidate Account_Identifier and Job identifier.
2. IF two or more Apply_Actions for the same Candidate and Job are received concurrently, THEN THE Application_Service SHALL create at most one Application and SHALL return that one Application to every request.
3. THE Application_Service SHALL enforce the rule in criterion 1 in the data store itself, in addition to the service layer, so that no code path can create a duplicate.
4. IF an Application for the pair exists in a Terminal_Status or in `Stale`, THEN THE Application_Service SHALL treat that Application as the pair's one Application and SHALL NOT create another (assumption A5).
5. WHEN a Job is re-posted, THE Application_Service SHALL treat the re-posted Job as a new Job with its own identifier, so that a Candidate may have an Application for it.
6. THE Application_Service SHALL NOT permit any request to change the Candidate Account_Identifier or the Job identifier of an existing Application.

### Requirement 3: Application status lifecycle

**User Story:** As HasoubLabs, I want every application to follow one defined
set of stages, so that status means the same thing to candidates and admins.

#### Acceptance Criteria

1. THE Application_Service SHALL represent each Application's status as exactly one Application_Status.
2. THE Application_Service SHALL hold the permitted Candidate-initiated transitions as the Application_Transition_Table data rather than as scattered conditionals.
3. THE Application_Transition_Table SHALL permit exactly these Self_Report transitions: `Interested` to `Submitted`; `Interested` to `Withdrawn`; `Submitted` to `Interviewing`; `Submitted` to `Rejected`; `Submitted` to `Withdrawn`; `Interviewing` to `Offer`; `Interviewing` to `Rejected`; `Interviewing` to `Withdrawn`; `Offer` to `Hired`; `Offer` to `Declined_By_Candidate`; `Offer` to `Withdrawn`; `Stale` to `Submitted`; `Stale` to `Interviewing`; `Stale` to `Offer`; `Stale` to `Rejected`; `Stale` to `Withdrawn`.
4. THE Application_Service SHALL permit the transition from `Submitted` to `Stale` only to the System_Actor.
5. THE Application_Service SHALL treat every Terminal_Status as having no permitted Self_Report transition out of it.
6. IF a Self_Report requests a pair of originating and resulting status that is not in the Application_Transition_Table, THEN THE Application_Service SHALL reject it with a conflict result indicating the current status, SHALL leave the Application unchanged and SHALL NOT append an Application_Timeline entry.
7. WHEN any transition is applied, THE Application_Service SHALL append exactly one Application_Timeline entry, atomically with the status change.
8. IF two or more status changes are requested concurrently for the same Application, THEN THE Application_Service SHALL apply at most one and SHALL reject every other under criterion 6 or the idempotency rule in Requirement 4, so that the Application retains exactly one status.
9. WHEN an Application enters `Submitted`, `Interviewing`, `Offer` or `Hired` and its Submission_Marker is not set, THE Application_Service SHALL set the Submission_Marker to the transition timestamp.
10. THE Application_Service SHALL NOT mark any Application `Rejected` or `Hired` except as a Self_Report or an Override.

### Requirement 4: Candidate self-reporting

**User Story:** As a Candidate, I want to tell the Platform when I submitted
and how each stage went, so that HL knows where I stand without chasing me.

#### Acceptance Criteria

1. WHEN a Candidate performs "I submitted my application" on their own Application whose status is `Interested`, THE Application_Service SHALL set the status to `Submitted`.
2. WHEN a Candidate reports a later stage on their own Application and the requested transition is in the Application_Transition_Table, THE Application_Service SHALL set the requested status.
3. IF a Candidate requests a status change on an Application belonging to another Candidate, THEN THE Application_Service SHALL respond with a not-found result and SHALL NOT change that Application.
4. IF a Self_Report requests the status the Application already holds, THEN THE Application_Service SHALL return the current Application unchanged and SHALL NOT append an Application_Timeline entry.
5. IF a Self_Report names a value that is not an Application_Status, or names `Stale`, THEN THE Application_Service SHALL reject it with a validation error and SHALL NOT change the Application.
6. WHEN a Self_Report is applied, THE Application_Service SHALL record the Candidate as the actor.
7. THE Application_Service SHALL NOT require any other input than the target status for a Self_Report.
8. WHILE an Application is in a Terminal_Status, THE Application_Service SHALL reject every Self_Report on it under Requirement 3 criterion 6.
9. WHEN the Application_Service applies a Self_Report, THE Application_Service SHALL NOT require the Job's Is_Open to be true (assumption A6).

### Requirement 5: HL_Admin override

**User Story:** As an HL Admin, I want to correct any application's stage, so
that the record stays right when a candidate forgets or reports wrongly.

#### Acceptance Criteria

1. WHEN an HL_Admin requests an Override of an Application to any Application_Status other than `Stale` and other than its current status, THE Application_Service SHALL set that status.
2. WHEN an Override is applied, THE Application_Service SHALL append exactly one Application_Timeline entry carrying the HL_Admin as actor, the actor kind `HL_Admin` and the Override indicator.
3. THE Application_Service SHALL permit an Override to originate from any status, including a Terminal_Status and `Stale`.
4. IF an Override requests the Application's current status, THEN THE Application_Service SHALL return the Application unchanged and SHALL NOT append an Application_Timeline entry.
5. IF an Override names `Stale` or a value that is not an Application_Status, THEN THE Application_Service SHALL reject it with a validation error and SHALL NOT change the Application.
6. IF an Override targets an Application that does not exist, THEN THE Application_Service SHALL respond with a not-found result.
7. IF an Override is requested through a Session whose Role is not `HL_Admin`, THEN THE Application_Service SHALL reject it with a forbidden result and SHALL NOT change any Application.
8. WHEN an Override moves an Application out of `Hired`, THE Application_Service SHALL NOT reverse any Placed lifecycle state already applied by Candidate_Service (assumption A8).
9. THE Application_Service SHALL NOT provide an Override that creates an Application, changes its Candidate or Job, or edits or deletes an Application_Timeline entry.

### Requirement 6: Application timeline and audit

**User Story:** As an HL Admin, I want every status change on every application
recorded with who made it and when, so that the history can be trusted.

#### Acceptance Criteria

1. THE Application_Service SHALL record every Application_Status transition, including creation, Self_Report, Override and system transitions, as an Application_Timeline entry carrying the originating status, the resulting status, the actor identifier, the actor kind and a timestamp taken from the Clock.
2. THE Application_Service SHALL treat the Application_Timeline as append-only, so that an existing entry cannot be modified or removed, and SHALL reject any request attempting to do so.
3. THE Application_Service SHALL NOT apply a status change without its Application_Timeline entry, so that either both are persisted or neither is.
4. WHEN an HL_Admin requests the Application_Timeline of an Application, THE Application_Service SHALL return all entries in ascending timestamp order with a stable tie-break by append order.
5. WHEN a Candidate requests the status history of their own Application, THE Application_Service SHALL return the status, actor kind and timestamp of each entry and SHALL NOT return the actor identifier of an HL_Admin or whether an entry was an Override.
6. IF a Candidate requests the history of another Candidate's Application, THEN THE Application_Service SHALL respond with a not-found result.
7. THE Application_Service SHALL NOT include in any Application_Timeline entry the Job description, the Candidate's profile data, CV content or any note.

### Requirement 7: Candidate and HL_Admin application views

**User Story:** As a Candidate, I want to see my own applications and their
status, and as an HL Admin I want to see everyone's, so that each of us knows
where things stand.

#### Acceptance Criteria

1. WHEN a Candidate lists their applications, THE Application_Service SHALL return only Applications whose Candidate Account_Identifier equals the Session's Account_Identifier, in every status, ordered by last status change timestamp descending with a stable tie-break by Application identifier.
2. WHEN a Candidate requests their own Application for a given Job, THE Application_Service SHALL return it, and WHERE none exists SHALL respond with a not-found result so the Frontend can show the Apply control.
3. WHEN the Application_Service returns Applications, THE Application_Service SHALL enrich each with the Job's title, company name, Is_Open and Application_Link obtained from the Job_Read_Contract in one batched request per page.
4. IF the Job_Read_Contract is unavailable while listing Applications, THEN THE Application_Service SHALL return the Applications without the Job fields and with a marker that the Job details are unavailable, and SHALL NOT fail the request.
5. WHEN an HL_Admin lists Applications, THE Application_Service SHALL support filtering by status, by Job identifier, by Candidate Account_Identifier and by the Needs_Attention_Flag, and SHALL return pages of at most 100 with a default page size of 20, ordered by last status change timestamp descending with a stable tie-break by Application identifier.
6. WHEN an HL_Admin requests one Application, THE Application_Service SHALL return its fields, its Job fields as in criterion 3, and its Application_Timeline.
7. WHEN an HL_Admin lists Applications, THE Application_Service SHALL include a count of Applications in Active_Status for the applied filter, and SHALL exclude `Stale` Applications from that count.
8. THE Application_Service SHALL keep `Stale` Applications visible to an HL_Admin in every list and read.
9. THE Application_Service SHALL use distinct response schemas for the Candidate and HL_Admin representations rather than one schema with fields blanked out.
10. THE Application_Service SHALL NOT return a suitability score, band or explanation in any representation.
11. WHEN an HL_Admin lists or reads Applications, THE Application_Service SHALL enrich each with the Candidate's full name, candidate record identifier and lifecycle state obtained from the Candidate_Service contract in one batched request per page, so that the HL_Admin can tell whose Application it is and open the candidate file.
12. IF the Candidate_Service contract is unavailable while an HL_Admin lists or reads Applications, THEN THE Application_Service SHALL return the Applications without the Candidate fields and with a marker that the Candidate details are unavailable, and SHALL NOT fail the request.

### Requirement 8: Nudges at 7, 14 and 30 days

**User Story:** As HasoubLabs, I want candidates who go quiet after submitting
to be nudged and then flagged, so that the pipeline stays accurate without
admins chasing people.

#### Acceptance Criteria

1. WHILE an Application is in `Submitted` and the first Nudge_Threshold (default 7 days) has elapsed since the start of its Nudge_Cycle, THE Stale_Sweep SHALL send exactly one Email_Nudge to the Candidate for that Nudge_Cycle.
2. WHILE an Application is in `Submitted` and the second Nudge_Threshold (default 14 days) has elapsed since the start of its Nudge_Cycle, THE Stale_Sweep SHALL set the Needs_Attention_Flag.
3. WHEN the Application leaves `Submitted` by any means, THE Application_Service SHALL clear the Needs_Attention_Flag.
4. THE Stale_Sweep SHALL apply each threshold action at most once per Nudge_Cycle, even if the sweep runs repeatedly, runs concurrently or is redelivered.
5. WHEN the Application_Service restarts a Nudge_Cycle, THE Application_Service SHALL clear the recorded threshold actions so that the thresholds apply again to the new Nudge_Cycle.
6. WHEN the Stale_Sweep has been unavailable and several thresholds have elapsed, THE Stale_Sweep SHALL apply each elapsed threshold action once, in ascending threshold order.
7. WHEN the Stale_Sweep applies the third Nudge_Threshold to an Application in the same run as the first, THE Stale_Sweep SHALL NOT send the Email_Nudge for that Application.
8. THE Application_Service SHALL render the Email_Nudge through the transactional-email infrastructure in the Candidate's preferred locale (English, Arabic or Hebrew), naming the Job's title and company name and linking to the Candidate's applications view.
9. THE Application_Service SHALL obtain the Candidate's email address and preferred locale from the Identity_Service contract and SHALL NOT store them.
10. IF the Email_Nudge cannot be sent because the email infrastructure, the Identity_Service contract or the Job_Read_Contract fails, THEN THE Stale_Sweep SHALL leave the nudge unrecorded as sent so that a later sweep retries it, and SHALL NOT fail the other Applications in the run.
11. IF the Email_Nudge was accepted by the email infrastructure and the sweep is run again, THEN THE Stale_Sweep SHALL NOT send a second Email_Nudge for the same Nudge_Cycle.
12. THE Application_Service SHALL validate at startup that the Nudge_Thresholds are positive integers in strictly ascending order, and SHALL refuse to start otherwise.
13. THE Stale_Sweep SHALL obtain the current time from the Clock.
14. THE Stale_Sweep SHALL run without any AWS resource, using the local queue/worker implementation selected by configuration.

### Requirement 9: Stale applications and reactivation

**User Story:** As HasoubLabs, I want long-silent applications marked stale and
kept out of active counts, and I want candidates to be able to bring them back
by updating their status.

#### Acceptance Criteria

1. WHILE an Application is in `Submitted` and the third Nudge_Threshold (default 30 days) has elapsed since the start of its Nudge_Cycle, THE Stale_Sweep SHALL transition the Application to `Stale` with the System_Actor as actor.
2. WHEN the move to `Stale` is applied, THE Application_Service SHALL append exactly one Application_Timeline entry with actor kind `System`.
3. IF the move to `Stale` is requested for an Application that is no longer in `Submitted`, THEN THE Application_Service SHALL leave it unchanged and SHALL NOT append an Application_Timeline entry.
4. WHILE an Application is `Stale`, THE Application_Service SHALL exclude it from every Active_Status count.
5. WHILE an Application is `Stale`, THE Application_Service SHALL keep it visible to the Candidate and to an HL_Admin.
6. WHEN a Candidate reports a status permitted from `Stale` in the Application_Transition_Table, THE Application_Service SHALL apply it as a reactivation.
7. WHEN a reactivation reports `Submitted`, THE Application_Service SHALL start a new Nudge_Cycle.
8. WHEN a reactivation reports `Interviewing` or `Offer`, THE Application_Service SHALL NOT start a Nudge_Cycle (assumption A3).
9. WHEN the Candidate performs "I submitted my application" or any Self_Report on a `Stale` Application, THE Application_Service SHALL NOT require any extra confirmation step.
10. THE Application_Service SHALL NOT delete a `Stale` Application or its Application_Timeline.
11. WHEN a `Stale` Application is reactivated, THE Application_Service SHALL keep its Submission_Marker unchanged, so that Referral_Count does not change.

### Requirement 10: Hired and Placed

**User Story:** As HasoubLabs, I want a candidate who is hired to be marked
Placed, so that the candidate lifecycle reflects the outcome.

#### Acceptance Criteria

1. WHEN an Application transitions to `Hired` by a Self_Report or an Override, THE Application_Service SHALL issue a Placement_Request to Candidate_Service for that Application's Candidate.
2. WHEN Candidate_Service receives a Placement_Request for a Candidate whose lifecycle state is `Approved_Active`, THE Candidate_Service SHALL transition the Candidate to `Placed` and SHALL append a candidate timeline entry carrying the acting actor identifier, the originating Application identifier and a timestamp.
3. WHEN Candidate_Service receives a Placement_Request for a Candidate whose lifecycle state is already `Placed`, THE Candidate_Service SHALL return success without a second transition or timeline entry (idempotent).
4. IF Candidate_Service receives a Placement_Request for a Candidate whose lifecycle state is neither `Approved_Active` nor `Placed`, THEN THE Candidate_Service SHALL reject it with a conflict result and SHALL leave the lifecycle state unchanged.
5. IF the Placement_Request fails because Candidate_Service times out, is unreachable or errors, THEN THE Application_Service SHALL keep the `Hired` status and its Application_Timeline entry, and SHALL retry the Placement_Request until it succeeds or is rejected as a conflict.
6. THE Application_Service SHALL make each retry of a Placement_Request safe to repeat, using an idempotency key derived from the Application identifier.
7. THE Application_Service SHALL NOT roll back a `Hired` status because a Placement_Request failed.
8. WHEN the Candidate_Service rejects a Placement_Request as a conflict, THE Application_Service SHALL record the outcome for HL_Admin visibility on the Application and SHALL stop retrying it.
9. THE Candidate_Service SHALL accept a Placement_Request only through a service-to-service contract that requires the Internal_Api_Key and is not routed publicly.
10. THE Candidate_Service SHALL NOT expose any Placement_Request or application data to a Candidate in a response beyond the resulting lifecycle state the Candidate already sees.
11. THE Application_Service SHALL NOT transition any other Application of a Placed Candidate because of the placement.

### Requirement 11: Referral count

**User Story:** As a Referrer, I want to see how many candidates reached
Submitted through my referral job and nothing else, so that I know the
referral is useful without seeing the candidate pool.

#### Acceptance Criteria

1. WHEN Job_Service requests Referral_Count values for a list of up to 100 Job identifiers through the Referral_Count_Contract, THE Application_Service SHALL return, for each identifier, the number of Applications for that Job whose Submission_Marker is set.
2. THE Application_Service SHALL return a count of 0 for a Job identifier that has no Application with a Submission_Marker, rather than omitting it.
3. THE Application_Service SHALL return only integers in the Referral_Count_Contract and SHALL NOT return any Candidate identifier, name, status or timestamp.
4. THE Application_Service SHALL count each Candidate at most once per Job.
5. THE Application_Service SHALL count an Application that has since been moved to `Stale`, `Rejected`, `Withdrawn`, `Declined_By_Candidate`, `Interviewing`, `Offer` or `Hired` if its Submission_Marker is set.
6. THE Application_Service SHALL NOT count an Application that has never had its Submission_Marker set, including one still in `Interested`.
7. THE Application_Service SHALL require the Internal_Api_Key for the Referral_Count_Contract, SHALL NOT route it publicly, and SHALL reject a missing or incorrect key with an unauthenticated result before executing any read.
8. IF the Referral_Count_Contract request lists more than 100 identifiers, THEN THE Application_Service SHALL reject it with a validation error.
9. WHERE Job_Service is configured with the Application_Service Referral_Count_Source, THE Job_Service SHALL obtain Referral_Count values through the Referral_Count_Contract and SHALL keep reporting `unavailable` when the contract fails, as `referrers-and-jobs` Requirement 13 defines.
10. THE Application_Service SHALL NOT make the Referral_Count available through any endpoint reachable by a Candidate or a Referrer.
11. FOR ALL sequences of status changes on an Application, THE Referral_Count of its Job SHALL never decrease because of that Application (monotonicity property).

### Requirement 12: Authorization matrix and row-level rules

**User Story:** As HasoubLabs, I want application access rules enforced on the
server for every role, so that no client can see or change more than the PRD
permits.

#### Acceptance Criteria

1. THE Application_Service SHALL enforce each endpoint's allowed Roles as a router-level dependency and SHALL additionally apply a service-layer row-level rule, independently of one another and of any Frontend enforcement.
2. THE Application_Service SHALL permit the following by Role: `Candidate` creates an Application through the Apply_Action and reads and Self_Reports only their own Applications; `HL_Admin` reads every Application and Application_Timeline and performs Overrides; `Referrer` has no access to any Application_Service public endpoint.
3. THE Application_Service SHALL reject a request carrying no valid Session with an unauthenticated result, evaluated before any Role or row-level check.
4. THE Application_Service SHALL reject a valid Session whose Role is not permitted for the endpoint with a forbidden result.
5. WHERE an endpoint returns Applications, WHILE the Session Role is `Candidate`, THE Application_Service SHALL return only Applications whose Candidate Account_Identifier equals the Session's Account_Identifier, regardless of any filter parameter supplied.
6. IF a Session's Account is `Disabled` or its token is invalid or expired, THEN THE Application_Service SHALL reject the request with an unauthenticated result.
7. IF a request to any Application_Service public endpoint is received through a Session whose Role is not one of the three recognized Roles, THEN THE Application_Service SHALL reject it with a forbidden result.
8. THE Application_Service SHALL NOT return any admin note, one-on-one write-up or internal assessment in any response, and SHALL NOT obtain them from Candidate_Service.
9. THE Application_Service SHALL NOT expose any Candidate data to a Referrer, either directly or through a count.
10. THE Application_Service SHALL NOT accept a Role, Account_Identifier or lifecycle state from the request body or query as authoritative.

### Requirement 13: Cross-service contracts, data ownership and failure behavior

**User Story:** As an engineer, I want application-service decoupled from the
services it depends on, so that each service can change and fail on its own.

#### Acceptance Criteria

1. THE Application_Service SHALL own the Application and Application_Timeline data and SHALL NOT read or write any table of Job_Service, Candidate_Service or Identity_Service.
2. THE Application_Service SHALL obtain Job data only through the Job_Read_Contract, and SHALL NOT store a Job field other than the Job identifier as canonical data.
3. THE Application_Service SHALL obtain candidate eligibility and lifecycle state only through a published Candidate_Service contract, and SHALL apply placement only through the Placement_Request.
4. THE Application_Service SHALL obtain Session information through the Identity_Service contract used by the other services, and the Candidate's email address and preferred locale through the Identity_Service contact contract.
5. THE Application_Service SHALL make every outbound HTTP call through a typed client in its own `app/clients/`, with a configured timeout not exceeding 10 seconds, and not from routers or business logic.
6. IF the Job_Read_Contract is unavailable during an Apply_Action, THEN THE Application_Service SHALL reject the request with a Dependency_Unavailable result and SHALL NOT create an Application, so that Apply fails closed.
7. IF Candidate_Service is unavailable during an Apply_Action, THEN THE Application_Service SHALL reject the request with a Dependency_Unavailable result and SHALL NOT create an Application.
8. IF the Identity_Service contract is unavailable while verifying a Session, THEN THE Application_Service SHALL reject the request with a Dependency_Unavailable result and SHALL NOT return any Application.
9. THE Application_Service SHALL NOT call Candidate_Service, Job_Service or Identity_Service to answer a Referral_Count_Contract request.
10. THE Application_Service SHALL NOT import any ORM model, repository or business logic from another service.
11. THE Candidate_Service SHALL publish the contract it exposes for Application_Service, including candidate eligibility and the Placement_Request, through its OpenAPI schema.
12. THE Application_Service SHALL publish its Candidate-facing, HL_Admin-facing and Referral_Count_Contract schemas through its OpenAPI schema.
13. THE Application_Service SHALL document the version of each contract it exposes, so that a breaking change requires a new version path.
14. THE Application_Service SHALL NOT include internal service addresses or Internal_Api_Key values in any response.

### Requirement 14: Frontend flows

**User Story:** As a Candidate or HL Admin, I want clear screens for applying,
tracking and overriding, in my own language and reading direction, so that I
can use the Platform without help.

#### Acceptance Criteria

1. WHEN a Candidate views an open job they have no Application for, THE Frontend SHALL show an Apply control.
2. WHEN a Candidate activates the Apply control, THE Frontend SHALL call the Apply_Action and, on success, open the Application_Link in a new tab and show the Application's status.
3. WHEN a Candidate views a job they already have an Application for, THE Frontend SHALL show the Application's status in place of the Apply control, together with the stage actions permitted by the Application_Transition_Table.
4. WHILE an Application is in `Interested`, THE Frontend SHALL show the "I submitted my application" action.
5. WHEN a Candidate opens their applications view, THE Frontend SHALL list their Applications with status, job title, company name and last status change, and SHALL show `Stale` Applications with a visible reactivation action.
6. WHEN an HL_Admin opens the applications view, THE Frontend SHALL list Applications with filters for status, job and Needs_Attention_Flag, and SHALL provide an Override action with a confirmation step.
7. WHEN an HL_Admin opens an Application, THE Frontend SHALL show its Application_Timeline.
8. WHEN a status change is rejected by the server, THE Frontend SHALL show a localized message and SHALL refresh the displayed status.
9. THE Frontend SHALL provide every user-facing string, including each Application_Status label, in English, Arabic and Hebrew through i18n keys.
10. THE Frontend SHALL render every new screen correctly in right-to-left layout and SHALL display job titles and company names with bidirectional text handling.
11. THE Frontend SHALL NOT show any Application control to a Referrer and SHALL NOT show a Candidate-level detail to a Referrer.
12. IF the Candidate's browsing is not available or the Job is no longer open, THEN THE Frontend SHALL NOT show the Apply control.

## Non-Functional Requirements

### NFR 1 — Reliability and idempotency

1. THE Application_Service SHALL make every background action (Email_Nudge, Needs_Attention_Flag, move to `Stale`, Placement_Request) idempotent, so that a repeated or concurrent run produces the same final state as a single run.
2. THE Application_Service SHALL keep a failed background action retryable without manual repair.
3. THE Stale_Sweep SHALL process each Application independently, so that a failure on one Application does not stop the run.

### NFR 2 — Security and privacy

1. THE Application_Service SHALL reject missing or invalid credentials on every internal contract before executing any lookup.
2. THE Platform SHALL refuse to start a service in a non-development environment with a default internal key value.
3. THE Application_Service SHALL NOT write the Candidate's email address, the Application_Link query string or any token to application logs.
4. THE Application_Service SHALL escape or reject any unrecognized field on request bodies rather than ignore it.

### NFR 3 — Performance

1. WHEN a Candidate or HL_Admin lists Applications, THE Application_Service SHALL return a page within 1 second at the 95th percentile for 10,000 stored Applications on the local development stack, excluding the Job_Read_Contract call.
2. THE Stale_Sweep SHALL evaluate its candidates in bounded batches, so that one run does not hold a database transaction open across the whole result set.

### NFR 4 — Local-first operation

1. THE Application_Service SHALL run all of its behavior, including background work and email delivery, on the local development stack without any AWS account or resource.
2. THE Application_Service SHALL select the local or cloud implementation of the background queue and email sender by configuration, with no change to business logic.

### NFR 5 — Accessibility and localisation

1. THE Frontend SHALL give each new interactive control an accessible name in the active language.
2. THE Frontend SHALL NOT convey an Application_Status by colour alone.

## Out of Scope

- Admin dashboard queues, the "Needs attention" list UI, pipeline board,
  analytics and CSV export (spec 11).
- Suitability scores, bands, ranking and the below-70 soft confirmation
  (spec 10).
- Threads and message batching (spec 9).
- Any in-platform application form, CV forwarding or company account.
- An admin screen to edit the nudge thresholds.
- Reversing the `Placed` lifecycle state.
- Automatic acceptance or rejection of any application.
- Writing application events into the candidate file view; `candidate-file-and-admin-notes`
  (spec 6) is done, and surfacing applications there is a follow-up that
  consumes the HL_Admin read API defined here.
- AWS infrastructure, SQS provisioning and SES configuration (spec 12).

## Open Questions

1. **Nudge scope (A3).** Should the nudge and stale rules also run while an
   Application is in `Interviewing` or `Offer`? This draft follows the PRD
   wording and applies them to `Submitted` only.
2. **Re-applying after Withdrawn (A5).** Should a Candidate who withdrew be
   allowed to apply again to the same open job? This draft says no: the
   Withdrawn Application remains the one Application, and HL can Override it.
3. **Nudge thresholds (A4).** PRD §8.2 calls them "admin-adjustable". This
   draft treats them as service configuration with no screen. Is a screen
   needed in V1?
4. **Referral_Count and Interested (A9).** The draft counts any Application
   that ever reached `Submitted`. Confirm that a direct admin Override from
   `Interested` to `Interviewing` should also count.
5. **Active counts (A10).** Confirm that `Interested` belongs among the
   Active_Status values.
6. **Other applications after Placed.** This draft leaves a Placed
   Candidate's other Applications untouched, so they eventually go `Stale`.
   Should HL be prompted to close them?
7. **Override reason.** The PRD asks only that overrides be logged with the
   actor. This draft does not require a reason text. Add one?
8. **Admin file view.** Should the candidate file (spec 6) show a Candidate's
   Applications in this spec, or is that left to spec 11?
9. **Candidate-service change.** This spec adds an eligibility lookup and a
   Placement_Request contract to `candidate-service`. Confirm that it is
   acceptable for this spec to change that service, and that no separate
   spec is wanted.
