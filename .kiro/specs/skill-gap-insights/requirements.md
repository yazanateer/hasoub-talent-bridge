# Requirements Document

**Status:** approved (2026-11-27)

## Introduction

A Candidate on Hasoub Talent Bridge sees, job by job, a Suitability_Score with the Gaps behind
it. What a Candidate cannot see today is the pattern across jobs: that most of the jobs they look
at ask for the same skill they do not show, and that learning that one skill is worth more than
any other. HasoubLabs has the same blind spot one level up: it decides which courses and
workshops to run without knowing which skills the open jobs ask for and the community lacks.

This feature turns the Gaps the Platform already stores into two views. A Candidate sees their own
missing skills, ranked by how many open jobs ask for them, with an estimate of how many jobs would
move to a higher Band if their confirmed profile showed the skill, and a link to a HasoubLabs
course where one exists. An HL_Admin sees the same picture across the whole community, as counts
without names, to plan courses and workshops. It was raised in the mentor meeting of 2026-11-26
and is slice 11g in `docs/roadmap.md`.

Every rule of matching stays in force: scores and Bands are a guide and never a gate, a Candidate
sees only their own data, and the Platform never invents or suggests a skill a Candidate does not
have.

### Dependencies and sequencing

Builds on `matching-and-scoring` (10): the Match_Result, Band, Gap, Confirmed_Profile and
Stale rules are used unchanged, and this feature adds no new kind of AI output. Uses the open
Jobs of `referrers-and-jobs` (7) and the Candidate lifecycle of
`candidate-registration-and-review` (2). Jobs that a later `external-job-feed` (11f) adds count
here once they are open Jobs on the Platform, with no change to this feature.

## Glossary

- **Platform, HL_Admin, Candidate, Confirmed_Profile, Job, Required_Skill,
  Nice_To_Have_Skill, Suitability_Score, Band, Gap, Match_Result, Stale, Human_Only_Note,
  Model_Client_Interface, Local_Mode**: As defined in `matching-and-scoring`.
- **Approved_Active**: The Candidate lifecycle state of `candidate-registration-and-review`.
- **Open_Job**: A Job whose status is open.
- **Skill_Gap**: One skill that appears as a Gap in at least one current Match_Result of a
  Candidate for an Open_Job.
- **Demand_Count**: For one Skill_Gap of one Candidate, the number of Open_Jobs whose
  Match_Result for that Candidate lists the skill as a Gap, split into `required` and
  `nice_to_have`.
- **Band_Lift_Estimate**: For one Skill_Gap of one Candidate, the number of Open_Jobs whose Band
  would be higher if the Confirmed_Profile showed that skill, all else unchanged, computed by the
  same scoring rules that produced the shown Suitability_Score.
- **Skill_Insights**: The Candidate view of this feature: the Candidate's Skill_Gaps with their
  Demand_Counts, Band_Lift_Estimates and Course_Links.
- **Community_Insights**: The HL_Admin view of this feature: per skill, counts across all
  eligible Candidates and Open_Jobs, with no Candidate identity.
- **Eligible_Candidate**: A Candidate in Approved_Active with a confirmed CV.
- **Small_Group_Threshold**: The smallest number of Candidates the Platform will show as an exact
  count in Community_Insights; 5 unless HasoubLabs sets another value.
- **Canonical_Skill**: The single name under which different spellings, cases, abbreviations
  and languages of the same skill are counted (for example "k8s" and "Kubernetes").
- **Course_Link**: A link to a HasoubLabs course or workshop that an HL_Admin attached to a
  Canonical_Skill.

## Requirements

### Requirement 1: A Candidate sees their own skill gaps across jobs

**User Story:** As a Candidate, I want to see which skills the open jobs ask for that my profile
does not show, ranked by how many jobs ask for them, so that I know what is worth learning first.

#### Acceptance Criteria

1. WHEN an Eligible_Candidate opens Skill_Insights THEN THE Platform SHALL list that
   Candidate's Skill_Gaps, each as a Canonical_Skill with its Demand_Count, ordered by the
   number of Open_Jobs that list the skill as a `required` Gap, then by the total Demand_Count,
   then by name.
2. THE Platform SHALL show for each Skill_Gap the number of Open_Jobs that ask for it as a
   Required_Skill and the number that ask for it as a Nice_To_Have_Skill, separately.
3. WHEN the Candidate selects a Demand_Count THEN THE Platform SHALL show the Open_Jobs behind
   that count, each with the Candidate's own Suitability_Score and Band for it, and each linking
   to the Job.
4. THE Platform SHALL show, next to the list, the number of Open_Jobs the insights were built
   from and when the underlying Match_Results were last computed.
5. IF the Candidate is not in Approved_Active THEN THE Platform SHALL show no Skill_Gaps and
   SHALL explain that insights appear once HasoubLabs has approved the registration.
6. IF the Candidate has no confirmed CV THEN THE Platform SHALL show no Skill_Gaps and SHALL
   direct the Candidate to review and confirm the CV first.
7. IF the Candidate has no Skill_Gap THEN THE Platform SHALL say that the open jobs show no
   missing skills for this profile and SHALL show no empty list.
8. IF a Candidate requests the Skill_Insights of another Candidate THEN THE Platform SHALL refuse
   the request and SHALL disclose nothing about the other Candidate, including whether that
   Candidate exists.

### Requirement 2: An honest estimate of what a skill would change

**User Story:** As a Candidate, I want to know how many jobs would move to a higher band if I
showed a skill, so that I can compare skills by their effect and not only by how often they are
mentioned.

#### Acceptance Criteria

1. THE Platform SHALL show for each Skill_Gap its Band_Lift_Estimate, labelled as an estimate.
2. WHEN the Candidate selects a Band_Lift_Estimate THEN THE Platform SHALL list the Open_Jobs
   behind it, each with its current Band and the Band it would move to.
3. THE Platform SHALL compute every Band_Lift_Estimate with the same scoring rules that produced
   the Candidate's shown Suitability_Scores, changing only the presence of that one skill.
4. IF a Band_Lift_Estimate cannot be computed for a Skill_Gap THEN THE Platform SHALL show that
   it is not available for that skill and SHALL still show the Demand_Count.
5. THE Platform SHALL word every estimate as a change of Band (for example "3 jobs would move to
   a higher band") and SHALL never state or imply that the Candidate would be accepted,
   interviewed, referred or hired.
6. THE Platform SHALL keep letting the Candidate apply to any Job at any Suitability_Score, and
   SHALL show no warning or blocking message tied to a Skill_Gap.

### Requirement 3: Truthfulness and wording

**User Story:** As HasoubLabs, I want the insights to push Candidates toward learning, never
toward overstating, so that the Platform stays trusted by Candidates and by Referrers.

#### Acceptance Criteria

1. THE Platform SHALL build Skill_Insights only from stored Match_Results, Gaps and Open_Jobs,
   and SHALL not add, infer or rename a skill that no Gap of the Candidate contains.
2. THE Platform SHALL never suggest that a Candidate add a skill to their profile or CV that they
   do not have; where it mentions the profile, it SHALL say to add a skill only after gaining real
   experience with it and to confirm the updated CV.
3. THE Platform SHALL show Skill_Insights and Community_Insights in English, Arabic and Hebrew,
   with skill names kept as written in the Job when no translation is configured.
4. IF a skill name in a Gap cannot be matched to a Canonical_Skill THEN THE Platform SHALL show
   it as written and SHALL not merge it with another skill by guess.
5. THE Platform SHALL count different spellings, cases, abbreviations and languages of one skill
   under one Canonical_Skill only where HasoubLabs or the Platform's skill list maps them.

### Requirement 4: HasoubLabs sees community-wide gaps without names

**User Story:** As an HL_Admin, I want to see which skills the open jobs ask for and how many
Candidates lack them, without seeing who, so that I can decide which courses and workshops to run.

#### Acceptance Criteria

1. WHEN an HL_Admin opens Community_Insights THEN THE Platform SHALL list Canonical_Skills
   with, for each: the number of Open_Jobs that ask for it as a Required_Skill and as a
   Nice_To_Have_Skill, the number of Eligible_Candidates for whom it is a Skill_Gap, and the
   number of Eligible_Candidates whose Confirmed_Profile shows it.
2. THE Platform SHALL order Community_Insights by the number of Eligible_Candidates for whom the
   skill is a `required` Gap, highest first, and SHALL let the HL_Admin order by any shown count.
3. THE Platform SHALL show in Community_Insights no Candidate name, contact detail, identifier,
   per-Candidate row or any value from which a single Candidate can be identified.
4. IF a Candidate count is above zero and below the Small_Group_Threshold THEN THE Platform SHALL
   show it as "under" the threshold instead of the exact number.
5. WHEN the HL_Admin selects the Open_Job count of a skill THEN THE Platform SHALL list those
   Open_Jobs; the Candidate counts SHALL not be selectable.
6. IF a user who is not an HL_Admin requests Community_Insights THEN THE Platform SHALL refuse the
   request and SHALL return no part of it.
7. THE Platform SHALL show the number of Open_Jobs and Eligible_Candidates the view was built
   from and when it was last computed.

### Requirement 5: Course links for a skill

**User Story:** As an HL_Admin, I want to attach a HasoubLabs course or workshop to a skill, so
that a Candidate who lacks that skill sees where to learn it.

#### Acceptance Criteria

1. WHEN an HL_Admin attaches a Course_Link with a title and an address to a Canonical_Skill THEN
   THE Platform SHALL store it and SHALL show it next to that skill in Skill_Insights for every
   Candidate who has that Skill_Gap.
2. WHEN an HL_Admin edits or removes a Course_Link THEN THE Platform SHALL show the change in
   Skill_Insights from the next page view.
3. IF the address of a Course_Link is not a valid `https` address THEN THE Platform SHALL refuse
   it and SHALL say why.
4. IF a Skill_Gap has no Course_Link THEN THE Platform SHALL show no course entry for it and SHALL
   not suggest an external course of its own.
5. THE Platform SHALL record who attached, edited or removed each Course_Link and when.
6. IF a user who is not an HL_Admin tries to attach, edit or remove a Course_Link THEN THE
   Platform SHALL refuse the request and change nothing.

### Requirement 6: Fresh, stored and private

**User Story:** As HasoubLabs, I want insights to load quickly from stored results and to stay
inside the privacy rules of matching, so that they add no cost and no risk.

#### Acceptance Criteria

1. WHEN a user opens Skill_Insights or Community_Insights THEN THE Platform SHALL serve stored
   results and SHALL not invoke the Model_Client_Interface for that page view.
2. WHEN a Candidate's Match_Results are recomputed or a Job's requirements change THEN THE
   Platform SHALL update the affected Skill_Insights and Community_Insights in the background.
3. IF any Match_Result an insight is built from is Stale THEN THE Platform SHALL still show the
   insight, labelled as being updated.
4. WHEN a Job stops being an Open_Job THEN THE Platform SHALL leave it out of every Demand_Count,
   Band_Lift_Estimate and Community_Insights count from the next update.
5. THE Platform SHALL exclude Human_Only_Notes, admin notes, one-on-one write-ups and internal
   assessments from every input and output of this feature.
6. THE Platform SHALL show a Candidate no information about other Candidates, including how many
   other Candidates share a Skill_Gap or how the Candidate ranks against them.

## Non-Functional Requirements

### NFR 1: Performance

1. THE Platform SHALL show Skill_Insights within 2 seconds and Community_Insights within 3
   seconds for 1,000 Eligible_Candidates and 500 Open_Jobs in Local_Mode on a development laptop.

### NFR 2: Accessibility and layout

1. THE Platform SHALL show both views in right-to-left and left-to-right layouts, on a phone from
   360 px wide to a desktop, with no horizontal scrolling and with every count readable as text,
   not only as a bar or colour.

### NFR 3: Local operation

1. THE Platform SHALL run this feature fully in Local_Mode with the local scoring implementation
   and no cloud account.

## Out of Scope

- Course content, a course catalogue, enrolment or payment; only Course_Links are stored.
- AI-written learning plans, AI-chosen external courses or any new kind of AI output.
- Market data from outside the Platform's Open_Jobs, salary data and trends over time.
- Notifications about new Skill_Gaps (a possible part of `job-alerts`, 11j).
- Insights for Referrers.
- Showing insights to a Candidate who is not in Approved_Active.

## Open Questions

1. Which HasoubLabs courses and workshops exist today, and where are they listed? This decides
   the first Course_Links.
2. Is 5 the right Small_Group_Threshold for Community_Insights?
3. Should a Candidate who registered but is not yet approved see Skill_Insights? This document
   follows `matching-and-scoring`, which shows no scores before Approved_Active;
   `public-job-board` (11i) asks the same question for matches.
4. Who maintains the list that maps skill spellings to a Canonical_Skill: HasoubLabs by hand, or
   a fixed list in the Platform that HL can extend?
