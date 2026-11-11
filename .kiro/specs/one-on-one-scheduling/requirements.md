# Requirements Document

**Status:** approved (2026-11-08)

## Introduction

This feature delivers the HasoubLabs (HL) one-on-one scheduling flow for Hasoub
Talent Bridge (PRD §9). The one-on-one is the mandatory session between an HL
admin and a candidate who is under review. This feature lets an HL_Admin
propose between two and five meeting slots, lets the Candidate accept a slot or
make exactly one counter-proposal, confirms the meeting with a calendar
invitation (`.ics`) emailed to both parties, sends a reminder 24 hours before
the meeting, supports reschedule and cancel by either side, and lets the
HL_Admin record the meeting outcome and an internal write-up afterwards.

The owning backend service is `candidate-service`, which already owns the
candidate lifecycle, the candidate timeline and "one-on-one records" per
`.kiro/steering/structure.md`. No new microservice is introduced. This feature
builds on two completed specs:

- `candidate-registration-and-review` (spec 2) supplies the Lifecycle_State
  machine (including the modeled `One_on_One_Scheduled` state), the append-only
  Candidate_Timeline, the explicit HL_Admin approve and decline actions, the
  session and role model resolved through `identity-service`, and the rule that
  no approval or decline is ever automatic.
- `transactional-email` (spec 3) supplies the shared Email_Capability
  (`shared.email`): the Email_Sender_Interface, the Local_Email_Sink, localized
  EN/AR/HE Templates, idempotency, bounded retries and Delivery_Records. This
  feature reuses that capability for every email and does not build a second
  email path. This feature needs two additive extensions to it, both free of
  product logic: an attachment on a message (for the `.ics` file) and
  Templates for the scheduling messages. Spec 3 explicitly deferred the digest
  primitive to later specs; this feature sends single transactional messages
  and does not use digest batching.

The one-on-one record, the Slot_Proposal, the Meeting and the Meeting_Outcome
write-up are Internal_Content-adjacent: the Candidate sees the scheduling facts
that concern the Candidate (proposed slots, the confirmed time, format and
joining details) but never the write-up, the internal assessment, or any admin
note. This is enforced server-side with separate Candidate-facing and
HL_Admin-facing response shapes.

The feature is local-first. The 24-hour reminder runs from a local
`candidate-service` background mechanism with no AWS account; no AWS resource is
provisioned or contacted. A cloud queue or scheduler for the reminder is
deferred to `infra-baseline` (spec 12) behind the same configuration-selected
interface approach used elsewhere in the Platform.

### Scope boundaries

In scope:

- Slot proposal by an HL_Admin: 2 to 5 candidate meeting slots plus a meeting
  format (video link, phone, or in person with address).
- Candidate response: accept one proposed slot, or make exactly one
  counter-proposal round, with HL_Admin acceptance or rejection of the
  counter-proposal.
- Meeting confirmation, the `.ics` calendar email to both parties, and the
  `One_on_One_Scheduled` lifecycle transition.
- The 24-hour reminder email.
- Reschedule and cancel by either the HL_Admin or the Candidate, with both
  parties notified.
- Meeting outcome: the HL_Admin records an approve or decline decision and an
  internal write-up after the meeting.
- The lifecycle transitions this feature drives, including one new permitted
  transition (see Requirement 11) and the timeline entries for each action,
  carrying actor and timestamp.
- Server-side authorization and the candidate-visibility rule.
- EN/AR/HE and right-to-left behavior for every user-facing screen and email
  introduced here.
- Local-first operation with no AWS dependency.

Out of scope (explicitly deferred or owned elsewhere):

- **Authentication, accounts and roles** (`auth-and-roles`, spec 1).
- **The candidate registration, review queue and the approve and decline
  actions themselves** (`candidate-registration-and-review`, spec 2). This
  feature invokes the existing approve and decline transitions as the meeting
  outcome and does not redefine them.
- **Email infrastructure** (`transactional-email`, spec 3), apart from the two
  additive extensions named above. The digest / batching primitive and
  user notification-frequency settings are not used here.
- **Threads** (`threads`, spec 9). When a counter-proposal round fails to
  produce an agreed time, this feature leaves the scheduling request in a
  terminal Unresolved state and does not create a thread. Handing the
  conversation to a thread is added by spec 9.
- **The full candidate file view, two-tier admin notes and view audit log**
  (`candidate-file-and-admin-notes`, spec 6). This feature stores the
  Meeting_Outcome write-up; presenting it inside the full candidate file and
  classifying it among note tiers belongs to spec 6.
- **Dashboard queues and the "today" widget** (`admin-dashboard-and-analytics`,
  spec 11). This feature exposes the queryable facts (meetings awaiting a
  write-up, meetings scheduled today) those queues consume.
- **Calendar sync** with external calendar providers (Phase 2). Only the
  emailed `.ics` file is in scope.
- **Company interviews**, which happen off-platform.
- **AWS infrastructure and any cloud scheduler or queue** (`infra-baseline`,
  spec 12).

## Glossary

- **Platform**: The Hasoub Talent Bridge system as a whole.
- **Candidate_Service**: The `candidate-service` backend application; the owner
  of this feature, the Lifecycle_State machine, the Candidate_Timeline and the
  Meeting data.
- **Identity_Service**: The `identity-service` backend application; the source
  of truth for Accounts, Roles, Sessions, email addresses and preferred
  language.
- **Frontend**: The React single-page application that talks to the Platform
  through a single public API origin.
- **HL_Admin**: A Hasoub staff Account whose Role is `HL_Admin`.
- **Candidate**: An Account whose Role is `Candidate`, linked to a
  Candidate_Record by Account_Identifier.
- **Candidate_Record**, **Lifecycle_State**, **Candidate_Timeline**,
  **Account_Identifier**, **Session**, **Role**, **Decline_Message**: As defined
  in `candidate-registration-and-review`.
- **Email_Capability**, **Email_Sender_Interface**, **Local_Email_Sink**,
  **Template**, **Recipient_Locale**, **Default_Locale**, **Idempotency_Key**,
  **Delivery_State**, **Delivery_Record**: As defined in `transactional-email`.
- **Internal_Content**: Any admin-internal content (admin notes, the
  Meeting_Outcome write-up, internal assessment, internal rationale) that a
  Candidate never receives.
- **Scheduling_Request**: The Candidate_Service record that tracks one attempt
  to agree a meeting time for one Candidate_Record, from slot proposal to
  confirmation, withdrawal or failure.
- **Slot**: One proposed meeting time, defined by a start instant and a
  duration, stored and exchanged as an unambiguous instant in UTC.
- **Slot_Proposal**: The set of 2 to 5 Slots, plus a Meeting_Format, that an
  HL_Admin attaches to a Scheduling_Request.
- **Counter_Proposal**: The single set of 1 to 5 alternative Slots a Candidate
  submits in response to a Slot_Proposal.
- **Meeting_Format**: Exactly one of `video` (with a joining link), `phone`
  (with a phone number), or `in_person` (with a postal address).
- **Meeting**: The confirmed one-on-one appointment created when a Slot is
  agreed, holding the agreed Slot, the Meeting_Format and its details, and a
  Meeting_Status.
- **Meeting_Status**: The state of a Meeting, exactly one of `Confirmed`,
  `Cancelled` or `Completed`.
- **Scheduling_Request_Status**: The state of a Scheduling_Request, exactly one
  of `Proposed` (awaiting the Candidate), `Countered` (awaiting the HL_Admin),
  `Confirmed`, `Withdrawn`, `Cancelled` or `Unresolved`.
- **Calendar_Invitation**: An iCalendar (RFC 5545) `.ics` file describing a
  Meeting, attached to an email.
- **Calendar_Method**: The iCalendar method of a Calendar_Invitation, either
  `REQUEST` (create or update the event) or `CANCEL` (remove the event).
- **Reminder**: The email sent to both parties before a Meeting starts.
- **Reminder_Lead_Time**: The interval before a Meeting start at which the
  Reminder is due; 24 hours by default, resolved from configuration.
- **Meeting_Outcome**: The record the HL_Admin creates after a Meeting,
  consisting of a decision (`approve` or `decline`) and an Outcome_Write_Up.
- **Outcome_Write_Up**: The HL_Admin's free-text account of the Meeting; always
  Internal_Content.
- **Scheduling_Notification**: Any Transactional_Email this feature issues.

## Requirements

### Requirement 1: Propose meeting slots

**User Story:** As an HL Admin, I want to propose several meeting slots and a meeting format to a candidate under review, so that the candidate can choose a time that suits them.

#### Acceptance Criteria

1. WHEN an HL_Admin submits a valid Slot_Proposal for a Candidate_Record whose Lifecycle_State is `Under_Review` and that has no Scheduling_Request in status `Proposed`, `Countered` or `Confirmed`, THE Candidate_Service SHALL create a Scheduling_Request in status `Proposed` containing that Slot_Proposal and SHALL return the created Scheduling_Request to the HL_Admin.
2. THE Candidate_Service SHALL accept a Slot_Proposal only IF it contains at least 2 and at most 5 Slots.
3. THE Candidate_Service SHALL require every Slot to have a start time at least 60 minutes after the time of submission, to have a duration between 15 and 120 minutes inclusive, and to have a start time that differs from every other Slot in the same Slot_Proposal and an interval that does not overlap any other Slot in the same Slot_Proposal.
4. THE Candidate_Service SHALL require the Slot_Proposal to carry exactly one Meeting_Format, with a joining link that is a syntactically valid `https` URL of 1 to 2048 characters for `video`, a phone number of 7 to 20 characters (digits and an optional leading plus sign) for `phone`, or a postal address of 1 to 300 characters after trimming leading and trailing whitespace for `in_person`.
5. IF a Slot_Proposal contains fewer than 2 or more than 5 Slots, or any Slot or Meeting_Format value violates criterion 3 or 4, THEN THE Candidate_Service SHALL reject the submission with a validation error identifying each offending field, SHALL NOT create a Scheduling_Request, and SHALL leave the Candidate_Record unchanged.
6. IF a Slot_Proposal is submitted for a Candidate_Record whose Lifecycle_State is not `Under_Review`, THEN THE Candidate_Service SHALL reject the submission with a conflict result indicating the current Lifecycle_State, SHALL NOT create a Scheduling_Request, and SHALL NOT issue a Scheduling_Notification.
7. IF a Slot_Proposal is submitted for a Candidate_Record that already has a Scheduling_Request in status `Proposed`, `Countered` or `Confirmed`, THEN THE Candidate_Service SHALL reject the submission with a conflict result, SHALL NOT create a second active Scheduling_Request, and SHALL leave the existing Scheduling_Request unchanged.
8. IF a Slot_Proposal is submitted for a Candidate_Record that does not exist, THEN THE Candidate_Service SHALL reject the submission with a not-found result and SHALL NOT create a Scheduling_Request.
9. WHEN an HL_Admin withdraws a Scheduling_Request in status `Proposed` or `Countered`, THE Candidate_Service SHALL set its status to `Withdrawn` and SHALL return the updated Scheduling_Request to the HL_Admin.
10. IF a withdraw request targets a Scheduling_Request whose status is not `Proposed` or `Countered`, THEN THE Candidate_Service SHALL reject the request with a conflict result indicating the current status and SHALL leave the status unchanged.
11. IF a withdraw request targets a Scheduling_Request that does not exist, THEN THE Candidate_Service SHALL reject the request with a not-found result.
12. WHEN a Scheduling_Request is created, THE Candidate_Service SHALL issue a Scheduling_Notification to the Candidate stating every proposed Slot (start time and duration) and the Meeting_Format with its joining link, phone number or postal address.
13. IF issuing the Scheduling_Notification fails, THEN THE Candidate_Service SHALL retain the created Scheduling_Request in status `Proposed` and SHALL indicate to the HL_Admin that the notification was not delivered.

### Requirement 2: Candidate views scheduling information

**User Story:** As a Candidate, I want to see the slots proposed to me and the confirmed meeting details, so that I can respond and attend.

#### Acceptance Criteria

1. WHEN a Candidate requests the current Scheduling_Request through a Session whose Account_Identifier is linked to the target Candidate_Record, THE Candidate_Service SHALL return the Scheduling_Request status, all of its Slots, its Meeting_Format with details, and, WHERE a Meeting exists for it, the Meeting.
2. THE Candidate_Service SHALL return every Slot start instant in UTC.
3. WHERE the requester is the HL_Admin or the Candidate linked to the Candidate_Record, THE Candidate_Service SHALL include the Meeting_Format details in the response, and for any other requester THE Candidate_Service SHALL omit the Meeting_Format details.
4. IF a Candidate requests a Scheduling_Request or Meeting belonging to a Candidate_Record that is not linked to the Session's Account_Identifier, THEN THE Candidate_Service SHALL reject the request with a forbidden result, SHALL NOT return any scheduling data, and SHALL leave all stored Scheduling_Request and Meeting data unchanged.
5. THE Candidate_Service SHALL use a Candidate-facing response shape for Scheduling_Request and Meeting data that is a separate schema from the HL_Admin-facing shape and that contains no Outcome_Write_Up, no Meeting_Outcome record and no other Internal_Content.
6. WHEN an HL_Admin requests the Scheduling_Request history or the Meeting of a Candidate_Record, THE Candidate_Service SHALL return all Scheduling_Requests for that Candidate_Record, each with its Slots, status and Meeting, ordered by creation time ascending.
7. IF a Candidate requests the current Scheduling_Request through a Session linked to the target Candidate_Record and no Scheduling_Request exists for that Candidate_Record, THEN THE Candidate_Service SHALL return a not-found result indicating that no Scheduling_Request exists and SHALL NOT return scheduling data.
8. WHEN an HL_Admin requests the Scheduling_Request history of a Candidate_Record that has no Scheduling_Requests, THE Candidate_Service SHALL return an empty list with a success result.

### Requirement 3: Candidate accepts a proposed slot

**User Story:** As a Candidate, I want to accept one of the proposed slots, so that my one-on-one is booked.

#### Acceptance Criteria

1. WHEN a Candidate selects one Slot of the Slot_Proposal of the Candidate's own Scheduling_Request in status `Proposed`, and that Slot starts at least 1 hour (3,600 seconds) after the time of the selection, THE Candidate_Service SHALL create exactly one Meeting in status `Confirmed` for that Slot, set the Scheduling_Request status to `Confirmed`, and set the Candidate_Record's Lifecycle_State to `One_on_One_Scheduled`, all in one transaction, and SHALL return a success result identifying the created Meeting to the Candidate within 3 seconds.
2. IF a Candidate selects a Slot that is not part of the Slot_Proposal, THEN THE Candidate_Service SHALL reject the selection with a validation error indicating the Slot is not part of the proposal and SHALL leave the Scheduling_Request, the Meeting data and the Lifecycle_State unchanged.
3. IF a Candidate selects a Slot that starts less than 1 hour (3,600 seconds) after the time of the selection or has already started, THEN THE Candidate_Service SHALL reject the selection with a conflict result indicating the Slot is no longer available and SHALL leave the Scheduling_Request, the Meeting data and the Lifecycle_State unchanged.
4. IF a Candidate selects a Slot on a Scheduling_Request whose status is not `Proposed`, THEN THE Candidate_Service SHALL reject the selection with a conflict result indicating the Scheduling_Request is not open for selection and SHALL leave the Scheduling_Request, the Meeting data and the Lifecycle_State unchanged.
5. IF a Candidate selects a Slot on a Scheduling_Request that belongs to a different Candidate_Record, THEN THE Candidate_Service SHALL reject the selection with a forbidden result without disclosing any detail of that Scheduling_Request, and SHALL leave the Scheduling_Request, the Meeting data and the Lifecycle_State unchanged.
6. IF two or more selections or other state-changing actions arrive concurrently for the same Scheduling_Request, THEN THE Candidate_Service SHALL apply exactly one of them, SHALL reject every other with a conflict result, and SHALL create no more than one Meeting for that Scheduling_Request.
7. WHEN a Meeting is confirmed, THE Candidate_Service SHALL issue the confirmation emails and Calendar_Invitations required by Requirement 7.
8. IF the transaction in criterion 1 fails for any reason, THEN THE Candidate_Service SHALL roll back all changes, leaving the Scheduling_Request in status `Proposed`, creating no Meeting, and leaving the Lifecycle_State unchanged, and SHALL return an error result indicating the booking could not be completed so the Candidate can retry.

### Requirement 4: One counter-proposal round

**User Story:** As a Candidate, I want to suggest alternative times when none of the proposed slots work, so that we can still agree on a time.

#### Acceptance Criteria

1. WHEN a Candidate submits a Counter_Proposal of 1 to 5 Slots for the Candidate's own Scheduling_Request in status `Proposed`, each Slot starting at least 1 hour after submission, having a duration between 15 and 120 minutes inclusive, and not overlapping another Slot of the Counter_Proposal, THE Candidate_Service SHALL store the Counter_Proposal and set the Scheduling_Request status to `Countered` in one transaction.
2. THE Candidate_Service SHALL accept at most one Counter_Proposal per Scheduling_Request.
3. IF a Candidate submits a Counter_Proposal for a Scheduling_Request that already holds a Counter_Proposal, THEN THE Candidate_Service SHALL reject the submission with a conflict result indicating a counter-proposal already exists and SHALL leave the Scheduling_Request and the stored Counter_Proposal unchanged.
4. IF a Counter_Proposal contains 0 Slots, more than 5 Slots, or any Slot violating criterion 1, THEN THE Candidate_Service SHALL reject the submission with a validation error identifying each offending Slot and field, store no Slots, and SHALL leave the Scheduling_Request unchanged.
5. IF a Counter_Proposal is submitted for a Scheduling_Request whose status is not `Proposed`, THEN THE Candidate_Service SHALL reject the submission with a conflict result indicating the current status and SHALL leave the Scheduling_Request unchanged.
6. WHEN an HL_Admin accepts one Slot of the Counter_Proposal of a Scheduling_Request in status `Countered` and that Slot starts at least 1 hour after the time of acceptance, THE Candidate_Service SHALL create a Meeting in status `Confirmed` for that Slot, set the Scheduling_Request status to `Confirmed`, and set the Candidate_Record's Lifecycle_State to `One_on_One_Scheduled`, all in one transaction.
7. WHEN an HL_Admin rejects the Counter_Proposal of a Scheduling_Request in status `Countered`, THE Candidate_Service SHALL set the Scheduling_Request status to `Unresolved`, leave the Candidate_Record's Lifecycle_State unchanged, and permit the HL_Admin to submit a new Slot_Proposal under Requirement 1.
8. IF an HL_Admin accepts a Slot that is not part of the Counter_Proposal, or that starts less than 1 hour after the time of acceptance, THEN THE Candidate_Service SHALL reject the action with a validation error identifying the offending Slot, create no Meeting, and SHALL leave the Scheduling_Request and Candidate_Record unchanged.
9. IF a Counter_Proposal acceptance or rejection is submitted for a Scheduling_Request whose status is not `Countered`, THEN THE Candidate_Service SHALL reject it with a conflict result and SHALL leave the Scheduling_Request and Candidate_Record unchanged.
10. IF a Counter_Proposal acceptance or rejection is submitted through a Session whose Role is not `HL_Admin`, THEN THE Candidate_Service SHALL reject it with a forbidden result and SHALL leave the Scheduling_Request unchanged.
11. WHEN a Counter_Proposal is submitted, accepted or rejected, THE Candidate_Service SHALL issue a Scheduling_Notification to the other party, and WHEN it is accepted, THE Candidate_Service SHALL issue the confirmation emails and Calendar_Invitations required by Requirement 7.

### Requirement 5: Reschedule a confirmed meeting

**User Story:** As an HL Admin or a Candidate, I want to reschedule a confirmed meeting, so that a changed availability does not force a cancellation.

#### Acceptance Criteria

1. WHEN an HL_Admin submits a new Slot_Proposal of 2 to 5 Slots for a Candidate_Record whose Meeting is `Confirmed` and has not started, THE Candidate_Service SHALL create a new Scheduling_Request in status `Proposed` linked to that Meeting and SHALL keep the existing Meeting `Confirmed` at its original Slot until a replacement Slot is agreed.
2. WHEN a Candidate requests a reschedule of the Candidate's own `Confirmed` Meeting that has not started, THE Candidate_Service SHALL record the reschedule request with an optional reason of 0 to 500 characters, SHALL keep the Meeting `Confirmed` at its original Slot, and SHALL issue a Scheduling_Notification to the HL_Admin who owns the Meeting within 60 seconds.
3. IF a Candidate submits a reschedule request with a reason longer than 500 characters, THEN THE Candidate_Service SHALL reject the request with a validation error indicating the reason length limit and SHALL leave the Meeting unchanged and record no reschedule request.
4. WHEN a replacement Slot is agreed through the flows of Requirement 3 or Requirement 4, THE Candidate_Service SHALL update the existing Meeting to the new Slot, keep its Meeting_Status `Confirmed`, and leave the Candidate_Record's Lifecycle_State at `One_on_One_Scheduled`.
5. WHEN a Meeting is rescheduled, THE Candidate_Service SHALL send both the HL_Admin and the Candidate a Scheduling_Notification and an updated Calendar_Invitation under Requirement 7 within 60 seconds of the new Slot being agreed.
6. IF a reschedule is requested for a Meeting that has already started, has `Cancelled` status or has `Completed` status, THEN THE Candidate_Service SHALL reject the request with a conflict result and SHALL leave the Meeting unchanged.
7. IF a replacement Slot_Proposal is rejected by the Counter_Proposal flow of Requirement 4 and the Scheduling_Request becomes `Unresolved`, THEN THE Candidate_Service SHALL keep the original Meeting `Confirmed` at its original Slot and SHALL leave the Candidate_Record's Lifecycle_State at `One_on_One_Scheduled`.
8. IF a reschedule request or replacement Slot_Proposal is submitted by a Candidate or HL_Admin for a Meeting belonging to a different Candidate_Record or by a Session without the required Role, THEN THE Candidate_Service SHALL reject it with a forbidden result and SHALL leave the Meeting and its Scheduling_Requests unchanged.

### Requirement 6: Cancel a meeting

**User Story:** As an HL Admin or a Candidate, I want to cancel a meeting I can no longer hold, so that both sides know and the candidate's status stays accurate.

#### Acceptance Criteria

1. WHEN an HL_Admin or the linked Candidate cancels a `Confirmed` Meeting whose start time is in the future, with an optional reason of 0 to 500 characters after trimming leading and trailing whitespace, THE Candidate_Service SHALL set the Meeting_Status to `Cancelled` and the associated Scheduling_Request status to `Cancelled` in a single atomic operation, and SHALL return a success result to the requester.
2. WHEN a `Confirmed` Meeting is cancelled, THE Candidate_Service SHALL set the Candidate_Record's Lifecycle_State from `One_on_One_Scheduled` to `Under_Review` in the same atomic operation as criterion 1.
3. WHEN a Meeting is cancelled, THE Candidate_Service SHALL send both the HL_Admin and the Candidate one Scheduling_Notification and one Calendar_Invitation with Calendar_Method `CANCEL` under Requirement 7.
4. WHEN a Meeting is cancelled, THE Candidate_Service SHALL cancel every pending Reminder for that Meeting so that no Reminder is sent for it after the cancellation completes.
5. IF a cancel request targets a Meeting whose start time is at or before the current time, or whose Meeting_Status is `Cancelled` or `Completed`, THEN THE Candidate_Service SHALL reject the request with a conflict result indicating the Meeting cannot be cancelled, SHALL leave the Meeting, the Scheduling_Request and the Lifecycle_State unchanged, and SHALL send no notification, invitation or reminder change.
6. IF a Candidate cancels a Meeting belonging to a different Candidate_Record, THEN THE Candidate_Service SHALL reject the request with a forbidden result and SHALL leave the Meeting, the Scheduling_Request and the Lifecycle_State unchanged.
7. WHEN a cancel reason is supplied by the Candidate, THE Candidate_Service SHALL make the trimmed reason visible to the HL_Admin in the Scheduling_Notification and on the cancelled Meeting, and WHEN it is supplied by the HL_Admin, THE Candidate_Service SHALL make the trimmed reason visible to the Candidate in the Scheduling_Notification and on the cancelled Meeting.
8. IF a cancel reason exceeds 500 characters after trimming, THEN THE Candidate_Service SHALL reject the request with a validation error indicating the reason is too long, and SHALL leave the Meeting, the Scheduling_Request and the Lifecycle_State unchanged.
9. IF the status or Lifecycle_State update in criterion 1 or 2 fails, THEN THE Candidate_Service SHALL roll back all changes, SHALL return an error result to the requester, and SHALL send no Scheduling_Notification or Calendar_Invitation.

### Requirement 7: Calendar invitation emails

**User Story:** As an HL Admin or a Candidate, I want a calendar file in my confirmation email, so that the meeting appears in my own calendar.

#### Acceptance Criteria

1. WHEN a Meeting is confirmed, THE Candidate_Service SHALL send one Scheduling_Notification to the Candidate and one to the HL_Admin owning the Meeting, each carrying exactly one Calendar_Invitation with Calendar_Method `REQUEST` and sequence number 0 as an attachment.
2. WHEN a Meeting is rescheduled, THE Candidate_Service SHALL send both parties a Calendar_Invitation with Calendar_Method `REQUEST`, the same event UID as the original, the new start and end, and a sequence number exactly 1 higher than the previous Calendar_Invitation for that Meeting.
3. WHEN a Meeting is cancelled, THE Candidate_Service SHALL send both parties a Calendar_Invitation with Calendar_Method `CANCEL`, the same event UID as the original, and a sequence number exactly 1 higher than the previous Calendar_Invitation for that Meeting.
4. THE Candidate_Service SHALL generate each Calendar_Invitation as valid RFC 5545 iCalendar content with start and end expressed in UTC, a stable event UID per Meeting that does not change across confirmation, rescheduling and cancellation, the Meeting_Format details, and a title and description taken from the Template in the recipient's Recipient_Locale.
5. THE Candidate_Service SHALL exclude every Internal_Content value from every Calendar_Invitation and every Scheduling_Notification addressed to the Candidate.
6. THE Candidate_Service SHALL include a Pretty_Printer for Calendar_Invitations and a parser able to read them back, such that FOR ALL valid Meetings, generating a Calendar_Invitation, parsing it and generating it again SHALL produce an equivalent Calendar_Invitation (round-trip property), where equivalent means identical Calendar_Method, event UID, sequence number, start, end, title, description and Meeting_Format details.
7. THE Candidate_Service SHALL deliver each Calendar_Invitation through the Email_Capability's Email_Sender_Interface as a message attachment with media type `text/calendar`, such that the active Email_Sender_Implementation is selected by configuration only.
8. WHERE the Local_Email_Sink is the active Email_Sender_Implementation, THE Local_Email_Sink SHALL record each attached Calendar_Invitation in full, with its media type and Calendar_Method, so that it is inspectable locally.
9. IF the Email_Capability fails to deliver a Scheduling_Notification or a Calendar_Invitation, THEN THE Candidate_Service SHALL retain the committed Meeting, Scheduling_Request status, Lifecycle_State and Candidate_Timeline entry unchanged, SHALL record the failure in the message's Delivery_State, and SHALL still attempt delivery to the other party.
10. IF the email address of either party cannot be resolved through Identity_Service, THEN THE Candidate_Service SHALL record a terminal `Failed` Delivery_State for that message without a Send_Attempt, SHALL still send the message to the other party, and SHALL leave the committed Meeting state unchanged.

### Requirement 8: 24-hour reminder

**User Story:** As an HL Admin or a Candidate, I want a reminder the day before the meeting, so that neither of us forgets it.

#### Acceptance Criteria

1. WHEN the current time reaches the Meeting's start minus the Reminder_Lead_Time for a `Confirmed` Meeting, THE Candidate_Service SHALL send one Reminder to the Candidate and one to the HL_Admin owning the Meeting, with each Reminder sent within 5 minutes of that moment.
2. THE Candidate_Service SHALL resolve the Reminder_Lead_Time from configuration as a positive duration between 1 minute and 30 days, defaulting to 24 hours WHERE no configuration value is supplied or the supplied value is non-numeric, zero, negative, or outside that range.
3. THE Candidate_Service SHALL send at most one Reminder per party per Meeting start time, using an Idempotency_Key derived from the Meeting identifier and the Meeting start time, such that Candidate_Service restarts and repeated due-time checks do not produce a second Reminder to the same party for the same start time.
4. WHEN a Meeting is rescheduled, THE Candidate_Service SHALL cancel the pending Reminder for the previous start time, SHALL schedule a Reminder for the new start time, and SHALL NOT send any Reminder for the previous start time after the reschedule is recorded.
5. IF a Meeting is `Cancelled` or `Completed` when the Reminder becomes due, THEN THE Candidate_Service SHALL NOT send a Reminder to either party.
6. IF a Meeting is confirmed or rescheduled with a start time less than the Reminder_Lead_Time after the time of confirmation, THEN THE Candidate_Service SHALL NOT send a Reminder for that start time.
7. IF the Candidate_Service was unavailable when a Reminder became due and the Meeting is still `Confirmed` and has not yet started when the Candidate_Service resumes, THEN THE Candidate_Service SHALL send the missed Reminder once, within 5 minutes of resuming.
8. THE Candidate_Service SHALL run the Reminder mechanism locally without any AWS resource and SHALL expose each setting it needs as an environment variable documented in the service's `.env.example`.
9. THE Candidate_Service SHALL include the Meeting date and time, the Meeting_Format details and the recipient's Recipient_Locale-selected text in each Reminder, and SHALL render the time in UTC with the original Slot instant so the recipient's calendar application can localize it.
10. IF a Reminder fails to send, THEN THE Candidate_Service SHALL leave the Meeting state unchanged, SHALL NOT send another Reminder for that party and start time other than through the missed-Reminder path in criterion 7, and SHALL record the failure in the Email_Capability's Delivery_Record so that it is observable.

### Requirement 9: Scheduling notifications reuse the transactional email capability

**User Story:** As an engineer, I want every scheduling email to go through the existing email infrastructure, so that delivery, languages and failure handling are consistent.

#### Acceptance Criteria

1. THE Candidate_Service SHALL send every Scheduling_Notification through the shared Email_Capability and SHALL NOT call any email provider directly or add a second email-sending mechanism.
2. WHEN a slot proposal, counter-proposal submission, counter-proposal acceptance, counter-proposal rejection, meeting confirmation, reschedule request, meeting reschedule, meeting cancellation or Reminder event occurs, THE Candidate_Service SHALL issue exactly one Scheduling_Notification of the matching kind to each affected recipient.
3. THE Candidate_Service SHALL provide every Scheduling_Notification Template in English, Arabic and Hebrew.
4. WHEN rendering a Scheduling_Notification, THE Candidate_Service SHALL use the recipient's Recipient_Locale, and IF the Recipient_Locale is missing or is not one of `en`, `ar` or `he`, THEN THE Candidate_Service SHALL render it in the Default_Locale.
5. WHERE the Recipient_Locale is `ar` or `he`, THE Candidate_Service SHALL render the Scheduling_Notification with right-to-left layout direction.
6. THE Candidate_Service SHALL derive a stable Idempotency_Key for each Scheduling_Notification from the notification kind, the Scheduling_Request or Meeting identifier, the recipient Account_Identifier and the event version, such that identical inputs always yield the same key and a repeated trigger within the Dedup_Window produces exactly one recipient-visible email.
7. WHEN resolving a recipient's email address and Recipient_Locale, THE Candidate_Service SHALL use Identity_Service's published contract via the typed client in `app/clients/` and SHALL NOT read Identity_Service's database.
8. IF Identity_Service is unreachable, returns an error, or returns no email address for the recipient, THEN THE Candidate_Service SHALL skip sending that Scheduling_Notification, record a failed Delivery_Record for it, and leave the originating transaction's committed state unchanged.
9. WHEN the originating transaction commits, THE Candidate_Service SHALL issue the Scheduling_Notification, and THE Candidate_Service SHALL NOT issue it if the transaction rolls back.
10. IF the Email_Capability fails to send a Scheduling_Notification, THEN THE Candidate_Service SHALL record a failed Delivery_Record and SHALL NOT roll back or alter the committed originating transaction.
11. THE Candidate_Service SHALL obtain the channel-selection setting (logging or email) for Scheduling_Notifications from the same configuration approach as the existing decline notification, such that local development works with no email provider configured.
12. THE Candidate_Service SHALL exclude every Outcome_Write_Up and every other Internal_Content value from every Scheduling_Notification and Delivery_Record addressed to the Candidate.

### Requirement 10: Meeting outcome and write-up

**User Story:** As an HL Admin, I want to record the outcome and my write-up after the one-on-one, so that the candidate file shows what was decided and why.

#### Acceptance Criteria

1. WHEN an HL_Admin records a Meeting_Outcome for a Meeting that is `Confirmed` and whose start time has passed, with a decision of `approve` or `decline` and an Outcome_Write_Up of 1 to 10000 characters after trimming, THE Candidate_Service SHALL store the Meeting_Outcome and set the Meeting_Status to `Completed`.
2. WHEN the decision is `approve`, THE Candidate_Service SHALL set the Candidate_Record's Lifecycle_State from `One_on_One_Scheduled` to `Approved_Active` using the existing explicit HL_Admin approve transition of `candidate-registration-and-review`.
3. WHEN the decision is `decline` and a Decline_Message of 1 to 2000 characters after trimming is supplied, THE Candidate_Service SHALL set the Candidate_Record's Lifecycle_State from `One_on_One_Scheduled` to `Declined` using the existing explicit HL_Admin decline transition, including the existing Decline_Message notification and Cooling_Period recording.
4. WHEN a Meeting_Outcome is recorded, THE Candidate_Service SHALL store the Meeting_Outcome, the Meeting_Status change and the Lifecycle_State transition in one transaction, such that either all persist or none do.
5. IF a Meeting_Outcome is recorded for a Meeting whose start time has not passed, THEN THE Candidate_Service SHALL reject it with a conflict result indicating the Meeting has not started, and SHALL leave the Meeting, the Meeting_Outcome and the Lifecycle_State unchanged.
6. IF a Meeting_Outcome is recorded for a Meeting that is not `Confirmed`, or that already has a Meeting_Outcome, THEN THE Candidate_Service SHALL reject it with a conflict result indicating the Meeting state, and SHALL leave the Meeting, the Meeting_Outcome and the Lifecycle_State unchanged.
7. IF the Outcome_Write_Up is empty after trimming or exceeds 10000 characters, or the decision is not `approve` or `decline`, or a `decline` decision lacks a Decline_Message of 1 to 2000 characters after trimming, THEN THE Candidate_Service SHALL reject the submission with a validation error identifying each offending field, and SHALL leave the Meeting, the Meeting_Outcome and the Lifecycle_State unchanged.
8. IF a Meeting_Outcome is submitted through a Session whose Role is not `HL_Admin`, THEN THE Candidate_Service SHALL reject it with a forbidden result and SHALL NOT store any outcome or change the Meeting or the Lifecycle_State.
9. IF the existing approve or decline transition fails while a Meeting_Outcome is being recorded, THEN THE Candidate_Service SHALL reject the submission with an error indicating the transition failure, and SHALL leave the Meeting, the Meeting_Outcome and the Lifecycle_State unchanged.
10. THE Candidate_Service SHALL make the Outcome_Write_Up available only to a Session whose Role is `HL_Admin`.
11. THE Candidate_Service SHALL NOT include the Outcome_Write_Up in any response, Candidate_Timeline representation, email or log entry returned or addressed to a Candidate.
12. THE Candidate_Service SHALL NOT approve or decline a Candidate_Record automatically at any point in the scheduling flow, such that the only path to `Approved_Active` or `Declined` is an explicit HL_Admin decision recorded in the Meeting_Outcome or through the existing approve and decline actions.
13. WHEN an HL_Admin requests the pending-outcome list, THE Candidate_Service SHALL return all `Confirmed` Meetings whose start time has passed and that have no Meeting_Outcome, ordered by start time ascending.
14. WHEN an HL_Admin requests the Meetings for a given calendar day, THE Candidate_Service SHALL return all Meetings scheduled to start on that day, ordered by start time ascending, or an empty list if there are none.

### Requirement 11: Candidate lifecycle transitions

**User Story:** As HasoubLabs, I want scheduling actions to move the candidate through the lifecycle consistently, so that each candidate's status always matches their meeting.

#### Acceptance Criteria

1. WHEN a Meeting is first confirmed for a Candidate_Record whose Lifecycle_State is `Under_Review`, THE Candidate_Service SHALL transition the Lifecycle_State to `One_on_One_Scheduled` in the same transaction as the Meeting confirmation and SHALL append one Candidate_Timeline entry recording the transition, which is among the transitions already permitted by `candidate-registration-and-review`.
2. THE Candidate_Service SHALL permit one new transition, from `One_on_One_Scheduled` to `Under_Review`, applied only by the cancel of a `Confirmed` Meeting under Requirement 6, and SHALL record it in the lifecycle transition table as data.
3. IF an action other than a Meeting cancellation attempts the transition from `One_on_One_Scheduled` to `Under_Review`, THEN THE Candidate_Service SHALL reject the action with a conflict result, SHALL leave the Lifecycle_State unchanged and SHALL NOT append a Candidate_Timeline entry.
4. WHEN a Meeting is rescheduled, THE Candidate_Service SHALL keep the Lifecycle_State at `One_on_One_Scheduled` and SHALL NOT append a Lifecycle_State transition entry to the Candidate_Timeline.
5. IF a scheduling action would require a Lifecycle_State transition that is not permitted, THEN THE Candidate_Service SHALL reject the action with a conflict result indicating the current Lifecycle_State, SHALL leave the Lifecycle_State and the Meeting data unchanged and SHALL NOT append a Candidate_Timeline entry.
6. THE Candidate_Service SHALL treat the amendment in criterion 2 as an extension of the permitted-transition set of `candidate-registration-and-review` Requirement 3, such that every other permitted transition, every terminal state and every explicit-admin rule of that Requirement remains unchanged.
7. IF a Candidate_Record is `Declined` or `Placed`, THEN THE Candidate_Service SHALL reject any new Slot_Proposal for it with a conflict result, SHALL NOT create a Scheduling_Request and SHALL leave the Candidate_Record unchanged.
8. WHEN an HL_Admin declines a Candidate_Record that has a Scheduling_Request in status `Proposed` or `Countered`, THE Candidate_Service SHALL set that Scheduling_Request to `Withdrawn` in the same transaction as the decline.
9. IF the transaction in criterion 1 or criterion 8 fails, THEN THE Candidate_Service SHALL roll back all changes in that transaction, SHALL leave the Lifecycle_State, Meeting and Scheduling_Request data unchanged, and SHALL return an error result to the caller.

### Requirement 12: Timeline and audit entries

**User Story:** As an HL Admin, I want every scheduling action recorded with who did it and when, so that I can see the full history of a candidate's one-on-one.

#### Acceptance Criteria

1. WHEN any of the following occurs, THE Candidate_Service SHALL append exactly one Candidate_Timeline entry carrying an event type, the acting actor identifier and the timestamp, recorded in UTC with millisecond precision: slot proposal created, proposal withdrawn, slot accepted, counter-proposal submitted, counter-proposal accepted, counter-proposal rejected, reschedule requested, meeting rescheduled, meeting cancelled, Meeting_Outcome recorded.
2. WHEN a scheduling action changes the Lifecycle_State, THE Candidate_Service SHALL record the originating and the resulting Lifecycle_State in the same Candidate_Timeline entry.
3. THE Candidate_Service SHALL append each Candidate_Timeline entry in the same transaction as the change it records, such that either both persist or neither does.
4. IF the Candidate_Timeline entry cannot be persisted, THEN THE Candidate_Service SHALL roll back the change it records, leave the Lifecycle_State unchanged, and return an error indicating that the action failed and was not applied.
5. THE Candidate_Service SHALL keep the Candidate_Timeline append-only for scheduling entries, such that no scheduling entry can be modified or removed, and any attempt to modify or remove one is rejected with an error indicating that scheduling entries are immutable.
6. WHEN the Reminder is sent, THE Candidate_Service SHALL record the send in the Delivery_Record and SHALL NOT be required to append a Candidate_Timeline entry.
7. THE Candidate_Service SHALL include in a scheduling Candidate_Timeline entry the Scheduling_Request or Meeting identifier and the affected Slot start instant, and SHALL NOT include the Outcome_Write_Up, the Decline_Message beyond its existing timeline treatment, or any other Internal_Content.
8. WHERE a scheduling action is performed by the system and not by a person, THE Candidate_Service SHALL record a fixed system actor identifier as the acting actor.
9. IF a scheduling action is rejected, THEN THE Candidate_Service SHALL NOT append a Candidate_Timeline entry for it.
10. WHEN a Candidate requests the Candidate_Timeline of the Candidate's own Candidate_Record, THE Candidate_Service SHALL return scheduling entries without Internal_Content.
11. WHEN an HL_Admin requests the Candidate_Timeline, THE Candidate_Service SHALL return all scheduling entries in chronological order, ascending by timestamp with a stable tie-break by append order.
12. IF a Candidate requests the Candidate_Timeline of a Candidate_Record other than the Candidate's own, THEN THE Candidate_Service SHALL reject the request with an authorization error and return no entries.

### Requirement 13: Server-side authorization and visibility

**User Story:** As HasoubLabs, I want scheduling access enforced on the server, so that no role can see or do more than intended.

#### Acceptance Criteria

1. WHEN a request invokes an HL_Admin-only scheduling action (propose, withdraw, accept or reject counter-proposal, admin reschedule, record outcome, list awaiting write-up), THE Candidate_Service SHALL check the Role at the router level and SHALL confirm the Role again in the service layer.
2. IF a request invokes an HL_Admin-only scheduling action through a Session whose Role is not `HL_Admin`, THEN THE Candidate_Service SHALL reject it with a forbidden result, SHALL NOT execute the action, and SHALL leave scheduling state unchanged.
3. WHEN a request invokes a Candidate scheduling action (view, select, counter-propose, request reschedule) through a Session whose Role is `Candidate`, THE Candidate_Service SHALL apply a service-layer row-level rule that restricts the Candidate to the Candidate_Record linked to the Session's Account_Identifier.
4. IF a Candidate Session targets a Scheduling_Request, Meeting or Meeting_Outcome that belongs to a Candidate_Record not linked to the Session's Account_Identifier, THEN THE Candidate_Service SHALL reject the request with a forbidden result, SHALL NOT disclose whether the target exists, and SHALL leave scheduling state unchanged.
5. WHEN a request invokes the cancel action, THE Candidate_Service SHALL permit it only for a Session whose Role is `HL_Admin`, or for a Session whose Role is `Candidate` and whose Account_Identifier is linked to the Meeting's Candidate_Record. Any other Session SHALL be rejected with a forbidden result and scheduling state SHALL remain unchanged.
6. IF a request presents no authenticated Session, or a Session that is expired or invalid, THEN THE Candidate_Service SHALL reject it with an unauthenticated result and SHALL NOT execute scheduling logic.
7. IF a request is received through a Session whose Role is `Referrer` or an unrecognized Role, THEN THE Candidate_Service SHALL reject it with a forbidden result and SHALL leave scheduling state unchanged.
8. THE Candidate_Service SHALL use separate Pydantic response schemas for the HL_Admin and Candidate views of Scheduling_Request, Meeting and Meeting_Outcome, such that Candidate response schemas define no field that carries the Outcome_Write_Up, including blanked, null or empty-string fields.
9. THE Candidate_Service SHALL NOT include the Outcome_Write_Up in any input to any AI prompt, embedding or retrieval path.
10. THE Candidate_Service SHALL enforce every rule in this requirement server-side, so that a request sent directly to the Candidate_Service without the Frontend yields the same accept or reject result as one sent through the Frontend.
11. IF Identity_Service is unavailable, or does not respond within 5 seconds, when the Candidate_Service must resolve a Session or a recipient, THEN THE Candidate_Service SHALL reject the dependent request with a dependency-unavailable result, SHALL leave scheduling state unchanged, and SHALL NOT retry the request automatically.

### Requirement 14: Localized, right-to-left Frontend

**User Story:** As an HL Admin or a Candidate, I want to schedule in my own language and script, so that I can use the flow comfortably.

#### Acceptance Criteria

1. THE Frontend SHALL provide an HL_Admin screen that allows an HL_Admin to create a Slot_Proposal, review a Counter_Proposal, reschedule a meeting, cancel a meeting and record a Meeting_Outcome.
2. THE Frontend SHALL provide a Candidate screen that allows a Candidate to view proposed Slots, select a Slot, submit a Counter_Proposal, request a reschedule and cancel a meeting.
3. THE Frontend SHALL render every user-facing string on the HL_Admin and Candidate screens through an i18n key that has a non-empty entry in each of English, Arabic and Hebrew, and SHALL contain no hard-coded display string on those screens.
4. WHEN a user selects Arabic or Hebrew as the language, THE Frontend SHALL render the HL_Admin and Candidate screens with right-to-left text direction and mirrored layout within 1 second and without a page reload.
5. WHEN THE Frontend displays a Slot or Meeting time, THE Frontend SHALL convert the time from UTC to the viewer's local time zone and SHALL show the time zone name next to the time.
6. THE Frontend SHALL NOT render the Outcome_Write_Up, or any part of its text, on any Candidate screen.
7. IF a scheduling request returns a validation, conflict or dependency-unavailable error, THEN THE Frontend SHALL display an error message in the selected language that indicates the error category, SHALL retain all values the user entered in the form, and SHALL leave the form editable so the user can resubmit.
8. WHEN a user attempts to submit a Slot_Proposal containing fewer than 2 or more than 5 Slots, or a Counter_Proposal containing more than 5 Slots, THE Frontend SHALL block the submission before any request is sent, SHALL display a translated message stating the allowed Slot count, and SHALL retain the entered values.

### Requirement 15: Local-first operation and service boundaries

**User Story:** As an engineer, I want this feature to run fully on the local stack without a new service, so that the candidate journey is demonstrable without an AWS account.

#### Acceptance Criteria

1. THE Candidate_Service SHALL implement all Scheduling_Request, Meeting, Meeting_Outcome and reminder logic inside `candidate-service` and SHALL NOT introduce a new microservice, meaning the feature adds 0 new deployable services, 0 new service entries in the local stack definition and 0 new network listeners beyond those existing in `candidate-service`.
2. THE Candidate_Service SHALL NOT require, provision or contact any AWS resource for any behavior in this feature, such that every behavior in this feature completes successfully when 0 AWS credentials are present and 0 outbound requests to AWS endpoints are made.
3. THE Candidate_Service SHALL document every new setting in its `.env.example`, each with a local default so that, WHEN the service starts with none of the new settings set in the environment, the service starts without a configuration error and every new setting resolves to its documented local default.
4. THE Candidate_Service SHALL NOT read or write another service's database or schema, and SHALL reach other services only through typed clients in `app/clients/`, such that 0 database connections from `candidate-service` target another service's database.
5. THE Candidate_Service SHALL NOT include any internal service address (host name, IP address or port of another service) in the body or headers of any response returned to the Frontend, including error responses.
6. WHEN the automated tests for this feature run with no AWS credentials, THE tests SHALL exercise slot proposal, acceptance, counter-proposal, reschedule, cancel, calendar generation, reminder and outcome flows against the Local_Email_Sink and a local database, SHALL make 0 requests to AWS endpoints, and SHALL complete with 0 failures and exit status 0.
7. THE Candidate_Service SHALL keep the Reminder trigger mechanism replaceable behind a configured interface, such that replacing the trigger implementation with a different one requires 0 changes to scheduling business logic and the Reminder flows behave identically under the local trigger and under a test double implementing the same interface.
8. IF a required setting for this feature is set to an invalid value, THEN THE Candidate_Service SHALL refuse to start, SHALL report an error identifying the setting name, and SHALL leave existing Scheduling_Request, Meeting and Meeting_Outcome data unchanged.

## Open Questions for Design

These are intentionally unresolved at the requirements level and are to be
settled in `design.md`:

- How the Reminder runs without a caller's bearer credentials, given that
  `identity-service` currently exposes account email and locale only to the
  account itself or to an admin caller (the existing decline notifier relies on
  the acting admin's credentials).
- The exact shape of the additive attachment extension to `shared.email`.
- How the Scheduling_Request, Meeting and Meeting_Outcome relate in the data
  model, and which admin owns a Meeting when several admins exist.

## Out of Scope

- Authentication, accounts, roles and sessions (spec 1).
- The candidate registration, review queue, approve and decline actions
  themselves (spec 2), except for the single new permitted lifecycle
  transition in Requirement 11.
- Email infrastructure, the digest primitive and notification-frequency
  settings (spec 3), except for the additive attachment support and
  scheduling Templates.
- Threads and the thread fallback after a failed counter-proposal (spec 9).
- The full candidate file, two-tier admin notes and view audit log (spec 6).
- Dashboard queues and analytics (spec 11).
- External calendar sync (Phase 2) and company interviews.
- AWS infrastructure, cloud schedulers or queues (spec 12).
