# Requirements Document

**Status:** draft

## Introduction

`public-job-board` (roadmap 11i, approved 2026-11-28, implemented) already lets a Visitor read
Open_Jobs without signing in, read one job's page, register or sign in from it, and return to it.
It also lets a not-yet-approved Candidate see their own Match band. It deliberately left three
things out: a Visitor starting a CV match from the board, a return to the intended action (not
only to the job page), and the "Request referral" action on a public job.

This feature, `public-job-board-v2`, closes those gaps and states, in one place, the privacy,
eligibility and advisory-score rules that every public-board flow must keep. It adds no new
data, no new matching algorithm, no CV pipeline, no authentication system and no microservice.
The approved spec `public-job-board` is not edited; where this document restates one of its
rules, that spec stays the source of truth for the detail.

### Flows covered

- **A. Browse.** A Visitor browses Open_Jobs and opens a Public_Job_Page (already built; this
  document adds acceptance coverage and the referral-privacy rules).
- **B. Match my CV.** A Visitor chooses "Match my CV", is asked to register or sign in first,
  then reaches the existing CV upload and confirmation, then sees their own Matches.
- **C. Apply.** A Visitor chooses Apply, signs in, and continues into the existing application
  flow, subject to its existing eligibility rules.
- **D. Request referral.** A Visitor chooses "Request referral" on a Referral_Job, signs in, and
  continues into the existing referral-request flow, subject to its existing eligibility rules.

### Ownership

- `job-service` owns the anonymous read of Open_Jobs, the public job representation, the
  visibility rules and the rate limit. No change to its data is expected.
- `ai-matching-service` owns Matches. This feature reuses its existing candidate-facing match
  reads and adds no second algorithm.
- `candidate-service` owns the CV upload, the confirmed CV facts and the Candidate lifecycle.
- `application-service` owns applications and referral requests, and their eligibility rules.
- `identity-service` owns sign-in and registration.
- The frontend owns the public pages, the actions, the sign-in gate, the return to the intended
  action and the presentation of Matches.

No service reads another service's data, and no new service is added.

### Known constraints

- **CV upload belongs to a Candidate record.** `cv-upload-and-parsing` stores a CV under the
  uploading Candidate's own record and requires a session. There is no anonymous CV store, and
  this feature does not add one. The sign-in gate for "Match my CV" therefore comes before any
  CV file is chosen or sent (Requirement 9). This is the "move the auth gate earlier" outcome.
- **Public job fields.** The existing public job representation carries more than the brief's
  minimal list (it also has employment type, description and required skills, all approved in
  `public-job-board` Requirement 2). This feature keeps that set and removes nothing from it.
  A leaner set is an Open Question.
- **Referral requests need an approved Candidate.** `referral-requests` (approved 2026-12-04)
  allows a request only from a Candidate whose lifecycle state is `Approved_Active`.
- **Dependencies may be incomplete.** `referrers-and-jobs`, `matching-and-scoring`,
  `google-sign-in`, `external-job-feed` and `referral-requests` are not redesigned here. If any
  is unavailable in an environment, the dependent action shows the unavailable state of
  Requirement 22 and the rest of the board keeps working.

## Glossary

- **Platform**: the Hasoub Talent Bridge system as a whole.
- **Frontend**: the single-page web application of the Platform.
- **Job_Service**: the service that owns jobs.
- **AI_Matching_Service**: the service that owns Matches and Match bands.
- **Candidate_Service**: the service that owns the Candidate lifecycle, CV uploads and confirmed
  CV facts.
- **Application_Service**: the service that owns applications and referral requests.
- **Identity_Service**: the service that owns sign-in, registration and sessions.
- **Visitor**: a person using the Platform without being signed in.
- **Candidate**, **Referrer**, **HL_Admin**: accounts with those roles (PRD §4).
- **Approved_Candidate**: a Candidate whose lifecycle state is `Approved_Active`.
- **Unapproved_Candidate**: a signed-in Candidate whose lifecycle state is not `Approved_Active`.
- **Open_Job**: a Job that is open for the public under the rules of `referrers-and-jobs`:
  status Open, expiry date not passed, and, for a Job taken from an external source, approved by
  an HL_Admin under `external-job-feed`.
- **Referral_Job**: a Job posted by a Referrer with a referral link.
- **Public_Job_View**: the representation of an Open_Job returned to a Visitor. Its fields are
  the title, company name, location, remote flag, employment type, seniority, description,
  required skills, Closing_Date, a Referral_Available flag, and the Job's public identifier.
- **Closing_Date**: the date after which a Job is no longer open (the Job's expiry date).
- **Referral_Available**: a flag that is true when a Job is a Referral_Job and false otherwise.
- **Sensitive_Job_Data**: a Referrer's name, contact, account or identifier; a referral link,
  referral code or any company application link; internal notes; a Job's status history,
  revision or source; an external-source linkage; any count of applications, referrals or
  Candidates; and any administrator-only field.
- **Public_Board**: the list of Open_Jobs shown to Visitors, and the page of one Open_Job.
- **Intent**: the action a Visitor chose before signing in: `view_job`, `match_my_cv`, `apply`
  or `request_referral`.
- **Return_Target**: the same-origin location and the Intent a Visitor chose before registering
  or signing in.
- **Match**: a Candidate's suitability result for one Job, with a band, as defined by
  `matching-and-scoring`.
- **Match_Band**: Recommended (70 and above), Possible fit (50 to 69) or Stretch (under 50).
- **Confirmed_CV**: a CV whose extracted facts the Candidate has reviewed and confirmed under
  `cv-upload-and-parsing`.

## Requirements

### Requirement 1: Anonymous browsing

**User Story:** As a Visitor, I want to browse the open jobs without an account, so that I can
see what HasoubLabs offers before I register.

#### Acceptance Criteria

1. WHEN a Visitor opens the Platform's front page, THE Frontend SHALL show the list of Open_Jobs without requiring sign-in.
2. WHEN a Visitor opens the page of one Open_Job, THE Frontend SHALL show the Public_Job_View of that Job without requiring sign-in.
3. WHEN the Frontend requests the list or one Open_Job for a Visitor, THE Job_Service SHALL answer without a session.
4. THE Frontend SHALL show each Open_Job in the list with its title, company name, location, seniority, Closing_Date and a "Referral available" mark where Referral_Available is true.
5. THE Job_Service SHALL return Open_Jobs newest first.

### Requirement 2: The public job representation

**User Story:** As HasoubLabs, I want one fixed public shape for a job, so that nothing internal can reach a Visitor by accident.

#### Acceptance Criteria

1. THE Job_Service SHALL return to a Visitor only the fields of the Public_Job_View.
2. THE Job_Service SHALL build the Public_Job_View with its own schema, separate from every Candidate, Referrer, HL_Admin and service-to-service job schema.
3. THE Job_Service SHALL set Referral_Available to true for a Referral_Job and to false for every other Job.
4. WHEN a field is added to the Job in the future, THE Job_Service SHALL leave it out of the Public_Job_View until the Public_Job_View is changed deliberately.
5. THE Job_Service SHALL identify a Job in the Public_Job_View by the same stable identifier that signed-in roles use for that Job.

### Requirement 3: Which jobs are public

**User Story:** As HasoubLabs, I want only jobs that are meant to be public to appear, so that drafts, closed and unapproved jobs stay hidden.

#### Acceptance Criteria

1. THE Job_Service SHALL include a Job in the public list only if the Job is an Open_Job.
2. THE Job_Service SHALL exclude from the public list every Job that is a draft, paused, closed, expired, rejected or hidden by an HL_Admin.
3. WHILE an imported Job has not been approved by an HL_Admin, THE Job_Service SHALL exclude it from the public list and from the public read of one Job.
4. WHEN a Job's expiry date passes, THE Job_Service SHALL stop returning that Job to Visitors by the next request after the expiry.
5. WHEN a Visitor requests the public page of a Job that is not an Open_Job, THE Job_Service SHALL answer with the same "not open" result whether the Job is unknown, closed, expired or hidden.
6. THE Job_Service SHALL read only its own data to build the public list, and SHALL contact no external job source.

### Requirement 4: The public job page

**User Story:** As a Visitor, I want to read one job in full, so that I can decide whether to register.

#### Acceptance Criteria

1. THE Frontend SHALL give each Public_Job_View page its own address that a Visitor can share.
2. THE Frontend SHALL show on that page the Public_Job_View and the actions of Requirement 8.
3. WHEN the requested Job is not an Open_Job, THE Frontend SHALL show a "This job is no longer open" page with a link back to the list, and no Job details.
4. WHILE a Visitor views a Public_Job_View, THE Frontend SHALL show no application link.

### Requirement 5: Referral jobs on the public board

**User Story:** As a Visitor, I want to see which jobs offer a referral, so that I know where HasoubLabs can help me get an introduction.

#### Acceptance Criteria

1. WHERE a Job is a Referral_Job and an Open_Job, THE Job_Service SHALL include it in the public list.
2. THE Job_Service SHALL express a Referral_Job's referral to a Visitor only through the Referral_Available flag.
3. WHEN Referral_Available is true, THE Frontend SHALL show "Referral available" on the card and on the page, with no Referrer detail.
4. WHEN a Job stops being a Referral_Job or stops being open, THE Job_Service SHALL reflect that in the next public response.

### Requirement 6: Referrer and sensitive-data privacy

**User Story:** As a Referrer, I want my identity and link kept private, so that candidates cannot contact me or bypass HasoubLabs.

#### Acceptance Criteria

1. THE Job_Service SHALL include no Sensitive_Job_Data in any response to a Visitor.
2. THE Job_Service SHALL include no Candidate data, Match or score in any response to a Visitor.
3. THE Platform SHALL include no Referrer name, contact, account or identifier and no referral link in any response to a Candidate about a Referral_Job, unless an existing spec already returns that field to Candidates.
4. THE Job_Service SHALL enforce criteria 1 to 3 in its responses, so that a client calling the service directly receives no more than the Frontend shows.
5. IF a public response is requested with an unknown query parameter or a malformed identifier, THEN THE Job_Service SHALL answer with a validation or "not open" result that reveals nothing about private Jobs.
6. THE Job_Service SHALL use identifiers for public Jobs that do not let a Visitor enumerate Jobs that are not public.

### Requirement 7: Search, filters and pagination

**User Story:** As a Visitor, I want to search and filter the list, so that I can find jobs that suit me.

#### Acceptance Criteria

1. WHEN a Visitor enters search words, THE Job_Service SHALL return the Open_Jobs whose title, company name or required skills contain those words.
2. WHEN a Visitor chooses a location, a remote flag or a seniority, THE Job_Service SHALL return only the Open_Jobs that match every chosen filter.
3. WHERE the Visitor chooses the "Referral available" filter, THE Job_Service SHALL return only Open_Jobs whose Referral_Available is true.
4. WHEN more Open_Jobs match than fit on one page, THE Job_Service SHALL return one page and a way to request the next page, and THE Frontend SHALL let the Visitor load more.
5. IF a Visitor sends a search text, a page size or a page position outside the allowed limits, THEN THE Job_Service SHALL reject the request with a validation error.
6. IF a search or filter matches no Open_Job, THEN THE Frontend SHALL say so and keep the filters visible so that the Visitor can change them.

### Requirement 8: Actions and the sign-in gate

**User Story:** As a Visitor, I want clear actions on a job, so that I know what needs an account and why.

#### Acceptance Criteria

1. THE Frontend SHALL show on each Public_Job_View page the actions "Sign in", "Register", "Match my CV" and "Apply".
2. WHERE Referral_Available is true, THE Frontend SHALL also show the action "Request referral".
3. WHEN a Visitor chooses "Match my CV", "Apply" or "Request referral", THE Frontend SHALL ask the Visitor to sign in or register and SHALL keep the Return_Target.
4. WHEN a Visitor chooses "Sign in" or "Register" from a job page, THE Frontend SHALL keep that job page as the Return_Target with the Intent `view_job`.
5. THE Frontend SHALL state, next to each of those actions, that an account is needed.
6. WHEN an anonymous request reaches an endpoint that applies, requests a referral or reads Matches, THE owning service SHALL reject it as unauthenticated and SHALL perform no action.

### Requirement 9: Match my CV from the board

**User Story:** As a Visitor, I want to start from my CV, so that I can see which jobs fit me.

#### Acceptance Criteria

1. THE Frontend SHALL offer "Match my CV" on the front page and on each Public_Job_View page.
2. WHEN a Visitor chooses "Match my CV", THE Frontend SHALL ask the Visitor to sign in or register before it shows any file chooser or CV upload control.
3. THE Frontend SHALL tell the Visitor, on the "Match my CV" entry, that matches are shown only after they sign in and confirm their CV.
4. THE Platform SHALL accept no CV file, CV text or CV-derived data from a Visitor.
5. THE Platform SHALL create no Candidate record, CV record, Match or other Candidate data for a Visitor.
6. THE Frontend SHALL keep nothing about the Visitor's CV before sign-in, only the Return_Target.

### Requirement 10: Reuse of the existing CV pipeline

**User Story:** As HasoubLabs, I want the board to use the CV flow we already have, so that CV privacy and confirmation rules cannot be bypassed.

#### Acceptance Criteria

1. WHEN a signed-in Candidate continues from "Match my CV", THE Frontend SHALL send the Candidate to the existing CV upload and confirmation page.
2. THE Platform SHALL store, parse and confirm a Candidate's CV only through the existing CV upload and confirmation flow of `cv-upload-and-parsing`.
3. THE Platform SHALL compute Matches only from a Confirmed_CV through the existing matching flow of `matching-and-scoring`.
4. WHERE the Candidate already has a Confirmed_CV, THE Frontend SHALL skip the upload and show the Candidate's Matches.
5. WHERE the Candidate's CV is uploaded but not confirmed, THE Frontend SHALL send the Candidate to the existing review and confirmation step.
6. THE Platform SHALL apply the existing privacy, retention and deletion rules to every CV uploaded from this flow.

### Requirement 11: Matches appear only after sign-in

**User Story:** As a Candidate, I want to see my own matches after I sign in, so that I can pick jobs worth my time.

#### Acceptance Criteria

1. WHEN a Candidate with a Confirmed_CV finishes the "Match my CV" Intent, THE Frontend SHALL show that Candidate's own Matches with their bands and explanations.
2. WHEN an anonymous request asks for a Match, THE AI_Matching_Service SHALL reject it as unauthenticated and return no Match data.
3. THE AI_Matching_Service SHALL return to a Candidate only that Candidate's own Matches.
4. IF a Candidate requests another Candidate's Match, THEN THE AI_Matching_Service SHALL answer as if that Match does not exist.
5. THE Frontend SHALL show each Match with its Match_Band label and the existing explanation, and SHALL name no hiring decision.
6. IF the Match for a Job is not yet computed, THEN THE Frontend SHALL show a "being prepared" state instead of an empty or zero result.

### Requirement 12: Matches for a Candidate who is not yet approved

**User Story:** As a Candidate waiting for approval, I want to see my own matches, so that I know where I stand while HL reviews me.

#### Acceptance Criteria

1. WHILE a Candidate is an Unapproved_Candidate and has a Confirmed_CV, THE Frontend SHALL show that Candidate's own Matches and the Public_Job_View of each Open_Job.
2. WHILE a Candidate is an Unapproved_Candidate, THE Frontend SHALL show "Apply" and "Request referral" as unavailable, with a message that they open once HL approves the Candidate, and the Candidate's next step.
3. WHILE a Candidate is an Unapproved_Candidate, THE Platform SHALL keep the application and referral-request rules of Requirements 13 and 14 unchanged.
4. IF an Unapproved_Candidate has no Confirmed_CV, THEN THE Frontend SHALL show no Match and SHALL invite the Candidate to upload and confirm a CV.
5. THE Platform SHALL leave the Candidate lifecycle unchanged by anything done on the Public_Board.

### Requirement 13: Application eligibility is not bypassed

**User Story:** As HasoubLabs, I want applying to stay behind approval, so that only approved Candidates apply through the platform.

#### Acceptance Criteria

1. WHEN a signed-in Candidate continues from the `apply` Intent, THE Frontend SHALL send the Candidate into the existing application flow for that Job.
2. THE Application_Service SHALL create an Application only under the rules of `applications-external-flow`, whatever page the request came from.
3. IF the Candidate is not an Approved_Candidate, THEN THE Application_Service SHALL reject the apply request with a forbidden result and create no Application.
4. IF the Job is no longer open when the Candidate applies, THEN THE Frontend SHALL show the "no longer open" state and no application link.
5. WHEN an Approved_Candidate applies, THE Application_Service SHALL return the company application link only to that Candidate and only through the existing flow.
6. IF a signed-in user who is a Referrer or HL_Admin chooses an Intent, THEN THE Frontend SHALL open that user's own home page and not the Intent.

### Requirement 14: Referral eligibility is not bypassed

**User Story:** As HasoubLabs, I want referral requests to stay behind approval and HL review, so that Referrers are protected.

#### Acceptance Criteria

1. WHEN a signed-in Candidate continues from the `request_referral` Intent on a Referral_Job, THE Frontend SHALL send the Candidate into the existing referral-request flow for that Job.
2. THE Application_Service SHALL create a referral request only under the rules of `referral-requests`, whatever page the request came from.
3. IF the Candidate is not an Approved_Candidate, THEN THE Application_Service SHALL reject the request with a forbidden result and create no referral request.
4. IF the Job is not a Referral_Job or is no longer open, THEN THE Frontend SHALL show a state that says so and SHALL not show a request control.
5. WHEN a referral request is created, THE Platform SHALL show the Candidate only the request status, and SHALL include no Referrer detail and no referral link.
6. IF the referral-request capability is unavailable in an environment, THEN THE Frontend SHALL hide the "Request referral" action or show it as unavailable, and SHALL keep every other action working.

### Requirement 15: Match scores are advisory

**User Story:** As HasoubLabs, I want scores to guide people and never decide for them, so that the AI never replaces a human decision.

#### Acceptance Criteria

1. THE Platform SHALL treat a Match and its band as advice only.
2. THE Platform SHALL not approve, decline or change the lifecycle state of a Candidate because of a Match.
3. THE Platform SHALL not create an Application or a referral request, or submit or send anything to a company or a Referrer, because of a Match.
4. THE Frontend SHALL allow a Candidate to start an application or a referral request on a Job in any Match_Band, subject to Requirements 13 and 14.
5. THE Frontend SHALL show next to every Match band a sentence that the band is a guide and not a hiring decision.
6. THE Frontend SHALL use wording that makes no promise of an interview, an offer or a hire.

### Requirement 16: Continuation after sign-in

**User Story:** As a Visitor, I want to land where I meant to go after I sign in, so that I do not have to find my way again.

#### Acceptance Criteria

1. WHEN a Candidate finishes signing in with the Intent `view_job`, THE Frontend SHALL open the chosen job page.
2. WHEN a Candidate finishes signing in with the Intent `match_my_cv`, THE Frontend SHALL open the existing CV page, or the Matches page where the Candidate already has a Confirmed_CV.
3. WHEN a Candidate finishes signing in with the Intent `apply` or `request_referral`, THE Frontend SHALL open the chosen job page with that action ready.
4. WHEN a new Candidate finishes registering, THE Frontend SHALL complete the existing next steps (email verification, candidate profile) and then continue to the Return_Target.
5. WHERE sign-in uses a provider that the Platform supports, THE Frontend SHALL keep the Return_Target through that provider's round trip.
6. IF the Return_Target is not a location of this Platform or names an unknown Intent, THEN THE Frontend SHALL ignore it and open the account's home page.
7. IF the Return_Target's Job is no longer open after sign-in, THEN THE Frontend SHALL show the "no longer open" state.
8. IF sign-in is interrupted or fails, THEN THE Frontend SHALL show the existing sign-in error and SHALL keep the Return_Target for the next attempt in the same browser session.
9. THE Frontend SHALL keep the Return_Target for no longer than the browser session.

### Requirement 17: Privacy of the Visitor

**User Story:** As a Visitor, I want to browse without being tracked, so that my interest in jobs stays my own.

#### Acceptance Criteria

1. THE Job_Service SHALL serve public reads without setting a cookie that identifies the Visitor.
2. THE Job_Service SHALL log no Visitor's search words together with an identifier of that Visitor.
3. THE Platform SHALL store nothing about a Visitor's browsing on the server.
4. IF a Visitor requests public reads faster than the configured limit, THEN THE Job_Service SHALL refuse further requests for a short time and say when to retry.

### Requirement 18: Authorization

**User Story:** As HasoubLabs, I want every protected action checked on the server, so that hiding a button is never the only protection.

#### Acceptance Criteria

1. THE owning service SHALL check the Role of the session on every protected action, and SHALL apply the row-level rule of that action as well.
2. THE Frontend SHALL leave the existing route guards of signed-in pages unchanged.
3. THE Frontend SHALL serve the public pages from routes that need no session, and SHALL serve no signed-in page from a public route.
4. WHEN a signed-in Candidate, Referrer or HL_Admin opens the front page, THE Frontend SHALL show that role's home page as it does today.
5. THE Platform SHALL keep every existing navigation entry of each Role working.
6. THE Frontend SHALL treat hiding or disabling an action as presentation only.

### Requirement 19: Languages

**User Story:** As a Visitor who reads Arabic, Hebrew or English, I want the board in my language.

#### Acceptance Criteria

1. THE Frontend SHALL show every string of the public pages, the actions, the sign-in gate, the continuation states and the error states in English, Arabic and Hebrew.
2. THE Frontend SHALL obtain every such string through translation keys, with the same keys present in all three languages.
3. THE Frontend SHALL show Job text as the poster wrote it, without translating it.
4. WHEN a Visitor switches language, THE Frontend SHALL keep the Visitor's filters, page and Return_Target.

### Requirement 20: Right-to-left layout

**User Story:** As an Arabic or Hebrew reader, I want the board laid out for my script.

#### Acceptance Criteria

1. WHILE the language is Arabic or Hebrew, THE Frontend SHALL lay out the list, filters, cards, job page, actions, pagination control and Match presentation right to left.
2. WHILE the language is English, THE Frontend SHALL lay them out left to right.
3. THE Frontend SHALL show each Job's text in its own direction, so that a mixed-script title or company name does not break the layout.
4. THE Frontend SHALL place direction-dependent icons and spacing by logical direction, not by physical side.

### Requirement 21: Accessibility and responsive layout

**User Story:** As a Visitor who uses a keyboard, a screen reader or a phone, I want the board to work for me.

#### Acceptance Criteria

1. THE Frontend SHALL mark up the public pages with a logical heading order and landmark regions.
2. THE Frontend SHALL make every action, filter and pagination control operable by keyboard alone, with a visible focus indicator.
3. THE Frontend SHALL give every form control a visible label and every icon-only control an accessible name.
4. WHEN an error or a result count changes, THE Frontend SHALL announce it to assistive technology.
5. THE Frontend SHALL show text and controls at the contrast ratios of the existing design system.
6. THE Frontend SHALL be usable without sideways scrolling from a 360-pixel-wide screen, with touch targets of at least 44 pixels.

### Requirement 22: Loading, empty and failure states

**User Story:** As a Visitor or Candidate, I want clear messages when something fails, so that I know what to do next.

#### Acceptance Criteria

1. WHILE the list or a job page is loading, THE Frontend SHALL show a loading state.
2. IF there are no Open_Jobs, THEN THE Frontend SHALL show an empty state with the register and sign-in actions.
3. IF the Job_Service is unavailable, THEN THE Frontend SHALL show an error with a retry action and SHALL keep the register and sign-in actions visible.
4. IF a Job is removed between the list and its page, or closes while a Visitor views it, THEN THE Frontend SHALL show the "no longer open" state on the next load or action, with a link back to the list.
5. IF a CV upload fails, or parsing fails, THEN THE Frontend SHALL show the existing CV failure state with its retry or re-upload action.
6. IF Match generation fails or is unavailable, THEN THE Frontend SHALL show that Matches are not available now, with a retry action, and SHALL keep Job pages usable.
7. IF a Candidate is not eligible to apply, THEN THE Frontend SHALL show the reason and the Candidate's next step.
8. IF a Candidate is not eligible to request a referral, THEN THE Frontend SHALL show the reason and the Candidate's next step.
9. THE Frontend SHALL show no raw error code, stack trace or internal identifier in any of these states.

### Requirement 23: Automated tests

**User Story:** As the team, I want tests that prove the rules, so that a later change cannot quietly weaken them.

#### Acceptance Criteria

1. THE Job_Service SHALL have automated tests proving that the public list and one-job read work without a session.
2. THE Job_Service SHALL have automated tests proving that draft, paused, closed, expired, hidden and unapproved imported Jobs are absent from the list, and that their pages answer "not open".
3. THE Job_Service SHALL have automated tests proving that no public response contains any Sensitive_Job_Data, including the Referrer's identity and the referral link, and that Referral_Available is correct for each Job source.
4. THE Job_Service SHALL have automated tests proving that the Public_Job_View schema has exactly the fields of the Glossary.
5. THE Application_Service SHALL have automated tests proving that apply and referral-request calls without a session are rejected.
6. THE AI_Matching_Service SHALL have automated tests proving that Match reads require a session and that a Candidate receives only their own Matches.
7. THE Platform SHALL have automated tests proving that an Unapproved_Candidate can read own Matches and cannot apply or request a referral, and that an Approved_Candidate can continue into both existing flows.
8. THE Frontend SHALL have automated tests for Intent continuation after sign-in and registration, the rejection of an unsafe Return_Target, and the unavailable-action messages.
9. THE Frontend SHALL have automated tests that English, Arabic and Hebrew define the same keys, and that the pages render right to left in Arabic and Hebrew.
10. THE Frontend SHALL have automated accessibility and 375-pixel layout checks for the list, the job page and the Match presentation.
11. THE Platform SHALL have one end-to-end test that covers the five acceptance scenarios of this document, run locally.

### Requirement 24: Local operation

**User Story:** As a developer, I want everything to run on my machine, so that I can demonstrate and test without AWS.

#### Acceptance Criteria

1. THE Platform SHALL run Flows A to D locally with the local Docker Compose database and the local substitutes for sign-in, email, object storage, queue and model access.
2. THE Platform SHALL add no cloud resource and no infrastructure change for this feature.
3. WHERE a setting is added, THE owning service SHALL list it in that service's `.env.example` with a default that works locally.
4. THE Platform SHALL pass the existing lint, format, type and test checks of every affected service and of the Frontend.

## Acceptance scenarios

These five scenarios must hold end to end. Each is covered by Requirement 23.11.

1. **Anonymous browsing.** A Visitor opens the front page, filters the list, and opens a job page, with no sign-in (Requirements 1 to 4, 7).
2. **Referral privacy.** A Visitor sees "Referral available" on a Referral_Job and nothing of the Referrer or the link, in the page and in the raw response (Requirements 5, 6).
3. **CV matching.** A Visitor chooses "Match my CV", registers or signs in, uploads and confirms a CV through the existing flow, and sees their own Matches (Requirements 9 to 11, 16).
4. **Not yet approved.** An Unapproved_Candidate sees own Matches, finds Apply and Request referral unavailable with an explanation, and the server rejects both if called directly (Requirements 12 to 14).
5. **Approved.** An Approved_Candidate continues from a job into the existing application flow and the existing referral-request flow (Requirements 13, 14, 16).

## Out of Scope

- Reading jobs from other sites, including LinkedIn and Indeed, and `external-job-feed` itself (roadmap 11f).
- Any anonymous CV upload, anonymous CV storage or anonymous Match.
- Any second matching algorithm, CV parser, authentication system, Job model or Candidate lifecycle.
- Automatic referral submission, automatic application, automatic approval or rejection of a Candidate.
- Messages between a Candidate and a Referrer.
- A new microservice, AWS or infrastructure changes, and unrelated admin dashboard work.

## Open Questions

1. **Leaner public fields.** The brief lists title, company, location, seniority, closing date and the referral flag. The implemented public view also has employment type, description, required skills and the remote flag, which the job page needs. Keep the approved set (assumed here), or reduce it?
2. **Pre-auth CV upload later.** Is a Visitor-side CV preview worth the cost of a temporary store, with its retention, deletion and ownership-transfer rules, in a future spec? This spec says no.
3. **Intent on the Return_Target.** Requirement 16 needs the Intent to travel with the Return_Target. Should the Intent be part of the return location or a separate value? This is a design decision.
4. **Where "Request referral" sits for a Candidate.** Requirement 14 sends the Candidate into the existing referral-request flow. If that flow's entry is only on the signed-in job page, the design should say which page the `request_referral` Intent opens.
5. **PRD addendum.** `public-job-board` recorded one in §13. Confirm that nothing in this spec needs a further addendum.
