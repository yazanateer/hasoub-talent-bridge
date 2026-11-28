# Requirements Document

**Status:** approved (2026-11-28)

## Introduction

Approved Candidates find new jobs only when they open the platform and look. A job
that fits a Candidate well can be posted, fill up through other channels and close
before that Candidate signs in again, and HasoubLabs (HL) then chases people by
WhatsApp to tell them about it (roadmap slice 11j). This feature sends an approved
Candidate a short email when a new job fits them in the Recommended band, at most
once a day, in their language, with a link to the job and a way to stop the emails.

It serves Candidates in Lifecycle_State Approved_Active. It adds no new kind of score:
a job "fits" when the existing matching (spec 10) places it in the Recommended band,
and the email repeats the PRD rule that a band is a guide, never a gate. WhatsApp is
out of scope for now.

## Glossary

- **Candidate**, **HL_Admin**, **Referrer**: accounts with those roles (PRD §4).
- **Eligible_Candidate**: a Candidate whose Lifecycle_State is Approved_Active, whose
  CV is confirmed (cv-upload-and-parsing), and whose account email is verified.
- **Job**, **Open_Job**: a job (PRD §7); an Open_Job has status Open and an expiry date
  that has not passed.
- **Match**, **Band**: the score and band that matching-and-scoring (spec 10) computes
  for a Candidate and a Job; Recommended is 70 and above (PRD invariant 5).
- **Alert_Match**: a pair of an Eligible_Candidate and an Open_Job whose Match is in
  the Recommended band, that the Candidate has not applied to (no Application exists)
  and that has never been included in an earlier Job_Alert to that Candidate.
- **Job_Alert**: one email to one Candidate listing one or more Alert_Matches.
- **Alert_Run**: the once-a-day moment at which Job_Alerts are prepared and sent.
- **Alert_Setting**: a Candidate's choice to receive Job_Alerts (on) or not (off).
- **Stop_Link**: a link in every Job_Alert that turns the Alert_Setting off.
- **Business_Day_Timezone**: the timezone in which "a day" and the Alert_Run time are
  counted (Asia/Jerusalem unless configured otherwise).

## Requirements

### Requirement 1: Which jobs trigger an alert

**User Story:** As an approved Candidate, I want to hear about new jobs that fit me
well, so that I can apply before they close without checking the site every day.

#### Acceptance Criteria

1. WHEN an Open_Job and an Eligible_Candidate form an Alert_Match THEN THE Platform
   SHALL include that Job in the Candidate's next Job_Alert.
2. THE Platform SHALL treat a Job as new for a Candidate only once: a Job that was
   included in a Job_Alert to that Candidate SHALL never be included again, even if its
   Match changes or it is edited.
3. IF a Job's Match for the Candidate is Possible fit or Stretch THEN THE Platform SHALL
   not include that Job in a Job_Alert.
4. IF the Candidate already has an Application for the Job in any status THEN THE
   Platform SHALL not include that Job in a Job_Alert.
5. IF a Job stops being an Open_Job (it is paused, closed or expires) before the
   Alert_Run THEN THE Platform SHALL not include it in that Job_Alert.
6. IF the Candidate stops being an Eligible_Candidate before the Alert_Run (for example
   is placed, or the CV is no longer confirmed) THEN THE Platform SHALL send that
   Candidate no Job_Alert.
7. WHEN a Job is reopened after being paused THEN THE Platform SHALL treat it as new for
   any Eligible_Candidate who has not yet received it in a Job_Alert.
8. WHEN Job_Alerts are switched on for the first time THEN THE Platform SHALL treat every
   Job that is already an Open_Job at that moment as already sent, so the first Job_Alerts
   list only Jobs that become Alert_Matches afterwards.

### Requirement 2: How often and when

**User Story:** As a Candidate, I want at most one alert email a day, so that the
alerts are useful and not noise.

#### Acceptance Criteria

1. THE Platform SHALL send each Candidate at most one Job_Alert per day, counted in the
   Business_Day_Timezone.
2. WHEN several Alert_Matches exist for a Candidate at the Alert_Run THEN THE Platform
   SHALL list all of them in one Job_Alert, ordered by Match score, highest first.
3. IF a Candidate has no Alert_Match at the Alert_Run THEN THE Platform SHALL send that
   Candidate no email.
4. THE Platform SHALL run the Alert_Run once a day at a configured time in the
   Business_Day_Timezone, 09:00 by default.
5. IF a Job_Alert would list more than ten Jobs THEN THE Platform SHALL list the ten with
   the highest Match score, state how many more there are, and link to the Candidate's
   matches page.
6. IF the Alert_Run did not happen on a day (for example the platform was down) THEN THE
   Platform SHALL include that day's Alert_Matches in the next Alert_Run and SHALL still
   send at most one Job_Alert per Candidate per day.

### Requirement 3: What the email says

**User Story:** As a Candidate, I want the email to tell me what the job is and why it
fits, in my language, so that I can decide quickly whether to open it.

#### Acceptance Criteria

1. THE Job_Alert SHALL show, for each Job, its title, company name, location (or that it
   is remote), its band label and a link to that Job's page on the Platform.
2. THE Job_Alert SHALL be written in the Candidate's preferred language: English,
   Arabic or Hebrew, with right-to-left layout for Arabic and Hebrew. (Amended
   2026-11-28, approved: the Job_Alert is plain text, like every Platform email, and
   carries its language so the mail client lays Arabic and Hebrew right to left; a
   right-to-left formatted version follows when the shared email capability supports
   formatted email.)
3. THE Job_Alert SHALL state that the band is a guide and not a promise, and that the
   Candidate may apply to any job at any score.
4. THE Job_Alert SHALL never state or imply that the Candidate will be accepted,
   shortlisted or contacted by the company.
5. THE Job_Alert SHALL contain no admin note, one-on-one write-up, internal assessment,
   or information about any other Candidate.
6. THE Job_Alert SHALL show the band and no numeric score.
7. THE Job_Alert SHALL include the Stop_Link and a link to the Candidate's Alert_Setting.

### Requirement 4: Turning alerts on and off

**User Story:** As a Candidate, I want to turn job alerts off and on myself, so that I
only get the emails I want.

#### Acceptance Criteria

1. THE Platform SHALL show the Candidate their Alert_Setting on their account page and
   let them change it.
2. WHEN the Candidate follows the Stop_Link THEN THE Platform SHALL turn the Alert_Setting
   off without asking the Candidate to sign in, and SHALL confirm it on the page that
   opens.
3. WHEN the Alert_Setting is turned off THEN THE Platform SHALL send no further Job_Alert
   to that Candidate, starting with the next Alert_Run.
4. WHEN the Candidate turns the Alert_Setting back on THEN THE Platform SHALL send
   Job_Alerts again from the next Alert_Run, and SHALL not send the Jobs that became
   Alert_Matches while the setting was off.
5. IF a Stop_Link is altered, expired or belongs to another account THEN THE Platform
   SHALL change no setting and SHALL show a neutral message that reveals nothing about
   any account.
6. WHEN a Candidate becomes an Eligible_Candidate for the first time THEN THE Platform
   SHALL set the Alert_Setting to on.
7. THE Platform SHALL offer one frequency only: at most one Job_Alert a day.

### Requirement 5: Delivery and records

**User Story:** As HasoubLabs, I want alerts to be reliable and traceable, so that a
Candidate is neither spammed nor silently missed.

#### Acceptance Criteria

1. THE Platform SHALL record, for every Job_Alert, the Candidate, the Jobs it listed and
   the time it was sent.
2. IF sending a Job_Alert fails THEN THE Platform SHALL retry it and, IF it still fails,
   SHALL record the failure and SHALL keep its Jobs eligible for the next Alert_Run.
3. IF the same Alert_Run is started twice THEN THE Platform SHALL send each Candidate at
   most one Job_Alert for that day.
4. THE Platform SHALL never send a Job_Alert to an HL_Admin or a Referrer account.
5. WHEN a Candidate's data is erased on request (candidate-file-and-admin-notes) THEN THE
   Platform SHALL delete that Candidate's Job_Alert records and send them no further
   Job_Alert.

### Requirement 6: What HasoubLabs sees

**User Story:** As an HL_Admin, I want to know whether a Candidate receives job alerts,
so that I know whether I still need to tell them about a job myself.

#### Acceptance Criteria

1. THE Platform SHALL show an HL_Admin, on the Candidate's record, whether the Candidate's
   Alert_Setting is on or off and the date of the last Job_Alert sent.
2. THE Platform SHALL not let an HL_Admin change a Candidate's Alert_Setting.
3. IF a Candidate or Referrer requests another account's Alert_Setting or Job_Alert
   records THEN THE Platform SHALL refuse the request.

## Non-Functional Requirements

### NFR 1 — Performance

1. THE Platform SHALL finish an Alert_Run within 15 minutes for 5,000 Eligible_Candidates
   and 500 Open_Jobs.
2. THE Platform SHALL compute Alert_Matches from Matches that are already stored and SHALL
   not run new scoring or call a language model for an Alert_Run.

### NFR 2 — Privacy and security

1. THE Platform SHALL enforce every access rule of this feature on the server.
2. THE Platform SHALL not write a Candidate's email address or name to logs when
   preparing or sending Job_Alerts.

### NFR 3 — Localization and accessibility

1. THE Platform SHALL provide every Job_Alert text, the account-page setting and the
   Stop_Link confirmation page in English, Arabic and Hebrew.
2. THE Job_Alert SHALL have a plain-text version with the same content as the formatted
   version. (Amended 2026-11-28, approved: the shared email capability sends plain text
   only, so the Job_Alert is plain text for now; when a formatted version is added it
   SHALL carry the same content as the plain text.)

## Out of Scope

- WhatsApp or SMS alerts (an approved business number is needed first).
- Alerts for Possible fit or Stretch jobs, and saved searches or custom filters.
- Push notifications in a browser or a mobile app.
- Alerts to Referrers about candidates, or to HL_Admins about new matches.
- Changing how matches or bands are computed.

## Decisions

The open questions of the first draft were answered by Tasnem on 2026-11-27:

1. **Default setting:** alerts are on for every newly approved Candidate, who can turn
   them off (4.6). A Job_Alert is a service message from a platform the Candidate joined
   and was approved into; HL may still want to confirm this against Israeli law on
   commercial messages before launch.
2. **Frequency:** daily only; no weekly option (4.7).
3. **Time of day:** 09:00 Israel time by default, configurable (2.4).
4. **Existing jobs at launch:** not included; only Jobs that become Alert_Matches after
   alerts are switched on (1.8).
5. **HL visibility:** wanted, as written in Requirement 6.
