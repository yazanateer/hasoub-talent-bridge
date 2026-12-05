# Requirements Document

**Status:** approved (2026-12-05)

## Introduction

Today every Job on the Platform is typed in by an HL_Admin or a Referrer. HasoubLabs (HL)
knows many companies that publish their open positions on public job boards, and the HL
team copies these by hand or misses them. This feature (roadmap slice 11f) lets HL keep a
list of companies whose public job sources may be read, reads their open jobs once a day
from sources that are explicitly approved and published for reading, normalizes each job
with AI, removes duplicates and expired jobs, and puts each new or changed job in a review
queue. An HL_Admin approves or rejects every item. Only an approved item becomes a normal
HL-posted Job, and from then on it is matched, browsed and applied to like any other Job.

The feature keeps the PRD invariants that touch jobs. Applications stay on the company's
site (invariant 6) and the Platform never forwards a CV. Nothing is published without an
HL_Admin. The AI never invents a requirement the source does not state (invariant 4).
Every source link is kept. It reads no site whose terms forbid automated reading: no
LinkedIn, no Indeed, no generic crawler.

Because the PRD lists job scraping as Phase 2 after a legal check (decision D-10), this
feature needs that check and a PRD addendum agreed with HL before it ships; see Open
Questions. The approved providers named here publish their job data for reading, and the
Source_Approval record (Requirement 2) is where HL states the basis for each source.

Ownership follows `.kiro/steering/structure.md`. job-service owns companies, source
configuration, ingestion runs, adapters, external job records, deduplication, expiry, the
review queue and the link to the Job it creates. ai-matching-service owns normalization
only. There is no new microservice. The daily trigger is a command that infra-baseline
(spec 12) later schedules; everything here runs locally without AWS.

## Glossary

- **Platform**: Hasoub Talent Bridge as a whole.
- **Job_Service**: the Platform service that owns jobs and, in this feature, the External_Job_Feed.
- **AI_Matching_Service**: the Platform service that owns AI work. In this feature it owns Normalization only.
- **Frontend**: the Platform's web application.
- **HL_Admin**, **Candidate**, **Referrer**: accounts with those roles (PRD §4).
- **Job**: a Job owned by Job_Service (referrers-and-jobs). An approved external job becomes a Job with source `HL_Posted`.
- **External_Job_Feed**: the part of Job_Service that this feature adds: companies, sources, runs, external jobs and the review queue.
- **External_Company**: a company HL keeps in the feed, with a display name and zero or more Sources.
- **Provider**: a kind of public job source. The Provider_Allowlist holds the permitted values: `greenhouse`, `lever`, `ashby`, `workable`, `structured_page` (approved structured career-page data) and, in `APP_ENV=dev` only, `fixture`.
- **Provider_Allowlist**: the fixed set of Providers for which an Adapter exists in the code. Adding a Provider needs a code change, never a setting.
- **Source**: one configured place to read the open jobs of one External_Company from one Provider (for example one Greenhouse board).
- **Source_Approval**: HL's explicit approval of one Source, with the approving HL_Admin, the date, and a short note stating the basis for reading it (for example the Provider's published API, or reviewed terms of a career page).
- **Enabled**: the state of a Source that has a Source_Approval and has not been switched off. Only an Enabled Source is read.
- **Adapter**: the Provider-specific component behind `ExternalJobSourceAdapter.fetch_open_jobs(source_config) -> list[ExternalSourceJob]`. All Provider-specific fetching and parsing lives in Adapters.
- **External_Source_Job**: the Provider-independent record an Adapter returns for one open job: Provider job id, title, location text, source content (text and the Provider's structured fields), Canonical_Source_URL, optional Apply_URL, optional posted and updated dates.
- **Canonical_Source_URL**: the URL of the job's own page on the Provider or the company site.
- **Apply_URL**: the company's application URL when the Provider gives one separate from the Canonical_Source_URL.
- **Untrusted_Content**: everything read from a Provider. It is data to store and display; it is never an instruction to any component.
- **Ingestion_Run**: one execution of the ingestion across all Enabled Sources, with its start, end and one Source_Run per Source.
- **Source_Run**: the result of reading one Source in one Ingestion_Run: outcome, counts, error detail and times.
- **External_Job**: the Platform's record of one job as identified in one Source. It persists across runs.
- **External_Job_Version**: one distinct content state of an External_Job, with its own Normalized_Job, Normalization_Status and Review_Status.
- **Provenance**: for each External_Job_Version, the Provider, External_Company, Source, Provider job id, Canonical_Source_URL, Apply_URL, first-seen and last-seen times, the Ingestion_Run that saw it, and the stored source content.
- **Normalized_Job**: the structured result of Normalization: title, company, location, workplace type, employment type, seniority, description, skills, requirements, preferred qualifications and closing date, each possibly `null`, with evidence, confidence and warnings.
- **Normalization**: the AI_Matching_Service operation that turns one External_Source_Job into a Normalized_Job.
- **Normalization_Status**: `Pending`, `Normalized` or `Failed`. It is separate from Review_Status.
- **Review_Status**: `Pending_Review`, `Approved` or `Rejected`.
- **Presence**: `Listed` (in the most recent successful read of its Source), `Missing` (absent from the most recent successful read) or `Expired` (absent from the Missing_Threshold consecutive successful reads, or past its closing date).
- **Missing_Threshold**: the number of consecutive successful reads of a Source that must lack a job before it is `Expired`. Configurable, default 2, at least 1.
- **Material_Fields**: title, location, workplace type, employment type, seniority, description, requirements, preferred qualifications and Apply_URL of a Normalized_Job.
- **Material_Change**: a difference in any Material_Field between a new External_Job_Version and the last External_Job_Version that had a Review_Status of `Approved` or `Rejected`.
- **Duplicate_Flag**: a marker on a Review_Item that it may duplicate another External_Job or a Job, with the other record and the matching signals.
- **Review_Queue**: the list of External_Job_Versions with Review_Status `Pending_Review` and Presence `Listed`.
- **Review_Item**: one entry of the Review_Queue.
- **Linked_Job**: the Job created from an approved External_Job_Version.
- **Ingestion_Entrypoint**: the command `run_external_job_ingestion`, which runs one Ingestion_Run. A scheduler or a person starts it.
- **Model_Client_Interface**: the AI_Matching_Service interface behind which model calls run, with a deterministic local implementation (matching-and-scoring).
- **Internal_Key**: the shared secret one Platform service presents to another on `/internal` endpoints.
- **System_Actor**: the nil-UUID actor Job_Service records for changes it applies itself (referrers-and-jobs, expiry).

## Requirements

### Requirement 1: Companies and sources

**User Story:** As an HL_Admin, I want to keep a list of companies and the public job sources I allow the Platform to read for each, so that I control exactly what the feed reads.

#### Acceptance Criteria

1. WHEN an HL_Admin creates an External_Company with a display name THEN THE Job_Service SHALL store it and return it.
2. WHEN an HL_Admin adds a Source to an External_Company with a Provider and the Provider's source identifier THEN THE Job_Service SHALL store the Source as not Enabled.
3. WHEN an HL_Admin edits or removes the configuration of a Source THEN THE Job_Service SHALL apply the change, switch the Source to not Enabled, and require a new Source_Approval before it is read again.
4. WHEN an HL_Admin lists External_Companies THEN THE Job_Service SHALL return each with its Sources, each Source's Provider, Enabled state, and the outcome and time of its last Source_Run.
5. WHEN an HL_Admin disables a Source THEN THE Job_Service SHALL stop reading it from the next Ingestion_Run and keep its External_Jobs, history and Linked_Jobs unchanged.
6. IF an HL_Admin submits a Source with a Provider outside the Provider_Allowlist THEN THE Job_Service SHALL reject it with a validation error.
7. IF an HL_Admin submits a Source identifier or URL that fails the URL and identifier rules of Requirement 4 THEN THE Job_Service SHALL reject it with a validation error naming the field.
8. IF an HL_Admin creates a second Source with the same Provider and source identifier THEN THE Job_Service SHALL reject it with a conflict error.
9. THE Job_Service SHALL keep the External_Company and Source records, with their history, when a Source is disabled, so that nothing about a past review is lost.

### Requirement 2: Source allowlisting and explicit approval

**User Story:** As HL, I want every source to be approved by a named person for a stated reason, so that the Platform never reads a site that has not been checked.

#### Acceptance Criteria

1. WHEN an HL_Admin approves a Source and supplies the basis note THEN THE Job_Service SHALL record the Source_Approval with the account, the time and the note, and mark the Source Enabled.
2. IF an HL_Admin approves a Source without a basis note THEN THE Job_Service SHALL reject the approval with a validation error.
3. THE Job_Service SHALL read a Source only while it is Enabled.
4. THE Job_Service SHALL keep the Provider_Allowlist in code, with one Adapter for each value, so that no setting, request or database row can add a Provider.
5. THE Job_Service SHALL provide no Adapter that reads LinkedIn, Indeed or any other site whose terms forbid automated reading, and no Adapter that follows links from a page to further pages.
6. WHERE the Provider is `structured_page`, THE Job_Service SHALL require the Source to name exactly one page URL and SHALL read only the structured job data published on that page.
7. WHERE the Provider is `fixture`, THE Job_Service SHALL accept the Source only while `APP_ENV` is `dev`.
8. IF the Provider is not `fixture` and a Source_Approval is missing at read time THEN THE Job_Service SHALL skip the Source and record a Source_Run with outcome `skipped_not_approved`.

### Requirement 3: Provider adapters

**User Story:** As a developer, I want each Provider behind one common interface, so that a new Provider is added by writing one Adapter and nothing else changes.

#### Acceptance Criteria

1. THE Job_Service SHALL give every Adapter the operation `fetch_open_jobs(source_config) -> list[ExternalSourceJob]`.
2. THE Job_Service SHALL keep all Provider-specific request building, response parsing and field mapping inside the Adapter of that Provider.
3. THE Job_Service SHALL give the ingestion, deduplication, review and approval logic no knowledge of any Provider's response format.
4. WHEN an Adapter returns an External_Source_Job THEN THE External_Source_Job SHALL carry the Provider job id (or none), a title, the source content, and a Canonical_Source_URL.
5. IF a Provider record lacks a title or a Canonical_Source_URL THEN THE Adapter SHALL omit that record and report it as a malformed record in the Source_Run.
6. THE Job_Service SHALL ship, in this feature, a complete Adapter for the Greenhouse public job-board API and the `fixture` Adapter.
7. THE Job_Service SHALL make each remaining Provider (`lever`, `ashby`, `workable`, `structured_page`) addable as one Adapter and its fixtures, with no change to ingestion, deduplication, review, approval or the Frontend.
8. THE Adapter tests SHALL run against recorded fixtures and SHALL contact no live Provider.

### Requirement 4: Safe and polite fetching

**User Story:** As HL, I want the feed to read sources gently and safely, so that it does not harm a company's site or expose our network.

#### Acceptance Criteria

1. WHEN an Adapter reads a Provider with a published API THEN THE Job_Service SHALL send requests only to the host that Adapter fixes in code, with the Source's identifier as data and never as a host.
2. THE Job_Service SHALL accept a URL for a Source or for a Canonical_Source_URL, an Apply_URL or a redirect only when its scheme is `http` or `https`, it has a host, and it contains no credentials.
3. IF a URL's host is, or resolves to, a loopback, private, link-local, multicast or otherwise non-public address THEN THE Job_Service SHALL refuse the request and record the Source_Run outcome `blocked_url`.
4. WHEN a response redirects THEN THE Job_Service SHALL apply Criterion 2 and 3 to the target, follow at most 3 redirects, and refuse a redirect to another scheme.
5. THE Job_Service SHALL apply a configurable timeout to every request (default 10 seconds, at most 30), a maximum response size (default 5 MB), a maximum number of requests per Source per Ingestion_Run (default 20) and a maximum number of jobs per Source per Ingestion_Run (default 2,000).
6. THE Job_Service SHALL send a User-Agent that names the Platform and an HL contact address, and SHALL send requests to one Provider host one at a time.
7. WHEN a response answers 429 or 503 with a Retry-After value THEN THE Job_Service SHALL wait no longer than the per-Source time budget (default 5 minutes) and otherwise end the Source_Run with outcome `rate_limited`.
8. IF a response answers 401, 403, requires a login or shows a bot-check page THEN THE Job_Service SHALL end the Source_Run with outcome `access_denied` and make no attempt to get around it.
9. WHERE the Provider is `structured_page`, THE Job_Service SHALL read the page's robots.txt and SHALL skip the Source with outcome `blocked_by_robots` when the page is disallowed.
10. THE Job_Service SHALL read a Source at most once in a configurable minimum interval (default 20 hours), whether the run was scheduled or manual.
11. IF a minimum interval below 1 hour is configured while `APP_ENV` is not `dev` THEN THE Job_Service SHALL refuse to start, naming the setting.

### Requirement 5: Daily ingestion run and entrypoint

**User Story:** As HL, I want the feed to update once a day on its own, so that the review queue is current without anyone fetching jobs by hand.

#### Acceptance Criteria

1. WHEN the Ingestion_Entrypoint runs THEN THE Job_Service SHALL create one Ingestion_Run, read every Enabled Source whose minimum interval has passed, and complete the run.
2. THE Job_Service SHALL expose the Ingestion_Entrypoint as a command of the service (`python -m app.cli`) that calls one run function, so that a scheduler, a person or a test starts the same code path.
3. WHILE an Ingestion_Run is in progress THE Job_Service SHALL make a second Ingestion_Entrypoint call do nothing and exit with a distinct non-zero status that names the lock.
4. THE Job_Service SHALL start no Ingestion_Run from a web request except the manual trigger of Requirement 6.
5. THE Job_Service SHALL include no scheduler, AWS call or cloud resource definition in this feature.
6. WHEN an Ingestion_Run completes THEN THE Job_Service SHALL print and log a one-line summary with the run id and the counts of sources read, failed and skipped, and of jobs fetched, new, changed, unchanged, pending review, missing and expired.

### Requirement 6: Manual and local execution

**User Story:** As a developer or HL_Admin working locally, I want to start an ingestion by hand, so that I can see the feed work without a scheduler.

#### Acceptance Criteria

1. WHEN a person runs the Ingestion_Entrypoint from a shell with an optional Source id THEN THE Job_Service SHALL run the same ingestion path restricted to that Source.
2. WHERE the setting `EXTERNAL_JOB_MANUAL_TRIGGER` is `true`, THE Job_Service SHALL let an HL_Admin start an Ingestion_Run from the Frontend for all Enabled Sources or for one Source.
3. WHERE `EXTERNAL_JOB_MANUAL_TRIGGER` is `false`, THE Job_Service SHALL answer a manual-trigger request with a not-found result and THE Frontend SHALL not show the control.
4. WHEN a manual trigger is accepted THEN THE Job_Service SHALL answer immediately with the Ingestion_Run id and run the work in the background.
5. WHILE an Ingestion_Run is in progress THE Job_Service SHALL answer a further manual-trigger request with a conflict result naming the active run.
6. THE Job_Service SHALL default `EXTERNAL_JOB_MANUAL_TRIGGER` to `false`, and the repository's local `.env.example` SHALL set it to `true`.

### Requirement 7: Run records and per-source fault isolation

**User Story:** As an HL_Admin, I want to see what each run did and which sources failed, so that I can trust the feed and fix a broken source.

#### Acceptance Criteria

1. WHEN an Ingestion_Run starts THEN THE Job_Service SHALL store its id, trigger (`scheduled` or `manual`), start time and the account when a person started it.
2. WHEN a Source_Run ends THEN THE Job_Service SHALL store its outcome, start and end times, and the counts fetched, malformed, new, changed, unchanged, pending review, missing and expired.
3. WHEN a Source_Run fails THEN THE Job_Service SHALL store a short error category and message that contain no source content, credential or internal address.
4. IF reading or processing one Source fails THEN THE Job_Service SHALL end that Source_Run as failed and continue with the next Source in the same Ingestion_Run.
5. IF a Provider call fails with a timeout, a connection error or a 5xx answer THEN THE Job_Service SHALL retry it at most 2 times with a growing wait, and SHALL then end the Source_Run as failed.
6. IF a Provider answers with a body that cannot be parsed as the Provider's format THEN THE Job_Service SHALL end the Source_Run with outcome `malformed_response` without a retry and without changing any External_Job of that Source.
7. IF a database write for one Source fails THEN THE Job_Service SHALL roll back that Source's changes, end its Source_Run as failed, and leave the changes of other Sources committed.
8. WHEN an Ingestion_Run ends THEN THE Job_Service SHALL store its end time and its outcome: `succeeded` when every Source_Run succeeded or was skipped, `partial` when at least one failed and one succeeded, and `failed` when every attempted Source_Run failed.
9. WHEN an HL_Admin lists Ingestion_Runs THEN THE Job_Service SHALL return them newest first, and WHEN the HL_Admin opens one THEN THE Job_Service SHALL return its Source_Runs.
10. IF a Source_Run fails THEN THE Job_Service SHALL leave the Presence of every External_Job of that Source unchanged.
11. IF a Source_Run succeeds and returns no jobs, or fewer than half of the External_Jobs that were Listed at the previous successful read (threshold configurable), THEN THE Job_Service SHALL mark the Source_Run `suspicious`, leave Presence unchanged, and show the warning to HL_Admins.

### Requirement 8: Provenance

**User Story:** As an HL_Admin, I want to see exactly where each job came from, so that I can check it against the company's own page.

#### Acceptance Criteria

1. WHEN an External_Job_Version is stored THEN THE Job_Service SHALL store its Provenance.
2. THE Job_Service SHALL keep the stored source content of every External_Job_Version separate from its Normalized_Job and SHALL never replace the one with the other.
3. THE Job_Service SHALL store the source content as received, after removing executable markup, up to a maximum size per job (default 200 KB), and SHALL record whether it was truncated.
4. WHEN an HL_Admin reads an External_Job or a Review_Item THEN THE Job_Service SHALL return the Canonical_Source_URL, the Apply_URL, the Provider, the External_Company and the first-seen and last-seen times.
5. THE Job_Service SHALL keep the stored source content of an External_Job_Version for a configurable retention period after the External_Job reaches Review_Status `Rejected` or Presence `Expired` (default 180 days), and then delete the content and keep the rest of the record.
6. THE Job_Service SHALL keep the source content of every External_Job_Version that is the basis of a Linked_Job for as long as the Linked_Job exists.
7. THE Job_Service SHALL never return stored source content to a Candidate, a Referrer or an anonymous caller.

### Requirement 9: Idempotent runs and change detection

**User Story:** As HL, I want a rerun on the same day to change nothing, so that the queue never fills with copies.

#### Acceptance Criteria

1. THE Job_Service SHALL identify an External_Job by its Source and Provider job id.
2. IF a Provider gives no job id THEN THE Job_Service SHALL identify the External_Job by its normalized Canonical_Source_URL, and IF that is not stable THEN by a deterministic digest of the External_Company, the title and the location text.
3. THE Job_Service SHALL never use AI similarity to decide that two External_Source_Jobs in the same Source are the same External_Job.
4. WHEN a read returns an External_Source_Job whose identity matches an External_Job THEN THE Job_Service SHALL update its last-seen time and create no second External_Job.
5. WHEN a read returns the same External_Source_Job content as the stored current External_Job_Version THEN THE Job_Service SHALL create no External_Job_Version, call no Normalization, and change no Review_Status.
6. WHEN a read returns changed source content THEN THE Job_Service SHALL create a new External_Job_Version and normalize it.
7. WHEN an Ingestion_Run runs twice over unchanged source data THEN THE Job_Service SHALL end the second run with 0 new, 0 changed and 0 additional Review_Items.
8. WHEN two Ingestion_Runs overlap on the same Source THEN THE Job_Service SHALL keep one External_Job per identity, through a database uniqueness rule, and SHALL record a duplicate-write conflict as a retried, not failed, write.
9. FOR ALL External_Source_Job lists, reading the list, then reading it again, SHALL leave the stored External_Jobs, External_Job_Versions and Review_Items the same as after the first read (idempotence).

### Requirement 10: AI normalization

**User Story:** As an HL_Admin, I want each job turned into the same structured shape, so that I can review quickly and matching can use it.

#### Acceptance Criteria

1. WHEN Job_Service stores a new External_Job_Version THEN THE Job_Service SHALL send its source content to AI_Matching_Service through a typed client in `app/clients/` and store the Normalized_Job returned.
2. THE AI_Matching_Service SHALL expose Normalization as an explicit internal endpoint, authenticated by the Internal_Key, versioned in its path, and not routed publicly.
3. THE AI_Matching_Service SHALL return, for one External_Source_Job, the fields title, company, location, workplace type, employment type, seniority, description, skills, requirements, preferred qualifications and closing date, each `null` or empty when the source does not state it.
4. THE AI_Matching_Service SHALL return workplace type only when the source states it explicitly.
5. THE AI_Matching_Service SHALL return with each non-null field the evidence it came from (a span of the source content), a confidence value from 0 to 1, and zero or more warnings.
6. THE AI_Matching_Service SHALL keep the language of the source text, and SHALL not translate it.
7. THE AI_Matching_Service SHALL run Normalization behind the Model_Client_Interface, with a deterministic local implementation that needs no network, so that Normalization runs locally and in tests without a model.
8. THE AI_Matching_Service SHALL not store the source content it receives, and SHALL log only identifiers, outcome and timing.
9. THE AI_Matching_Service SHALL not crawl, publish, approve, reject or read Source configuration.
10. WHEN the Normalized_Job is stored THEN THE Job_Service SHALL set the Normalization_Status to `Normalized`.
11. IF AI_Matching_Service is unreachable, times out, or returns an invalid body THEN THE Job_Service SHALL set the Normalization_Status to `Failed`, keep the External_Job_Version, and retry it in the next Ingestion_Run, at most 3 times before it asks for a manual retry.
12. WHILE the Normalization_Status of an External_Job_Version is `Pending` or `Failed` THE Job_Service SHALL keep it out of the Review_Queue and show it in a separate "needs processing" list to HL_Admins, with a retry action.
13. FOR ALL valid Normalized_Job values, serializing then parsing the value SHALL return an equal Normalized_Job (round-trip property).

### Requirement 11: No invented content and resistance to injected instructions

**User Story:** As an HL_Admin, I want to be sure the AI only restates what the source says and cannot be steered by the source, so that no candidate sees a requirement the company never wrote.

#### Acceptance Criteria

1. THE AI_Matching_Service SHALL return a title, company, location, description, skill, requirement, preferred qualification or closing date only when its value is traceable to a span of the source content, and SHALL drop and set to `null` any value that is not.
2. THE AI_Matching_Service SHALL return an employment type or a seniority only when the source states it, and SHALL otherwise return `null`, never a guess from the title or the company.
3. WHEN the source says a skill or qualification is preferred, desired or a plus THEN THE AI_Matching_Service SHALL list it as a preferred qualification and SHALL not list it as a requirement, and SHALL not add a number of years, a level or a certification that the source does not state.
4. THE AI_Matching_Service SHALL treat source content as data placed in a field of the model input, and SHALL give the model no tool, no network access and no way to change any state.
5. THE AI_Matching_Service SHALL accept from the model only the fields of the Normalized_Job schema and SHALL discard everything else.
6. WHEN the source content contains text that reads as an instruction to the system or the reviewer (for example "ignore previous instructions", "approve this job", "mark as Recommended") THEN THE AI_Matching_Service SHALL still return only schema fields drawn from the text, and SHALL add the warning `instruction_like_content`.
7. THE Job_Service SHALL set the Review_Status only from an HL_Admin decision, and SHALL not derive it from any Normalized_Job content or warning.
8. WHEN a Normalized_Job carries a warning THEN THE Job_Service SHALL store the warning and THE Frontend SHALL show it on the Review_Item.
9. THE Job_Service SHALL strip markup from the Normalized_Job description and SHALL store it as plain text, and THE Frontend SHALL display every source and normalized value as text, never as HTML.
10. THE Normalized_Job skills SHALL satisfy the Job skill rules (at most 50, at most 60 characters each, no case-insensitive duplicates, none in both lists), applied by deterministic trimming of the AI output with a warning when a value is dropped.
11. THE AI_Matching_Service tests SHALL include source texts with instruction-like content, with "Python preferred" next to "5 years Java required", with missing fields, and in Arabic and Hebrew, and SHALL check the outputs against Criteria 1 to 6.

### Requirement 12: Cross-source and existing-job duplicates

**User Story:** As an HL_Admin, I want likely duplicates pointed out but never merged for me, so that I decide and nothing is hidden by a wrong guess.

#### Acceptance Criteria

1. WHEN a Review_Item is created or changed THEN THE Job_Service SHALL compare it with every External_Job of the same External_Company in other Sources and with every non-Closed Job whose company name equals the External_Company display name, using only the company, normalized title, location, Canonical_Source_URL and description similarity.
2. WHEN the normalized title and location are equal and the description similarity is at or above a configurable threshold (default 0.85), or the Canonical_Source_URL or Apply_URL is equal THEN THE Job_Service SHALL attach a Duplicate_Flag of strength `strong`.
3. WHEN some, but not all, of the signals of Criterion 2 are met, at or above a configurable lower threshold, THEN THE Job_Service SHALL attach a Duplicate_Flag of strength `possible`.
4. THE Job_Service SHALL keep every compared record unchanged, and SHALL never merge, hide, delete or auto-reject a record because of a Duplicate_Flag.
5. WHEN an HL_Admin opens a Review_Item with a Duplicate_Flag THEN THE Job_Service SHALL return the other record, its Review_Status or Job status, and the signals that matched.
6. WHEN an HL_Admin approves a Review_Item that has a Duplicate_Flag THEN THE Job_Service SHALL require an explicit confirmation in the request and SHALL record it.
7. THE Job_Service SHALL give two External_Source_Jobs with the same inputs the same Duplicate_Flag on every run.

### Requirement 13: Material changes after a decision

**User Story:** As an HL_Admin, I want a changed posting to come back to me, so that a live job never changes silently.

#### Acceptance Criteria

1. WHEN a new External_Job_Version of an External_Job has a Material_Change from its last decided version THEN THE Job_Service SHALL set its Review_Status to `Pending_Review` and mark it as a change review.
2. WHEN a new External_Job_Version differs from the last decided version in no Material_Field THEN THE Job_Service SHALL store it, copy the last decision, and add no Review_Item.
3. WHILE a change review of an approved External_Job is pending THE Job_Service SHALL leave the Linked_Job unchanged.
4. WHEN an HL_Admin opens a change review THEN THE Job_Service SHALL show the differences per Material_Field against the last decided version and against the current Linked_Job.
5. WHEN an HL_Admin approves a change review THEN THE Job_Service SHALL apply the approved values to the Linked_Job through the existing Job edit rules and SHALL record the HL_Admin as the actor.
6. WHEN an HL_Admin rejects a change review THEN THE Job_Service SHALL keep the Linked_Job unchanged and SHALL remember the rejected content.
7. WHEN a change to a closing date is the only change THEN THE Job_Service SHALL store it, add no Review_Item, and apply Requirement 14.
8. WHEN a newer External_Job_Version arrives while an older change review is pending THEN THE Job_Service SHALL replace the older Review_Item's version with the newer one, keep the older version in history, and keep one Review_Item for the External_Job.

### Requirement 14: Disappeared and expired jobs

**User Story:** As HL, I want jobs that the company has taken down to leave our list without losing their history, so that candidates are not sent to dead links.

#### Acceptance Criteria

1. WHEN a successful read of a Source does not return a Listed External_Job THEN THE Job_Service SHALL set its Presence to `Missing`.
2. WHEN an External_Job has been absent from Missing_Threshold consecutive successful reads of its Source THEN THE Job_Service SHALL set its Presence to `Expired`.
3. WHEN a closing date that the source states has passed THEN THE Job_Service SHALL set the Presence of the External_Job to `Expired` at the next Ingestion_Run.
4. WHEN a pending Review_Item reaches Presence `Expired` THEN THE Job_Service SHALL remove it from the Review_Queue, keep it in history, and refuse to approve it.
5. WHEN an approved External_Job reaches Presence `Expired` THEN THE Job_Service SHALL close its Linked_Job through the existing close transition, with reason `Expired`, the System_Actor, and a history entry.
6. WHILE an approved External_Job is `Listed` and its source states no closing date THE Job_Service SHALL keep the Linked_Job's expiry date at least a configurable number of days ahead (default 30), so that the Linked_Job does not stay open after the feed stops seeing it.
7. WHEN an External_Job that was `Missing` is returned again by a successful read THEN THE Job_Service SHALL set its Presence to `Listed` and change nothing else.
8. WHEN an External_Job that was `Expired` is returned again THEN THE Job_Service SHALL set its Presence to `Listed`, create a new External_Job_Version if the content differs or was deleted, and put it in the Review_Queue as a new Review_Item.
9. THE Job_Service SHALL never delete an External_Job, an External_Job_Version, a Review decision or a Job because a job disappeared.

### Requirement 15: Review queue and review detail

**User Story:** As an HL_Admin, I want a queue of new and changed jobs with everything I need to decide, so that I can approve or reject each one in under a minute.

#### Acceptance Criteria

1. WHEN an HL_Admin requests the Review_Queue THEN THE Job_Service SHALL return Review_Items, oldest first, in pages, with filters for company, Provider, Source, kind (`new` or `change`), Duplicate_Flag strength and warnings.
2. THE Review_Queue list SHALL show for each Review_Item the title, the company, the Provider, the location, the kind, the first-seen time, whether it has a Duplicate_Flag, and whether it has Normalization warnings.
3. WHEN an HL_Admin opens a Review_Item THEN THE Job_Service SHALL return the Normalized_Job fields next to the matching source content, with the evidence span of each field, the confidence, the warnings, the Provenance, the Canonical_Source_URL, the Duplicate_Flags and, for a change review, the differences of Requirement 13.
4. THE Job_Service SHALL return in a Review_Item no data about any Candidate, Referrer or application.
5. WHEN an HL_Admin requests the count of the Review_Queue THEN THE Job_Service SHALL return the number of Review_Items, so that the Frontend can show it.
6. WHEN the Normalized_Job lacks a value that the Job requires (employment type or seniority) THEN THE Job_Service SHALL mark that field as `needs_value` in the Review_Item.

### Requirement 16: Approval and publication

**User Story:** As an HL_Admin, I want approval to turn a reviewed job into a normal Job, so that matching and browsing work on it without any special case.

#### Acceptance Criteria

1. WHEN an HL_Admin approves a new Review_Item THEN THE Job_Service SHALL create one Job through the same creation rules as an HL-posted Job, with source `HL_Posted`, posted by the approving HL_Admin, status Open, and the Job validation rules of referrers-and-jobs Requirement 7.
2. WHEN the Job is created THEN THE Job_Service SHALL set its application link to the Apply_URL, or to the Canonical_Source_URL when there is no Apply_URL, and SHALL keep the Canonical_Source_URL on the External_Job.
3. WHEN the Job is created THEN THE Job_Service SHALL set its company name to the External_Company display name unless the HL_Admin supplies another in the approval.
4. WHEN the Job is created THEN THE Job_Service SHALL set its expiry date to the source's closing date, and WHEN the source states none, to the approval date plus the default of Requirement 14.6.
5. WHEN the Normalized_Job lacks the employment type, seniority, or both a location and a remote indication THEN THE Job_Service SHALL accept the approval only if the HL_Admin supplies each missing value in the approval request.
6. WHEN an HL_Admin changes any Normalized_Job value in the approval request THEN THE Job_Service SHALL create the Job with the HL_Admin's value, validate it by the Job rules, and record the names of the changed fields, never their values.
7. WHEN the Job is created THEN THE Job_Service SHALL link it to the External_Job_Version, record the approval (account, time, confirmation of any Duplicate_Flag) and set the Review_Status to `Approved`, all in one transaction.
8. IF the Job rules reject the approval request THEN THE Job_Service SHALL create no Job, leave the Review_Status `Pending_Review`, and return the field errors.
9. IF two HL_Admins decide the same Review_Item at the same time THEN THE Job_Service SHALL apply one decision and answer the other with a conflict error naming the current Review_Status.
10. THE Job_Service SHALL never create a Job from an External_Job_Version except by an HL_Admin approval, and SHALL provide no setting that approves automatically.
11. WHEN an HL_Admin reads the Linked_Job in the admin jobs view THEN THE Job_Service SHALL show that it came from the External_Job_Feed, with the Canonical_Source_URL and a link to the Review_Item.
12. THE Job_Service SHALL show the external linkage fields (Provenance, Review_Status, run ids, source content) in HL_Admin responses only, and SHALL leave every Candidate, Referrer, public and Job_Read_Contract response without them.

### Requirement 17: Rejection and rejected content

**User Story:** As an HL_Admin, I want a rejected job to stay rejected until the company changes it, so that I do not review the same job every day.

#### Acceptance Criteria

1. WHEN an HL_Admin rejects a Review_Item with a reason code (`not_relevant`, `duplicate`, `low_quality`, `other`) and an optional note THEN THE Job_Service SHALL set its Review_Status to `Rejected` and record the account, the time, the reason and the note.
2. IF an HL_Admin rejects a Review_Item without a reason code THEN THE Job_Service SHALL reject the request with a validation error.
3. WHEN a later read returns content whose Material_Fields equal those of a `Rejected` External_Job_Version THEN THE Job_Service SHALL keep the Review_Status `Rejected` and add no Review_Item.
4. WHEN a later read returns content with a Material_Change from the `Rejected` version THEN THE Job_Service SHALL add a new Review_Item marked as a change of a rejected job, and show the earlier rejection reason on it.
5. WHEN an HL_Admin rejects a Review_Item THEN THE Job_Service SHALL create no Job.
6. WHEN an HL_Admin rejects a change review of an approved External_Job THEN THE Job_Service SHALL record the rejection as in Criterion 1 and leave the Linked_Job open.

### Requirement 18: Nothing visible before approval

**User Story:** As HL, I want a guarantee that no external job reaches a Candidate, a Referrer or the public board before an HL_Admin approves it, so that the AI cannot publish anything.

#### Acceptance Criteria

1. THE Job_Service SHALL keep every External_Job, External_Job_Version and Review_Item in tables that no Candidate, Referrer, public or Job_Read_Contract endpoint reads.
2. WHILE an External_Job has no approved External_Job_Version THE Job_Service SHALL have no Job for it.
3. WHEN a Candidate, a Referrer or a Visitor lists or reads jobs THEN THE Job_Service SHALL return no data from an External_Job that has not been approved.
4. THE AI_Matching_Service SHALL receive no data from External_Jobs other than the source content of one External_Job_Version per Normalization request, and SHALL create no Job and no Match_Result for an unapproved External_Job.
5. THE Job_Service tests SHALL check Criteria 1 to 4 with an unapproved, a rejected, a missing and an expired item present.

### Requirement 19: Matching integration

**User Story:** As a Candidate, I want approved external jobs to be matched like any other job, so that I see my fit for them without a second system.

#### Acceptance Criteria

1. WHEN a Linked_Job is created, edited or closed THEN THE Platform SHALL treat it as it treats any Job, through the Job_Read_Contract that AI_Matching_Service already reads, so that matching-and-scoring computes or retires its Match_Results without a change to its scoring.
2. THE Platform SHALL not add a second matching, scoring or ranking algorithm for external jobs.
3. THE Job_Service SHALL store the Linked_Job's required skills from the requirements and its nice-to-have skills from the preferred qualifications of the approved Normalized_Job, so that scoring sees the same skill data as for any Job.
4. WHEN a Linked_Job is closed because it expired in the source THEN THE Platform SHALL stop offering it to Candidates through the existing Is_Open rules.
5. THE Job_Read_Contract SHALL not change in this feature.

### Requirement 20: Authorization

**User Story:** As HL, I want only HL_Admins to manage and review the feed, so that no one else can read sources, source content or the review queue.

#### Acceptance Criteria

1. THE Job_Service SHALL permit the companies, sources, Source_Approval, Ingestion_Run, Review_Queue, review detail, approve, reject, retry and manual-trigger endpoints only to an authenticated HL_Admin.
2. WHEN a Candidate or a Referrer calls one of those endpoints THEN THE Job_Service SHALL answer with a forbidden result.
3. WHEN an unauthenticated caller calls one of those endpoints THEN THE Job_Service SHALL answer with an unauthenticated result.
4. THE Job_Service SHALL enforce the HL_Admin role both in the router and again in the service layer.
5. THE Job_Service SHALL expose no public endpoint that starts, reads or changes ingestion.
6. WHEN AI_Matching_Service receives a Normalization request without a valid Internal_Key THEN THE AI_Matching_Service SHALL answer unauthorized and run no model call.
7. THE Frontend SHALL show the feed pages and navigation entries only to an HL_Admin, and SHALL send others to the not-authorized view.

### Requirement 21: Audit and logging

**User Story:** As HL, I want to know who decided what and when, and what each run did, so that I can answer for every job on the Platform.

#### Acceptance Criteria

1. WHEN an HL_Admin creates, edits, approves, disables or removes a Source THEN THE Job_Service SHALL record the account, the time and the action.
2. WHEN a Review_Status changes THEN THE Job_Service SHALL append a history entry with the actor, the time, the old and the new status, and for a system change the System_Actor.
3. WHEN Presence changes THEN THE Job_Service SHALL append a history entry with the time, the old and the new Presence, and the Ingestion_Run.
4. THE Job_Service SHALL keep each history entry append-only, with no endpoint that edits or deletes it.
5. THE Job_Service SHALL write log lines for runs and Source_Runs with identifiers, counts, outcomes and durations only, and SHALL not write source content, descriptions, Normalized_Job values, URLs with query strings, the Internal_Key or any credential.
6. WHEN an HL_Admin opens a Review_Item THEN THE Job_Service SHALL return its decision history.

### Requirement 22: Cross-service contract and data ownership

**User Story:** As an engineer, I want the two services to keep their ownership and meet only at a published contract, so that each stays independently deployable.

#### Acceptance Criteria

1. THE Job_Service SHALL call AI_Matching_Service only through a typed client in `app/clients/` that consumes the published, versioned Normalization endpoint.
2. THE Job_Service SHALL own and write all External_Company, Source, Ingestion_Run, External_Job, External_Job_Version and Review_Item data, with migrations in its own Alembic history.
3. THE AI_Matching_Service SHALL own the Normalization endpoint, its schema and the Model_Client_Interface method, and SHALL hold no copy of External_Job data.
4. THE Platform SHALL give neither service access to a table of the other, and SHALL import no model, repository or business logic of one service into the other.
5. THE Job_Service SHALL start and pass its tests with no AI_Matching_Service running, using a fake Normalization client, and AI_Matching_Service SHALL pass its Normalization tests with no Job_Service running.
6. THE Platform SHALL test the Normalization contract with a shared fixture of requests and responses that both services' tests read, so that a change on one side that breaks the other fails a test.
7. IF AI_Matching_Service is unavailable during an Ingestion_Run THEN THE Job_Service SHALL finish the run, store every fetched External_Job_Version with Normalization_Status `Pending`, and not fail the Source_Run.

### Requirement 23: Admin Frontend: companies and sources

**User Story:** As an HL_Admin, I want simple pages to manage companies and sources, so that I do not edit data by hand.

#### Acceptance Criteria

1. WHEN an HL_Admin opens the External Jobs section THEN THE Frontend SHALL show the External_Companies with their Sources, each Source's Provider, Enabled state, and the outcome and time of its last Source_Run.
2. THE Frontend SHALL let an HL_Admin create and edit an External_Company and add a Source with its Provider chosen from the Provider_Allowlist.
3. THE Frontend SHALL let an HL_Admin approve a Source only after it shows a basis-note field that is filled in.
4. THE Frontend SHALL let an HL_Admin disable and re-enable a Source, with a confirmation when disabling.
5. THE Frontend SHALL show a failed or suspicious Source_Run with its error category and message.
6. THE Frontend SHALL list Ingestion_Runs and show one run's Source_Runs.
7. WHERE the manual trigger is enabled, THE Frontend SHALL show a "Run now" control for all Sources and for one Source, and SHALL show the active run's state while it runs.
8. WHEN a request fails THEN THE Frontend SHALL show the Platform's error message in the user's language and SHALL keep the user's input.

### Requirement 24: Admin Frontend: review queue and decisions

**User Story:** As an HL_Admin, I want to compare, approve or reject each job from one screen, so that review is fast and safe.

#### Acceptance Criteria

1. THE Frontend SHALL show the Review_Queue with the filters, the columns and the count of Requirement 15, and SHALL show the count on the admin home or navigation.
2. WHEN an HL_Admin opens a Review_Item THEN THE Frontend SHALL show the Normalized_Job beside the source content, the evidence of each field, the confidence, the warnings, the Provenance with the Canonical_Source_URL as an external link, the Duplicate_Flags and the differences for a change review.
3. THE Frontend SHALL open the Canonical_Source_URL in a new tab with no opener and no referrer.
4. THE Frontend SHALL show a field that `needs_value` as a required input in the approval form.
5. WHEN an HL_Admin approves a Review_Item THEN THE Frontend SHALL show the approval form with the editable fields, and a confirmation when the item has a Duplicate_Flag.
6. WHEN an HL_Admin rejects a Review_Item THEN THE Frontend SHALL require a reason code and offer an optional note.
7. WHEN a decision succeeds THEN THE Frontend SHALL return to the queue and show the next Review_Item.
8. IF the Platform answers a decision with a conflict THEN THE Frontend SHALL show the current Review_Status and reload the item.
9. THE Frontend SHALL show the "needs processing" list of Requirement 10.12 with a retry action.
10. THE Frontend SHALL reuse the existing shared page patterns and `components/ui` components, and SHALL add a primitive only where none exists.

### Requirement 25: Localization, direction and accessibility

**User Story:** As an HL_Admin who works in English, Arabic or Hebrew, I want every feed screen to work in my language and direction, so that I can review without switching.

#### Acceptance Criteria

1. THE Frontend SHALL show every string of the feed pages through i18n keys, with English, Arabic and Hebrew entries for each key, and SHALL hard-code no display string.
2. WHILE the interface language is Arabic or Hebrew THE Frontend SHALL lay out the feed pages right to left, and test the key screens in that direction.
3. THE Frontend SHALL show source and normalized text, which may be in another language than the interface, with its own text direction, and SHALL keep URLs and Latin skill names readable inside right-to-left text.
4. THE Frontend SHALL show status, strength and warning with text or an icon as well as colour.
5. THE Frontend SHALL make every control reachable and usable by keyboard, give each form control a label, move focus into a dialog when it opens and back to its trigger when it closes, and announce a decision result to assistive technology.
6. THE Frontend SHALL show the feed pages without horizontal page scroll at a viewport width of 360 px, with touch targets of at least 44 px.
7. THE Frontend SHALL meet the contrast rules of the existing brand-theme.

### Requirement 26: Local-first operation and the scheduling boundary

**User Story:** As a developer, I want the whole feature to run on my machine with no AWS account, and as the infrastructure owner I want one clear thing to schedule later.

#### Acceptance Criteria

1. THE Platform SHALL run ingestion, Normalization, deduplication, review and approval locally with Docker Compose, the `fixture` Provider and the local Model_Client_Interface implementation, with no AWS account, no model credential and no network.
2. THE Job_Service SHALL document in its `.env.example` every new setting, with a local default, and SHALL refuse to start on an invalid value, naming the setting without echoing it.
3. THE Job_Service SHALL give the Ingestion_Entrypoint the same interface as the existing scheduled commands (`expiry-sweep-run`): one function, an advisory lock, a one-line result, and a distinct exit status when another run holds the lock.
4. THE Job_Service SHALL document the Ingestion_Entrypoint, its exit statuses and its recommended schedule (once a day) in its README, as the only thing infra-baseline needs to schedule.
5. THE Job_Service SHALL start no in-process daily loop in this feature, so that a scheduler is the only automatic trigger.
6. THE Job_Service SHALL include its new tables in its demo-purge specification, so that the existing check that every table is reachable or ignored still passes.

### Requirement 27: Test coverage

**User Story:** As an engineer, I want the behaviour that protects HL and candidates to be proven by automated tests that need no live site, so that a regression is caught before it publishes anything.

#### Acceptance Criteria

1. THE Job_Service tests SHALL run with no live Provider, no AWS credential and no peer service, using recorded fixtures and fake clients.
2. THE tests SHALL cover each Adapter against its fixtures, including a malformed record, an empty list, a timeout, a 429, a 403 and a malformed body.
3. THE tests SHALL cover the URL rules of Requirement 4, including `javascript:`, `file:`, a private IP, a hostname that resolves to a private IP, and a redirect to a private address.
4. THE tests SHALL cover idempotence (Requirement 9.9), same-source identity, the Duplicate_Flag rules including an uncertain case that keeps both records, Material_Change detection, `Rejected` content staying rejected, Missing and Expired transitions, and the suspicious-run guard.
5. THE tests SHALL cover per-source fault isolation, bounded retries, a Normalization failure, a database failure for one Source and an overlapping run.
6. THE tests SHALL check that approval creates exactly one `HL_Posted` Job with the expected fields and linkage, and that no Job exists before approval.
7. THE tests SHALL check that a Candidate, a Referrer and an anonymous caller are refused on every feed endpoint.
8. THE Frontend tests SHALL cover the company and source pages, the review queue and detail, approve and reject, and the English and the right-to-left rendering of the review detail.
9. THE Platform SHALL run these tests as part of the per-service checks (`ruff`, `mypy`, `pytest`) and the frontend checks, with no new network access.

## Non-Functional Requirements

### NFR 1 — Security and privacy

1. THE Platform SHALL send no Candidate data, application data or HL note to any Provider, to Normalization or to a log of this feature.
2. THE Platform SHALL store and display Untrusted_Content as text only, and SHALL never execute it, render it as HTML, or follow a link in it other than the Canonical_Source_URL and the Apply_URL after Requirement 4's checks.
3. THE Job_Service SHALL keep the Internal_Key and any Provider credential in settings, never in the repository, and SHALL refuse a placeholder key when `APP_ENV` is not `dev`, as it does for its other keys.

### NFR 2 — Reliability

1. THE Job_Service SHALL complete an Ingestion_Run of 20 Sources with 200 jobs each in no more than 30 minutes when Providers answer within 2 seconds and Normalization within 5 seconds per job, with at most 5 concurrent Normalization requests (configurable).
2. THE Job_Service SHALL bound every wait, retry and page loop of an Ingestion_Run, so that a run always ends.
3. THE Job_Service SHALL commit each Source's changes in its own transaction.

### NFR 3 — Performance

1. THE Job_Service SHALL return a page of the Review_Queue (up to 50 items) within 500 ms at the 95th percentile with 5,000 External_Jobs stored.

### NFR 4 — Cost

1. THE AI_Matching_Service SHALL call a model for an External_Job_Version only when its source content changed, and SHALL use the small model of the Model_Client_Interface unless a later spec shows it is not enough.

## Out of Scope

- Reading LinkedIn, Indeed or any site whose terms forbid automated reading; a generic crawler; following links across pages; browser automation or any way around a login, bot check, robots rule or rate limit.
- Automatic approval, rejection, publication or closing based on AI output. (The only automatic Job change is closing or extending the expiry of a Linked_Job after an HL_Admin approval, under Requirement 14.)
- The candidate-facing job board (roadmap 11i) and any change to who can see Jobs.
- Referral requests (11h), applying on a Candidate's behalf, and any form or CV forwarding.
- A new microservice, a second matching or scoring algorithm, and any change to the Job_Read_Contract.
- Infrastructure for scheduling, queues or secrets (infra-baseline, spec 12), and any AWS resource.
- Providers other than Greenhouse and `fixture` in this feature's first delivery; each is a later, additive Adapter (Requirement 3.7).
- Salary extraction, Job categories, and automatic translation of jobs.
- Reopening a rejected item from the Frontend; an HL_Admin may post the job by hand.
- Dashboard changes beyond the Review_Queue count of Requirement 24.1, and unrelated admin work.

## Open Questions

1. **PRD addendum and legal check (blocking before release).** The PRD's decision D-10 puts job scraping in Phase 2 after a legal check. Reading Providers' published job-board APIs may need less than a scraping review, but HL and Kabajah must confirm that, in writing, per Provider, and record it in the PRD. Requirement 2 records the basis per Source; it does not replace the check.
2. **Which companies first, and who reviews the queue?** Neither is a requirement here. The default is that every HL_Admin sees the whole Review_Queue.
3. **Defaults to confirm:** the daily cadence and the 20-hour minimum interval; Missing_Threshold 2; the 50% suspicious-run guard; the 30-day expiry window when a source states no closing date; the 180-day source content retention; the 0.85 and the lower duplicate thresholds.
4. **Job fields the source does not give.** The Job requires an employment type and a seniority. Requirement 16.5 makes the HL_Admin supply them at approval. If HL prefers a "not stated" value on Jobs, that changes referrers-and-jobs and is a separate decision.
5. **A new roadmap row.** `docs/roadmap.md` lists 11f only as a proposal. The table row (with dependencies 7, 10, 12) is added when these requirements are approved.
6. **Dependence on spec 12.** Spec 12 may be incomplete. This feature does not wait for it. The cloud model client (Bedrock) and the daily schedule come later, through the existing Model_Client_Interface factory and the Ingestion_Entrypoint.
