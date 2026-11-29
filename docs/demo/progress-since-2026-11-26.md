# Progress since the mentor review (26 November 2026)

What shipped since the mentor meeting of 26 November, measured against the plan
made there ("Plan to 15 December 2026" in [`docs/roadmap.md`](../roadmap.md)), and
what is next. Status as of 29 November 2026: 136 pull requests merged since 26
November. For each shipped slice, the demo script
([`demo-script.md`](demo-script.md)) has the flow to show it.

## Against the plan to 15 December

| Plan item | Due | Status |
|---|---|---|
| Finish `google-sign-in` (11e) | 3 Dec | Done, including a check with real Google on localhost |
| Clickable mockup: open landing page, referral requests, skill insights, admin dashboard | 4 Dec | Done 27 Nov ([prototype](https://claude.ai/artifact/J357Gv6AFRF5ezLzEJot4i)) |
| `admin-dashboard-and-analytics` (11) | 4 to 12 Dec | Done |
| `skill-gap-insights` (11g) | 4 to 12 Dec | Done |
| `referral-requests` (11h) | 4 to 12 Dec | Not started: no spec yet |
| Mobile check of the main screens | 13 to 15 Dec | A first pass is merged (no sideways scroll, 44 px touch targets at 375 px); a full check is still due |
| Demo preparation | 13 to 15 Dec | In progress: demo data, five flows in the demo script; dry run not done |

Planned for after 15 December, already done: `public-job-board` (11i),
`job-alerts` (11j) and the rest of `ai-help-assistant` (11b).

## What shipped

| Slice | What a person sees | Spec | Demo |
|---|---|---|---|
| `google-sign-in` (11e) | "Sign in with Google" next to email and password, for sign-in and sign-up; the Role, the candidate review and the referrer approval stay as they were. Only identity scopes. | `.kiro/specs/google-sign-in/` | fake Google provider in the local demo (README) |
| `skill-gap-insights` (11g) | A Candidate sees the skills open jobs ask for that their confirmed profile does not show, ranked by demand, with how many jobs would move up a band and HasoubLabs course links. HL sees the same across the community as counts, never names. | `.kiro/specs/skill-gap-insights/` | **Skills to learn** (Candidate), **Community skills** (HL) |
| `admin-dashboard-and-analytics` (11) | HL's home queues, needs-attention rules, today, the pipeline board and table, minimal analytics and CSV export. | `.kiro/specs/admin-dashboard-and-analytics/` | **Admin home**, **Pipeline**, **Analytics** (HL) |
| `public-job-board` (11i) | Open jobs on the front page without signing in; choosing one leads to sign in or register and back to that job. A Candidate not yet approved reads the job and sees their own band, without applying. | `.kiro/specs/public-job-board/` | start page |
| `job-alerts` (11j) | At most one email a day to an approved Candidate with new jobs that match them as Recommended, in their language, with a stop link and an on/off setting; HL sees on/off and the last sent date. One run for 5,000 candidates and 500 jobs took 66 s against a 15-minute limit. | `.kiro/specs/job-alerts/` | Flow 4 |
| `ai-help-assistant` (11b) | "Ask the assistant" in the header for every Role: short answers from data that Role can already see, with links to the source pages, in English, Arabic and Hebrew. It explains, never acts. Human-only notes never reach it, an admin's question about a candidate is in the file-view audit log, and each account has a daily limit. Local stub model; the cloud model comes with `infra-baseline`. | `.kiro/specs/ai-help-assistant/` | Flow 5 |
| `brand-theme` (10b) | Hasoub navy and coral as tokens, a generic mark and its own favicon, a brand band on each Role's home, and a positive tone for good outcomes; contrast, RTL and touch targets re-checked. All tasks are checked off; the roadmap row still says "requirements". | `.kiro/specs/brand-theme/` | every page |

Fixes found while preparing the demo:

- CV tips no longer repeat the general advice under every job, and a range of years
  such as "2021-2026" is no longer read as a phone number (#82).
- A first review pass of the Arabic and Hebrew texts of the assistant and Google
  sign-in (#90); web addresses kept left to right inside Arabic and Hebrew text.
- On Windows: the static scans pass, and the services start without a system
  time-zone database (#151, in review).

## What is next

| Item | Owner | Issue | Notes |
|---|---|---|---|
| `referral-requests` (11h) | Yazan | #84 | Planned 4 to 12 December; requirements first. The only plan item not started. |
| Mobile check of the main screens | | | 13 to 15 December, on top of the first pass. |
| Demo dry run with the team | Almaza | #83 | Before 15 December, on the local demo ([`demo-script.md`](demo-script.md)). |
| Native-speaker review of Arabic and Hebrew | Tasnem | #90 | Ongoing; a first pass covered the assistant and Google sign-in texts. |
| `infra-baseline` (12) | Almaza, Yazan | #11 | Requirements approved; design next. Brings the cloud model, Cognito, SES, S3 and SQS. |
| `external-job-feed` (11f) | Yazan | #86 | After 15 December. |
| `mobile-app` (11k) | | #101 | After V1; until then the web app stays responsive. |

Waiting on HasoubLabs:

- The assistant's daily question limit and model budget, and whether to keep
  conversations (open questions in `.kiro/specs/ai-help-assistant/requirements.md`).
- The questions that matter most to Najwa and Rinan, to Candidates and to
  Referrers, which decide the assistant's example questions and help text.

Housekeeping: the roadmap row for `brand-theme` (10b) and issue #87 still show it
as unfinished although every task is checked off; issue #79 (the mockup) is still
open although the roadmap marks it done.
