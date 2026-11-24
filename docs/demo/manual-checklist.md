# Manual demo checklist

Run on a clean local checkout with the Demo_Dataset (README, "Run the full
local demo"; accounts in `demo-script.md`). Record the result of every step.
Each language must be exercised on at least one page per Role (steps marked
**[lang]**).

- Tester: ____________________
- Date: ____________________
- Commit: ____________________

## Candidate journey (demo.candidate.5@example.org)

| # | Step | Expected result | Pass / Fail |
|---|------|-----------------|-------------|
| 1 | Open http://localhost:5173 while signed out | Start page with the platform name, purpose sentence, "Create an account" and "Sign in" | |
| 2 | Sign in as demo.candidate.5@example.org | Home shows status "Approved" and the next step "Browse jobs" | |
| 3 | **[lang]** Switch to العربية | Every string is Arabic; navigation on the right; page right-to-left | |
| 4 | Reload the page | Arabic is kept | |
| 5 | **[lang]** Switch to עברית, open Jobs | Hebrew, right-to-left; both demo jobs listed | |
| 6 | Switch to English, open "Backend Engineer (Python) - demo" | Breadcrumb "Open jobs"; action card shows "Interested" | |
| 7 | Open My applications | One Interested, one Submitted application | |
| 8 | Open My matches | Both jobs with score and band; CV tips below | |
| 9 | Open Threads, then the welcome thread; send a reply | The reply appears in the thread | |
| 10 | Account menu → Sign out | Sign-in screen; going back to /home asks to sign in | |

## HL_Admin journey (demo.admin@example.org)

| # | Step | Expected result | Pass / Fail |
|---|------|-----------------|-------------|
| 1 | Sign in as demo.admin@example.org | Admin home: 2 new registrations, 1 referrer awaiting approval, 0 meetings awaiting write-up; badge "2" on New registrations | |
| 2 | Open New registrations, "Move to review" on one row | Confirmation naming the candidate with a link to the review queue; row gone; badge "1" | |
| 3 | Open Review queue | The moved candidate and Omar Khalil, each with a status badge | |
| 4 | Open Candidates, filter "Approved" | Only لينا منصور and ريم خوري; "Clear filters" works after a search with no results | |
| 5 | Open her record | Status, profile, job scores, scheduling panel; links to file, scheduling, thread | |
| 6 | Follow "Candidate thread" | Candidate file opens on the Threads tab | |
| 7 | Open Scheduling | Both upcoming meetings with names and "Confirmed"; "Show 7 more days" adds days | |
| 8 | **[lang]** Switch to العربية on Scheduling, then עברית | Tables mirror; names and times readable | |
| 9 | Open Jobs → demo job → Ranking | Ranking lists ريم خوري with Recommended and لينا منصور with Possible fit | |
| 10 | Open Referrers, approve Tamar Golan | She leaves the queue; admin home count drops to 0 | |

## Referrer journey (demo.referrer.1@example.org, then demo.referrer.2)

| # | Step | Expected result | Pass / Fail |
|---|------|-----------------|-------------|
| 1 | Sign in as demo.referrer.1@example.org | Home shows status "Approved" and "Open my referral jobs" | |
| 2 | Open My referral jobs | The demo referral job with its referral count | |
| 3 | "Post a job", submit with one empty required field | Inline error on the field; nothing is created | |
| 4 | Fill in and submit | Back on the list with the new job | |
| 5 | **[lang]** Switch to עברית, then العربية, on My referral jobs | Right-to-left; job titles readable | |
| 6 | Open Threads, start a thread with HL | Thread opens with your message | |
| 7 | Sign out, sign in as demo.referrer.2@example.org | My referral jobs is marked "Available once HL approves your account" | |
| 8 | Open My referral jobs | Page explains that approval is pending; no posting control | |

## Self-service screens

| # | Step | Expected result | Pass / Fail |
|---|------|-----------------|-------------|
| 1 | Register a new Candidate with a 5-character password | The unmet password rule is named; nothing sent | |
| 2 | Register with a valid password | Confirmation names the address; resend works once per click | |
| 3 | Open the verification link from the identity-service log (or Mailpit) | "Your email address is verified" with a sign-in link | |
| 4 | Forgot password with the same address | Neutral acknowledgement; reset link in the log; new password works | |

Overall result (pass only if every step passed): ____________________
