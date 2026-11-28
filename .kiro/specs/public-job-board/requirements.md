# Requirements Document

**Status:** approved (2026-11-28)

## Introduction

Today a person who opens Hasoub Talent Bridge sees a sign-in page and no jobs. Only an
approved Candidate can browse jobs (referrers-and-jobs, Requirement on browsing). People
who hear about HasoubLabs (HL) cannot see what is on offer before they register, so
many never start.

This feature makes the platform's front page a public job board. Anyone, without an
account, sees the open jobs. When a visitor chooses a job, the platform asks them to
register, or to sign in if they already have an account, and then brings them back to
that job (roadmap slice 11i).

It changes one rule of referrers-and-jobs: open jobs become readable without signing
in. It changes nothing else. Applying still requires an approved Candidate, applications
still happen on the company's site (PRD invariant 6), and a referrer's identity and
referral link stay private. Because the PRD says only approved Candidates browse jobs,
this feature needs a PRD addendum, which HL records when it approves these requirements.

Jobs from other websites (LinkedIn, AllJobs and similar) are not part of this feature;
see Out of Scope.

## Glossary

- **Visitor**: a person using the platform without being signed in.
- **Candidate**, **Referrer**, **HL_Admin**: accounts with those roles (PRD §4).
- **Approved_Candidate**: a Candidate whose Lifecycle_State is Approved_Active.
- **Job**, **Open_Job**: a job (PRD §7); an Open_Job has status Open and an expiry date
  that has not passed.
- **Referral_Job**: a Job posted by a Referrer, with a referral link (referrers-and-jobs).
- **Public_Job_Board**: the list of Open_Jobs shown to Visitors on the front page.
- **Public_Job_Page**: the page of one Open_Job shown to Visitors.
- **Public_Job_Fields**: title, company name, location or remote, employment type,
  seniority, description, required skills, the closing date, and whether a referral is
  available. Nothing else about a Job is public.
- **Return_Target**: the Public_Job_Page a Visitor chose before registering or signing
  in.

## Requirements

### Requirement 1: The front page lists open jobs

**User Story:** As a Visitor, I want to see the open jobs as soon as I open the site, so
that I know what is on offer before I register.

#### Acceptance Criteria

1. WHEN a Visitor opens the platform's front page THEN THE Platform SHALL show the
   Public_Job_Board without asking the Visitor to sign in.
2. THE Public_Job_Board SHALL show, for each Open_Job, its title, company name, location
   or remote, seniority and closing date.
3. THE Public_Job_Board SHALL mark each Referral_Job with "Referral available".
4. THE Public_Job_Board SHALL list only Open_Jobs, newest first.
5. THE Public_Job_Board SHALL let the Visitor search by words in the title, company or
   skills, and filter by location, remote and seniority.
6. WHEN more Open_Jobs match than fit on one page THEN THE Public_Job_Board SHALL let
   the Visitor load more.
7. IF there are no Open_Jobs, or none match the search, THEN THE Public_Job_Board SHALL
   say so and show the register and sign-in actions.
8. THE front page SHALL show, next to the Public_Job_Board, the register and sign-in
   actions and one short sentence about what HL does.

### Requirement 2: One job's page

**User Story:** As a Visitor, I want to read a job's details, so that I can decide
whether it is worth registering for.

#### Acceptance Criteria

1. WHEN a Visitor chooses a Job on the Public_Job_Board THEN THE Platform SHALL show its
   Public_Job_Page with the Public_Job_Fields.
2. THE Public_Job_Page SHALL show an action "Register to apply" and an action "I have an
   account, sign in".
3. THE Public_Job_Page SHALL not show the company's application link to a Visitor.
4. IF the Job is not an Open_Job (paused, closed, expired or unknown) THEN THE Platform
   SHALL show a neutral "This job is no longer open" page with a link back to the
   Public_Job_Board, and SHALL not show the Job's details.
5. THE Public_Job_Page SHALL have its own address, so that it can be shared as a link.

### Requirement 3: From a job to registering or signing in

**User Story:** As a Visitor, I want to register or sign in from the job I chose and
land back on it, so that I don't have to find it again.

#### Acceptance Criteria

1. WHEN a Visitor chooses "Register to apply" THEN THE Platform SHALL open registration
   and SHALL keep the Job as the Return_Target.
2. WHEN a Visitor chooses "I have an account, sign in" THEN THE Platform SHALL open
   sign-in, with email or with Google, and SHALL keep the Job as the Return_Target.
3. WHEN a Visitor finishes signing in as a Candidate THEN THE Platform SHALL open the
   Return_Target.
4. WHEN a Visitor finishes registering as a Candidate THEN THE Platform SHALL show the
   next registration step (email verification or the candidate profile), and after it
   SHALL open the Return_Target.
5. WHEN an Approved_Candidate opens the Return_Target THEN THE Platform SHALL show the
   Job as approved Candidates see it today, with the apply action.
6. WHEN a Candidate who is not an Approved_Candidate opens the Return_Target THEN THE
   Platform SHALL show the Job's Public_Job_Fields and a message that applying opens
   once HL approves them, with their next step (for example, upload a CV or book the
   one-on-one), and SHALL show no apply action.
7. WHEN a Referrer or an HL_Admin signs in from a Public_Job_Page THEN THE Platform SHALL
   open their own home page, not the Return_Target.
8. IF the Return_Target is not an address of this platform THEN THE Platform SHALL ignore
   it and open the account's home page.
9. WHEN a Candidate who is not an Approved_Candidate and has a confirmed CV opens a Job or
   their matches page THEN THE Platform SHALL show their Match band for the Job, as
   approved Candidates see it, with the rule that a band is a guide and never a gate.
10. IF a Candidate who is not an Approved_Candidate has no confirmed CV THEN THE Platform
    SHALL show no Match and SHALL invite them to upload a CV.

### Requirement 4: What stays private

**User Story:** As HasoubLabs, I want the public board to show only what a job seeker
needs, so that referrers, candidates and companies are protected.

#### Acceptance Criteria

1. THE Platform SHALL return to a Visitor only the Public_Job_Fields of a Job.
2. THE Platform SHALL never return to a Visitor a Referrer's name, contact or account,
   a referral link, a company's application link, a Job's history, or any count of
   applications or candidates.
3. THE Platform SHALL show a Visitor no Candidate data and no match or score.
4. THE Platform SHALL enforce 4.1 to 4.3 on the server, so that a Visitor calling the
   platform directly receives no more than the page shows.
5. IF a Visitor requests the jobs list or a job page faster than a configured limit THEN
   THE Platform SHALL refuse further requests for a short time.

### Requirement 5: Signed-in users keep their current home

**User Story:** As a signed-in user, I want the front page to keep taking me to my own
work, so that nothing I use today moves.

#### Acceptance Criteria

1. WHEN a signed-in Candidate, Referrer or HL_Admin opens the front page THEN THE Platform
   SHALL show their role's home page as it does today.
2. THE Platform SHALL keep every existing job page and rule for signed-in roles as
   defined in referrers-and-jobs, except that Requirements 3.6 and 3.9 let a
   not-yet-approved Candidate read one Job's Public_Job_Fields and see their matches.

### Requirement 6: Languages, layout and search engines

**User Story:** As a Visitor who reads Arabic, Hebrew or English, I want the board in my
language and readable on my phone.

#### Acceptance Criteria

1. THE Public_Job_Board, the Public_Job_Page and the "no longer open" page SHALL be
   available in English, Arabic and Hebrew, with right-to-left layout for Arabic and
   Hebrew, and SHALL let the Visitor switch language.
2. THE Platform SHALL show Job text as the poster wrote it, without translating it.
3. THE Public_Job_Board and the Public_Job_Page SHALL be usable on a 375-pixel-wide
   screen without sideways scrolling.
4. THE Public_Job_Page SHALL have a page title made of the Job's title and company name.

## Non-Functional Requirements

### NFR 1 — Performance

1. THE Platform SHALL return a page of the Public_Job_Board within 1 second at the 95th
   percentile with 1,000 Open_Jobs.

### NFR 2 — Security and privacy

1. THE Platform SHALL serve the public reads without a session and SHALL not set a
   tracking cookie for Visitors.
2. THE Platform SHALL not log a Visitor's search words together with an address that
   identifies them.

### NFR 3 — Accessibility

1. THE Public_Job_Board and the Public_Job_Page SHALL be operable by keyboard alone and
   SHALL label every control for screen readers.

## Out of Scope

- Jobs taken from LinkedIn, AllJobs, Indeed or other sites. Their terms forbid automated
  reading. Reading jobs from company career APIs published for that purpose
  (Greenhouse, Lever, Workable and similar), with HL approving each job, is the separate
  feature `external-job-feed` (roadmap 11f).
- A Visitor uploading a CV to see matches before registering (a later step of 11i).
- Applying, asking for a referral or seeing matches without an account.
- Company accounts.

## Decisions

Answered by Tasnem on 2026-11-28:

1. **Referral jobs on the public board:** yes, listed with "Referral available", never with
   the Referrer or the link (1.3, 4.2).
2. **Not-yet-approved Candidates see their matches:** yes, once their CV is confirmed
   (3.9, 3.10). Applying still opens only after HL approval (3.6).
