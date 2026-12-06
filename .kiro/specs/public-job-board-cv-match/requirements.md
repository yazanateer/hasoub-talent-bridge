# Requirements Document

**Status:** approved (2026-12-05)

## Introduction

`public-job-board` (roadmap 11i, approved and implemented) lets a Visitor read Open_Jobs without
signing in, open one job, register or sign in from it, and come back to that job. A Candidate who
HL has not yet approved sees the job's public fields, a message that applying opens after
approval, and their own Match band once their CV is confirmed.

That spec listed one thing as out of scope: "A Visitor uploading a CV to see matches before
registering." **This spec supersedes only that line.** It does not edit `public-job-board`, and it
restates none of what that spec already delivers (anonymous list and page, filters, the privacy of
the Referrer and of the application link, matches for a not-yet-approved Candidate, sign-in and
registration with return to a job, English, Arabic and Hebrew with right-to-left layout).

### Decision: sign in first, upload second

The CV pipeline stores a CV under the uploading Candidate's own record and requires a session
(`cv-upload-and-parsing`, Requirements 1 and 10). There is no anonymous CV store, and adding one
would create a second CV domain with its own privacy, deletion and abuse rules. This spec therefore
does **not** let a Visitor choose or send a file. "Match my CV" records the Visitor's *intent*,
asks them to register or sign in, and then continues into the existing Candidate CV upload, parse
and confirm flow, and then into the Candidate's own Matches. Nothing about a CV exists before the
Candidate is signed in, so there is no pre-sign-in CV to retain, expire or delete. The only thing
held before sign-in is the Return_Target (Requirement 2).

### What the code already does, and what is missing

Checked against the code on the main branch:

| Area | Already there | Missing (this spec) |
|------|---------------|---------------------|
| Public board and job page | list, filters, page, "Register to apply" and "I have an account, sign in", closed-job page | any "Match my CV" entry; any "Request referral" action |
| Return after sign-in | one stored same-origin path, validated; `SignInPage` and Google carry it | a stored Intent; registration returns only to a job page, so a CV or Matches target is dropped after the profile step |
| CV flow | upload, parse status, review, correct, confirm, retry on failure, own-record access only | a way in from the board, and a way on from confirm to the Candidate's Matches |
| Matches | own Matches for Registered to Approved_Active once the CV is confirmed; `cv_not_confirmed` before; anonymous refused | an entry from the board; checks that the advisory wording is shown wherever a band is shown |
| Not-yet-approved Candidate | job page with "applying opens after approval" and next step | the same explanation for requesting a referral |
| Referral request | approved Candidate asks from the candidate job page (`referral-requests`) | a Visitor's route to it; a clear reason and next step for a Candidate who cannot yet ask |
| Tests | public-job-board unit, integration and one end-to-end test | tests for the new entries, intents, failures and leak checks listed below |

### Flows

- **A. Match my CV.** Visitor chooses "Match my CV", registers or signs in, completes the existing
  profile step if new, uploads and confirms a CV, sees their own Matches.
- **B. Request referral.** Visitor chooses "Request referral" on a Referral_Job, registers or signs
  in, lands on that job, and either reaches the existing request step (Approved_Candidate) or reads
  why it is not yet available.

Applying keeps its current path ("Register to apply", then the existing apply step) and is changed
only by the explanation in Requirement 9.

### Ownership

- `frontend` owns the entries, the Intent, the continuation and every message.
- `candidate-service` owns the CV and the Candidate record, unchanged.
- `ai-matching-service` owns Matches, unchanged.
- `application-service` owns Applications and referral requests, unchanged.
- `job-service` owns the public job representation, unchanged.
- `identity-service` owns sign-in and registration, unchanged.

No new service, table, migration, endpoint or dependency is expected. If the design finds that a
backend change is needed, it must say so and name the owning service.

### Known constraints

- **Referral requests** (`referral-requests`, approved) accept a request only from an
  Approved_Candidate on an open Referral_Job, after a confirmation step. This spec reuses that and
  changes none of it. If the capability is missing in an environment, Requirement 8.6 applies.
- **A new Candidate needs a candidate record before a CV upload.** Registration of the record is
  an existing step; this spec places the CV step after it.
- **Email verification in another browser tab** loses the Return_Target, because it is kept per
  browser tab. This is the existing behaviour of `public-job-board` (its design, flow 5) and is
  kept; the Candidate lands on their home page, from which the CV page is one link away.
- **Matches are prepared in the background** after a CV is confirmed, so a Match may not exist yet
  when the Candidate arrives. The existing "being prepared" state applies.
- **Dependencies may be incomplete** (`referrers-and-jobs`, `matching-and-scoring`,
  `google-sign-in`, `referral-requests`, `external-job-feed`). None is redesigned here. Where one is
  unavailable, the dependent action says so (Requirement 11) and the rest of the board keeps
  working.
- **An unapproved draft `public-job-board-v2` exists in the repository.** This spec does not depend
  on it.

## Glossary

- **Platform**: the Hasoub Talent Bridge system as a whole.
- **Frontend**: the single-page web application of the Platform.
- **Visitor**: a person using the Platform without being signed in.
- **Candidate**, **Referrer**, **HL_Admin**: accounts with those roles (PRD §4).
- **Approved_Candidate**: a Candidate whose lifecycle state is Approved_Active.
- **Unapproved_Candidate**: a signed-in Candidate whose lifecycle state is not Approved_Active.
- **Open_Job**, **Referral_Job**, **Public_Job_Fields**, **Public_Job_Board**, **Public_Job_Page**:
  as defined in `public-job-board`.
- **Return_Target**: as defined in `public-job-board`: the same-origin location a Visitor chose
  before registering or signing in. In this spec it may also carry an Intent.
- **Intent**: one value from a fixed list, kept with the Return_Target: `match_my_cv` or
  `request_referral`. A Return_Target without an Intent behaves as it does today.
- **Confirmed_CV**: a CV whose extracted facts the Candidate has reviewed and confirmed under
  `cv-upload-and-parsing`.
- **Match**, **Match_Band**: a Candidate's suitability result for one Job and its band
  (Recommended 70 and above, Possible fit 50 to 69, Stretch under 50), as defined in
  `matching-and-scoring`.
- **Own_Matches**: the Matches of the signed-in Candidate, and no one else's.
- **CV_Page**: the existing Candidate page for CV upload, parse status, review and confirmation.
- **Matches_Page**: the existing Candidate page that lists Own_Matches.
- **Referral_Request_Step**: the existing confirmation step on the candidate job page through which
  an Approved_Candidate asks for a referral.
- **Sensitive_Job_Data**: a Referrer's name, contact, account or identifier; a referral link or any
  company application link; a Job's status history, revision or source; any count of applications,
  referrals or Candidates; and any HL-only field.

## Requirements

### Requirement 1: "Match my CV" entry for a Visitor

**User Story:** As a Visitor, I want to start from my CV on the job board, so that I can find the
jobs that suit me before I choose one to read.

#### Acceptance Criteria

1. THE Frontend SHALL show exactly one "Match my CV" action on the Public_Job_Board and exactly one on each Public_Job_Page, visible without scrolling past the first job listing or the job title respectively.
2. WHEN a Visitor chooses "Match my CV", THE Frontend SHALL open an authentication screen that offers both registration and sign-in, with the Return_Target set to the CV_Page and the Intent set to `match_my_cv`.
3. WHEN a Visitor chooses "Match my CV", THE Frontend SHALL show no file chooser, upload control, file name or CV content on the Public_Job_Board, on the Public_Job_Page or on any authentication screen before the Visitor is signed in.
4. WHEN a Visitor completes registration or sign-in with the Intent set to `match_my_cv`, THE Frontend SHALL navigate the Visitor to the Return_Target (the CV_Page) within 2 seconds of authentication completing.
5. IF authentication is cancelled or fails after a Visitor chose "Match my CV", THEN THE Frontend SHALL keep the Visitor on the page where they chose the action, show an error or notice indicating that sign-in did not complete, and keep the "Match my CV" action available for retry.
6. THE Frontend SHALL state next to the "Match my CV" action, in the same visible block, that an account is needed, that the Visitor will upload and confirm their CV after signing in, and that matches are shown only after the CV is confirmed.
7. THE Frontend SHALL use no wording on the "Match my CV" action or its authentication screens that promises or implies matches, results, a score or a percentage before sign-in.
8. WHILE a signed-in user views the front page, THE Frontend SHALL show that user's own home page as `public-job-board` Requirement 5 defines, with no "Match my CV" Visitor action.
9. THE Frontend SHALL provide the "Match my CV" action text, its explanatory statement and its error notice in English, Arabic and Hebrew through i18n keys, and SHALL lay them out correctly in right-to-left direction for Arabic and Hebrew.

### Requirement 2: Nothing about a CV exists before sign-in

**User Story:** As HasoubLabs, I want no CV to be accepted or held before the person is signed in,
so that there is no anonymous CV store to protect, expire or erase.

#### Acceptance Criteria

1. IF a Visitor submits a CV file, CV text or CV-derived data through any route, THEN THE Platform SHALL reject the submission with an error indicating that sign-in is required, and SHALL persist none of the submitted content.
2. THE Platform SHALL create zero Candidate records, CV records, Matches or other Candidate data for a Visitor.
3. WHEN a Visitor chooses "Match my CV" or "Request referral", THE Frontend SHALL store exactly one Return_Target and its Intent in the browser's tab-session storage, and SHALL send neither to any server.
4. IF a Return_Target Intent is not a value from the fixed list in the Glossary, THEN THE Frontend SHALL store no Return_Target or Intent, and SHALL continue the sign-in flow without a Return_Target.
5. WHEN a Return_Target is used, or the user signs out, or the browser tab session ends, THE Frontend SHALL remove the stored Return_Target and Intent, so that reading the tab-session storage afterwards returns no Return_Target or Intent.
6. WHEN a Visitor chooses a second action before completing the first, THE Frontend SHALL replace the stored Return_Target and Intent with those of the second action, so that exactly one pair is stored.
7. IF a Visitor abandons registration or sign-in, THEN THE Platform SHALL hold zero CV records, zero profile records and zero account records for that Visitor.

### Requirement 3: Continuation after sign-in or registration

**User Story:** As a Visitor, I want to land on my CV step after I sign in or register, so that I do
not have to find it again.

#### Acceptance Criteria

1. WHEN a Candidate finishes signing in with the Intent `match_my_cv` and has a Confirmed_CV, THE Frontend SHALL open the Matches_Page.
2. WHEN a Candidate finishes signing in with the Intent `match_my_cv` and has no Confirmed_CV, THE Frontend SHALL open the CV_Page.
3. WHEN a Visitor finishes registering with the Intent `match_my_cv`, THE Frontend SHALL complete the existing next steps in this order (email verification, then the candidate profile) and then open the CV_Page.
4. WHEN a Candidate finishes the candidate profile step while the stored Return_Target is the CV_Page or the Matches_Page, THE Frontend SHALL open that Return_Target and SHALL keep the stored Return_Target and its Intent until that page is displayed.
5. WHERE sign-in uses Google, THE Frontend SHALL keep the Return_Target and its Intent unchanged through the Google round trip, so that the destination after returning from Google is the same as it would be without the round trip.
6. WHEN a Referrer or an HL_Admin signs in with a stored Intent, THE Frontend SHALL open that user's own home page and SHALL discard the stored Intent and Return_Target.
7. IF the stored Return_Target is not a same-origin location of the Platform (its scheme, host and port differ from the Platform's, or it is not an absolute-path or full URL location, for example a protocol-relative or script URL), THEN THE Frontend SHALL ignore it, discard it, and open the account's home page.
8. IF the user finishes email verification in a browser tab that holds no Return_Target, THEN THE Frontend SHALL open the account's home page.
9. IF the Frontend cannot determine within 5 seconds whether a Candidate who signed in with the Intent `match_my_cv` has a Confirmed_CV, THEN THE Frontend SHALL open the CV_Page, SHALL show an error indication that the CV status could not be checked, and SHALL keep the Return_Target and Intent stored.

### Requirement 4: Auth interruption and recovery

**User Story:** As a Visitor, I want a sign-in that fails or is interrupted to be recoverable, so
that I do not have to start the flow again.

#### Acceptance Criteria

1. IF sign-in or registration fails or is interrupted, THEN THE Frontend SHALL show the existing sign-in or registration error within 2 seconds, SHALL keep the stored Return_Target and Intent unchanged until a sign-in completes or the browser tab is closed, and SHALL allow the Visitor to start another attempt without re-selecting the job or action.
2. IF the Google round trip is cancelled or fails, THEN THE Frontend SHALL return to the sign-in screen within 2 seconds of the return from Google, SHALL show the existing error, and SHALL keep the stored Return_Target and Intent unchanged.
3. IF a signed-in session expires while a Candidate is on the CV_Page or the Matches_Page, THEN THE Frontend SHALL, within 2 seconds of detecting the expiry, show a prompt asking the Candidate to sign in again, and WHEN the Candidate signs in again, THE Frontend SHALL return the Candidate to the same page they were on.
4. IF the stored Return_Target names a Job that is closed, expired or removed at the time of sign-in completion, THEN THE Frontend SHALL show the "This job is no longer open" state with a link to the Public_Job_Board, and SHALL discard the stored Intent for that Job.
5. WHEN the user chooses the sign-in link after an interrupted attempt, THE Frontend SHALL still apply Requirement 2.5 and Requirement 3.7 to the stored Return_Target.
6. IF no stored Return_Target exists, or the stored Return_Target or Intent cannot be read or is not a valid in-app destination, THEN THE Frontend SHALL discard it and SHALL send the Visitor to the default post-sign-in destination for their role without showing an error.

### Requirement 5: The existing CV flow and the confirmation gate

**User Story:** As a Candidate, I want to upload and confirm my CV in the existing flow, so that
only facts I approved are used to match me.

#### Acceptance Criteria

1. THE Platform SHALL store, parse, review and confirm a Candidate's CV only through the existing CV upload and confirmation flow of `cv-upload-and-parsing`, and SHALL add no second parser, no second CV store and no second matcher.
2. THE Platform SHALL compute and show Matches only from a Confirmed_CV. IF a Candidate has no Confirmed_CV (no CV uploaded, or a CV uploaded but not confirmed), THEN THE Platform SHALL compute no Matches for that Candidate, and THE Matches_Page SHALL show no Match entries and no scores.
3. WHEN a Candidate arrives at the CV_Page with the Intent `match_my_cv` and a CV that is uploaded but not confirmed, THE Frontend SHALL show the existing review and confirmation step for that CV, without asking the Candidate to upload the CV again.
4. WHEN a Candidate confirms a CV while the Intent is `match_my_cv` and the confirmation succeeds, THE Frontend SHALL show a link to the Matches_Page within 1 second of the success response.
5. WHEN a Candidate opens the Matches_Page before the Matches for a newly confirmed CV are ready, THE Frontend SHALL show the existing "being prepared" state, and SHALL not show an empty list or a zero score. WHEN the Matches become ready while the Matches_Page is open, THE Frontend SHALL replace the "being prepared" state with the Matches within 10 seconds, without a manual reload.
6. THE Platform SHALL apply the existing privacy, access and deletion-on-request rules to every CV uploaded in this flow, and SHALL add no separate retention rule for it.
7. THE Platform SHALL leave the Candidate's lifecycle state unchanged by anything done in Flow A, and SHALL create no lifecycle transition timeline entry as a result of Flow A actions.
8. IF confirming a CV fails while the Intent is `match_my_cv`, THEN THE Frontend SHALL show an error indicating that the confirmation did not complete, SHALL not show the link to the Matches_Page, and THE Platform SHALL keep the CV in its unconfirmed state with the Candidate's review edits retained so the Candidate can retry.
9. IF computing the Matches for a Confirmed_CV fails, THEN THE Frontend SHALL show an error on the Matches_Page indicating that the Matches could not be prepared, together with a retry action, and SHALL not show an empty list or a zero score.

### Requirement 6: Matches are private to the Candidate

**User Story:** As a Candidate, I want my matches to be mine alone, so that no one else can read
them.

#### Acceptance Criteria

1. IF a request for Matches carries no valid session (missing, malformed, expired or revoked), THEN THE ai-matching-service SHALL reject the request as unauthenticated, return an error indicating authentication is required, and return no Match data, no score and no indication of whether any Match exists.
2. WHEN an authenticated Candidate requests Matches, THE ai-matching-service SHALL return only Matches whose owner is that Candidate, and SHALL return zero Matches belonging to any other Candidate in the response body, including list, count and pagination fields.
3. IF an authenticated Candidate requests a Match owned by a different Candidate, THEN THE ai-matching-service SHALL return the same error indicating "not found" that it returns for a Match identifier that does not exist, with the same response content, so that the two cases cannot be told apart, and SHALL reveal no data from the requested Match.
4. IF a Candidate who has no Confirmed_CV requests Matches, THEN THE ai-matching-service SHALL return the existing "CV not confirmed" result, SHALL return zero Matches and no score, and SHALL NOT create or store any Match for that Candidate.
5. WHEN a Visitor (a request with no session) calls any public job endpoint, THE job-service SHALL return job data only, and SHALL NOT include in the response any Candidate data, Match or score.
6. WHEN a user whose role is not Candidate (including a Referrer or an HL Admin) requests a Candidate's Matches through the Candidate-facing Match endpoints, THE ai-matching-service SHALL return an error indicating the request is not permitted and SHALL return no Match data.

### Requirement 7: "Request referral" for a Visitor

**User Story:** As a Visitor, I want to ask for a referral on a referral job, so that I can get a
warm introduction once I have an account.

#### Acceptance Criteria

1. WHEN a Public_Job_Page is rendered for a Job that is a Referral_Job, THE Frontend SHALL show exactly one "Request referral" action in the same action group as the existing actions on that page.
2. WHEN a Public_Job_Page is rendered for a Job that is not a Referral_Job, THE Frontend SHALL show zero "Request referral" actions on that page.
3. WHEN a Visitor chooses "Request referral", THE Frontend SHALL present both a registration choice and a sign-in choice, and each choice SHALL carry the Return_Target set to that Job's candidate job page and the Intent set to `request_referral`.
4. WHEN a Public_Job_Page shows the "Request referral" action, THE Frontend SHALL display, without requiring hover, focus or any other interaction, text adjacent to the action stating all three of the following: an account is needed, HL reviews each request, and applying is done on the company's site.
5. THE Frontend SHALL render the "Request referral" action and its adjacent text from i18n keys with English, Arabic and Hebrew entries, and SHALL lay them out correctly in both left-to-right and right-to-left directions.
6. THE Frontend SHALL show no Referrer name, contact detail, account, identifier or referral link anywhere in the rendered content of the Public_Job_Page.
7. IF the data for a Public_Job_Page does not allow the Frontend to determine whether the Job is a Referral_Job, THEN THE Frontend SHALL show no "Request referral" action and SHALL still render the rest of the page.
8. THE Platform SHALL return from the public job endpoints exactly the same set of fields as before this feature, because this feature adds no field to them.

### Requirement 8: Request referral after sign-in

**User Story:** As a Candidate, I want to land on the job with the referral action ready, so that I
can ask for the introduction without searching.

#### Acceptance Criteria

1. WHEN an Approved_Candidate finishes signing in with the Intent `request_referral`, THE Frontend SHALL open the candidate job page of that Job within 3 seconds of sign-in completing, showing the existing Referral_Request_Step with the request control enabled and the Job's title visible.
2. WHEN an Approved_Candidate arrives at the candidate job page with the Intent `request_referral`, THE Platform SHALL create zero referral requests until the Candidate activates the confirm control in the Referral_Request_Step.
3. WHEN the Candidate confirms in the Referral_Request_Step, THE Platform SHALL create exactly one referral request for that Candidate and Job, and THE Frontend SHALL show the new request's status in place of the request control.
4. THE Platform SHALL decide eligibility for a referral request through the existing rules of `referral-requests`, whatever page the request came from, so that the same Candidate and Job yield the same eligibility result from every entry point.
5. THE Platform SHALL include no Referrer name, contact, account, identifier or referral link in any response shown to a Candidate for a referral request, beyond what `referral-requests` already allows.
6. IF the Job is not a Referral_Job, or its status is not open, THEN THE Frontend SHALL show a message stating which of the two applies and SHALL show no request control.
7. IF the referral-request capability is unavailable in an environment, THEN THE Frontend SHALL show the "Request referral" action as disabled with a reason of at most 120 characters, and SHALL keep every other action on the page working.
8. IF the Candidate already has a referral request for the Job, THEN THE Frontend SHALL show its current status in place of the request control, and THE Platform SHALL create no second request for that Candidate and Job.
9. IF the Job cannot be loaded, or the request fails when the Candidate confirms, THEN THE Frontend SHALL show an error message indicating the failure and offering a retry, SHALL create no referral request on the failed attempt, and SHALL keep the Candidate on the same page.

### Requirement 9: Why apply and referral are not yet available

**User Story:** As an Unapproved_Candidate, I want to know why I cannot apply or ask for a referral
yet and what to do next, so that I am not left guessing.

#### Acceptance Criteria

1. WHILE a Candidate is an Unapproved_Candidate, THE Frontend SHALL show on each Open_Job's candidate job page a message stating that applying and requesting a referral open once HL approves the Candidate.
2. WHILE a Candidate is an Unapproved_Candidate, THE Frontend SHALL show exactly one next step on each Open_Job's candidate job page, chosen as the first unmet item in this order: (a) register the candidate record, (b) upload or confirm a CV, (c) book the one-on-one, (d) wait for HL's approval decision when items (a) to (c) are all complete.
3. WHILE a Candidate is an Unapproved_Candidate, THE Frontend SHALL render zero apply controls and zero referral-request controls on every candidate job page and in every job list.
4. WHILE a Match is shown to an Unapproved_Candidate, THE Frontend SHALL display the Match, the apply availability and the referral-request availability as three separately labelled items, and the Match item SHALL contain no apply control, no referral-request control and no text stating that either is available.
5. THE application-service SHALL check on every apply request and every referral-request that the requesting Candidate is approved, and SHALL NOT rely on the Frontend hiding a control for this check.
6. IF an Unapproved_Candidate calls the apply or referral-request endpoint directly, THEN THE application-service SHALL reject the call with a forbidden result, SHALL create no application, referral request or timeline entry, and SHALL leave all existing Candidate and Open_Job data unchanged.
7. IF the Frontend cannot determine whether a Candidate is approved or which next step applies, THEN THE Frontend SHALL show an error message stating that the status could not be loaded with a retry action, and SHALL render zero apply controls and zero referral-request controls until the status loads.
8. WHEN HL approves an Unapproved_Candidate, THE Frontend SHALL show the apply and referral-request controls and SHALL remove the not-yet-available message and next step on the Candidate's next page load or refresh of the candidate job page.

### Requirement 10: Matches are advice only

**User Story:** As HasoubLabs, I want scores to guide people and never decide for them, so that the
AI never replaces a human decision.

#### Acceptance Criteria

1. THE Platform SHALL NOT approve a Candidate, decline a Candidate, or change a Candidate's lifecycle state as a result of computing, storing or displaying a Match, at any score from 0 to 100.
2. THE Platform SHALL NOT create an Application or a referral request, and SHALL NOT send or submit any data to a company, a Referrer or HL, as a result of computing, storing or displaying a Match.
3. WHEN a Candidate who is eligible to apply or to ask for a referral on a Job chooses to do so, THE Frontend SHALL offer the same apply and referral actions, with no additional blocking step, whether the Job's Match_Band is Recommended (70 or higher), Possible fit (50 to 69) or Stretch (under 50).
4. WHEN THE Frontend displays a Match_Band, THE Frontend SHALL display, in the same view and next to that Match_Band, a sentence stating that the band is a guide and not a hiring decision, in the Candidate's selected language (EN, AR or HE).
5. THE Frontend SHALL NOT display, in any text shown with a Match, Match_Band or score in EN, AR or HE, wording that states or implies a guaranteed or likely interview, offer or hire.

### Requirement 11: Failure handling

**User Story:** As a Visitor or Candidate, I want a clear message and a way forward when something
fails, so that I can recover without losing my place.

#### Acceptance Criteria

1. IF a CV upload fails, or its file is rejected, THEN THE Frontend SHALL show the existing upload error stating the reason (upload failed, unsupported file type, file too large, or file unreadable), SHALL offer an action to choose another file, and SHALL keep the user on the same page with any previously confirmed CV unchanged.
2. IF CV parsing fails, THEN THE Frontend SHALL show the existing parse-failure state with its retry action, and SHALL keep the uploaded CV file listed and any previously confirmed CV unchanged.
3. IF Match generation fails or the ai-matching-service does not respond within 10 seconds or returns an error, THEN THE Frontend SHALL show a message that matches are not available now with a retry action, and SHALL keep the job pages, the CV_Page and the Public_Job_Board usable.
4. IF a Job is removed or closes while a Visitor or Candidate is viewing it, THEN THE Frontend SHALL show the "This job is no longer open" state on the next load or action, with a link to the Public_Job_Board, and SHALL show no Match, apply action or referral action for that Job.
5. IF the public job API does not respond within 10 seconds or returns an error, THEN THE Frontend SHALL show the existing error state with a retry action, and SHALL keep the "Match my CV", register and sign-in actions available.
6. IF a Candidate is not eligible to apply, THEN THE Frontend SHALL show the reason and the Candidate's next step, as Requirement 9 describes.
7. IF a Candidate is not eligible to request a referral, THEN THE Frontend SHALL show the reason and the Candidate's next step, as Requirement 9 describes.
8. WHEN the user activates a retry action in this requirement, THE Frontend SHALL repeat the failed operation once per activation and SHALL show a loading indicator until the operation succeeds or fails again.
9. THE Frontend SHALL show no raw error code, stack trace or internal identifier in any state of this requirement.

### Requirement 12: Public responses stay private

**User Story:** As a Referrer and as HasoubLabs, I want the public board to reveal nothing private,
so that no new entry point opens a leak.

#### Acceptance Criteria

1. THE job-service SHALL return to a Visitor only the Public_Job_Fields, and SHALL include no Sensitive_Job_Data in any public response, including the list, a single Public_Job_Page, empty results and error results.
2. IF a Job in a public response is a Referral_Job, THEN THE job-service SHALL express that to a Visitor only through the "referral available" flag, and SHALL include no referral link, Referrer identity or contact, or referral count.
3. IF a public request is for a Job that is not an Open_Job, THEN THE job-service SHALL return the same "not open" result, with identical observable content, whether the Job is unknown, closed, expired or hidden.
4. IF a field is added to a Job record and is not listed in the Public_Job_Fields, THEN THE job-service SHALL exclude that field from every public response.
5. THE Frontend SHALL keep in the stored Return_Target only a same-origin path and an Intent, and SHALL keep no Sensitive_Job_Data, no Candidate data and no Match in the stored Return_Target, in any URL it builds for these flows, or in any page title.
6. THE Frontend SHALL write no Visitor's search words, Return_Target or Intent, together with any identifier of that Visitor (including an IP address, session identifier, device identifier or account identifier), to any log, analytics event or error report.

### Requirement 13: Languages and right-to-left layout

**User Story:** As a Visitor who reads Arabic, Hebrew or English, I want every new entry, message
and state in my language and laid out for my script.

#### Acceptance Criteria

1. THE Frontend SHALL show every string added by this feature, including action labels, explanatory text, error messages, empty states and accessible names, in English, Arabic and Hebrew, through translation keys that exist in all three languages, and SHALL show no raw translation key and no hard-coded display string in any of the three languages.
2. WHILE the language is Arabic or Hebrew, THE Frontend SHALL set the page direction to right to left and lay out every entry, message and state added by this feature right to left, and WHILE the language is English, THE Frontend SHALL set the page direction to left to right and lay them out left to right.
3. WHEN a Visitor switches language after choosing "Match my CV" or "Request referral", THE Frontend SHALL show the current screen's added strings and layout direction in the new language within 1 second, without a page reload, and SHALL keep the stored Return_Target and Intent unchanged.
4. THE Frontend SHALL show the text of an Open_Job or Referral_Job (title, company, location and description) exactly as the poster wrote it, without translating or altering it, and SHALL render each text block in the direction of its own script, whatever the current interface language.
5. IF a translation is missing in the current language for a string added by this feature, THEN THE Frontend SHALL show the English string for that key and SHALL keep the screen's other strings and layout direction in the current language.

### Requirement 14: Accessibility and small screens

**User Story:** As a Visitor who uses a keyboard, a screen reader or a phone, I want the new entries
and messages to work for me.

#### Acceptance Criteria

1. THE Frontend SHALL make "Match my CV", "Request referral" and every message and recovery action added by this feature operable by keyboard alone, with a visible focus indicator that has a contrast ratio of at least 3:1 against adjacent colors and an accessible name that matches the visible label text.
2. WHEN an error, an unavailable state or a "being prepared" state appears, THE Frontend SHALL announce it to assistive technology within 1 second of it appearing, without moving keyboard focus away from the control the Visitor last used.
3. WHEN an error state appears after the Visitor submits an action, THE Frontend SHALL keep the values the Visitor entered and SHALL leave the action that failed available to retry by keyboard.
4. THE Frontend SHALL keep a heading order that never skips a level, with exactly one level-1 heading, and SHALL place all content in landmark regions (header, navigation, main, footer) on every page this feature changes.
5. THE Frontend SHALL show the new entries and messages without horizontal scrolling at viewport widths from 375 pixels to 1920 pixels, in English (left-to-right) and in Arabic and Hebrew (right-to-left), with touch targets of at least 44 by 44 pixels.
6. THE Frontend SHALL give the text of the new entries and messages a contrast ratio of at least 4.5:1 against its background.

### Requirement 15: Tests and local operation

**User Story:** As a developer, I want automated tests and a local run for every new rule, so that a
later change cannot quietly weaken them.

#### Acceptance Criteria

1. THE Platform SHALL run Flows A and B locally with the local Docker Compose database and the local substitutes for sign-in, email, object storage, queue and model access, with no network call to any cloud service.
2. THE Platform SHALL add no cloud resource and no infrastructure change in this feature.
3. THE Frontend SHALL have at least one automated test for each criterion of Requirements 1 to 4, 7 and 9 that it enforces, including the rejection of an unsafe Return_Target, the rejection of an unknown Intent, and the continuation to the original destination after email sign-in, after Google sign-in and after registration.
4. THE job-service SHALL have automated tests asserting that the public list response and the public one-job response, for an HL-posted Job and for a Referral_Job, contain no Sensitive_Job_Data and that each response's field set is exactly the Public_Job_Fields, with no field added or missing.
5. THE ai-matching-service SHALL have automated tests asserting that a Match read without a session is rejected with no match data returned, and that a Candidate's Match read returns only that Candidate's Own_Matches and none belonging to another Candidate.
6. THE application-service SHALL have automated tests asserting that an apply call and a referral-request call without a session, and the same calls from an Unapproved_Candidate, are each rejected and create no application and no referral request.
7. THE Platform SHALL have one local end-to-end test for Flow A, covering the public board, sign-in, CV upload and confirmation, and Own_Matches, and asserting that an Unapproved_Candidate cannot apply or ask for a referral.
8. THE Platform SHALL have one local end-to-end test for Flow B, covering a public referral job and sign-in, asserting the eligibility outcome for an Approved_Candidate and for an Unapproved_Candidate, and asserting that no response contains Referrer detail.
9. THE Frontend SHALL have automated tests asserting that English, Arabic and Hebrew define identical sets of keys, that each new state renders right to left in Arabic and in Hebrew, and that each new entry shows zero accessibility violations and no horizontal overflow at a viewport width of 375 pixels.
10. WHERE a setting is added, THE owning service SHALL list it in that service's `.env.example` with a default value that lets the service start and pass its tests locally without edits.
11. WHEN the lint, format, type and test checks are run for each affected service and for the Frontend, THE Platform SHALL pass every check with zero errors and a zero exit status.

## Out of Scope

- Any anonymous upload, storage, parsing or matching of a CV, and any temporary server-side hold of a Visitor's file or intent.
- Match results shown before sign-in, and any score on the public board.
- A second CV parser, matcher, CV store or Candidate domain.
- Changes to the public job fields, the public job API or its rate limit.
- Changes to referral-request eligibility, its lifecycle, its emails or its confirmation step.
- Candidate to Referrer communication, and any disclosure of a Referrer's identity or link to a Candidate beyond what `referral-requests` allows.
- Automatic approval, applying, rejection or sending on the strength of a Match.
- Jobs from other websites, `external-job-feed` logic and scraping.
- A new microservice, direct cross-service database access, and AWS or infrastructure changes.

## Open Questions

1. **Unconfirmed uploads.** The existing CV flow has no automatic expiry for a CV that a signed-in Candidate uploaded and never confirmed. Requirement 5.6 keeps that rule unchanged. Does HL want an expiry? It would be a change to `cv-upload-and-parsing`, not to this feature.
2. **Referral action for an Unapproved_Candidate.** Requirement 9 shows it as unavailable with a reason. Should the platform instead let an Unapproved_Candidate "register interest" in a referral? The current answer is no, because `referral-requests` allows requests only from an Approved_Candidate.
3. **Apply Intent.** "Register to apply" already returns to the job page. Is a separate `apply` Intent wanted? This draft says no, to keep the change small.
