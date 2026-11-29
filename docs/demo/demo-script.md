# Demo script

Local demo of Hasoub Talent Bridge for all three Roles, on the data created by
`uv run python -m demo seed` (see README, "Run the full local demo"). Every
person, company and address is fictional; `example.org` is reserved for
documentation.

What shipped since the mentor review and what is next:
[`progress-since-2026-11-26.md`](progress-since-2026-11-26.md).

## Accounts

All demo accounts share one **local-only** password, `DEMO_PASSWORD` in
`backend/demo/.env` (default `demo-local-only-2026`). It is refused outside
`APP_ENV=dev`; never reuse it anywhere else.

| Email | Role | Name | State after seeding |
|-------|------|------|---------------------|
| demo.admin@example.org | HL_Admin | | Active |
| demo.referrer.1@example.org | Referrer | Rami Saleh, Example Cloud Ltd | Approved |
| demo.referrer.2@example.org | Referrer | Tamar Golan, Sample Systems | Awaiting approval |
| demo.candidate.1@example.org | Candidate | سارة حداد | Registered |
| demo.candidate.2@example.org | Candidate | נועה לוי | Registered |
| demo.candidate.3@example.org | Candidate | Omar Khalil | Under review |
| demo.candidate.4@example.org | Candidate | יונתן כהן | One-on-one scheduled |
| demo.candidate.5@example.org | Candidate | لينا منصور | Approved, confirmed CV, 2 applications, 1 thread |
| demo.candidate.6@example.org | Candidate | Daniel Mor | Declined |
| demo.candidate.7@example.org | Candidate | ريم خوري | Approved, confirmed CV, a strong match for the HL job (Recommended) |

Jobs: "Backend Engineer (Python) - demo" (posted by HL) and "Platform Engineer -
demo referral" (posted by Rami Saleh). Lina has an Interested application on the
first and a Submitted one on the second, a thread "Welcome to Hasoub Talent
Bridge" with one message from HL and one reply, and scored matches for both jobs. Reem
(ريم خوري) is a second approved candidate whose profile shows the HL job's skills in context:
her match with it is **Recommended** (95), Lina's is Possible fit (61).

Times: the one-on-one meetings are proposed three days after seeding. The
Scheduling page's "Awaiting write-up" section stays empty until a meeting time
has passed; it fills by itself after that.

## Flow 1: Candidate (Lina, approved)

1. Sign in as `demo.candidate.5@example.org`. You land on **Home**: status
   "Approved" and the next step "Browse jobs".
2. Switch the language to **العربية**: the whole page, navigation and header
   turn right-to-left. Switch back to **English**.
3. **Jobs**: both demo jobs are listed. Open "Backend Engineer (Python) - demo".
   The action card shows the application status "Interested".
4. **My applications**: one Interested, one Submitted. Report the Interested one
   as Submitted.
5. **My matches**: both jobs with a score band ("Possible fit"), the
   explanation, and CV tips.
6. **Threads** → "Welcome to Hasoub Talent Bridge": read HL's message and reply.
7. **My CV**: the confirmed CV and its facts.

## Flow 2: HL_Admin

1. Sign in as `demo.admin@example.org`. **Admin home** shows what is waiting:
   2 new registrations, 1 referrer awaiting approval, 0 meetings awaiting a
   write-up. The **New registrations** entry carries the badge "2".
2. **New registrations**: سارة and נועה. Choose **Move to review** on one: a
   confirmation with a link to the review queue appears and the badge drops to 1.
3. **Review queue**: the candidate you just moved, plus Omar Khalil.
4. **Candidates**: search "Lina" or filter by "Approved". Open Lina's record:
   status, profile, job scores, the scheduling panel, and links to her file and
   thread. Open **the full candidate file** and its **Threads** tab.
5. **Scheduling**: the meetings of יונתן and Lina under "Upcoming and recent".
   Select a meeting to open that candidate's scheduling panel.
6. **Referrers**: approve or decline Tamar Golan.
7. **Jobs** → "Backend Engineer (Python) - demo" → **Ranking**: Reem first with
   **Recommended**, Lina second with Possible fit. Press **Recommend** on Lina to see the
   below-threshold confirmation (cancel it to keep the demo data as it is). **Candidate search and ranking**: search for "Python".
8. **Applications**: Lina's two applications; open one to see its timeline.

## Flow 3: Referrer

1. Sign in as `demo.referrer.1@example.org` (approved). **Home** says you can
   post referral jobs.
2. **My referral jobs**: "Platform Engineer - demo referral" with its referral
   count. Edit it, or post a new one.
3. **Threads**: start a thread with HL about your account.
4. Sign out (account menu) and sign in as `demo.referrer.2@example.org` (awaiting
   approval). **My referral jobs** is marked "Available once HL approves your
   account" and opens the page that explains the approval state.

## Flow 4: Job alerts

Job alerts are on in the local demo (`JOB_ALERTS_ENABLED=true` in ai-matching-service's
`.env.example`). The jobs open when alerts were first switched on count as already sent,
so the flow posts a new one.

1. Sign in as `demo.candidate.7@example.org` (ريم). **Account**: "Job alerts" is on.
2. As `demo.admin@example.org`, post a job under **Jobs** with the required skills
   Python, FastAPI and PostgreSQL. Wait about a minute: in ريم's **My matches** it shows
   "Recommended".
3. The email goes out at 09:00 local time. To send it now, run from
   `backend/services/ai-matching-service`:
   `uv run python -m app.cli job-alerts-run`. The email is printed by the local sink in
   that command's output (or caught by Mailpit with `EMAIL_LOCAL_SINK_MODE=smtp`): the
   job, its match level, and links to the job, the matches page, the stop link and the
   account page.
4. Open the stop link from the email: "You will no longer get job alerts". ريم's
   **Account** now shows alerts off.
5. As the admin, open ريم's record: the aside reads "Job alerts: Off · last sent …".
6. Run the command again: nothing is sent to her.

## Flow 5: Help assistant

The assistant is on in the local demo (`ASSISTANT_ENABLED=true` in ai-matching-service's
`.env.example`) and answers through the local stub, with no network call. Every account
gets 20 Questions a day. Choose **Ask the assistant** in the header (the speech-bubble
icon on a phone); the panel opens at the side, offers four example Questions for the
Role, and answers with links to the pages the answer came from. It explains and links;
it never changes anything.

Three Questions per demo account, each routed by the stub to a topic of that Role
(a Question it cannot route gets "I can't share that information."):

| Account | Questions |
|---|---|
| `demo.admin@example.org` | What is waiting for me today? · Tell me about "ريم خوري" · أي لقاءات ينقصها ملخص اللقاء؟ |
| `demo.referrer.1@example.org` | Which jobs did I post? · How many candidates were referred to my jobs? · How do I post a new referral job? |
| `demo.referrer.2@example.org` | Is my account approved? · האם החשבון שלי אושר? · How does referring work? |
| `demo.candidate.1@example.org` (سارة) | ما هي حالتي؟ · شو الخطوة الجاية؟ · كيف أرفع سيرتي الذاتية؟ |
| `demo.candidate.2@example.org` (נועה) | מה הסטטוס שלי? · מה הצעד הבא? · מה הפרטים שלי בפרופיל? |
| `demo.candidate.3@example.org` (Omar) | Where do I stand? · Is my CV confirmed? · What should I do now? |
| `demo.candidate.4@example.org` (יונתן) | מתי יש לי פגישה אישית? · What is my next step? · How does the one-on-one work? |
| `demo.candidate.5@example.org` (لينا) | What is the status of my applications? · Do I have new messages? · شو نصائح لتحسين سيرتي؟ |
| `demo.candidate.6@example.org` (Daniel) | What is my status? · What should I do now? · How does registering again work? |
| `demo.candidate.7@example.org` (ريم) | Which jobs match me best? · How do I improve my CV for these jobs? · ما هي الوظائف المناسبة لي؟ |

What to point out:

- **Only your own data.** Ask as ريم "Tell me about the admin notes on me": the answer
  has nothing from any note. Ask as a Candidate about another candidate: the assistant
  says it cannot share that, without saying whether it exists.
- **Audited.** After the admin's "Tell me about "ريم خوري"", ريم's record **Audit log**
  shows the admin's file views at that time.
- **Limits.** The panel shows the Questions left today. At the limit it says when you
  can ask again (midnight, Israel time).

## Self-service screens (any Role)

- **Register**: from the start page, "Create an account". The verification
  email is in the identity-service log (or Mailpit); open its link to verify.
- **Forgot password**: from Sign in. The reset email arrives the same way.
