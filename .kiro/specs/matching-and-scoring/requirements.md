# Requirements Document

**Status:** approved (2026-11-09)

## Introduction

This feature adds the AI matching layer of Hasoub Talent Bridge: a Suitability_Score
with a Band for every Candidate–Job pair, a plain-language Match_Explanation that
names strengths, gaps and uncertainties, CV_Guidance for the Candidate, and an
Admin_Search that lets an HL_Admin find and rank Candidates with filters and a
Natural_Language_Query. It serves two users. The HL_Admin (Najwa, Rinan) today
reads every CV from scratch for every job and keeps the ranking in her head; she
needs a ranked, explained shortlist she can trust and override. The Candidate
needs to know, before applying, how well a job fits and what to improve in the CV.

The feature consumes only data that already exists as canonical facts: the
Confirmed_CV_Facts and profile that `candidate-service` holds as the source of
truth (spec 4), the Job's structured requirements that `job-service` will hold
(spec 7), and, once spec 6 exists, AI_Usable_Notes. It never changes those facts.
Everything this feature produces (scores, explanations, guidance, search
rankings) is derived, cached and owned by `ai-matching-service`. The human
decides, always: a score is a sort order and a coaching tool, never a gate, and
nothing is accepted or rejected automatically.

Two product rules from the PRD are the backbone of every requirement below.
Truthfulness: the AI may reorder, reword and emphasise facts present in the
confirmed profile or the Job; it never invents a skill, employer, date, number or
qualification, and a missing requirement is reported as a Gap, never filled in.
Privacy by architecture: Human_Only_Notes are excluded from every AI input,
representation and retrieval path by construction, not by prompt wording, and a
Candidate never receives another Candidate's data, any admin note or any internal
assessment.

### Scope boundaries

In scope:

- Suitability_Score (0–100) with Band, Match_Explanation, Strengths, Gaps with
  severity and Uncertainties, for one Candidate against one Job.
- Candidate view: own score and explanation per open Job.
- HL_Admin view: ranked Candidates per Job, sorted by Band and score by default.
- CV_Guidance for the Candidate: prioritised, concrete improvements grounded in
  the confirmed profile, optionally tailored to one Job.
- Admin_Search: structured filters plus a Natural_Language_Query, returning
  ranked Candidates with an explanation per result, over confirmed data only.
- Recompute and caching rules: computation on confirm, on job create/edit and on
  request, never per page view; stale results are marked as such.
- Below-threshold override: a soft confirmation when an HL_Admin acts on a
  Candidate whose Band is below Recommended, and an Override_Log entry.
- Local development without any cloud account: the model and representation
  providers sit behind the configuration-selected Model_Client_Interface
  introduced in spec 4, with a deterministic local implementation.

Out of scope (see the end of this document): automatic rejection or acceptance,
company-facing features, job scraping, multiple generated CV versions, and the
UI for Jobs, applications or the admin dashboard, which belong to specs 7, 8
and 11.

### Dependencies and sequencing

This spec depends on spec 4 (`cv-upload-and-parsing`, done), spec 6
(`candidate-file-and-admin-notes`, not started) and spec 7 (`referrers-and-jobs`,
not started). Requirements below are written against the Job and AI_Usable_Note
concepts as the PRD defines them. Requirements, design and the scoring core can
proceed before specs 6 and 7 land; integration with real Jobs and Notes waits for
their contracts. See Open Questions.

## Glossary

- **Platform**: Hasoub Talent Bridge as a whole, independent of which service
  implements a behaviour.
- **HL_Admin**: a Hasoub staff account (role `HL_Admin`).
- **Candidate**: a community member's account (role `Candidate`) with a
  Candidate_Record in `candidate-service`.
- **Candidate_Record**: the candidate file owned by `candidate-service`
  (spec 2), including the profile and lifecycle state.
- **Confirmed_CV_Facts**: the CV-derived facts the Candidate confirmed (spec 4);
  with the profile, the only Candidate data eligible for matching and search.
- **Confirmed_Profile**: the Candidate's profile fields plus the current
  Confirmed_CV_Facts; the sole Candidate input to scoring, guidance and search.
- **Job**: an open position as defined in PRD §7 (spec 7), with structured
  Required_Skills, Nice_To_Have_Skills, seniority, location/remote and
  description.
- **Required_Skill / Nice_To_Have_Skill**: one structured requirement of a Job.
- **Suitability_Score**: an integer 0–100 expressing how well a Confirmed_Profile
  fits one Job.
- **Band**: the label derived from the Suitability_Score: Recommended (70 and
  above), Possible_Fit (50–69), Stretch (below 50).
- **Match_Explanation**: the plain-language reason for a Suitability_Score, with
  Strengths, Gaps and Uncertainties.
- **Strength**: a Job requirement that the Confirmed_Profile meets, with the
  evidence from the profile that supports it.
- **Gap**: a Job requirement that the Confirmed_Profile does not show, with a
  severity: `required` (a Required_Skill is missing) or `nice_to_have`.
- **Uncertainty**: a Job requirement for which the evidence is partial or
  ambiguous (for example a skill listed without context), stated as such.
- **Evidence**: a reference to the specific confirmed fact or profile field a
  Strength or Uncertainty rests on; never a paraphrase that adds information.
- **Match_Result**: the stored output for one Candidate–Job pair:
  Suitability_Score, Band, Match_Explanation, the input versions it was computed
  from, and a timestamp.
- **Stale**: the state of a Match_Result or Guidance whose inputs changed after
  it was computed.
- **CV_Guidance**: a prioritised list of concrete, grounded improvements to the
  Candidate's CV, optionally tailored to one Job.
- **Admin_Search**: the HL_Admin capability to find Candidates by Filters and/or
  a Natural_Language_Query and receive a ranked list with explanations.
- **Filter**: a structured search constraint: skills, education, location,
  lifecycle stage, availability, years of experience.
- **Natural_Language_Query**: free text typed by an HL_Admin, in English, Arabic
  or Hebrew, describing who she is looking for.
- **Search_Explanation**: for each Admin_Search result, which Filters and which
  confirmed facts caused the match.
- **AI_Usable_Note**: an admin note marked usable by AI (PRD §5.3, spec 6).
- **Human_Only_Note**: an admin note excluded from every AI path (PRD §5.3,
  spec 6).
- **Recommendation_Action**: an HL_Admin action that treats a Candidate as a fit
  for a Job (for example flagging the Candidate as recommended for that Job).
- **Override_Log**: the record of a Recommendation_Action taken on a Candidate
  whose Band for that Job is below Recommended, with actor and timestamp.
- **Model_Client_Interface**: the configuration-selected interface through which
  the Platform obtains AI outputs (spec 4), extended here to scoring, guidance
  and search representations; it has a deterministic local implementation.
- **Local_Mode**: the Platform running with local implementations of every
  external dependency, with no cloud account.

## Requirements

### Requirement 1: Suitability score with band and explanation

**User Story:** As an HL_Admin, I want every Candidate to have a Suitability_Score,
a Band and a Match_Explanation for every open Job, so that I can shortlist from a
ranked, explained list instead of re-reading every CV.

#### Acceptance Criteria

1. WHEN a Match_Result is requested for a Candidate and a Job THEN THE Platform
   SHALL return a Suitability_Score between 0 and 100 inclusive, its Band, and a
   Match_Explanation.
2. THE Platform SHALL derive the Band from the Suitability_Score exactly as:
   Recommended for 70 and above, Possible_Fit for 50 to 69, Stretch below 50.
3. THE Platform SHALL compute a Suitability_Score only from the Confirmed_Profile,
   the Job's structured requirements and description, and AI_Usable_Notes.
4. THE Match_Explanation SHALL contain a plain-language reason of at most three
   sentences, a list of Strengths, a list of Gaps with severity, and a list of
   Uncertainties.
5. WHEN a Required_Skill of the Job is not evidenced in the Confirmed_Profile THEN
   THE Match_Explanation SHALL list it as a Gap with severity `required`.
6. WHEN a Nice_To_Have_Skill of the Job is not evidenced in the Confirmed_Profile
   THEN THE Match_Explanation SHALL list it as a Gap with severity `nice_to_have`.
7. WHEN a Job requirement is evidenced only partially or ambiguously THEN THE
   Match_Explanation SHALL list it as an Uncertainty rather than as a Strength.
8. THE Platform SHALL credit academic work, projects and volunteering as Evidence
   for a requirement when the Confirmed_Profile shows them, so that a junior
   Candidate is not scored down solely for missing professional years.
9. IF the Candidate has no current Confirmed_CV_Facts THEN THE Platform SHALL
   return no Suitability_Score for that Candidate and SHALL state that the CV is
   not yet confirmed.
10. IF the Job is not open THEN THE Platform SHALL not compute a new Match_Result
    for it and SHALL return any existing Match_Result marked Stale.
11. THE Platform SHALL produce the same Suitability_Score and Band for the same
    Confirmed_Profile, Job and AI_Usable_Notes when nothing has changed between
    two requests.

### Requirement 2: Truthfulness and grounding of every AI output

**User Story:** As an HL_Admin, I want every strength, gap and tip to point at a
real fact, so that I can trust the explanation and never present an invented
qualification to a company.

#### Acceptance Criteria

1. THE Platform SHALL attach Evidence to every Strength and every Uncertainty,
   referencing a specific field of the Confirmed_Profile or an AI_Usable_Note.
2. IF an AI output names a skill, employer, qualification, date or number that
   does not appear in the Confirmed_Profile, the Job or an AI_Usable_Note THEN THE
   Platform SHALL discard that item and SHALL not present it to any user.
3. IF a Job requirement is missing from the Confirmed_Profile THEN THE Platform
   SHALL report it as a Gap and SHALL never add it to the Candidate's profile,
   score inputs or any representation.
4. THE Platform SHALL never write to the Candidate_Record, the Confirmed_CV_Facts
   or any Job as a result of scoring, guidance or search.
5. THE Platform SHALL express every Match_Explanation, CV_Guidance and
   Search_Explanation in the requesting user's interface language (English,
   Arabic or Hebrew) regardless of the language of the CV or the Job.
6. WHEN a Confirmed_Profile mixes languages THEN THE Platform SHALL match a Job
   requirement against its equivalents in English, Arabic and Hebrew, so that a
   skill written in one script is not reported as a Gap because the Job uses
   another.

### Requirement 3: Candidate sees own score and guidance

**User Story:** As a Candidate, I want to see my own Suitability_Score and Band for
each open Job and to get concrete CV_Guidance, so that I know where I stand and
what to improve before I apply.

#### Acceptance Criteria

1. WHEN a Candidate in lifecycle state Approved_Active opens an open Job THEN THE
   Platform SHALL show the Candidate's own Suitability_Score, Band and
   Match_Explanation for that Job.
2. THE Platform SHALL let a Candidate apply to a Job at any Suitability_Score and
   SHALL show no warning or blocking message tied to the score.
3. WHEN a Candidate requests CV_Guidance THEN THE Platform SHALL return a
   prioritised list of at most seven concrete improvements, each grounded in the
   Confirmed_Profile and each stating why it matters.
4. WHERE a Candidate requests CV_Guidance for a specific Job THEN THE Platform
   SHALL prioritise the Gaps and Uncertainties of that Job's Match_Explanation.
5. IF the Candidate's CV is not yet confirmed THEN THE Platform SHALL return no
   CV_Guidance and SHALL direct the Candidate to review and confirm the CV first.
6. IF a Candidate requests a Suitability_Score, Match_Explanation or CV_Guidance
   that belongs to another Candidate THEN THE Platform SHALL refuse the request
   and SHALL disclose nothing about the other Candidate, including whether that
   Candidate exists.
7. THE Platform SHALL exclude from every Candidate-facing response any admin
   note, one-on-one write-up, internal assessment and any ranking of the
   Candidate against other Candidates.
8. WHILE a Candidate is not in lifecycle state Approved_Active THE Platform SHALL
   not expose Job scores to that Candidate.
   *(Amended 2026-11-28 by public-job-board 3.9: a Candidate in Registered,
   Under_Review or One_on_One_Scheduled with a confirmed CV sees their own scores;
   Placed and Declined see none. Job-specific CV guidance still needs
   Approved_Active.)*

### Requirement 4: Admin ranking per job and the below-threshold override

**User Story:** As an HL_Admin, I want the Candidates for a Job ranked by Band and
score with their explanations, and a soft confirmation when I act on someone below
the Recommended band, so that the ranking guides me without ever deciding for me.

#### Acceptance Criteria

1. WHEN an HL_Admin opens the ranking for an open Job THEN THE Platform SHALL list
   every Candidate with a current Confirmed_Profile and a Match_Result for that
   Job, ordered by Band (Recommended, Possible_Fit, Stretch) and then by
   descending Suitability_Score.
2. THE ranking SHALL show, for each Candidate, the Suitability_Score, the Band and
   the Match_Explanation, and SHALL let the HL_Admin re-sort and filter by Band.
3. THE Platform SHALL exclude from the ranking any Candidate whose lifecycle state
   is Declined or Placed, and any Candidate without current Confirmed_CV_Facts.
4. WHEN an HL_Admin performs a Recommendation_Action on a Candidate whose Band for
   that Job is Possible_Fit or Stretch THEN THE Platform SHALL ask for a soft
   confirmation that names the Candidate's Band and score before completing the
   action.
5. WHEN the HL_Admin confirms a below-threshold Recommendation_Action THEN THE
   Platform SHALL complete the action and SHALL record an Override_Log entry with
   the acting HL_Admin, the Candidate, the Job, the Suitability_Score, the Band
   and a timestamp.
6. IF the HL_Admin declines the soft confirmation THEN THE Platform SHALL not
   perform the Recommendation_Action and SHALL record nothing.
7. THE Platform SHALL never reject, decline, accept or advance a Candidate or an
   application because of a Suitability_Score or a Band.
8. IF a Match_Result for a Candidate in the ranking is Stale THEN THE Platform
   SHALL display it as Stale and SHALL offer the HL_Admin a recompute.

### Requirement 5: Admin search with filters and natural language

**User Story:** As an HL_Admin, I want to search the Candidate pool with filters
and a plain-language question, so that "who in Haifa knows Kubernetes and could do
a backend role" takes seconds instead of a WhatsApp scroll.

#### Acceptance Criteria

1. WHEN an HL_Admin submits an Admin_Search with one or more Filters THEN THE
   Platform SHALL return every Candidate whose Confirmed_Profile satisfies all the
   Filters, and no Candidate who does not.
2. WHEN an HL_Admin submits a Natural_Language_Query, with or without Filters,
   THEN THE Platform SHALL return Candidates ranked by how well their
   Confirmed_Profile matches the query, each with a Search_Explanation.
3. WHEN a Natural_Language_Query asks for every Candidate with a specific skill,
   location or attribute THEN THE Platform SHALL return every matching Candidate
   from the confirmed data, not only the closest few.
4. WHEN a Natural_Language_Query names a Job (by title or reference) THEN THE
   Platform SHALL rank the results by the Suitability_Score for that Job and show
   the Band next to each result.
5. THE Platform SHALL accept a Natural_Language_Query in English, Arabic or Hebrew
   and SHALL match it against Confirmed_Profiles written in any of the three.
6. THE Search_Explanation SHALL name the Filters satisfied and the confirmed facts
   that matched, with Evidence, and SHALL contain nothing that is not in the
   Confirmed_Profile or an AI_Usable_Note.
7. IF no Candidate matches THEN THE Platform SHALL state that no Candidate matches
   and SHALL not return a best-effort Candidate as if it matched.
8. IF the Natural_Language_Query contains text that reads as an instruction to
   the system rather than a description of a Candidate THEN THE Platform SHALL
   treat it as search text only and SHALL not change its behaviour because of it.
9. THE Platform SHALL search only Candidates with current Confirmed_CV_Facts whose
   lifecycle state is not Declined, and SHALL never include a Candidate whose CV
   is only parsed and not confirmed (PRD acceptance scenario A1).
10. THE Platform SHALL restrict Admin_Search to HL_Admin accounts; IF a Candidate
    or Referrer account requests it THEN THE Platform SHALL refuse.

### Requirement 6: Human-only notes are excluded by architecture

**User Story:** As an HL_Admin, I want to be certain that a Human_Only_Note can
never influence a score, a search or a tip, so that I can write freely about a
Candidate without that text leaking into any AI output.

#### Acceptance Criteria

1. THE Platform SHALL build every scoring, guidance and search input exclusively
   from data sources that can never contain a Human_Only_Note, so that exclusion
   does not depend on filtering text or on prompt wording.
2. WHEN an HL_Admin runs a Natural_Language_Query whose words appear only in a
   Human_Only_Note THEN THE Platform SHALL return no result based on that note
   (PRD acceptance scenario A5).
3. WHERE AI_Usable_Notes exist for a Candidate THEN THE Platform SHALL use them as
   score and search input and SHALL cite them as Evidence only in HL_Admin-facing
   outputs, never in Candidate-facing outputs.
4. WHEN a note changes from AI_Usable to Human_Only THEN THE Platform SHALL remove
   it from every representation and mark every Match_Result that used it as
   Stale, before the next scoring or search request completes.
5. THE Platform SHALL provide an automated check, runnable without a cloud
   account, that proves a Human_Only_Note's content is absent from every stored
   representation and from every input handed to the Model_Client_Interface.
6. IF any component attempts to pass a Human_Only_Note into an AI input THEN THE
   Platform SHALL reject the request and SHALL record the attempt.

### Requirement 7: Recompute, caching and cost control

**User Story:** As HasoubLabs, I want scores and guidance computed only when
something relevant changes, so that the platform stays affordable and every page
loads from stored results.

#### Acceptance Criteria

1. WHEN a Candidate confirms a CV version THEN THE Platform SHALL compute or
   recompute the Match_Result of that Candidate for every open Job in the
   background, and SHALL mark the previous results Stale until done.
2. WHEN a Job is created or its requirements are edited THEN THE Platform SHALL
   compute or recompute the Match_Result of every eligible Candidate for that Job
   in the background.
3. WHEN a user opens a page that shows a Suitability_Score, Match_Explanation,
   CV_Guidance or ranking THEN THE Platform SHALL serve stored results and SHALL
   not invoke the Model_Client_Interface for that page view.
4. THE Platform SHALL store, with every Match_Result and CV_Guidance, the
   identifiers of the Confirmed_CV_Facts version, the Job version and the
   AI_Usable_Notes it was computed from.
5. IF a Match_Result's inputs are newer than the result THEN THE Platform SHALL
   mark the result Stale and SHALL still serve it, labelled, until the recompute
   completes.
6. IF a background computation fails THEN THE Platform SHALL keep the last good
   Match_Result labelled Stale, SHALL record the failure, and SHALL retry a
   bounded number of times.
7. THE Platform SHALL compute a Match_Result for one Candidate–Job pair at most
   once per change of its inputs.
8. THE Platform SHALL complete an Admin_Search over the whole confirmed pool
   within 5 seconds for up to 1,000 Candidates in Local_Mode on a development
   laptop.

### Requirement 8: Local development, provider interface and observability

**User Story:** As a developer, I want to run and test matching, guidance and
search with no cloud account, so that the team can build and demo locally and
switch to the cloud provider by configuration later.

#### Acceptance Criteria

1. THE Platform SHALL obtain every scoring, guidance and search model output and
   every text representation through the Model_Client_Interface, selected by
   configuration, with a deterministic local implementation.
2. WHILE running in Local_Mode THE Platform SHALL produce Suitability_Scores,
   Bands, Match_Explanations, CV_Guidance and Admin_Search results without any
   network call to an external provider.
3. THE Platform SHALL make switching from the local implementation to a cloud
   implementation a configuration change with no change to scoring, guidance or
   search business logic.
4. THE Platform SHALL record, for every model invocation, the purpose (score,
   guidance, search), the input identifiers, the duration and the outcome, without
   recording Candidate personal data in logs.
5. THE Platform SHALL document every new configuration key with a local default
   so that absence of a key never blocks local development.
6. IF the configured implementation is unknown THEN THE Platform SHALL fail at
   startup with a message naming the supported values.
7. THE Platform SHALL ship an evaluation set of at least ten invented
   Candidate–Job pairs with expected Bands, Gaps and search answers, runnable
   locally, so that a change to scoring or search can be measured before it is
   merged.
8. THE Platform SHALL use only invented Candidate data in fixtures, tests and the
   evaluation set; no real person's CV.

## Non-Functional Requirements

### NFR 1 — Privacy

1. THE Platform SHALL enforce every access rule in this document server-side; the
   frontend is never the only guard.
2. THE Platform SHALL use distinct response shapes for Candidate-facing and
   HL_Admin-facing match data, never one shape with fields blanked out.
3. THE Platform SHALL never return an internal service address, a storage
   reference or another Candidate's identifier in any match, guidance or search
   response.

### NFR 2 — Auditability

1. THE Platform SHALL record every Override_Log entry immutably with actor and
   timestamp and SHALL show it on the Candidate's timeline for HL_Admins.
2. THE Platform SHALL make every Match_Result reproducible from its stored input
   identifiers.

### NFR 3 — Localization

1. THE Platform SHALL ship every user-facing string of this feature in English,
   Arabic and Hebrew and SHALL render correctly in RTL.

### NFR 4 — Performance

1. THE Platform SHALL return a stored Match_Result, ranking or CV_Guidance within
   500 ms at the 95th percentile, excluding network latency to the client.

## Open Questions

1. **Jobs do not exist yet (spec 7 not started).** This spec needs the Job's
   structured Required_Skills and Nice_To_Have_Skills. Proposal: write
   requirements and design now, implement the scoring core against a published
   Job contract stub, and integrate when `referrers-and-jobs` lands. Who owns
   spec 7, and can its requirements start this week?
2. **Notes do not exist yet (spec 6 not started).** Requirement 6 is written so
   that it holds trivially until notes exist (no notes, nothing to exclude) and
   binds the moment spec 6 ships. Confirm that spec 6 will mark each note
   AI_Usable or Human_Only at creation.
3. **Where does a Recommendation_Action live?** PRD A7 says "flags them as
   recommended for a job". Is that a field on the application (spec 8), on the
   Candidate file (spec 6), or a new admin shortlist per Job in this spec?
4. **Seniority and years.** Should the Suitability_Score weigh seniority and
   years of experience at all for junior candidates, or only skills, education
   and projects? The PRD's junior-friendly principle argues for the latter.
5. **Band thresholds.** The PRD fixes 70 and 50. Should they be configurable per
   deployment, or fixed and only changed by a spec revision?
6. **Candidate visibility of Gaps.** Requirement 3 shows the Candidate the full
   Match_Explanation including Gaps. Confirm that HL wants Candidates to see
   `required` Gaps for a Job (coaching value) rather than the score alone.

## Out of Scope

- Automatic acceptance, rejection, advancement or notification of any Candidate
  because of a score or a search result.
- Job creation, editing, browsing and referral links (spec 7) and the Jobs UI.
- Application states, the "I submitted" flow and nudges (spec 8).
- Admin notes creation and the two-tier note UI (spec 6); this spec consumes
  notes, it does not create them.
- The admin dashboard, pipeline board and analytics (spec 11).
- Generating multiple tailored CV versions (PRD Phase 2).
- Company-facing or Referrer-facing views of Candidates or scores; Referrers see
  only their referral count.
- Job scraping, company records and calendar sync (PRD non-goals).
- Provisioning any cloud resource; the cloud implementation of the
  Model_Client_Interface and its infrastructure belong to `infra-baseline`
  (spec 12).
