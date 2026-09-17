---
inclusion: always
---

# Product — Hasoub Talent Bridge

Distilled from `docs/prd-v0.2.md` (team baseline, 4 Sep 2026). When this file
and the PRD disagree, the PRD wins; fix this file.

## Purpose

HasoubLabs (HL) helps community candidates get placed into tech jobs through
CV coaching, a mandatory one-on-one, and warm referrals from senior engineers.
Today that work lives in WhatsApp, email and individual admins' memory. The
platform gives HL one living file per candidate and one place where admins
see and drive every candidate's journey from registration to placement.

## Users and roles (three, no more)

| Role | Who | Entry |
|------|-----|-------|
| HL Admin | Hasoub staff (Najwa, Rinan) | created by another admin; seed at setup |
| Candidate | community member seeking a tech job | self-registers → HL reviews → one-on-one → approve/decline |
| Referrer | senior engineer willing to refer candidates at their employer | self-registers → HL verifies |

Companies are **not** users. A company is text on a job. Referrers never see
the candidate pool; they post a job with their referral link and see a count.

## Core objects

- **Candidate file**: profile, CVs (original + confirmed parse), one-on-one
  record, applications, admin notes (two tiers), threads, append-only timeline.
- **Job**: HL-posted or referral; always has an external application link.
- **Application**: Interested → Submitted → Interviewing → Offer → Hired, with
  Rejected / Withdrawn / Declined-by-candidate / Stale side states.
  Candidate self-reports; admin can override; every change logged.
- **Thread**: attached to a candidate file or a job. Candidate↔HL and
  Referrer↔HL only. HL reads and can post in every thread.

Candidate lifecycle: Registered → Under Review → One-on-one Scheduled →
Approved/Active → Placed, with Declined from review or one-on-one.
Declined may re-register after a cooling period (default 6 months).

## Invariants (non-negotiable, enforced server-side)

1. The candidate never sees admin notes, the one-on-one write-up, or internal
   assessment.
2. Human-only admin notes are excluded from every AI input and retrieval path
   by architecture, not by prompt wording.
3. A CV parse enters search or scoring only after the candidate confirms it.
4. The AI never invents a skill, employer, date, number or qualification.
5. Scores are bands and sort order, never a gate. Recommended 70+, Possible
   fit 50–69, Stretch under 50. Candidates apply at any score. An admin acting
   on a below-70 candidate gets a soft confirmation; the override is logged.
6. Applications happen on the company's site. The platform never holds an
   application form or forwards a CV.
7. Every state transition is logged with actor and timestamp.

## Version 1 scope

Three roles and gating flows · candidate file with two-tier notes and
timeline · CV upload, parsing and validation in English, Arabic, Hebrew ·
jobs (HL-posted and referral) with external links · external application
flow with nudges (7 d email, 14 d admin flag, 30 d stale) · suitability
score with bands, CV guidance, admin search · one-on-one scheduling with
.ics and reminders · threads with email notifications · admin dashboard,
pipeline, jobs view, minimal analytics · EN/AR/HE UI with RTL.

## Not in version 1

Company accounts or portal · in-platform applications · job scraping ·
company CRM · calendar sync · native mobile · post-placement tracking ·
candidate↔referrer threads.

## Success (first three months)

Every active candidate has a status in the platform; registration-to-decision
≤ 7 days; every approved candidate has a one-on-one record; ≥ 80 % of
Submitted applications updated within 14 days without chasing; admins say the
dashboard replaced their manual checks.

## Open items (PRD §13)

Delivery timeline; mapping onto Hasoub's 12-question PRD template; legal check
on scraping sources (Phase 2); confirm three languages at launch vs Arabic
first.
