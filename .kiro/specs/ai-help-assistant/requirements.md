# Requirements Document

**Status:** approved (2026-11-26)

## Introduction

HasoubLabs staff, candidates and referrers ask the same questions again and again, today
on WhatsApp: "what is my next step?", "why is this job only a Possible fit?", "how many
people used my referral link?", "who has been waiting longest for a one-on-one?". The
answers already exist in the Platform, spread over several pages.

This feature adds an Assistant: a panel where a signed-in user asks a question in plain
language, in English, Arabic or Hebrew, and gets a short answer built only from data that
user may already see, with a link to the page the answer came from. It explains and points;
it never acts. It does not change a state, apply, approve, decline or send a message.

It serves the three roles of the PRD:

- **Candidate**: their own lifecycle state and next step, their applications, their scores,
  strengths and gaps per job, their CV guidance, their one-on-one, and how the Platform works.
- **Referrer**: their own referral jobs, their statuses and expiry, the count of candidates
  who used their link, and how the Platform works.
- **HL_Admin**: what an admin may already see across the Platform (queues, candidates, jobs,
  applications, schedules, rankings), except human-only notes, and how the Platform works.

The PRD's invariants apply in full: a candidate never sees admin notes, the one-on-one
write-up or internal assessment; human-only notes never enter any AI path; the AI never
invents a fact about a candidate; scores are bands and never a gate; referrers never see
the candidate pool; nothing is decided automatically.

### Scope boundaries

In scope:

- The Assistant panel in the signed-in application for all three roles.
- Answers grounded in Platform_Data the asker may see and in Help_Content.
- Source_Links, Question_Limits, failure handling and a local implementation that needs no
  cloud account.

Out of scope: see the end of this document.

### Dependencies and sequencing

Depends on `candidate-file-and-admin-notes` (6, for the visibility rule and the two note
tiers), `matching-and-scoring` (10, for scores and guidance and the model-client interface)
and `ui-integration-and-demo-readiness` (10a, for the application shell). It is proposed as
slice 11b in `docs/roadmap.md`. It does not block and is not blocked by spec 11 or spec 12;
the cloud model is wired in during `infra-baseline` like every other model call.

## Glossary

- **Platform**: Hasoub Talent Bridge, its services and its Frontend.
- **Assistant**: The feature this document describes: the panel, and the server-side part
  that answers questions.
- **Asker**: The signed-in user who sends a Question.
- **Role**: HL_Admin, Candidate or Referrer, as in `auth-and-roles`.
- **Question**: The text an Asker sends to the Assistant, up to the Question_Length limit.
- **Answer**: The Assistant's reply to one Question.
- **Platform_Data**: Data the Platform already stores and shows on its pages: lifecycle
  states, profiles, confirmed CV facts, applications, jobs, scores, bands, guidance,
  meetings, threads and counts.
- **Visible_Data**: The part of Platform_Data that the Asker's Role and identity may already
  see on the Platform's pages, under the existing permission matrix (PRD 4.1) and visibility
  rule (PRD 5.1).
- **Help_Content**: Written explanations of how the Platform works (roles, lifecycle stages,
  bands, the external application flow, one-on-one scheduling, threads), maintained in the
  repository in English, Arabic and Hebrew.
- **Human_Only_Note**: An admin note of the human-only tier (PRD 5.3).
- **Internal_Assessment**: Admin notes of either tier, the one-on-one write-up and any
  admin-only evaluation of a Candidate.
- **Source_Link**: A link in an Answer to the Platform page where the Asker can see the data
  the Answer used.
- **Grounded**: An Answer is Grounded when every fact it states about a person, job,
  application, score or date appears in the Visible_Data or Help_Content given for that
  Question.
- **Question_Limit**: The maximum number of Questions one Asker may send in one day.
- **Question_Length**: The maximum number of characters in one Question.
- **Model_Client**: The existing interface through which the Platform calls a language model,
  with a local implementation for development and a cloud implementation later.
- **Supported_Language**: English, Arabic or Hebrew.

## Requirements

### Requirement 1: Ask a question

**User Story:** As a signed-in user of any Role, I want to ask a question in my own words and
get a short answer, so that I do not have to search several pages or message HL.

#### Acceptance Criteria

1. THE Frontend SHALL offer the Assistant from the application shell on every signed-in
   page, to every Role.
2. WHEN an Asker sends a Question, THE Assistant SHALL return one Answer in the
   Supported_Language the Asker has selected.
3. THE Assistant SHALL accept Questions written in any Supported_Language, whatever language
   the interface is set to.
4. THE Frontend SHALL show the Asker's Questions and the Answers of the current session in
   order, with the most recent at the end.
5. WHILE an Answer is being prepared, THE Frontend SHALL show a pending state, SHALL announce
   it to assistive technology, and SHALL keep the rest of the page operable.
6. IF a Question is empty or longer than the Question_Length, THEN THE Frontend SHALL not send
   it and SHALL show a message stating the limit.
7. THE Frontend SHALL offer up to four example Questions suited to the Asker's Role when the
   panel opens with no history.
8. THE Assistant panel SHALL be keyboard operable, SHALL be labelled for assistive
   technology, and SHALL mirror correctly in right-to-left languages.

### Requirement 2: Role-scoped data

**User Story:** As HasoubLabs, I want the Assistant to know only what the asker may already
see, so that it can never become a way around the Platform's permissions.

#### Acceptance Criteria

1. THE Assistant SHALL build every Answer only from the Asker's Visible_Data and from
   Help_Content.
2. THE Assistant SHALL decide the Asker's Visible_Data on the server from the Asker's
   authenticated identity and Role, and SHALL ignore any Role, identity or permission claimed
   inside a Question.
3. WHILE the Asker is a Candidate, THE Assistant SHALL use only that Candidate's own data and
   the open jobs a Candidate may browse.
4. THE Assistant SHALL NOT include any Internal_Assessment in an Answer to a Candidate.
5. WHILE the Asker is a Referrer, THE Assistant SHALL use only that Referrer's own profile,
   own referral jobs and the counts the Referrer may already see, and SHALL NOT use any data
   about an individual Candidate.
6. WHILE the Asker is an HL_Admin, THE Assistant SHALL use only data an HL_Admin may already
   see on the Platform's pages.
7. THE Assistant SHALL NOT pass any Human_Only_Note to the Model_Client, to any retrieval
   index, or to any log, for any Role.
8. IF a Question asks for data outside the Asker's Visible_Data, THEN THE Assistant SHALL
   answer that it cannot share that information and SHALL NOT state whether the data exists.
9. WHEN an HL_Admin's Question causes the Assistant to read a Candidate's file, THE Platform
   SHALL record that read in the existing file-view audit log with the HL_Admin as actor.

### Requirement 3: Grounded and honest answers

**User Story:** As a user, I want answers I can trust and check, so that I never act on
something the Assistant made up.

#### Acceptance Criteria

1. THE Assistant SHALL give only Grounded Answers.
2. IF the Visible_Data and Help_Content do not contain what the Question asks, THEN THE
   Assistant SHALL say that it does not know and SHALL suggest where the Asker can find out,
   such as a page or a thread with HL.
3. THE Assistant SHALL NOT state a skill, employer, date, number or qualification about a
   Candidate that is not in that Candidate's confirmed data.
4. THE Assistant SHALL include at least one Source_Link in every Answer that uses
   Platform_Data.
5. WHEN an Answer mentions a score, THE Assistant SHALL state the band with it and SHALL NOT
   describe the score as a reason a Candidate can or cannot apply.
6. THE Assistant SHALL keep each Answer to a length that fits the panel without scrolling on
   a wide viewport, unless the Asker asks for more detail.

### Requirement 4: Explain, never act

**User Story:** As HasoubLabs, I want the Assistant to point people to the right place, so
that every decision and status change stays with a person and stays logged.

#### Acceptance Criteria

1. THE Assistant SHALL NOT create, change or delete any Platform_Data.
2. THE Assistant SHALL NOT approve, decline, recommend, apply, withdraw, schedule, cancel,
   post, close or send anything on behalf of anyone.
3. WHEN a Question asks the Assistant to perform an action, THE Assistant SHALL explain how
   the Asker can do it and SHALL include a Source_Link to the page where the action is done.
4. THE Assistant SHALL NOT suggest that a Candidate is accepted or rejected anywhere because
   of a score or band.

### Requirement 5: Cost and limits

**User Story:** As HasoubLabs, I want the Assistant's cost to stay predictable, so that it
cannot run up a bill.

#### Acceptance Criteria

1. THE Assistant SHALL call the Model_Client only when an Asker sends a Question, and SHALL
   NOT call it when a page is viewed or the panel is opened.
2. THE Platform SHALL enforce a Question_Limit per Asker per day, configurable by deployment
   setting.
3. IF an Asker has reached the Question_Limit, THEN THE Assistant SHALL refuse further
   Questions until the next day and SHALL tell the Asker when they can ask again.
4. THE Platform SHALL enforce a Question_Length, configurable by deployment setting.
5. WHERE the Assistant is switched off by deployment setting, THE Frontend SHALL not show
   the Assistant and THE Platform SHALL reject Questions.

### Requirement 6: Privacy of conversations

**User Story:** As a user, I want my questions handled with the same care as my file, so that
asking for help does not expose me.

#### Acceptance Criteria

1. THE Platform SHALL keep a Question and its Answer only for the duration of the Asker's
   session, unless HasoubLabs enables conversation keeping by deployment setting.
2. WHERE conversation keeping is enabled, THE Platform SHALL keep conversations for no
   longer than the configured retention period and SHALL let only the Asker and HL_Admins
   read them.
3. WHEN a Candidate's data is deleted on request, THE Platform SHALL delete every kept
   conversation of that Candidate.
4. THE Platform SHALL NOT write the text of a Question or an Answer to application logs or
   error reports.

### Requirement 7: Languages

**User Story:** As a user who reads Arabic or Hebrew, I want the Assistant in my language, so
that I can use it as easily as the rest of the Platform.

#### Acceptance Criteria

1. THE Assistant SHALL answer in the Asker's selected Supported_Language.
2. THE Frontend SHALL take every label, message, example Question and error of the
   Assistant from the translation files, with an entry in English, Arabic and Hebrew.
3. THE Platform SHALL hold Help_Content in English, Arabic and Hebrew.
4. WHILE the direction is right-to-left, THE Frontend SHALL show email addresses, links,
   identifiers and numbers inside Answers as left-to-right runs.

### Requirement 8: Failure and local operation

**User Story:** As a developer and as HasoubLabs, I want the Assistant to fail safely and to
run without any cloud account, so that it never blocks the rest of the Platform.

#### Acceptance Criteria

1. IF the Model_Client fails or does not answer within a bounded time, THEN THE Assistant
   SHALL show a plain-language message with a retry control and SHALL NOT show error codes.
2. IF the Assistant is unavailable, THEN every other page and action of the Platform SHALL
   keep working.
3. THE Assistant SHALL work in local development and in automated tests through the local
   implementation of the Model_Client, with no cloud account.
4. THE Assistant's choice between local and cloud model SHALL be a configuration change,
   not a code change.

### Requirement 9: Verification

**User Story:** As a reviewer, I want proof that the Assistant cannot leak data, so that I can
approve it with confidence.

#### Acceptance Criteria

1. THE Platform SHALL have automated tests showing that, for each Role, the data given to the
   Model_Client for a Question contains only Visible_Data and Help_Content.
2. THE Platform SHALL have automated tests showing that no Human_Only_Note reaches the
   Model_Client, a retrieval index or a log, including for Questions that ask for notes
   directly.
3. THE Platform SHALL have automated tests in which a Question claims another Role or
   identity, showing the Answer uses only the real Asker's Visible_Data.
4. THE Platform SHALL have automated tests for the refusal at the Question_Limit and for the
   failure message when the Model_Client fails.
5. IF any of these tests fails, THEN THE change SHALL NOT be merged.

## Open Questions

1. **Budget.** What monthly model cost is acceptable, and so what default Question_Limit?
   The design proposes a default; HasoubLabs decides.
2. **Keeping conversations.** Off by default (requirement 6.1). Does HL want them kept to
   learn what people ask, and for how long?
3. **Top questions.** Which questions matter most to Najwa and Rinan, to Candidates and to
   Referrers? They decide the example Questions and the Help_Content written first.
4. **Model.** Which model answers: the small model used for parsing, or the larger one used
   for guidance? A cost and quality trade-off for the design.
5. **Threads hand-off.** When the Assistant cannot answer, should it offer to start a thread
   with HL with the Question filled in (the Asker still sends it), or only link to threads?

## Out of Scope

- Any action on the Asker's behalf (requirement 4), including applying for jobs.
- The paid apply coach and membership (proposed slice 11c) and the community features
  (proposed slice 11d).
- Channels other than the Platform's own pages, such as email or WhatsApp.
- Memory across sessions beyond the optional conversation keeping in requirement 6.
- Voice input and file upload inside the Assistant.
- Any change to scores, bands, guidance or the permission matrix.
