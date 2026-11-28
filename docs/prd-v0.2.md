# Hasoub Talent Bridge — PRD v0.2 (Merged Team Baseline)

**Status:** Team baseline for presentation, 4 Sep 2026
**Team:** Group 1 — Nour, Faisal, Almaza + 2
**Supersedes:** Nour v0.1, Faisal v1.0, Almaza Draft v1
**Client contacts:** Najwa and Rinan (HasoubLabs)

> This document merges the three PRD drafts into one baseline. Section 0 records every decision that was made, what it resolved, and which draft it came from, so the team can see how the three documents became one. Anything still open is in Section 13.

---

## 0. Decision log

| ID | Decision | Resolution | Source |
|---|---|---|---|
| D-1 | Are hiring companies users of the platform? | **No.** Three roles only: HL Admin, Candidate, Referrer. Companies are text on a job, not accounts. Company portal is a possible later phase. | Client interview (Almaza, Faisal) |
| D-2 | In-platform chat? | **Yes, as threads attached to objects** (candidate file, job, referral), not a free-standing inbox. HL sees every thread by default. | Nour's chat + Faisal's request-scoped messaging, merged |
| D-3 | Two-tier admin notes (AI-usable vs human-only)? | **Yes.** Human-only notes are excluded from all AI paths by architecture. | Faisal |
| D-4 | What does the ~70% threshold mean? | **Bands + soft warning, never a gate.** Recommended 70+, Possible fit 50–69, Stretch under 50. Candidates can apply at any score. | Client interview (Almaza), resolution by Nour |
| D-5 | Can declined candidates re-register? | **Yes, after a cooling period, default 6 months,** admin can shorten per candidate. | Nour |
| D-6 | How does a candidate apply? | **Always externally.** Every job carries a link. Candidate clicks through, applies on the company's page, returns and marks "I submitted." HL never forwards CVs. | Client interview / Nour |
| D-7 | What does a referrer do? | **Posts a job with their referral link. That is all.** No candidate browsing, no status duties. Sees a count of candidates who used their link. | Client interview (Almaza), Nour |
| D-8 | Languages at launch? | **English, Arabic, Hebrew — all three, UI and CV parsing,** with RTL. | Nour, Faisal |
| D-9 | Who updates application status? | **The candidate self-reports.** HL admin can override. Referrers are not involved. | Nour |
| D-10 | Job scraping? | **Phase 2,** pending a legal check on sources. | Nour, Almaza |
| D-11 | Interview scheduling? | **Yes for HL's one-on-one.** Company interviews happen off-platform; the candidate reports them as status. | Nour, Almaza |
| D-12 | Company records (mini-CRM)? | **Not in this version.** | Nour |
| D-13 | Nudge cadence for self-reported applications | **Email at 7 days without update, HL flagged at 14, auto-stale at 30.** Admin-adjustable. | Nour |
| D-14 | Tech stack | **Open.** Leaning Node/React, TypeScript, Postgres. Team to confirm. | — |

## 1. Problem

HasoubLabs helps community candidates get placed into tech jobs. The help is real and personal: CV coaching, interview preparation, warm referrals through senior engineers in the industry. The problem is that none of it lives in one place.

Today a candidate exists across WhatsApp threads, email, phone calls, and the memory of whichever admin last spoke to them. There is no single record of where a candidate stands, which jobs they applied to, what happened in their interviews, or what Hasoub decided to do next. When Najwa is out, Rinan cannot pick up a candidate cleanly, and vice versa. Nothing is searchable, nothing is countable, and the same CV gets reviewed from scratch more than once.

Hasoub needs one place where every candidate has a living file, admins see and drive the whole journey from first contact to placement, and senior engineers contribute referral opportunities through a controlled channel instead of an ad hoc favor.

## 2. Goals

1. **One file per candidate.** Profile, CVs, one-on-one record, applications, interviews, notes, and full history in one record.
2. **Admins see and control everything.** One shared view; no ownership handoffs; HL can override any status.
3. **Private by design.** HL's notes and internal assessment are never visible to the candidate.
4. **Validate before matching.** A CV is parsed, reviewed by the candidate, and confirmed before it powers search or scoring.
5. **Every conversation in one place.** Candidate ↔ HL and Referrer ↔ HL communication happens in threads inside the platform, with email notifications.
6. **Human decides, always.** The AI scores and explains. A person chooses. No automatic acceptance or rejection.
7. **Involvement ends at placement.**

## 3. Non-goals for this version

- Companies as users; company pages; recruiter accounts; company-side applicant management.
- Any in-platform application handling. The platform never holds an application form or forwards a CV.
- Post-placement follow-up, alumni tracking, retention metrics.
- Automatic job scraping (Phase 2).
- Company records / CRM.
- Calendar sync (Google/Outlook), automatic video-room creation.
- Native mobile apps. Responsive web with RTL.
- Payroll, contracts, employer-of-record.

## 4. Users and roles

| Role | Who | How they get in |
|---|---|---|
| **HL Admin** | Hasoub staff (Najwa, Rinan today) | Created by another admin; seed account at setup |
| **Candidate** | Community member seeking a tech job | Self-registers → HL reviews → HL schedules one-on-one → HL approves or declines |
| **Referrer** | Senior engineer at any company willing to refer candidates internally | Self-registers → HL verifies and approves |

### 4.1 Permission matrix

| Capability | Admin | Candidate | Referrer |
|---|---|---|---|
| Approve/decline candidates and referrers | ✔ | | |
| See a candidate's private file and notes | ✔ | | |
| Browse and search candidates | ✔ | | |
| See ranked candidates per job (with bands) | ✔ | | |
| Post / edit / close jobs | ✔ (any) | | ✔ (own referral jobs) |
| Browse jobs, see own score per job | | ✔ | |
| Mark "I submitted" and update own application status | | ✔ | |
| Override any application or candidate status | ✔ | | |
| CV guidance and tips | | ✔ | |
| See count of candidates who used their referral link | | | ✔ |
| Start a thread with a candidate | ✔ | | |
| Start a thread with HL | | ✔ | ✔ |
| Read every thread | ✔ | | |
| Schedule one-on-one | ✔ | Accept or propose slots | |
| Analytics | ✔ | Own activity | Own referral counts |

The referrer deliberately has no access to the candidate pool. Their whole contribution is the referral job. This keeps candidate data inside Hasoub's control and matches the interview intent.

## 5. The candidate file

The core object. Everything else exists to fill it or act on it.

Contents:
- **Profile** — structured: name, contact, location, languages, education, experience, skills, career goals, preferences.
- **CVs** — original uploaded file(s), stored as source of truth, plus the confirmed parsed version.
- **One-on-one record** — date, admin, write-up. Internal.
- **Applications** — every job the candidate marked as submitted, with self-reported stage history.
- **Admin notes** — two kinds (5.3).
- **Threads** — every conversation the candidate has had with HL.
- **Timeline** — automatic, append-only, chronological log of everything that happened, with actor and timestamp.

### 5.1 Visibility rule (non-negotiable)

The candidate sees their own profile, CVs, scores, guidance, applications, and threads. The candidate never sees admin notes, the one-on-one write-up, or internal assessment. Enforced server-side.

### 5.2 Candidate lifecycle

```
Registered → Under Review → One-on-one Scheduled → Approved / Active → Placed
                 ↓                   ↓
              Declined            Declined
```

- **Registered:** account created, basic info + CV uploaded. Cannot browse jobs.
- **Under Review:** in the admin queue. Admin declines or schedules the one-on-one.
- **One-on-one Scheduled:** booked via the scheduling flow (Section 9). Admin records outcome after.
- **Approved / Active:** full access. "Active" = at least one open application.
- **Placed:** any application reaches Hired. Out of the active pipeline; file stays. Admin can reverse.
- **Declined:** sees HL's message; cannot browse. May re-register after the cooling period (default 6 months; admin can shorten).

### 5.3 Two kinds of admin note

- **AI-usable internal note** — private from the candidate; matching and search may use it ("strong on backend, nervous in interviews").
- **Human-only note** — private from the candidate and excluded from every AI input and retrieval path by architecture, not by prompt wording.

## 6. CV submission and validation

1. Candidate uploads PDF or DOCX, in **English, Arabic, or Hebrew**, including mixed documents. File stored unchanged.
2. AI parses into the structured profile with a confidence signal per field and a pointer to where in the CV each fact came from.
3. **Validation:** candidate reviews, corrects, completes, then confirms. Nothing enters search or scoring until confirmed.
4. Admins can flag a field for correction; corrections are logged.

**Truthfulness rule:** the AI may reorder, reword, and emphasize facts present in the CV or confirmed profile. It never invents a skill, employer, date, number, or qualification. If a job needs a skill the candidate lacks, the system reports the gap; it does not add the skill.

**Phase 2:** multiple CV versions generated from the confirmed profile, tailored per job family.

## 7. Jobs

A job holds: title, company name (text), location / remote, employment type, seniority, description, required skills (structured), nice-to-have skills, optional salary range, status (Open / Paused / Closed), **application link** (required), source (HL-posted or referral), posted-by, expiry date.

Two sources in this version:
- **HL-posted:** admin enters the job with the company's application URL.
- **Referral job:** a referrer posts the job with their personal referral link. Marked visibly as "Referral available" to candidates.

Both are external. There is no on-platform application form.

**Phase 2:** scraped jobs with HL review queue, deduplication, and staleness checks.

## 8. Applications — the external flow

```
Interested → Submitted → Interviewing → Offer → Hired
                ↓             ↓          ↓
             Rejected      Rejected   Declined-by-candidate
             Withdrawn (candidate, before Hired)
             Stale (system, see 8.2)
```

1. Candidate opens a job, sees their suitability score and band, and can apply at any score.
2. Clicking **Apply** opens the external link in a new tab and records **Interested** on the candidate file.
3. Candidate completes the application on the company's page, returns, and clicks **"I submitted my application"** → **Submitted**.
4. From then on the candidate self-reports each stage. HL can override any stage; every change is logged with actor.
5. One application per candidate per job while the job is open. A closed job re-posted is a new job.

### 8.1 Referral count

Each Referral job shows its referrer the number of candidates who reached Submitted through it. Nothing else.

### 8.2 Nudges and staleness

Self-reporting carries the system, so the nudge rule is aggressive by default and admin-adjustable:
- **7 days** with no update after Submitted → email nudge to the candidate.
- **14 days** → candidate appears in the admin's "Needs attention" list.
- **30 days** → application auto-marked **Stale**. Visible to HL, excluded from active counts. Candidate can reactivate by updating the status.

## 9. One-on-one scheduling

Used only for HL's mandatory one-on-one (company interviews happen off-platform).

- Admin proposes 2–5 slots and a format (video link / phone / in person + address).
- Candidate picks one or proposes alternatives; one round of counter-proposal before it falls back to the thread.
- On confirmation: both get an email with an .ics file; candidate moves to **One-on-one Scheduled**.
- Reminder email 24h before. Either side can reschedule or cancel; both notified.
- After the session, admin records the outcome (approve / decline) and the write-up on the candidate file.

## 10. Chat — threads on objects

Every thread is attached to something: a candidate file, a job, or a referral job. There is no free-standing inbox.

- **Candidate ↔ HL:** always available from the candidate's own file. HL can start a thread from any candidate file.
- **Referrer ↔ HL:** always available, attached to the referrer's job or account.
- **Candidate ↔ Referrer:** not in this version. Referrers are not to be bothered; questions about a referral go to HL.
- HL admins see every thread and can post into any of them, labeled as HL.
- Every message triggers an email notification (batched: immediate for the first message in a thread, then a 30-minute digest).
- Threads appear on the candidate timeline.

## 11. Matching and scoring

| Feature | Input | Output | Who sees it |
|---|---|---|---|
| **Suitability score** | Confirmed profile + job's structured requirements | 0–100, band label, short plain-language reason, strengths, gap list with severity ("required: Docker — not found"), and what is uncertain | Candidate: own score per job. Admin: ranked candidates per job. |
| **CV guidance** | Confirmed profile + original text | Prioritized concrete improvements; optionally tailored to a specific job | Candidate only |
| **Admin search** | Filters (skills, education, location, stage, availability) + natural-language query | Ranked candidates with explanation. Human-only notes never enter this. | Admin only |

**Bands (D-4):** Recommended 70+, Possible fit 50–69, Stretch under 50. Bands are labels and default sort order. If an admin acts on a candidate below 70 (e.g. flags them as recommended for a job), they see a soft "below threshold" confirmation and the override is logged. Candidates apply at any score with no warning.

Principles: explain every score; a score is a sort order and coaching tool, not a gate; no automatic rejection; junior-friendly matching that credits academic and project evidence rather than penalizing missing professional years.

## 12. Admin workspace

What Najwa and Rinan open every morning. Must be faster than scrolling WhatsApp.

**Home dashboard**
- **Queues:** new candidates to review; referrers awaiting approval; one-on-ones awaiting a write-up.
- **Needs attention:** applications with no update in 14+ days; candidates with no activity in 14+ days; open jobs with zero Interested after 7 days; jobs expiring this week.
- **Today:** one-on-ones scheduled today.

**Candidate pipeline:** board or table by lifecycle stage. Click into a candidate for the full file.

**Jobs view:** all jobs, source, Interested/Submitted counts, referrer, expiry.

**Analytics (minimal):** candidates by stage, applications by status, placements per month, median time from Approved to Placed, referral jobs by Submitted count. CSV export. Anything richer is Phase 2.

## 13. Open items

| # | Item | Owner |
|---|---|---|
| 1 | Tech stack (Node/React/TypeScript/Postgres proposed) | Team |
| 2 | Code delivery timeline (none set yet) | Team + HL |
| 3 | Mapping onto the Hasoub 12-question PRD template for submission | Assign |
| 4 | Legal check on scraping sources before Phase 2 | Assign |
| 5 | Confirm with client: three languages at launch is what they want, or Arabic first | Client |

**Addendum (2026-11-28, `public-job-board`, approved by Tasnem):** open jobs are public:
title, company, location, seniority, closing date and a "Referral available" marker,
never the referrer or the referral link. Applying and referrals still need an approved
Candidate, and applications still happen on the company's site. A Candidate who is not
yet approved and has confirmed their CV sees their own match bands. This amends §5.2
("Registered Candidates cannot browse").

## 14. Phasing

**Version 1 (this document)**
- Three roles and gating flows
- Candidate file with two-tier notes, timeline, visibility rule
- CV upload, parsing, validation, three languages
- Jobs (HL-posted and referral) with external links; the external application flow; nudges and staleness
- Suitability score with bands, CV guidance, admin search
- One-on-one scheduling with .ics and reminders
- Threads on objects with email notifications
- Admin dashboard, pipeline, jobs view, minimal analytics

**Phase 2**
- Job scraping with review queue and dedup
- Multiple CV versions; interview-prep content per job
- Company records (mini-CRM); possibly a company portal
- Calendar sync
- Richer analytics and exports
- Candidate ↔ Referrer threads if HL wants them

## 15. Non-functional requirements

- **Auth:** email + password with verification; RBAC enforced server-side; password reset by email.
- **Privacy:** candidate data visible only to approved accounts in their role; audit log of who viewed which file; deletion on candidate request; admin file never exposed to the candidate.
- **Localization:** English, Arabic, Hebrew UI with RTL; CV parsing in all three including mixed documents.
- **Files:** PDF/DOCX up to 10 MB; virus scan on upload; original stored, parsed text indexed.
- **Reliability:** daily backups, error monitoring, uptime alerts. This is HL's operational tool, not a demo.
- **AI cost control:** parsing and scoring run on upload, on confirm, and on job edit; cached; never recomputed per page view.

## 16. Success metrics — first three months of HL use

- Every active candidate has a status in the platform; no candidate lives only in someone's WhatsApp.
- Median time from registration to HL decision ≤ 7 days.
- Every approved candidate has a completed one-on-one record.
- ≥ 80% of Submitted applications have a status update within 14 days without HL chasing.
- Every placement HL makes is recorded in the platform.
- Najwa and Rinan report the morning dashboard replaced their manual status checks.

## 17. Acceptance scenarios

- **A1** A candidate registers and uploads an Arabic CV. The parsed profile appears for review; after confirmation, the admin sees them in the review queue. Before confirmation, they do not appear in search.
- **A2** An admin schedules a one-on-one; the candidate picks a slot; both receive .ics emails; the admin records "Approved" afterward and the candidate can now browse jobs.
- **A3** A referrer posts a job with a referral link. A candidate with a Stretch score applies anyway, marks Submitted, and the referrer's count increments by one. The referrer sees nothing about who the candidate is.
- **A4** A candidate marks Submitted and goes quiet. At day 7 they get an email; at day 14 they appear in Needs attention; at day 30 the application is Stale. They update to Interviewing and it reactivates.
- **A5** An admin writes a human-only note. An admin natural-language search that would match that note's content returns nothing based on it.
- **A6** A candidate opens their own file. No admin notes, no one-on-one write-up, no internal assessment are present in the response payload.
- **A7** An admin marks a below-70 candidate as recommended for a job; a confirmation appears; the override is logged with the admin's name.
- **A8** HL opens a thread on a candidate file; the candidate receives an email; the reply appears on the candidate's timeline.

## 18. Glossary

- **HL** — HasoubLabs.
- **Candidate file** — the single record holding everything about one candidate.
- **Referral job** — a job posted by a referrer with their personal referral link.
- **Submitted** — candidate confirms they completed the external application.
- **Stale** — a self-reported application with no update for 30 days.
- **Band** — Recommended / Possible fit / Stretch, derived from the suitability score.
- **Placed** — Hired on any application; end of HL's involvement.
