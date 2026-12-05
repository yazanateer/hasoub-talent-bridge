# Requirements Document

**Status:** approved (2026-12-04)

## Introduction

A Referral_Job carries a Referrer's personal referral link. Today a Candidate
can only see that "Referral available" and apply on the company's site. There
is no way to ask for the warm introduction that the PRD promises, and HL has
no record of who asked.

This feature adds the Referral_Request. An approved Candidate asks for a
referral on a Referral_Job. HL reviews the request and may forward it to the
Referrer who owns that job. The Referrer answers inside the Platform: marked
Referred, or declined. The Candidate and HL can follow the status at every step.
The Candidate and the Referrer never communicate with each other, and the
Referrer sees a request only after HL forwards it. The job application itself
still happens on the company's site (PRD invariant 6).

`application-service` owns this feature and its data, because it already owns
the Candidate's pursuit of jobs. It uses the published contracts of the
services that own the surrounding facts, and reads none of their data:

- `job-service` is the source of truth for jobs. Its Job_Read_Contract says
  whether a job is a Referral_Job, whether it is open, and which Account posted
  it.
- `candidate-service` is the source of truth for the candidate lifecycle and for
  the Candidate's name.
- `identity-service` verifies sessions and supplies the contact details and
  preferred language of the people who receive email.

Notifications reuse the transactional-email infrastructure. No new
microservice, no AWS resource and no new thread kind is added.

### Scope boundaries

In scope:

- The Referral_Request, its lifecycle as a transition table, and its
  append-only Referral_History (`application-service`).
- Candidate create, own list, own detail and own history.
- HL_Admin list with filters, detail, forward, decline and full history.
- Referrer list and detail of forwarded requests, and the two responses.
- Email notifications to HL, the Referrer and the Candidate.
- Frontend pages for the three Roles, in English, Arabic and Hebrew with RTL.
- Automated tests, including one local end-to-end run.

Out of scope: see the Out of Scope section.

### Stated assumptions

Decisions this document takes where the brief or the PRD is silent. Each is
also listed under Open Questions.

- **A1. Two active states are enough.** The brief suggests `Requested` and
  `With_HL`. The existing workflow has no step in which an HL_Admin claims or
  assigns work: every HL_Admin sees every item and acts directly (Application
  override, referrer approval queue). A claim step would add a transition,
  a race between two admins and a status that tells the Candidate nothing new.
  This draft therefore keeps four states: `Requested` (waiting for HL, which is
  the state HL reviews), `Sent_To_Referrer`, `Referred` and `Declined`. The
  Frontend labels `Requested` as "With HL" for the Candidate.
- **A2. One request per Candidate per Referral_Job, permanently.** This follows
  the existing rule for Applications (applications-external-flow A5). A
  `Declined` request stays the pair's one request; a second request is not
  allowed. HL has no override that reopens it in V1.
- **A3. What the Referrer sees of the Candidate.** The Candidate's full name
  only. No email address, CV, profile, score, note or lifecycle detail. The
  Candidate agrees to this at request time (Requirement 1). A Referrer who needs
  more asks HL through the existing Referrer to HL thread.
- **A4. No free text in a request.** A Referral_Request carries no message, note
  or reason, from any Role. This keeps Candidate and Referrer from talking
  through the request, and keeps internal HL remarks out of it.
- **A5. Existing Applications are independent.** Creating, forwarding or
  answering a Referral_Request never creates or changes an Application. The
  Apply action of `applications-external-flow` is available regardless of any
  Referral_Request.
- **A6. A closed job does not freeze a request.** Only creating and forwarding
  require the job to be open. A forwarded request on a job that later closes can
  still be answered.
- **A7. Decline carries no reason in V1.** See A4.

## Glossary

- **Platform**: The Hasoub Talent Bridge system as a whole.
- **Application_Service**: The `application-service` backend application; source
  of truth for Referral_Requests and the Referral_History.
- **Job_Service**: The `job-service` backend application; source of truth for
  Jobs, consumed through the Job_Read_Contract.
- **Candidate_Service**: The `candidate-service` backend application; source of
  truth for the candidate lifecycle state and the Candidate's name.
- **Identity_Service**: The `identity-service` backend application; verifies
  Sessions and supplies contact details and preferred languages.
- **Frontend**: The React single-page application that talks to the Platform
  through one public API origin.
- **Role**: One of `HL_Admin`, `Candidate`, `Referrer`.
- **Session**: An authenticated context carrying the Account_Identifier and the
  Role of the acting Account.
- **Account_Identifier**: The stable identifier issued by Identity_Service for
  an Account.
- **Referral_Job**: A Job whose Source is `Referral` in the Job_Read_Contract.
- **Is_Open**: The Job_Read_Contract value that is true only while a Job accepts
  new Candidate activity.
- **Owning_Referrer**: The Account whose Account_Identifier is the posted-by
  value of the Referral_Job.
- **Referral_Request**: The record of one Candidate's request for a referral on
  one Referral_Job, held by Application_Service. It stores the Candidate's
  Account_Identifier, the Job identifier, the Referral_Status, timestamps and,
  after forwarding, the Owning_Referrer's Account_Identifier. It stores no copy
  of any Job field, no referral link and no free text.
- **Referral_Status**: One of `Requested`, `Sent_To_Referrer`, `Referred`,
  `Declined`.
- **Terminal_Referral_Status**: `Referred` or `Declined`.
- **Active_Referral_Status**: `Requested` or `Sent_To_Referrer`.
- **Referral_Transition_Table**: The data table of permitted (from-status,
  to-status, permitted Role) triples, defined in Requirement 3.
- **Forward_Action**: The HL_Admin action that moves a request from `Requested`
  to `Sent_To_Referrer`.
- **Forwarded_Request**: A Referral_Request that has been through the
  Forward_Action, whatever its current status.
- **Referral_History**: The append-only record of every Referral_Status
  transition of a Referral_Request. Each entry holds the Referral_Request
  identifier, the previous status (absent at creation), the new status, the
  actor Account_Identifier, the actor Role and a timestamp.
- **Consent_Acknowledgement**: The Candidate's explicit confirmation, supplied
  with a request, that HL may share the Candidate's full name with the
  Owning_Referrer.
- **Candidate_Contract**: The published Candidate_Service contract that reports
  a Candidate's lifecycle state and full name.
- **Dependency_Unavailable**: The result Application_Service returns when a
  required cross-service contract times out, is unreachable or errors.
- **Clock**: The injectable source of the current time.

## Requirements

### Requirement 1: Candidate requests a referral

**User Story:** As an approved Candidate, I want to ask for a referral on a
Referral_Job, so that a senior engineer can introduce me at the company.

#### Acceptance Criteria

1. WHEN a Candidate whose lifecycle state is `Approved_Active` submits a request containing the identifier of an open Referral_Job and an affirmative Consent_Acknowledgement, and has no Referral_Request for that Job, THE Application_Service SHALL create one Referral_Request with status `Requested` and return it with its identifier, the Job identifier, the status `Requested` and the created timestamp taken from the Clock.
2. WHEN a Referral_Request is created, THE Application_Service SHALL append one Referral_History entry with no previous status, the new status `Requested`, the Candidate as actor and the Candidate Role, such that either both the Referral_Request and the entry persist or neither does.
3. WHEN a Candidate submits a request, THE Application_Service SHALL determine the Job's existence, Source and Is_Open from the Job_Read_Contract for that request, and SHALL NOT use any client-supplied job state or any value cached from an earlier request.
4. WHEN a Candidate submits a request, THE Application_Service SHALL determine the Candidate's lifecycle state from the Candidate_Contract for that request, and SHALL NOT use any client-supplied value or any value cached from an earlier request.
5. IF the Candidate's lifecycle state is anything other than `Approved_Active`, or the Candidate has no candidate record, THEN THE Application_Service SHALL reject the request with a forbidden result and SHALL NOT create a Referral_Request or append a Referral_History entry.
6. IF the Job identifier is not found in Job_Service, THEN THE Application_Service SHALL reject the request with a not-found result and SHALL NOT create a Referral_Request.
7. IF the Job exists and is not a Referral_Job, THEN THE Application_Service SHALL reject the request with a conflict result whose code states that the Job does not offer referrals, and SHALL NOT create a Referral_Request.
8. IF the Job is a Referral_Job and its Is_Open is false, THEN THE Application_Service SHALL reject the request with a conflict result whose code states that the Job is not open, and SHALL NOT create a Referral_Request.
9. IF the Consent_Acknowledgement is missing, null or any value other than an affirmative boolean, THEN THE Application_Service SHALL reject the request with a validation error naming the Consent_Acknowledgement field, and SHALL NOT create a Referral_Request.
10. IF the request body contains any field other than the Job identifier and the Consent_Acknowledgement (assumption A4), THEN THE Application_Service SHALL reject the request with a validation error naming the unrecognized field, and SHALL NOT create a Referral_Request.
11. THE Application_Service SHALL NOT apply any suitability score, band or threshold to a request (PRD invariant 5).
12. THE Application_Service SHALL NOT accept from the Candidate the choice of Referrer, a Referral_Status, a Role or a lifecycle value, and SHALL take the Candidate's Account_Identifier and Role only from the Session.
13. IF a request fails more than one check, THEN THE Application_Service SHALL report only the first failing check in this order: missing or invalid Session, validation errors (criteria 9, 10 and 15), Candidate eligibility (criterion 5), Job not found (criterion 6), not a Referral_Job (criterion 7), Job not open (criterion 8), existing request (Requirement 2 criteria 2 and 3).
14. IF the Job_Read_Contract or the Candidate_Contract times out, is unreachable or returns an error while a request is being processed, THEN THE Application_Service SHALL reject the request with a Dependency_Unavailable result within the configured timeout of Requirement 11 criterion 5, and SHALL NOT create a Referral_Request or append a Referral_History entry.
15. IF the Job identifier is missing, empty or not a valid Job identifier, THEN THE Application_Service SHALL reject the request with a validation error naming the Job identifier field, without calling the Job_Read_Contract, and SHALL NOT create a Referral_Request.

### Requirement 2: One request per Candidate per Referral_Job

**User Story:** As HasoubLabs, I want each Candidate to have at most one
request per Referral_Job, so that referrers and HL are not flooded with
duplicates.

#### Acceptance Criteria

1. THE Application_Service SHALL permit at most one Referral_Request for any pair of Candidate Account_Identifier and Job identifier, in every status (assumption A2).
2. IF a Candidate submits a request for a Job on which they already have a Referral_Request in an Active_Referral_Status, THEN THE Application_Service SHALL reject it with a conflict result whose code states that a request is already active and which carries the existing request's identifier and current status, and SHALL NOT create a Referral_Request, append a Referral_History entry or send an email.
3. IF a Candidate submits a request for a Job on which they already have a Referral_Request in a Terminal_Referral_Status, THEN THE Application_Service SHALL reject it with a conflict result whose code states that the request has already been answered and which carries the existing request's identifier and current status, and SHALL NOT create a Referral_Request, append a Referral_History entry or send an email.
4. IF two or more requests for the same Candidate and Job are received so that a later one starts before an earlier one has committed or failed, THEN THE Application_Service SHALL create exactly one Referral_Request with exactly one creation Referral_History entry, and SHALL reject every other request with the conflict result of criterion 2.
5. THE Application_Service SHALL enforce criterion 1 in the data store itself, in addition to the service layer, so that a violating write fails even when the service-layer check is bypassed.
6. WHEN a Candidate has Referral_Requests for different Jobs, THE Application_Service SHALL keep them independent, with no limit on their number in V1, and a Referral_Request of one Candidate SHALL NOT affect another Candidate's ability to request the same Job.
7. IF any request attempts to change the Candidate Account_Identifier or the Job identifier of an existing Referral_Request, THEN THE Application_Service SHALL reject it with a validation error and leave the Referral_Request unchanged.
8. IF a Candidate who already has a Referral_Request for a Job submits a request for that Job and the Job is no longer open, THEN THE Application_Service SHALL reject it with the conflict result of criterion 2 or criterion 3 for the existing request's status, not with the not-open result of Requirement 1 criterion 8.
9. IF a request fails before it is committed, including by Dependency_Unavailable, THEN THE Application_Service SHALL leave no Referral_Request or Referral_History entry, so that the Candidate can submit again for the same Job.

### Requirement 3: Referral lifecycle

**User Story:** As HasoubLabs, I want one defined set of stages and moves, so
that status means the same to the Candidate, HL and the Referrer.

#### Acceptance Criteria

1. THE Application_Service SHALL hold the permitted transitions as the Referral_Transition_Table data rather than as scattered conditionals.
2. THE Referral_Transition_Table SHALL permit exactly these transitions and no others: `Requested` to `Sent_To_Referrer` by `HL_Admin`; `Requested` to `Declined` by `HL_Admin`; `Sent_To_Referrer` to `Referred` by `Referrer`; `Sent_To_Referrer` to `Declined` by `Referrer`; `Sent_To_Referrer` to `Declined` by `HL_Admin`.
3. THE Application_Service SHALL permit no transition out of a Terminal_Referral_Status, and SHALL NOT permit a Session whose Role is `Candidate` to perform any transition.
4. IF a requested transition is not in the Referral_Transition_Table for the current status of the Referral_Request, including a transition out of a Terminal_Referral_Status, THEN THE Application_Service SHALL reject it with a conflict result that states the Referral_Request's current status, leave the Referral_Request unchanged, and append no Referral_History entry.
5. IF a requested target status is not one of `Requested`, `Sent_To_Referrer`, `Referred` or `Declined`, THEN THE Application_Service SHALL reject it with a validation error naming the status field, leave the Referral_Request unchanged, and append no Referral_History entry.
6. WHEN a transition is applied, THE Application_Service SHALL change the status and append exactly one Referral_History entry in one atomic operation, so that either both persist or neither does.
7. IF two or more transitions are requested concurrently for the same Referral_Request, THEN THE Application_Service SHALL apply exactly one, and SHALL reject every other under criterion 4 with the status set by the applied transition.
8. IF a transition names the status the Referral_Request already holds, THEN THE Application_Service SHALL reject it under criterion 4 and SHALL NOT append a Referral_History entry.
9. THE Application_Service SHALL NOT change any Referral_Status automatically, and SHALL NOT mark any request `Referred` or `Declined` without an HL_Admin or Referrer action.
10. THE Application_Service SHALL take the Role and Account_Identifier of every actor from the Session, and SHALL reject with a validation error any request body that supplies either value.
11. THE Application_Service SHALL represent each Referral_Request's status as exactly one Referral_Status at all times, with `Requested` as the status at creation.
12. IF the Role of the Session is not the Role the Referral_Transition_Table permits for the requested target status on any row, THEN THE Application_Service SHALL reject the request with a forbidden result before evaluating the current status, leave the Referral_Request unchanged, and append no Referral_History entry.
13. WHEN a transition is applied, THE Application_Service SHALL set the Referral_Request's last-status-change timestamp to the same Clock value as the timestamp of the Referral_History entry appended for that transition.

### Requirement 4: Referral history

**User Story:** As an HL Admin, I want every change recorded with who made it
and when, so that the history can be trusted.

#### Acceptance Criteria

1. WHEN a Referral_Request is created or a transition is applied, THE Application_Service SHALL record one Referral_History entry holding the previous status (absent at creation), the new status, the actor Account_Identifier, the actor Role and a timestamp taken from the Clock, and SHALL persist the entry atomically with the creation or status change.
2. THE Application_Service SHALL treat the Referral_History as append-only, so that no endpoint of any Role can modify or remove an entry, and a request to do so is answered with a method-not-allowed or not-found result and leaves the history unchanged.
3. WHEN an HL_Admin requests the Referral_History of a Referral_Request, THE Application_Service SHALL return every entry in ascending timestamp order with a stable tie-break by append order, each entry including the previous status, new status, actor Account_Identifier, actor Role and timestamp.
4. WHEN a Candidate requests the history of their own Referral_Request, THE Application_Service SHALL return every entry in the same order as criterion 3, each entry containing only the new status, the actor Role and the timestamp, and SHALL NOT return any actor Account_Identifier or previous status.
5. IF a Candidate requests the history of a Referral_Request that does not exist or belongs to another Candidate, THEN THE Application_Service SHALL respond with the same not-found result for both cases and SHALL NOT return any entry.
6. IF a Referrer requests the Referral_History of any Referral_Request, THEN THE Application_Service SHALL respond with a forbidden result and SHALL NOT return any entry (Requirement 8 criterion 14).
7. WHEN a Referral_Request has had one creation and N applied transitions, THE Application_Service SHALL return exactly N + 1 history entries for it, and a rejected transition or rejected creation SHALL leave the entry count unchanged.
8. THE Application_Service SHALL NOT include any Candidate profile data, CV content, Job description, referral link, note or free text in a Referral_History entry.

### Requirement 5: Candidate views

**User Story:** As a Candidate, I want to see where each of my requests
stands, so that I do not have to ask HL.

#### Acceptance Criteria

1. WHEN a Candidate lists their Referral_Requests, THE Application_Service SHALL return only requests whose Candidate Account_Identifier equals the Session's Account_Identifier, in every Referral_Status, ordered by last status change descending with a stable tie-break by Referral_Request identifier, in pages of at most 100 with a default of 20.
2. WHEN a Candidate lists their Referral_Requests and supplies a page size, THE Application_Service SHALL accept integer page sizes from 1 to 100 and SHALL include in the response the total count of the Candidate's requests and whether a further page exists.
3. IF a Candidate supplies a page size below 1, above 100 or not an integer, or a page position that is not valid, THEN THE Application_Service SHALL reject the request with a validation error naming the field and SHALL return no Referral_Requests.
4. WHEN a Candidate has no Referral_Requests, THE Application_Service SHALL return an empty page with a total count of 0.
5. WHEN a Candidate requests their Referral_Request for a given Job, THE Application_Service SHALL return it, and IF the Candidate has none for that Job, THEN THE Application_Service SHALL respond with a not-found result so that the Frontend can show the request control.
6. WHEN a Candidate reads one of their Referral_Requests, THE Application_Service SHALL return its identifier, Job identifier, status, created timestamp, last status change timestamp, and the Job's title and company name from the Job_Read_Contract.
7. IF the Job_Read_Contract is unavailable while the Application_Service lists or reads Referral_Requests, THEN THE Application_Service SHALL return the requests with every other field intact, without the Job title and company name, and with a marker that Job details are unavailable.
8. IF a Candidate reads or requests the history of a Referral_Request that belongs to another Candidate or does not exist, THEN THE Application_Service SHALL respond with the same not-found result in both cases.
9. THE Application_Service SHALL NOT include in any Candidate representation the Owning_Referrer's Account_Identifier or any other Referrer data, the referral link, the Job's posted-by value, any HL_Admin Account_Identifier, or any other Candidate's request.
10. WHILE a Candidate's lifecycle state is not `Approved_Active`, THE Application_Service SHALL still return that Candidate's existing Referral_Requests and their history.
11. WHILE the Candidate_Contract is unavailable, THE Application_Service SHALL still return the Candidate's own Referral_Requests, because the list, read and history operations depend only on the Session and the Application_Service's own data.
12. THE Application_Service SHALL return a Candidate's own timestamps in a single consistent time representation that identifies the time zone, so that the created and last status change values compare identically across responses.

### Requirement 6: HL_Admin views

**User Story:** As an HL Admin, I want a queue of requests I can filter and
open, so that I can review each one with its context.

#### Acceptance Criteria

1. WHEN an HL_Admin lists Referral_Requests, THE Application_Service SHALL support filtering by status, by Job identifier, by Candidate Account_Identifier and by a created-timestamp range with an inclusive start and an inclusive end, SHALL combine all supplied filters with logical AND, and SHALL accept each filter as optional, so that a list with no filter returns every Referral_Request.
2. WHEN an HL_Admin lists Referral_Requests, THE Application_Service SHALL return pages of at most 100 with a default of 20, ordered by last status change descending with a stable tie-break by Referral_Request identifier, and SHALL return an empty page with a total count of 0 where no request matches.
3. IF a list request carries a status that is not a Referral_Status, a malformed Job identifier or Candidate Account_Identifier, a created-timestamp range whose start is later than its end, or a page size below 1 or above 100, THEN THE Application_Service SHALL reject the request with a validation error naming the offending parameter and SHALL return no Referral_Request.
4. WHEN an HL_Admin lists Referral_Requests, THE Application_Service SHALL include the total count of requests matching the supplied filters, across all pages, and the count of those matching requests whose status is `Requested`.
5. WHEN an HL_Admin reads one Referral_Request, THE Application_Service SHALL return its fields, its Referral_History in the order defined in Requirement 4 criterion 3, the Job's title, company name, Is_Open and Source from the Job_Read_Contract, and the Candidate's full name, candidate record identifier and lifecycle state from the Candidate_Contract.
6. IF an HL_Admin reads a Referral_Request identifier that does not exist, THEN THE Application_Service SHALL respond with the not-found result of Requirement 10 criterion 5.
7. WHEN an HL_Admin lists Referral_Requests, THE Application_Service SHALL enrich the page with the Job and Candidate fields of criterion 5 using at most one batched request per contract per page.
8. IF the Job_Read_Contract or the Candidate_Contract is unavailable, or reports no record for an identifier, while an HL_Admin lists or reads Referral_Requests, THEN THE Application_Service SHALL still return the Referral_Request fields and Referral_History, SHALL omit only the fields supplied by the affected contract, and SHALL mark each affected request with an indicator, separate for Job details and for Candidate details, that those details are unavailable.
9. THE Application_Service SHALL NOT return to an HL_Admin any admin note, one-on-one write-up, internal assessment or suitability score, and SHALL NOT return any referral link.
10. THE Application_Service SHALL use response schemas for the HL_Admin that are separate from the Candidate and Referrer schemas.

### Requirement 7: HL forwards or declines

**User Story:** As an HL Admin, I want to decide which requests reach a
Referrer, so that referrers only see requests HL has reviewed.

#### Acceptance Criteria

1. WHEN an HL_Admin performs the Forward_Action on a Referral_Request in `Requested` whose Job is an open Referral_Job with a posted-by Account_Identifier, THE Application_Service SHALL, in one atomic operation, set the status to `Sent_To_Referrer`, store the Owning_Referrer's Account_Identifier obtained from the Job_Read_Contract during that action, store a forwarded timestamp taken from the Clock, and append one Referral_History entry with the HL_Admin as actor and the `HL_Admin` Role, and SHALL return the updated Referral_Request.
2. THE Application_Service SHALL make a Referral_Request visible to a Referrer only through the Forward_Action, and the Forward_Action SHALL be permitted only to a Session whose Role is `HL_Admin`.
3. IF the Job is not open when the Forward_Action is requested, THEN THE Application_Service SHALL reject it with a conflict result whose code states that the Job is not open, leave the request in `Requested`, store no Owning_Referrer Account_Identifier or forwarded timestamp, and append no Referral_History entry.
4. IF the Job is no longer a Referral_Job, or the Job_Read_Contract reports no posted-by Account_Identifier, THEN THE Application_Service SHALL reject the Forward_Action with a conflict result whose code states which of the two conditions failed, leave the request in `Requested`, store no Owning_Referrer Account_Identifier or forwarded timestamp, and append no Referral_History entry.
5. IF the Job_Read_Contract times out, is unreachable or returns an error during the Forward_Action, THEN THE Application_Service SHALL reject it with a Dependency_Unavailable result, leave the request in `Requested`, store no Owning_Referrer Account_Identifier or forwarded timestamp, and append no Referral_History entry.
6. WHEN an HL_Admin declines a Referral_Request in `Requested` or in `Sent_To_Referrer`, THE Application_Service SHALL set the status to `Declined` and append one Referral_History entry with the HL_Admin as actor and the `HL_Admin` Role, atomically, without requiring the Job's Is_Open to be true or calling the Job_Read_Contract, and SHALL return the updated Referral_Request.
7. WHEN a Referral_Request moves from `Sent_To_Referrer` to `Declined` by an HL_Admin, THE Application_Service SHALL keep its stored Owning_Referrer Account_Identifier and forwarded timestamp, so that it remains a Forwarded_Request and the Owning_Referrer sees it as `Declined` under Requirement 8 criterion 6.
8. IF a Forward_Action or decline is requested through a Session whose Role is not `HL_Admin`, THEN THE Application_Service SHALL reject it with a forbidden result, change nothing and append no Referral_History entry.
9. THE Application_Service SHALL NOT forward a request automatically, and SHALL NOT re-forward a request to a different Referrer.
10. IF the Referral_Request named by a Forward_Action or decline does not exist, THEN THE Application_Service SHALL reject it with a not-found result and change nothing.
11. IF a Forward_Action or decline is requested on a Referral_Request whose status does not permit it in the Referral_Transition_Table, including a request already in a Terminal_Referral_Status or already `Sent_To_Referrer` for the Forward_Action, THEN THE Application_Service SHALL reject it under Requirement 3 criterion 4, without calling the Job_Read_Contract.
12. IF a Forward_Action or decline request body contains any field, THEN THE Application_Service SHALL reject it with a validation error and change nothing (assumptions A4 and A7).
13. WHEN a Forward_Action or an HL_Admin decline is applied, THE Application_Service SHALL send the notifications defined in Requirement 9 for that transition after the transition is committed.

### Requirement 8: Referrer views and responds

**User Story:** As a Referrer, I want to see the requests HL sends me for my
jobs and answer them, so that I can refer a Candidate when I choose to.

#### Acceptance Criteria

1. WHEN a Referrer lists Referral_Requests, THE Application_Service SHALL return only Forwarded_Requests whose stored Owning_Referrer Account_Identifier equals the Session's Account_Identifier, in every status, ordered by forwarded timestamp descending with a stable tie-break by Referral_Request identifier, in pages of at most 100 with a default of 20.
2. WHEN a Referrer lists Referral_Requests, THE Application_Service SHALL support an optional filter by Referral_Status, and IF the filter value is not a Referral_Status, THEN THE Application_Service SHALL reject the request with a validation error naming the field.
3. WHEN a Referrer lists Referral_Requests and none match, THE Application_Service SHALL return an empty page with a total count of zero.
4. WHEN a Referrer reads one of their Forwarded_Requests, THE Application_Service SHALL return its identifier, status, forwarded timestamp, the Job's identifier, title and company name from the Job_Read_Contract, and the Candidate's full name from the Candidate_Contract (assumption A3).
5. IF the Job_Read_Contract or the Candidate_Contract is unavailable while a Referrer lists or reads Forwarded_Requests, THEN THE Application_Service SHALL return the requests without the affected fields and with a marker that those details are unavailable, and SHALL NOT substitute a value from any other source.
6. THE Application_Service SHALL keep a Forwarded_Request visible to its Owning_Referrer in every later status, read-only once it is in a Terminal_Referral_Status.
7. IF a Referrer requests a Referral_Request that is not forwarded, belongs to another Referrer's Job, or does not exist, THEN THE Application_Service SHALL respond with the same not-found result, with an identical body, in all three cases.
8. WHEN the Owning_Referrer marks a Referral_Request in `Sent_To_Referrer` as referred, THE Application_Service SHALL set the status to `Referred` and append the Referral_History entry with the Referrer as actor, atomically, and return the updated Referral_Request.
9. WHEN the Owning_Referrer declines a Referral_Request in `Sent_To_Referrer`, THE Application_Service SHALL set the status to `Declined` and append the Referral_History entry with the Referrer as actor, atomically, and return the updated Referral_Request.
10. WHEN the Application_Service applies a Referrer response, THE Application_Service SHALL NOT require the Job's Is_Open to be true and SHALL NOT call the Job_Read_Contract to decide whether the response is permitted (assumption A6).
11. IF a Referrer requests a response on a Forwarded_Request that is not in `Sent_To_Referrer`, THEN THE Application_Service SHALL reject it under Requirement 3 criterion 4, returning the current status, leaving the Referral_Request unchanged and appending no Referral_History entry.
12. IF a Referrer response request contains any field other than the response choice, THEN THE Application_Service SHALL reject it with a validation error and leave the Referral_Request unchanged (assumptions A4 and A7).
13. IF two responses to the same Forwarded_Request are received concurrently, THEN THE Application_Service SHALL apply at most one and reject every other under Requirement 3 criterion 4.
14. THE Application_Service SHALL NOT return to a Referrer any Candidate email address, phone number, profile, CV, score, lifecycle state, other request of the same Candidate, Referral_History entry, HL_Admin identifier or Candidate_Contract field other than the full name.
15. THE Application_Service SHALL NOT provide any Referrer-accessible endpoint that lists, searches or reads Candidates, Applications or unforwarded Referral_Requests.
16. THE Application_Service SHALL NOT include HL notes or Candidate to HL thread content in any Referrer representation.

### Requirement 9: Notifications

**User Story:** As HL, a Referrer and a Candidate, I want to be told when a
request needs me or has an outcome, so that no one has to check the Platform
repeatedly.

#### Acceptance Criteria

1. WHEN a Referral_Request is created, THE Application_Service SHALL send one email to each HL recipient reported by the Identity_Service, saying that a referral request needs review and linking to the HL_Admin queue.
2. WHEN a Referral_Request moves to `Sent_To_Referrer`, THE Application_Service SHALL send one email to the Owning_Referrer, using the contact details reported by the Identity_Service for the stored Owning_Referrer Account_Identifier, saying that a referral request needs attention and linking to the Referrer's request page.
3. WHEN a Referral_Request moves to `Referred` or to `Declined`, THE Application_Service SHALL send one email to the Candidate stating the outcome and the Job's title and company name from the Job_Read_Contract, and linking to the Candidate's request page.
4. THE Application_Service SHALL send each email in the recipient's preferred language as reported by the Identity_Service, and in English where that language is absent or is not English, Arabic or Hebrew, using the shared transactional-email capability and the local email implementation in development.
5. THE Application_Service SHALL send at most one email per recipient per transition, so that a repeated or retried delivery does not send a second message.
6. THE Application_Service SHALL NOT include in any email the Candidate's name or email address, the referral link, or the Owning_Referrer's identity, and SHALL word the Candidate's `Declined` email identically whichever Role declined.
7. WHEN a Referral_Request creation or transition has been committed, THE Application_Service SHALL hand each resulting email to the shared transactional-email capability only after that commit, and within 60 seconds of the commit under normal local operation.
8. THE Application_Service SHALL NOT write a recipient's email address to application logs.
9. THE Application_Service SHALL NOT notify a recipient of any transition other than those in criteria 1 to 3.
10. IF an email cannot be delivered, or a recipient has no email address, THEN THE Application_Service SHALL leave the committed creation or transition unchanged, SHALL record the failure for retry under the shared email capability's rules without a second email being sent to any other recipient of that transition, and SHALL return the same successful result to the acting caller as when delivery succeeds.
11. IF the Identity_Service contract is unavailable or reports no HL recipient when an email's recipients or contact details are needed, THEN THE Application_Service SHALL leave the committed creation or transition unchanged, SHALL send no email for that recipient set, and SHALL record the failure for retry under the shared email capability's rules.
12. IF the Job_Read_Contract is unavailable when the Candidate's outcome email is composed, THEN THE Application_Service SHALL send the email stating the outcome and linking to the Candidate's request page without the Job title and company name.

### Requirement 10: Authorization and privacy

**User Story:** As HasoubLabs, I want access rules enforced on the server for
every Role, so that no client can see or change more than the PRD permits.

#### Acceptance Criteria

1. THE Application_Service SHALL enforce each endpoint's allowed Roles as a router-level dependency and SHALL additionally apply a service-layer row-level rule, so that removing either check alone causes a test of the other to still reject an out-of-scope caller, independently of any Frontend enforcement.
2. THE Application_Service SHALL permit: `Candidate` to create and read only their own Referral_Requests; `HL_Admin` to read every Referral_Request and its full history, forward and decline; `Referrer` to read and answer only their own Forwarded_Requests; and SHALL permit no other Role and no other Role-to-action pair.
3. IF a request carries no Session, an expired Session, or a Session that Identity_Service reports as invalid, THEN THE Application_Service SHALL reject it with an unauthenticated result, evaluated before any Role or row-level check, and SHALL NOT read or change any Referral_Request.
4. IF a valid Session's Role is not permitted for an endpoint, THEN THE Application_Service SHALL reject the request with a forbidden result, evaluated before any row-level check, and SHALL NOT read or change any Referral_Request.
5. IF a Referral_Request does not exist, or exists outside the caller's row-level scope, THEN THE Application_Service SHALL respond with a not-found result whose body, headers set by the Application_Service and error code are identical in both cases, and whose response content does not depend on the Referral_Request's existence.
6. THE Application_Service SHALL use separate response schemas for the Candidate, HL_Admin and Referrer, and SHALL NOT use one schema with fields blanked out or omitted by Role.
7. THE Application_Service SHALL return every error in the existing error envelope, and SHALL NOT include in any error response a stack trace, internal service address, Internal_Api_Key value, or the data of a Referral_Request outside the caller's row-level scope.
8. THE Application_Service SHALL NOT include in any response to a Candidate the data of any other Candidate, and SHALL NOT include in any response to a Referrer the data of any Candidate other than the one named on a Forwarded_Request that the Referrer owns.
9. THE Application_Service SHALL NOT provide any endpoint, field or stored message by which a Candidate and a Referrer communicate, and SHALL NOT create a Candidate to Referrer thread.
10. THE Application_Service SHALL NOT copy thread content into Application_Service data, and the Frontend SHALL reach conversations only through the existing Candidate to HL and Referrer to HL thread pages.
11. IF a request body or query supplies an Account_Identifier, Role, owner or status that conflicts with the Session or with the stored Referral_Request, THEN THE Application_Service SHALL ignore or reject the value under Requirement 3 criterion 10 and Requirement 1 criterion 10, and SHALL NOT use it for any authorization decision.
12. WHEN a Referrer's Account is no longer the Owning_Referrer stored on a Referral_Request, or a Candidate's or Referrer's Session Role changes, THE Application_Service SHALL apply the Session's current Role and the stored Owning_Referrer on the next request, so that access granted earlier does not persist.

### Requirement 11: Cross-service contracts and data ownership

**User Story:** As an engineer, I want this feature to depend on other
services only through their published contracts, so that each service can
change and fail on its own.

#### Acceptance Criteria

1. THE Application_Service SHALL own the Referral_Request and Referral_History data and SHALL NOT read or write any table or schema of Job_Service, Candidate_Service or Identity_Service.
2. THE Application_Service SHALL obtain Job data only through the Job_Read_Contract, and SHALL persist no Job field other than the Job identifier and, after forwarding, the Owning_Referrer's Account_Identifier.
3. THE Application_Service SHALL obtain a Candidate's lifecycle state and full name only through the Candidate_Contract, SHALL NOT persist either value, and SHALL NOT duplicate candidate approval logic.
4. THE Application_Service SHALL obtain Sessions, HL recipients, and recipient contact details and preferred languages only through the Identity_Service contract, and SHALL NOT persist a recipient's email address.
5. THE Application_Service SHALL make every outbound HTTP call through a typed client in its own `app/clients/`, with a configured timeout of at most 10 seconds per call, and SHALL NOT make any outbound HTTP call from a router or from business logic.
6. IF the Job_Read_Contract, the Candidate_Contract or the Identity_Service contract times out, is unreachable or returns an error while the Application_Service is creating a Referral_Request, THEN THE Application_Service SHALL reject the request with a Dependency_Unavailable result that names no internal address, SHALL NOT create a Referral_Request, and SHALL NOT append a Referral_History entry.
7. IF the Identity_Service contract times out, is unreachable or returns an error while the Application_Service is verifying a Session, THEN THE Application_Service SHALL reject the request with a Dependency_Unavailable result and SHALL NOT return any Referral_Request or perform any transition.
8. IF a response from the Job_Read_Contract, the Candidate_Contract or the Identity_Service contract is missing a required field or contains a value of the wrong type, THEN THE Application_Service SHALL treat that call as unavailable under criteria 6, 7 and the unavailable-case criteria of Requirements 5, 6 and 7, and SHALL NOT infer a default value for the missing field.
9. THE Application_Service SHALL NOT import any ORM model, repository, service-layer code or internal schema of another service.
10. THE Application_Service SHALL publish its Candidate, HL_Admin and Referrer schemas as separate named components of its OpenAPI schema, referenced by the responses of each Role's endpoints. (Amended 2026-12-05: public routes carry no version segment, as in the rest of the repository; only `/internal/v1/*` contracts are versioned.)
11. THE Application_Service SHALL NOT include internal service addresses or any internal service credential, including the Internal_Api_Key, in any response body, response header or error body.
12. WHERE a contract of another service lacks a field this feature needs, THE Platform SHALL add the field to that contract as an additive change under the contract's existing version, such that the contract tests of every existing consumer of that contract still pass, and SHALL NOT read the owning service's data instead.

### Requirement 12: Frontend flows

**User Story:** As a Candidate, an HL Admin or a Referrer, I want clear screens
in my own language and reading direction, so that I can use the Platform
without help.

#### Acceptance Criteria

1. WHEN a Candidate whose lifecycle state is `Approved_Active` views an open Referral_Job on which they have no Referral_Request, THE Frontend SHALL show a "Request referral" control, and SHALL NOT show the control for a Job that is not a Referral_Job, is not open, or on which the Candidate already has a Referral_Request, or to a Candidate whose lifecycle state is not `Approved_Active`.
2. WHEN a Candidate activates the "Request referral" control, THE Frontend SHALL show a confirmation step that states that HL reviews the request first, that the Candidate's full name may be shared with the Referrer, and that the application itself is made on the company's site, with one confirm action and one cancel action, and SHALL submit the Job identifier and the Consent_Acknowledgement only after the Candidate activates the confirm action.
3. WHEN a Candidate activates the cancel action or dismisses the confirmation step, THE Frontend SHALL close the step, submit nothing and leave the control available.
4. WHILE a request submission, Forward_Action, decline or Referrer response is in progress, THE Frontend SHALL disable the confirm action of that step so that the same action cannot be submitted twice, and SHALL show an in-progress indication.
5. WHEN a Candidate views a Job on which they have a Referral_Request, THE Frontend SHALL show the request's status label in place of the control, and SHALL label `Requested` as "With HL" (assumption A1).
6. WHEN a Candidate opens their referral requests page, THE Frontend SHALL list each of their requests with the Job title, company name, status label and last status change date, in the order of Requirement 5 criterion 1, and WHEN they open one, THE Frontend SHALL show its history from Requirement 4 criterion 4 as the new status label, the actor Role and the timestamp for each entry, in ascending timestamp order.
7. WHEN an HL_Admin opens the referral requests page, THE Frontend SHALL list requests in pages of 20 with controls to move between pages, SHALL offer the filters of Requirement 6 criterion 1 (status, Job identifier, Candidate Account_Identifier and created-timestamp range), and SHALL show the count of requests in `Requested` and the total count matching the filter.
8. WHEN an HL_Admin opens a request, THE Frontend SHALL show the Candidate and Job context of Requirement 6 criterion 5 and the full history of Requirement 4 criterion 3, and SHALL show a Forward control and a Decline control, each requiring a confirmation step, with Forward enabled only WHILE the status is `Requested`, Decline enabled only WHILE the status is `Requested` or `Sent_To_Referrer`, and both disabled WHILE the status is a Terminal_Referral_Status.
9. WHEN a Referrer opens their referral requests page, THE Frontend SHALL list their Forwarded_Requests in the order of Requirement 8 criterion 1, and WHEN they open one, THE Frontend SHALL show the Candidate's full name, the Job title and company name, and the status label, and WHILE the status is `Sent_To_Referrer` SHALL show "Mark as referred" and "Decline" controls, each requiring a confirmation step, and WHILE the status is a Terminal_Referral_Status SHALL show neither control.
10. THE Frontend SHALL NOT show a Candidate the Referrer's identity or any control to contact the Referrer, and SHALL NOT show a Referrer any Candidate control or any Candidate detail beyond Requirement 8 criterion 4.
11. WHERE a conversation link is shown, THE Frontend SHALL link to the existing Candidate to HL thread page for a Candidate and the existing Referrer to HL thread page for a Referrer.
12. WHILE data for a new page is loading, THE Frontend SHALL show a loading state, WHEN a list has no items THE Frontend SHALL show an empty state that names the absence of requests (and, for a filtered HL_Admin list, offers to clear the filters), and IF loading fails THEN THE Frontend SHALL show a localized error state with a retry control that reloads the data when activated.
13. IF the server rejects an action with a conflict, forbidden, not-found, validation or Dependency_Unavailable result, THEN THE Frontend SHALL close the confirmation step, show a localized message that identifies the kind of rejection, and reload the displayed request so that its status matches the server's.
14. IF a response carries the marker that Job or Candidate details are unavailable (Requirement 5 criterion 7, Requirement 6 criterion 8), THEN THE Frontend SHALL show a localized "details unavailable" placeholder in place of each affected field and SHALL still show every other field and every control that remains valid for the status.
15. THE Frontend SHALL add the new pages to the existing role-aware navigation for each Role and to the route guard for that Role, and IF a Session whose Role is not permitted opens a new page, THEN THE Frontend SHALL NOT show that page's content and SHALL show the existing Not-authorized page. (Amended 2026-12-05: matches the existing `RouteGuard` behaviour for every guarded route.)
16. THE Frontend SHALL provide every user-facing string, including each Referral_Status label, confirmation text and error message, in English, Arabic and Hebrew through i18n keys, with the same set of keys in all three locale files and no hard-coded display string.
17. WHILE the active language is Arabic or Hebrew, THE Frontend SHALL render every new screen with right-to-left direction, and THE Frontend SHALL isolate job titles, company names and Candidate names as bidirectional text so that a name in a script different from the surrounding text keeps its own order and punctuation placement.
18. THE Frontend SHALL give each new interactive control an accessible name in the active language, and SHALL convey each Referral_Status by its text label and not by colour alone.
19. WHEN a confirmation step opens, THE Frontend SHALL move keyboard focus into it, keep focus within it until it closes, close it when the Escape key is pressed, and return focus to the control that opened it, and THE Frontend SHALL make every new control operable by keyboard alone.
20. THE Frontend SHALL lay out each new page without horizontal page scrolling at viewport widths from 320 px to 1920 px.
21. THE Frontend SHALL reuse the existing UI components and page patterns.

### Requirement 13: Local operation and test coverage

**User Story:** As an engineer, I want the whole flow to run and be tested on
the local stack, so that the feature is proven before any cloud work.

#### Acceptance Criteria

1. THE Platform SHALL run every behavior of this feature on the local development stack, with email delivered through the local email implementation, and SHALL require no AWS account, AWS credential or AWS resource.
2. THE Application_Service SHALL have automated tests for each of the following outcomes: an approved Candidate creating a request and receiving status `Requested`; a Candidate in each lifecycle state other than `Approved_Active`, and a Candidate with no candidate record, being refused with a forbidden result; a Job that is not a Referral_Job, a Job that is not open, and an unknown Job identifier being refused with the conflict, conflict and not-found results of Requirement 1; a missing, `false` or non-boolean Consent_Acknowledgement being refused with a validation error; a request body with one extra field being refused with a validation error; a duplicate request in each Active_Referral_Status and in each Terminal_Referral_Status being refused with the conflict codes of Requirement 2; and 10 simultaneous identical requests from one Candidate for one Job producing exactly one Referral_Request, exactly one Referral_History entry and 9 conflict results.
3. THE Application_Service SHALL have an automated test that applies every one of the 48 (from-status, to-status, Role) combinations of the 4 Referral_Statuses and 3 Roles, and that asserts the 5 combinations in the Referral_Transition_Table succeed and the other 43 are rejected (with a conflict result, or a forbidden result under Requirement 3 criterion 12), leaving the status unchanged and appending no Referral_History entry.
4. THE Application_Service SHALL have automated tests asserting that each successful transition and each creation appends exactly one Referral_History entry holding the previous status (absent at creation), new status, actor Account_Identifier, actor Role and a timestamp from the Clock, that 2 simultaneous transitions on one Referral_Request apply exactly one, and that no endpoint modifies or removes an entry.
5. THE Application_Service SHALL have automated tests asserting that a request with no valid Session is rejected as unauthenticated before any Role check; that a Role not permitted for an endpoint is rejected as forbidden; that only an HL_Admin can forward or decline on behalf of HL; that a Referrer lists and reads only Forwarded_Requests of their own Jobs; that a Referrer reading an unforwarded request, another Referrer's request or a nonexistent request receives identical not-found bodies; and that a Candidate reading another Candidate's request or a nonexistent request receives identical not-found bodies.
6. THE Application_Service SHALL have automated tests asserting that no Candidate response contains the Owning_Referrer's Account_Identifier, the referral link, the Job's posted-by value or an HL_Admin Account_Identifier; that no Referrer response contains any Candidate field other than the full name; that no HL_Admin response contains an admin note, one-on-one write-up, internal assessment or suitability score; and that no email contains the Candidate's name or email address, the referral link or the Owning_Referrer's identity.
7. THE Application_Service SHALL have automated tests of the email policy in Requirement 9 asserting: exactly one email to each HL recipient on creation, to the Owning_Referrer on forwarding, and to the Candidate on `Referred` and on `Declined`; no email for any other transition; each email in the recipient's preferred language for each of English, Arabic and Hebrew; a retried delivery sending no second email to the same recipient for the same transition; the Candidate's `Declined` email being identical whether HL_Admin or Referrer declined; and a transition remaining committed, with the failure recorded for retry, when email delivery fails.
8. THE Application_Service SHALL have contract tests for its use of the Job_Read_Contract, the Candidate_Contract and the Identity_Service contract, covering the success response and each of the timeout, unreachable and error cases, and asserting for each case the Dependency_Unavailable result or the "details unavailable" marker required by Requirements 5, 6, 7 and 11.
9. THE Frontend SHALL have automated tests for: the Candidate request control and confirmation step, including that nothing is submitted before confirmation; the HL_Admin forward and decline flows, including that each control is enabled only for statuses in the Referral_Transition_Table; the Referrer "Mark as referred" and "Decline" flows; the loading, empty and error state of each new page; Role-based navigation and route guards for each Role; and each new page rendered in English, Arabic and Hebrew, with the document direction right-to-left for Arabic and Hebrew.
10. THE Platform SHALL have a black-box end-to-end test on the local stack in which an approved Candidate requests a referral, an HL_Admin reviews and forwards it, the Owning_Referrer marks it referred, the Candidate sees `Referred`, and the HL_Admin history shows exactly 3 entries (creation, the transition to `Sent_To_Referrer` and the transition to `Referred`), each with actor, Role and timestamp, in ascending timestamp order.
11. WHEN the automated tests run with no database configured, THE Platform SHALL pass all unit tests and SHALL skip, rather than fail, every test that requires a database.
12. IF a service required by the end-to-end test is unreachable on the local stack, THEN THE end-to-end test SHALL fail with a message naming the unreachable service within 60 seconds, and SHALL NOT pass or be skipped.

## Non-Functional Requirements

### NFR 1 — Reliability

1. THE Application_Service SHALL make creation idempotent in effect under concurrent submission, as Requirement 2 criterion 4 requires.
2. THE Application_Service SHALL keep a failed email delivery retryable without manual repair.

### NFR 2 — Security and privacy

1. THE Application_Service SHALL reject unrecognized fields on every request body.
2. THE Application_Service SHALL NOT write a Candidate's name, a recipient's email address or a referral link to application logs.

### NFR 3 — Performance

1. WHEN a Candidate, HL_Admin or Referrer lists Referral_Requests, THE Application_Service SHALL return a page within 1 second at the 95th percentile for 10,000 stored requests on the local development stack, excluding the calls to other services.

## Out of Scope

- A Candidate cancelling or withdrawing a request.
- A decline reason, an HL remark or any free text on a request (assumption A4).
- Reopening a `Declined` request, a second request after one is answered, and
  forwarding to a different Referrer.
- Creating or changing an Application from a Referral_Request (assumption A5).
- Sharing a Candidate's email address, CV or profile with a Referrer.
- Candidate to Referrer messaging of any kind, and any new thread kind.
- Notifying HL when a Referrer answers, reminders and escalation when a
  Referrer does not answer.
- Dashboard widgets, analytics and CSV export of requests.
- Free-text search over Candidate names across services.
- Suitability scores, bands and below-70 confirmation.
- AWS infrastructure and SES configuration (`infra-baseline`).

## Open Questions

1. **Two states or three (A1).** This draft drops `With_HL`. Should HL be able
   to claim a request so that Candidates see "HL is reviewing"?
2. **What the Referrer sees (A3).** Full name only may be too little for a
   Referrer to act. Should the Candidate also consent to sharing an email
   address or a CV link, and is that decided here or in a later spec?
3. **A second request after `Declined` (A2).** This draft follows the
   Application rule and allows none. Should a Candidate be allowed to ask again
   after an HL decline, for example after a cooling period?
4. **Candidate withdrawal.** The brief gives the Candidate no way to cancel.
   Is that intended for V1?
5. **HL decline after forwarding.** Requirement 3 lets HL recall a forwarded
   request by declining it. Confirm that HL needs this.
6. **Applications (A5).** Should a `Referred` request mark or link the
   Candidate's Application for the same Job, or stay independent?
7. **HL notification on response.** Should HL get an email when a Referrer
   answers? The brief lists only three notifications.
8. **Contract additions.** `identity-service` has an HL recipients contract that
   `job-service` already uses; `application-service` would call it too. Confirm
   that no further change to `candidate-service` or `job-service` is expected.
