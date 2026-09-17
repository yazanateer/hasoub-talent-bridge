# Roadmap — proposed spec slicing

A proposal for how Version 1 of the PRD (`prd-v0.2.md`) breaks into specs,
in dependency order. Each row becomes a folder in `.kiro/specs/<name>/` when
someone starts it. Argue about the slicing here, in a PR, before starting a
spec; once a spec exists, its documents are the source of truth.

Status values: `not started` · `requirements` · `design` · `tasks` ·
`in progress` · `done`.

| # | Spec | Covers (PRD) | Depends on | Status |
|---|------|--------------|------------|--------|
| 1 | `infra-baseline` | §15 reliability; tech-stack AWS section. Terraform: RDS + pgvector, ECS service for API, S3 + CloudFront for SPA, Cognito user pool, S3 bucket for CVs, SQS queue, SSM params, CloudWatch, GitHub Actions deploy. Dev environment only. | – | not started |
| 2 | `auth-and-roles` | §4, §4.1, §15 auth. Cognito email + password with verification, three groups, RBAC dependency on the API, seed admin, password reset, Amplify UI on the frontend. | 1 (user pool) | not started |
| 3 | `candidate-registration-and-review` | §4, §5.2. Registration form, candidate lifecycle state machine, timeline (append-only), admin review queue, decline with message, cooling period and re-registration. | 2 | not started |
| 4 | `transactional-email` | §10 notifications, §9 emails. Sending via SES, templates in three languages, a digest/batching primitive (immediate first message, then 30-min digest), user frequency settings. | 1 | not started |
| 5 | `cv-upload-and-parsing` | §6, §15 files. Presigned S3 upload, size/type limits, virus scan, text extraction (pypdfium2 / python-docx / Tesseract), Bedrock structured parse with per-field confidence and provenance, candidate validation UI, confirm gate. First consumer of the SQS worker, so it also introduces `app/worker/`. | 2, 3 | not started |
| 6 | `one-on-one-scheduling` | §9. Slot proposal (2–5), one counter-proposal round, .ics emails, 24 h reminder, reschedule/cancel, outcome write-up, lifecycle transitions. | 3, 4 | not started |
| 7 | `candidate-file-and-admin-notes` | §5, §5.1, §5.3, §15 privacy. Full file view for admins, two-tier notes, self view for candidates with the visibility rule enforced server-side, view audit log, data deletion on request. | 3, 5 | not started |
| 8 | `referrers-and-jobs` | §4 referrer, §7. Referrer registration and approval, job model, HL-posted jobs, referral jobs with link, expiry, status, admin jobs view, candidate job browsing. | 2 | not started |
| 9 | `applications-external-flow` | §8, §8.1, §8.2. Apply opens external link and records Interested, "I submitted", self-reported stages, admin override, one application per candidate per open job, nudges at 7/14/30 days (scheduled worker job), stale and reactivation, Placed on Hired, referral counts. | 4, 5 worker, 8 | not started |
| 10 | `threads` | §10. Threads attached to candidate files and jobs, Candidate↔HL and Referrer↔HL, HL visibility and labelled posts, email notifications with batching, timeline entries. | 4, 7, 8 | not started |
| 11 | `matching-and-scoring` | §11, invariants. Embeddings in pgvector, suitability score with bands, explanation, strengths, gaps with severity, uncertainty; CV guidance; admin search (filters + natural language) that provably excludes human-only notes; caching rules; below-70 override confirmation and log. | 5, 7, 8 | not started |
| 12 | `admin-dashboard-and-analytics` | §12. Home queues, needs-attention rules, today, pipeline board/table, minimal analytics, CSV export. | 3, 6, 8, 9 | not started |

## Cross-cutting, not separate specs

- **i18n and RTL** — every spec ships its strings in EN/AR/HE and is checked
  in RTL. A final `localisation-qa` spec may be added before launch.
- **Timeline** — introduced in spec 3; every later spec adds its own entries.
- **Audit and logging** — same; each spec logs its transitions with actor.
- **Observability** (CloudWatch, Sentry) — wired in spec 1; each spec adds
  what it needs.

## Suggested first sprint

Specs 1 and 2 can run in parallel with a stub: the auth spec can be designed
against a Cognito pool created by hand, then the infra spec codifies it.
Spec 3 is the first thing HL can see, so it is the target for the first demo.

## Phase 2 (not sliced)

Job scraping with review queue; multiple CV versions and interview prep;
company records and maybe a portal; calendar sync; richer analytics;
candidate↔referrer threads.
