# Requirements Document

**Status:** approved (2026-11-26)

## Introduction

This feature delivers the HasoubLabs (HL) admin workspace for Hasoub Talent
Bridge (PRD §12): the page Najwa and Rinan open every morning instead of
scrolling WhatsApp. Today the work that needs doing is spread across the review
queue, candidate files, the scheduling panel and (once specs 7 and 8 land) jobs
and applications. An HL_Admin has to remember where to look, and things that
have gone quiet, such as an application nobody updated for weeks or a job no
candidate showed interest in, are noticed late or not at all.

The feature gives every HL_Admin one home dashboard with work queues, a
needs-attention list and today's one-on-ones; a candidate pipeline by lifecycle
stage; a jobs view; and a minimal set of analytics with CSV export. It serves
HL_Admin accounts only.

The roadmap places this feature in the frontend plus read APIs owned by the
relevant domain services, with no dashboard microservice. Each figure on the
dashboard comes from the service that owns the underlying data:
`candidate-service` (spec 2 lifecycle and timeline, spec 5 one-on-ones),
`identity-service` and `job-service` (spec 7 referrers and jobs) and
`application-service` (spec 8 applications). Specs 7 and 8 are not built yet,
so the parts of this feature that read jobs, referrers and applications can only
be implemented once those specs publish their data; the requirements below
state what the dashboard must show regardless of build order.

## Glossary

- **Admin_Workspace**: the HL_Admin-only area this feature delivers: the
  Home_Dashboard, the Pipeline_View, the Jobs_View and the Analytics_View.
- **Home_Dashboard**: the first page an HL_Admin sees after signing in, holding
  the Work_Queues, the Needs_Attention list and the Today list.
- **HL_Admin**: a Hasoub staff account (role `HL_Admin`).
- **Candidate**, **Referrer**: accounts with those roles (PRD §4).
- **Lifecycle_State**: the candidate lifecycle of spec 2: Registered,
  Under_Review, One_on_One_Scheduled, Approved_Active, Placed, Declined.
- **Work_Queue**: a list of items waiting for an HL_Admin action, with a count
  and a link to the place where the action is taken.
- **Review_Queue_Item**: a Candidate in Lifecycle_State Registered, waiting for
  an HL_Admin to move them into review or decline them (the spec 2 review
  queue).
- **Referrer_Approval_Item**: a Referrer account that registered and is
  waiting for HL verification and approval (spec 7).
- **Write_Up_Pending_Item**: a one-on-one whose confirmed time has passed and
  whose outcome write-up has not been recorded (spec 5).
- **Needs_Attention_Item**: an item that matches one of the Needs_Attention
  rules (Requirement 2), with the rule that matched and the age that triggered
  it.
- **Application**: a Candidate's application to a Job and its status (PRD §8):
  Interested, Submitted, Interviewing, Offer, Hired, Rejected,
  Declined-by-candidate, Withdrawn, Stale.
- **Job**: an open position (PRD §7) with a source (HL-posted or referral), a
  status (Open, Paused, Closed), a posted-by account and an expiry date.
- **Candidate_Activity**: any entry on the Candidate's timeline whose actor is
  the Candidate (for example a profile edit, a CV upload or confirmation, a
  scheduling response or an application status update).
- **Attention_Thresholds**: the day counts the Needs_Attention rules use, with
  defaults 14 (application without update), 14 (candidate without activity), 7
  (open job without Interested) and 7 (job expiring within).
- **Business_Day_Timezone**: the timezone in which "today" and "this week" are
  computed for the dashboard (Asia/Jerusalem unless configured otherwise).
- **Pipeline_View**: the list of Candidates grouped by Lifecycle_State.
- **Jobs_View**: the list of every Job with its source, status, referrer,
  expiry and application counts.
- **Analytics_View**: the page of minimal metrics (Requirement 6).
- **CSV_Export**: a downloadable comma-separated file of one metric's rows.
- **Internal_Content**: admin notes (both kinds), one-on-one write-ups and
  internal assessments (PRD §5.1, §5.3).

## Requirements

### Requirement 1: Home dashboard work queues

**User Story:** As an HL_Admin, I want the things waiting for me in one place
with counts, so that I start the day knowing what to act on without checking
each page.

#### Acceptance Criteria

1. WHEN an HL_Admin opens the Home_Dashboard THEN THE Admin_Workspace SHALL show
   a Work_Queue of Review_Queue_Items with their count.
2. WHEN an HL_Admin opens the Home_Dashboard THEN THE Admin_Workspace SHALL show
   a Work_Queue of Referrer_Approval_Items with their count.
3. WHEN an HL_Admin opens the Home_Dashboard THEN THE Admin_Workspace SHALL show
   a Work_Queue of Write_Up_Pending_Items with their count.
4. THE Admin_Workspace SHALL order the items of each Work_Queue oldest first by
   the time the item started waiting.
5. WHEN an HL_Admin selects an item in a Work_Queue THEN THE Admin_Workspace
   SHALL open the page where that item's action is taken (the candidate record
   for a Review_Queue_Item or a Write_Up_Pending_Item, the referrer approval
   for a Referrer_Approval_Item).
6. THE Admin_Workspace SHALL take every action on its existing page and SHALL
   not approve, decline, schedule or record anything from the Home_Dashboard
   itself.
7. IF a Work_Queue has no items THEN THE Admin_Workspace SHALL show that queue
   as empty with a count of zero rather than hiding it.
8. IF the data for one Work_Queue cannot be loaded THEN THE Admin_Workspace
   SHALL show that queue as unavailable and SHALL still show every other part
   of the Home_Dashboard that loaded.

### Requirement 2: Needs attention

**User Story:** As an HL_Admin, I want the dashboard to flag what has gone
quiet, so that stalled applications, inactive candidates and unloved jobs are
caught early instead of discovered late.

#### Acceptance Criteria

1. WHEN an Application in status Submitted, Interviewing or Offer has had no
   status change for at least the application Attention_Threshold THEN THE
   Admin_Workspace SHALL list it as a Needs_Attention_Item.
2. WHEN a Candidate in Lifecycle_State Approved_Active has had no
   Candidate_Activity for at least the candidate Attention_Threshold THEN THE
   Admin_Workspace SHALL list the Candidate as a Needs_Attention_Item.
3. WHEN a Job in status Open has existed for at least the job Attention_Threshold
   with zero Applications in status Interested or later THEN THE Admin_Workspace
   SHALL list the Job as a Needs_Attention_Item.
4. WHEN a Job in status Open has an expiry date within the next seven days,
   counted in the Business_Day_Timezone, THEN THE Admin_Workspace SHALL list
   the Job as a Needs_Attention_Item.
5. THE Admin_Workspace SHALL show, for each Needs_Attention_Item, the rule that
   matched and the number of days that triggered it.
6. THE Admin_Workspace SHALL let an HL_Admin filter the Needs_Attention list by
   rule.
7. THE Admin_Workspace SHALL exclude Applications in status Stale, Hired,
   Rejected, Declined-by-candidate or Withdrawn from the application rule.
8. IF an item stops matching its rule (for example the application is updated
   or the job closes) THEN THE Admin_Workspace SHALL drop it from the
   Needs_Attention list the next time the list is loaded.
9. THE Admin_Workspace SHALL never change a Candidate's Lifecycle_State, an
   Application's status or a Job's status because an item appears in the
   Needs_Attention list.

### Requirement 3: Today

**User Story:** As an HL_Admin, I want to see today's one-on-ones at a glance,
so that I can prepare for each session.

#### Acceptance Criteria

1. WHEN an HL_Admin opens the Home_Dashboard THEN THE Admin_Workspace SHALL list
   every confirmed one-on-one whose start time falls on the current day in the
   Business_Day_Timezone.
2. THE Admin_Workspace SHALL show, for each listed one-on-one, the start time,
   the Candidate's name, the format and the HL_Admin who scheduled it.
3. THE Admin_Workspace SHALL order the Today list by start time.
4. WHEN an HL_Admin selects a one-on-one in the Today list THEN THE
   Admin_Workspace SHALL open that Candidate's record.
5. IF a one-on-one was cancelled THEN THE Admin_Workspace SHALL not list it in
   the Today list.
6. IF there are no one-on-ones today THEN THE Admin_Workspace SHALL say so.

### Requirement 4: Candidate pipeline

**User Story:** As an HL_Admin, I want every candidate grouped by lifecycle
stage, so that I can see the whole pipeline and move into any candidate's file.

#### Acceptance Criteria

1. WHEN an HL_Admin opens the Pipeline_View THEN THE Admin_Workspace SHALL group
   every current Candidate record by Lifecycle_State, with a count per state.
2. THE Admin_Workspace SHALL offer the Pipeline_View both as a board (one column
   per Lifecycle_State) and as a table, and SHALL remember the HL_Admin's last
   choice for that browser.
3. THE Admin_Workspace SHALL show, for each Candidate in the Pipeline_View, the
   name, the Lifecycle_State, the date the Candidate entered that state and the
   date of the last Candidate_Activity.
4. WHEN an HL_Admin selects a Candidate in the Pipeline_View THEN THE
   Admin_Workspace SHALL open that Candidate's full file.
5. THE Admin_Workspace SHALL let an HL_Admin filter the Pipeline_View by
   Lifecycle_State and search it by name.
6. THE Admin_Workspace SHALL hide Declined Candidates from the Pipeline_View by
   default and SHALL let the HL_Admin show them.
7. IF the Pipeline_View holds more Candidates than fit on one page THEN THE
   Admin_Workspace SHALL page the results and SHALL keep the count per
   Lifecycle_State correct for the whole pipeline.
8. THE Admin_Workspace SHALL not move a Candidate between Lifecycle_States from
   the Pipeline_View; transitions stay on the candidate record where spec 2 and
   spec 5 define them.

### Requirement 5: Jobs view

**User Story:** As an HL_Admin, I want all jobs in one table with their source,
counts and expiry, so that I can see which jobs are working and which need a
push.

#### Acceptance Criteria

1. WHEN an HL_Admin opens the Jobs_View THEN THE Admin_Workspace SHALL list every
   Job with its title, company name, source, status, posted-by account (the
   Referrer's name for a referral Job) and expiry date.
2. THE Admin_Workspace SHALL show, for each Job, the number of Applications that
   reached Interested and the number that reached Submitted.
3. THE Admin_Workspace SHALL exclude Applications in status Stale from the
   counts of the Jobs_View.
4. THE Admin_Workspace SHALL let an HL_Admin filter the Jobs_View by source and
   by status, and sort it by expiry date and by each count.
5. WHEN an HL_Admin selects a Job in the Jobs_View THEN THE Admin_Workspace SHALL
   open that Job's ranking of Candidates (spec 10).
6. IF a Job's expiry date has passed while its status is still Open THEN THE
   Admin_Workspace SHALL mark the Job as expired in the Jobs_View.

### Requirement 6: Minimal analytics and CSV export

**User Story:** As an HL_Admin, I want a few honest numbers about the program
and a way to export them, so that I can report progress without building
spreadsheets by hand.

#### Acceptance Criteria

1. WHEN an HL_Admin opens the Analytics_View THEN THE Admin_Workspace SHALL show
   the number of current Candidates per Lifecycle_State.
2. WHEN an HL_Admin opens the Analytics_View THEN THE Admin_Workspace SHALL show
   the number of Applications per status, with Stale shown separately from the
   active statuses.
3. WHEN an HL_Admin opens the Analytics_View THEN THE Admin_Workspace SHALL show
   the number of Candidates placed per calendar month, counted by the month of
   the transition to Placed in the Business_Day_Timezone.
4. WHEN an HL_Admin opens the Analytics_View THEN THE Admin_Workspace SHALL show
   the median number of days from Approved_Active to Placed across Candidates
   placed in the selected period.
5. WHEN an HL_Admin opens the Analytics_View THEN THE Admin_Workspace SHALL list
   referral Jobs ordered by their number of Applications that reached
   Submitted.
6. THE Admin_Workspace SHALL let an HL_Admin choose the period the time-based
   metrics cover (criteria 6.3 and 6.4), defaulting to the last twelve months.
7. WHEN an HL_Admin requests a CSV_Export of a metric THEN THE Admin_Workspace
   SHALL produce a file whose rows equal the figures shown for that metric and
   period.
8. THE Admin_Workspace SHALL include in a CSV_Export only aggregate figures and
   Job titles, and SHALL never include Candidate contact details or
   Internal_Content.
9. IF a metric has too few placements to compute a median THEN THE
   Admin_Workspace SHALL show the median as not available rather than a
   misleading number.
10. IF a CSV value begins with `=`, `+`, `-` or `@` THEN THE Admin_Workspace
    SHALL neutralise it so that a spreadsheet does not treat it as a formula.

### Requirement 7: Access and data boundaries

**User Story:** As HasoubLabs, I want the admin workspace to show staff
everything they need and nothing they should not see, so that a dashboard never
becomes a way around the privacy rules.

#### Acceptance Criteria

1. THE Admin_Workspace SHALL be available to HL_Admin accounts only.
2. IF a Candidate or Referrer account requests any Admin_Workspace page or the
   data behind it THEN THE Platform SHALL refuse the request and SHALL return
   no dashboard data.
3. IF an unauthenticated user requests any Admin_Workspace page or the data
   behind it THEN THE Platform SHALL refuse the request before any dashboard
   data is computed.
4. THE Admin_Workspace SHALL show no Internal_Content on the Home_Dashboard,
   the Pipeline_View, the Jobs_View or the Analytics_View; Internal_Content stays
   on the candidate file where spec 6 governs it.
5. THE Platform SHALL compute each figure from the service that owns the
   underlying data and SHALL not copy another service's records into a
   dashboard store.
6. IF the service that owns part of the dashboard data is unavailable THEN THE
   Admin_Workspace SHALL show that part as unavailable and SHALL not show stale
   figures as if they were current.

## Non-Functional Requirements

### NFR 1 — Performance

1. THE Platform SHALL return the data of the Home_Dashboard within 2 seconds at
   the 95th percentile with 5,000 Candidate records, 500 Jobs and 20,000
   Applications, excluding network latency to the client.
2. THE Platform SHALL produce a CSV_Export within 5 seconds at the same volumes.

### NFR 2 — Security and privacy

1. THE Platform SHALL enforce the HL_Admin-only rule on the server for every
   endpoint this feature adds; the frontend route guard is a usability aid only.
2. THE Platform SHALL not write Candidate personal data to logs when serving
   the Admin_Workspace.

### NFR 3 — Localization

1. THE Admin_Workspace SHALL ship every user-facing string in English, Arabic
   and Hebrew and SHALL render correctly in RTL, including the board, tables
   and charts.
2. THE Admin_Workspace SHALL show dates, times and numbers in the format of the
   selected language, with times in the Business_Day_Timezone.

### NFR 4 — Accessibility

1. THE Admin_Workspace SHALL make every count, list and chart available as text
   or a table, so that no figure is conveyed by colour or a chart alone.

## Out of Scope

- A dashboard microservice or a separate analytics store (roadmap: no dashboard
  microservice by default).
- Analytics beyond the five metrics of Requirement 6 (PRD §12: anything richer
  is Phase 2), including charts over custom dimensions and scheduled reports.
- Candidate and Referrer analytics (PRD §4.1 "own activity", "own referral
  counts"); the referral count shown to a Referrer belongs to spec 8.
- Taking actions from the dashboard (approve, decline, schedule, override);
  every action stays on its existing page.
- Real-time push updates; the dashboard reflects the data when it is loaded or
  refreshed.
- Email digests of the needs-attention list.
- Editing the Attention_Thresholds from the user interface (see Open
  Questions).

## Open Questions

1. **"New candidates to review":** does the review Work_Queue hold only
   Registered Candidates (the spec 2 review queue), or also Candidates already
   Under_Review who have no one-on-one scheduled yet?
2. **Thresholds:** PRD §8.2 says the nudge rule is "admin-adjustable". Should
   the Attention_Thresholds be editable by an HL_Admin in the interface in this
   spec, or is configuration enough for V1?
3. **Candidate activity:** is the definition of Candidate_Activity above
   (timeline entries whose actor is the Candidate) right, or should HL actions
   on the file also count as activity?
4. **Specs 7 and 8 contracts:** this spec needs, from `job-service`, Jobs with
   source, status, referrer and expiry, and from `application-service`, counts
   per Job and status plus the last status-change time per Application. Can the
   owners of specs 7 and 8 confirm these will be exposed as read APIs, so the
   design phase can reference them?
5. **Write-up pending:** spec 5 records the outcome and the write-up together.
   Is "outcome recorded, write-up empty" possible, and if so does it count as
   pending?
