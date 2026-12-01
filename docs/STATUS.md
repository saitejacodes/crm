# Status and what I need from Teja

- **Updated:** 1 Dec 2026
- **Branch:** `claude/repo-review-63ec0c` (pushed to GitHub)
- **Plan:** `docs/PRODUCTION_PLAN.md`
- **Audit:** `docs/AUDIT.md`

| Prompt | State | Commit |
|---|---|---|
| 0. Audit | Done | `0c9e6d0`, `72bd023` |
| 1. Foundations | Done | `1f655af` |
| 2. Existing members + machine | Done, checker fixes in | `47e6257`, `b0dc7ae`, `d792852`, `ad67aca` |
| 3. QR add member with approval | Done, checker fixes in | `24916f1`, `53bf8e2`, `1c24f87` |
| 4. Renewals, receipts, money | Done, checker fixes in | `b20f7d2`, `85298e4`, `1c01249` |
| 5. Simpler dashboard | Done, checker fixes in | `d7e9972`, `54118b9` |
| 6. WhatsApp | Done, checker fixes in | `50072ea`, `7ffdc93` |
| 7. Login | Done, checker fixes in | `f0f2157`, `18d9d3f` |
| 8. Machine hardening | Done, checker fixes in | `1fc061e`, `4298b7b` |
| 9. Hosting prep | Done, checker fixes in | `13cb3bc` |
| 10. Final check | Done, checker fixes in | `e6a57e4` |

Working mode: a planner agent writes each prompt's brief from the plan, I build and test it, a checker agent reviews it against Rules 1–10. **Owner only**: staff, trainer and member-app items are listed under "Skipped (not owner)". Questions are collected at the end of this file.

---

## Final report (Prompt 10)

### Where it stands
The owner dashboard is built and tested, but **not live**: nothing is deployed, and it has never talked to the
real machine. Going live needs your answers (below), then [GO_LIVE.md](GO_LIVE.md) step by step.

**Done:**
- **0** Audit of the old code.
- **1** Safe database changes (migrations), gym-day dates, safe settings.
- **2** Bringing in the paper register and the people already on the machine.
- **3** New members by QR form, approved by the owner.
- **4** Renewals, receipts, undo within 24 hours, money totals and Excel.
- **5** Today: one screen for the day.
- **6** WhatsApp reminders and the reminder round (sent by hand).
- **7** Safer sign-in, devices list, recovery code.
- **8** The machine: refused changes, retries, Test one member, debug log.
- **9** Neon + Vercel setup, backups, DEPLOY.md.
- **10** This check, OWNER_GUIDE.md, GO_LIVE.md.

**Left before go-live:**
- Your answers to questions 1 (register), 2 (machine model), 3 (prices), 4 (address and phones) and 87–93.
- A Preview deploy, and the rehearsal with real phones (GO_LIVE.md).
- The 15-minute check on the real machine (MACHINE.md), and confirming its error codes.

### What was checked in Prompt 10
- **Tests:** the full suite on SQLite and Postgres; the frontend type check and build; the demo build.
- **Lint and audits:**
  - ruff for real errors: 4 unused imports removed. The SQL it flags is built only from fixed table names.
  - `pip-audit`: no known problems.
  - `npm audit`: 0 problems.
  - eslint isn't set up (question 94).
- **Who can call what:** 110 API routes:
  - 44 owner only, 31 owner and desk, 8 also trainers, 9 member app (off), 9 any signed-in user, 9 public (sign-in, health, the join form, the hourly check).
  - New tests: every route that needs a sign-in refuses without one (the member-app routes tested with the member app on), and trainers can't reach desk routes.
- **Security:**
  - No raw HTML from user data; no SQL from user input.
  - CSV downloads defuse formulas (`=`, `+`, `-`, `@`).
  - Join links are long random tokens, stored hashed, valid about 20 minutes, with limits per network.
  - The sign-in cookie is HttpOnly, SameSite and Secure.
  - No secrets in the repository or the web bundle.
  - **Added:** security headers on Vercel and Caddy:
    - a strict Content-Security-Policy: only our own site, no framing;
    - Permissions-Policy;
    - `no-store` on `/api`.
  - The built demo was clicked through with them on: no violations on Today, Members, Payments, Machine, the QR sheet or the join form.
- **Data safety:**
  - Members and payments are never deleted, only marked left, merged or undone.
  - The only machine removal is the Rule 3 one, checked again just before it is sent.
  - Migrations go up, down and up in the tests; 0003, 0004, 0006 and 0008 refuse to go down when that would lose data, on purpose.
  - The backup and restore drill was run on a local Postgres 17 (Prompt 9).
- **Rehearsal (local, not on real phones):**
  - A messy 100-row register: Telugu and Hindi names, shared family phones, `31-02-2026`, `2026/13/01`, a missing name, `=SUM(…)`, "free" as an amount, duplicate machine IDs. Every bad row is named with its reason. The owner either fixes them, or saves the good rows and brings the red ones in later.
  - **Changed:** a birth year alone ("1990") no longer blocks the row. It goes into the member's notes ("Born 1990 (from the register)") with a warning. Nothing in the app reads the date of birth yet, and the demo's import never checked it.
  - 150 members imported cleanly. Today, Members, Payments, the reminder round and the machine check each answer in about 16 ms on SQLite and on Postgres.
  - At phone width (360px): add, approve, renew, remind and Machine are each 1 tap from Today, and today's money shows on Today.
  - Renewals, custom price, undo and the reminder round are covered by their own tests (test_money, test_whatsapp).
- **New docs:** [OWNER_GUIDE.md](OWNER_GUIDE.md) (one page, English, with 7 demo screenshots; Telugu is question 96) and [GO_LIVE.md](GO_LIVE.md).

### Checker fixes (after the review)
- Wrong question numbers fixed: before go-live you need questions 1–4 and 87–93 (I had written 9 for the address; it is 4).
- The import doesn't block on red rows: the owner can save the good rows and bring the red ones in later. GO_LIVE.md and this report said otherwise.
- The sign-in test now runs with the member app on, so the 9 member routes are really checked (401 without a sign-in).
- OWNER_GUIDE.md:
  - Forgot password also needs the mobile number and a new password, and the code works once.
  - Undo: the real button name, "undo the later renewal first", and "Change paid-till date" after 24 hours.
  - Machine offline: people who joined or renewed meanwhile aren't on the machine yet.
  - "Continue from", and the reminders button only shows when someone is due.
- GO_LIVE.md: the "Today on the machine" box only appears when something is wrong; the Go-live checklist opens from the Machine page.
- A birth year alone is kept in the notes instead of dropped.
- A test that the VPS (Caddy) sends the same security policy as Vercel.
- Question 97 now says a report-only week would need an extra endpoint.

### Known limits
- WhatsApp messages are sent by hand; there is no automatic sender (question 63).
- The machine's error-code table comes from the common ADMS documents, not the gym's model (question 77).
- Anyone who knows the machine's serial number could send made-up punches (question 84).
- Five wrong passwords lock that phone number for 15 minutes, so someone could keep the owner locked out (question 73).
- If the machine sends names in GBK and one name in a batch is broken, the whole batch's names can come out wrong.
- Vercel accepts requests up to 4.5 MB (enough for about 1,500 fingerprints in one Read users).
- Vercel's free plan is for non-commercial use.
- Supabase's free plan keeps no backups of its own: the daily GitHub backup is the only copy until Supabase Pro.

### Monthly running cost
- **Trial: ₹0.** Vercel Hobby, Supabase free (always on, so the machine can be connected), GitHub Actions (backups and the hourly check fit in the free minutes), UptimeRobot free. No domain in the free month.
- **Domain:** about ₹800 a year, only for the Cloudflare option (question 88).
- **After the trial**, one of:
  - Vercel Pro (about $20 a month) plus Supabase Pro (see Supabase's pricing page).
  - A VPS with everything on it: about ₹700 a month all in.
- Questions 92–93.

### For the members' app phase (not started)
- Member sign-in, `/api/me`, and paying by UPI in the app with the desk confirming.
- Workout and diet plans; kiosk QR check-in.
- Members choosing their language and stopping reminders.
- An automatic WhatsApp sender (Cloud API).
- Staff and trainer logins, with a password change at first sign-in (question 74).
- An installable app.

---

## Prompt 9 report: ready to go live on Neon + Vercel

Nothing was created, bought, deployed or migrated: no Neon or Vercel account was touched. This prompt prepares the code, the settings and the steps. **`docs/DEPLOY.md`** is the step-by-step for going live.

### What changed
- **Database (Neon):**
  - The app uses Neon's pooled address. Migrations, `manage init` and backups use the direct one (`DATABASE_URL_DIRECT`).
  - On Vercel there is no connection pool in the app (Neon's pooler does it); elsewhere a small one.
  - A sleeping Neon database gets 10 seconds to wake.
  - `postgres://` addresses from Neon or Supabase work as pasted.
- **Refuses to start** with: a pooled address used for migrations, a Neon address without `sslmode=require`, a direct address on Vercel, no proxy header on Vercel, a non-https `PUBLIC_BASE_URL` in production, a machine address like `http://...`, or a short `CRON_SECRET`.
- **One address setting:** `PUBLIC_BASE_URL` sets CORS and the QR join link. Changing the domain later is one setting.
- **Sign-in limits behind Vercel** count each visitor's real address (`TRUSTED_PROXY_HEADER=x-real-ip`). A header is only trusted when named, since anyone can send one.
- **Health check:** `/api/health` checks the database and that it is migrated to this code. "behind" or "not set up" give a 503, so an uptime monitor catches a deploy that skipped the migration.
- **Vercel files:** `vercel.json` (Singapore, `/api` and `/iclock` to one Python function, the rest to the web app), `api/index.py`, `requirements.txt`, `.python-version`, `.vercelignore`.
- **Machine address:** the Machine page shows the address to type into the machine, from `PUBLIC_MACHINE_HOST`. On a live server without it, the page says "Server address not set up yet. Ask Teja." instead of guessing. The three ways to connect an HTTP-only machine are in DEPLOY.md.
- **Hourly check:** `POST /api/cron/sweep`, protected by `CRON_SECRET` (off without it), called hourly by `.github/workflows/cron-sweep.yml`. Sync mode and Rule 3 apply as always.
- **Backups:** `.github/workflows/backup.yml` runs daily at 02:00 IST: `pg_dump`, gzip, encrypted with an `age` public key, kept 30 days. `scripts/restore_drill.sh` restores into an empty test database and refuses production or a database that has tables. `python -m app.manage summary` prints counts and the money total to compare.

### How it was tested
- `tests/test_hosting.py`, 9 tests: settings checks, no pool on Vercel, direct URL for migrations, proxy header, cron secret (404 off, 401 wrong, a sign-in is not the secret), health, join link and machine address from settings, Vercel routes, restore drill refusing production.
- Backup and restore drill on a local Postgres 17: backup, restore into an empty database, counts match. A second restore into the same database is refused, a tiny dump is refused and nothing is kept. `age` was replaced by a pass-through for this test; the real encryption runs on GitHub.
- Full suite on SQLite and Postgres; frontend type check and build; demo build.
- **Not tested:** a real Vercel deploy, Neon, GitHub Actions runs, Cloudflare. Those need the accounts (questions 87–93). DEPLOY.md has a Preview check to do first. Loading the app for a cold start took 0.8 s on a laptop; not measured on Vercel.

### Checker fixes (after the review)
- **Neon's free plan isn't enough once the machine is on** (it polls every 10 s, so the database never sleeps). This is now a warning at the top of DEPLOY.md and question 93.
- The Vercel function leaves out the web app's files, docs and tests (smaller, faster to start), and the project is pinned to "no framework" so Vercel's own detection can't change the routing.
- **A Preview deploy refuses to start on the production database** (`PRODUCTION_DB_HOST`), since Vercel's form ticks every environment by default.
- DEPLOY.md:
  - With Cloudflare, only the machine's `iclock` address goes through it, so sign-in limits still see each visitor.
  - The restore drill uses a new empty database (a Neon branch is a copy).
  - Postgres 17, not 18; the order of first deploy; the port setting; the uptime check every 15 minutes; scheduled workflows start after merging to `main`.
- A failed backup now stops at its own step with its own message.
- The Machine page says so if it can't load the server address, and shows port 8000 on a laptop.
- More tests: health "behind", "ahead", "not set up" and "down"; migrations on the direct address; the Vercel entry file imported for real; the Preview guard.

### Notes
- Vercel's free Hobby plan is for personal, non-commercial use. A paying gym should move to Vercel Pro or the VPS after the trial (question 92).
- Sentry error reports and a weekly members CSV are not built (questions 90, 91).
- Vercel accepts requests up to 4.5 MB. The machine's "Read users" upload for about 100 members is far below that.

---

## Prompt 8 report: the fingerprint machine, ready for the real unit

The machine model number is still missing (question 2). Everything here works without it. Checking against the real model's manual is in `docs/MACHINE.md` (question 77).

### What changed
- **Reading what the machine sends:**
  - Names in GBK (older Chinese firmware) or UTF-8 are both read correctly; before, GBK names came out garbled.
  - A batch of punches the machine sends twice is stored once.
  - A punch at 00:30 counts for that morning in the gym (stored in UTC).
  - Uploads over 10 MB are refused.
- **When the machine refuses a change:**
  - Its code is turned into plain words, for example "The machine is full" or "The machine was busy".
  - A change is sent at most 3 times. Before, an unconfirmed change was re-sent forever and a refused one never. Codes where trying again can't help stop at once.
  - "This person isn't on the machine" counts as done for a removal.
  - A late "done" from the machine is recorded; a late failure doesn't undo anything.
- **Rule 3, checked again at the last moment:** just before a removal is sent, the app checks again:
  - the mode is Full;
  - it holds a fingerprint backup;
  - the plan has really ended;
  - the person is not a machine admin;
  - the ID on the machine is theirs.

  If any of these fails, the removal is not sent.
- **Machine page:**
  - It refreshes itself every 30 seconds while open: "Online · last heard 2 min ago" / "Offline since 30 Nov, 6:10 pm".
  - New **Changes the machine refused** list, for example "Add to machine · Ravi Kumar (M0012): The machine is full. Tried 3 times.", each with **Retry**. Retry checks again that the change is still right, otherwise it says why ("Not needed any more: their plan is paid again."). The Change history shows "Sent a refused machine change again".
  - New **Test one member**: pick a paid member, the app sends them and their saved fingerprints, then says "Done. Ask Ravi to put a finger on the machine." or "Didn't work: …". It only adds; it never removes anyone or changes the mode. It is switched off while sync is Off.
- **Debug log for go-live day:** with `ICLOCK_DEBUG=1`, the app keeps 7 days of what the machine sends and what it answered. Fingerprints are blanked to their length. `python -m app.manage iclock-log --out FILE` exports it so the real machine's bodies become test cases.
- **`docs/MACHINE.md`:** how it works, the sync modes and Rule 3, the error-code table, the debug log, the HTTP/HTTPS question for Prompt 9, what to do if the model has no ADMS, and the **15-minute go-live check**. The README's old, wrong machine lines ("user ID = member number", "removed when plan ends") now point there.
- **Migration 0010:** a try count on each machine change, the debug log table, and an index for spotting repeated punches. Going back drops them; no gym data is lost.

### How it was tested
- Backend: 288 pass on SQLite; on Postgres 287 pass and 1 is skipped.
- `tests/test_machine_hardening.py` has 20 new tests:
  - GBK and UTF-8 names; the 10 MB cap;
  - duplicate punches; IST to UTC with the gym-local day;
  - sample bodies in all five formats (`tests/fixtures/iclock/`, marked "sample, not from the gym");
  - busy tried 3 times then shown with its meaning; full not retried; unconfirmed gives up after 3 sends; late answers;
  - at most 20 changes per poll;
  - "not on the machine" counts as done; a removal for a non-member or a member with no backup is never sent; a removal after a renewal or a mode change is never sent;
  - Retry refused when no longer safe, allowed when it is; Retry of an add;
  - the refused list hides what the app cancelled itself;
  - Test one member only adds and is refused while Off or for an unpaid member;
  - owner only;
  - the debug log blanks fingerprints and drops entries older than 7 days;
  - migration 0010 up, down and up.
- Migration 0010 on a copy of the audit DB: 8 members, 7 payments, ₹20,500, 9 logins and 2 machine commands unchanged; down to 0009 and up again OK.
- Frontend: type check, real build and demo build pass.
- One older test now gives its member a fingerprint backup, because the new last-moment check rightly refused to send a removal without one.
- Demo at 360px: the refused list with Retry (refused while Off, then sent), and Test one member through to "Done".

### Checker fixes (after the review)
The checker found no way for a removal to break Rule 3. It found ways a **paid member could be left off the machine without anyone seeing**, which are fixed:
- **An add sent with fingerprints** and never confirmed: the add was dropped as "replaced" by its own fingerprint command, so only the fingerprint went again. The add now goes again too. The "newer command" rule is gone; the last-moment check decides instead (new test).
- **Busy machine:** the 3 tries were used up in 30 seconds. Now a busy or refused change waits 5 minutes between tries. After the last try, the hourly check queues it again on its own, so a paid member never stays off the machine. A removal that failed is likewise tried again later, still under Rule 3 (new test).
- **Adds are checked at the last moment too:** an add queued while the machine was offline isn't sent if the plan ended meanwhile (new test).
- **Repeated answers:** the machine repeating "done" for Read users no longer queues everyone again (new test). A late "removed" answer after the member renewed and was added back no longer drops them from the app's copy of the machine (new test). A late "added" answer marks the member as on the machine.
- **Undoing a payment** while an add was waiting for its next try no longer marks the member as "not on the machine", since it may have reached it.
- **Debug log:** machine PINs (`Passwd`), card numbers and photo data are hidden too, and only machines you added are logged. The export swaps names and machine IDs for made-up ones, so a file can become a test case without real member data (`--keep-names` keeps them for your own look). MACHINE.md now says to read the file before committing it (new test).
- **Refused list:** shows each change once (its latest try), and hides changes that are no longer needed or have since gone through. "Tried 0 times" no longer shows for old rows.
- **Big uploads** are read in pieces and stop at 10 MB even when the machine doesn't say the size. A punch batch is checked against known punches in one query, not one per line, so the machine's first upload of its whole history is fast.
- Codes -1004 and -1006 (data too long) are no longer retried.
- MACHINE.md:
  - it says which rule allows a removal when the app put the person there itself;
  - switching to "Add paid members" sends every paid member, not only the test one;
  - an upload over 10 MB makes the machine re-send it.

Not changed:
- One broken byte in a UTF-8 upload makes the app read the whole batch as GBK (Chinese), so non-English names in that one batch come out wrong. Machines don't mix the two.

### Notes
- The return-code meanings follow the ZKTeco PUSH protocol as commonly documented. They must be confirmed on the real model; `docs/MACHINE.md` says how.
- Machine clock setting, a per-machine secret, and the newer firmware's extra endpoints were not built (beyond the plan; questions 82 and 84).

---

## Prompt 7 report: safer sign-in

### What changed
- **Staying signed in:**
  - The app keeps a sign-in cookie that JavaScript can't read (`HttpOnly`, sent only to `/api/auth`, `Secure` in production).
  - The short pass the app uses for each request lives only in memory and lasts 60 minutes (`ACCESS_MINUTES`). Nothing is kept in the phone's storage any more.
  - The cookie renews itself on use and lasts 30 days from the last use (`SESSION_DAYS`). It is swapped for a new one at most every 12 hours.
  - If someone copies an old cookie and uses it after a minute, that sign-in is ended.
  - Two tabs renewing at the same moment both carry on.
- **After the deploy, every phone and computer must sign in once.** Old sign-ins stop working.
- **Ending sign-ins:**
  - Changing your password signs out every other phone and computer; this one carries on.
  - When the owner resets a staff password or disables someone, that person is signed out everywhere within the hour, at most.
  - The `manage.py reset-owner-password` command signs the owner out everywhere.
  - Marking a member as left or merging them does the same for their login.
  - Each person can have at most 10 signed-in devices; the oldest one is ended first.
- **New page, More → Sign-in and security** (owner):
  - A list of the phones and computers signed in ("Chrome on Android · This phone", last used, signed in on), each with **Sign out**.
  - **Sign out all other phones and computers**, behind a confirm.
  - **Recovery code:** after you type your password, it shows a 12-letter code once (like `PXQ2-S6DJ-CJ6Z`) to write in the register book. Making a new code stops the old one.
- **Forgot password?** on the sign-in page:
  - Owner: mobile number + recovery code + new password, then you are signed in.
  - The code works once, signs out every other device, and is accepted in small letters or with spaces.
  - Staff are told to ask the owner.
- **Password rules** (new passwords only): at least 8 characters, not your mobile number, and not a common one like `password123`. Existing passwords keep working.
- **Too many wrong tries:** 5 wrong passwords on one number, or 20 from one internet address, within 15 minutes give "Too many attempts. Try again in 15 minutes." The count now lives in the database, so it survives a restart and works with more than one server. The QR join form's limits moved there too.
- **Wrong sign-ins:**
  - All wrong sign-ins say "Wrong mobile number or password." (it never says which).
  - A wrong number takes as long as a wrong password.
  - The server log keeps the number masked (`98******10`).
- **Change history:** "Changed password", "Signed out all other devices", "Made a recovery code", "Set a new password with the recovery code". The code itself is never stored or logged, only a hash.
- **No internet when the app opens:** "Can't reach the server … You're still signed in. We'll keep trying." with Retry, instead of throwing you out to the sign-in page.
- **Log out** goes to a plain sign-in page, so the next person doesn't land on your last screen.
- **Role check:**
  - A test walks every server route.
  - Only health, sign-in, renew, log out and recover are open without a login.
  - Over 20 owner-only routes refuse staff and trainers.
  - Staff never see money totals or downloads.
- **Migration 0009:** sign-ins, rate-limit counts, and on users a version number and the recovery code hash. Going back drops them, which only signs everyone out.
- **`.env.example`:** `JWT_HOURS` is replaced by `ACCESS_MINUTES` and `SESSION_DAYS`. `OWNER_PASSWORD` is now empty with a note to pick 8+ characters.

### How it was tested
- Backend: 265 pass on SQLite; on Postgres 264 pass and 1 is skipped. New tests:
  - `tests/test_auth_sessions.py` (35): the cookie, renewing, the reused-cookie rule, expiry, log out, password change and the rules, sign out all, the device list, staff reset/disable, the manage command, old tokens, bad tokens, the 10-device cap, old short passwords still working, the lockouts, the masked log, the recovery code, and migration 0009 up/down/up.
  - `tests/test_roles.py` (4): the route walk above.
- Migration 0009 on a copy of the audit DB: 8 members, 7 payments, ₹20,500 and 9 logins unchanged; down to 0008 and up again OK.
- Frontend: type check, real build and demo build pass.
- In the demo at 360px:
  - sign in;
  - reload and stay signed in;
  - sign out the other device;
  - make a recovery code;
  - log out (plain sign-in page);
  - Forgot password: a wrong code is refused, the phone number as password is refused, the right code typed in small letters works;
  - Change password: too short, too common, typed differently, wrong current password;
  - 5 wrong passwords, then even the right one waits 15 minutes.

### Checker fixes (after the review)
- **Two tabs renewing at once could sign you out.** The swap is now "only if nobody swapped it first": the second tab carries on with the first one's new cookie (new test that races two requests).
- **Fewer swaps:** the cookie is swapped at most every 12 hours; in between, the same cookie is renewed for 30 more days. A reply lost on weak mobile data can then no longer sign you out an hour later.
- **Staff passwords:** the Team page (also linked from Sign-in and security as "Staff passwords") has **Reset password** for each staff member and trainer. They are signed out everywhere, and you tell them the new password. The hint now says 8 characters, not 6.
- **Change history** now shows "Added to the team", "Reset a team member's password" (never the password) and "Changed a team member" (new test).
- **Password rule:** "+91 90000 00000" and "09000000000" are refused like the plain number. A real phrase like "MyPassword-Horse" is no longer refused just because it contains "password".
- Log out also ends a sign-in whose cookie was swapped a moment earlier. "Sign them out" can't be sent twice. The badge reads "This device" (it may be a computer). A request that fails just after another one renewed the pass no longer renews it again.

Not changed:
- Anyone who knows your number can type 5 wrong passwords and make you wait 15 minutes. "Forgot password?" with the recovery code still works then (separate count). See question 73.
- The internet-address limit (20 wrong tries) trusts the address the web server passes on. Prompt 9 must check this still works on the new hosting, or the whole gym could share one address.
- Changing your password or making a recovery code needs you signed in, and has no try limit of its own.

### Notes
- The front end and the API must stay on the same site (same domain, or `/api` passed through by Vercel) so the cookie is sent. Prompt 9 sets this up.
- The demo keeps its sign-in cookie in the browser's storage, since it has no server.

---

## Prompt 6 report: WhatsApp reminders and messages

### What changed
- **How sending works:** the app writes the message and opens WhatsApp (the phone app on a phone, WhatsApp Web on a computer). You press send. Nothing goes out by itself. The server writes every message; the app only opens the link. An automatic sender can plug in later at one place (`WHATSAPP_MODE`, only `link` exists now; anything else stops the server starting in production).
- **Today:**
  - A **"Send today's reminders (N)"** button opens a one-by-one round: "3 of 12", the message as it will look, **Open WhatsApp** or **Skip**. After WhatsApp opens it asks "Did you press send in WhatsApp?" **Sent ✓ / Not sent**. At the end: "All done. Sent X · Skipped Y." With nobody due: "Nobody needs a reminder today."
  - Each Renew soon row says **"Reminder due today"** or **"Reminded 2 days ago"**. Its Remind button opens the ready message.
  - A tick box **"Hide people reminded in the last 2 days"** (remembered on that phone).
- **When a reminder is due:** 7, 3 and 1 days before the end and 1, 3 and 7 days after (the owner can change these). A day you missed stays due for 2 more days. Once a reminder is opened it isn't due again until the next reminder day. A reminder marked "Not sent" still counts as due.
- **Other messages:**
  - **Welcome** after approving a new member, or **Send receipt** when the QR form was a renewal.
  - **Send receipt on WhatsApp** after a renewal, and **Share on WhatsApp** on the receipt page (not for an undone payment).
  - **Tell members on WhatsApp** on a running offer: people whose plan ends in the next 30 days or ended in the last 90, who can get that offer and haven't been sent it yet. The offer price is worked out per member. A coded offer adds "Code: SV5YRS" so they can claim it.
- **A member's page:** "Remind on WhatsApp" when their plan is ending or ended, otherwise a plain "Hi Ravi, " chat. History shows each WhatsApp message (who opened it, sent or only opened). Edit details has **WhatsApp language** (same as the gym, English, Telugu, Hindi).
- **Wrong mobile numbers:** the button becomes **"Fix phone number"** (opens Edit details); the Members list greys out the WhatsApp icon. Numbers like +91 98765 43210, 0091…, or 098765… are understood; stored numbers are never changed.
- **New page, More → WhatsApp messages** (owner only):
  - When to remind (days before and after), the gym's language, and "Add a UPI pay link at the end of reminders" (needs the gym's UPI ID).
  - Each message in English, Telugu and Hindi: edit it, tap buttons to put in the member's name, plan, end date, price and so on, see a live preview, **Save message** or **Use the original**. Unknown words, words from another message, or "use the app" (while the members' app is off) are refused with a plain reason.
  - Changes appear in Change history as "Changed a WhatsApp message" and "Changed reminder settings".
- **Reminders show the price they'd pay today**, offers included, worked out on the server.
- **Settings:** the expiry box now reads "Show as 'ending soon' this many days before the end", since reminder days are set on the new page.
- **Migration 0008:** gym message settings, a member's language, the edited messages and a message log. Going back refuses (and changes nothing) if any messages were logged or edited.

### How it was tested
- Backend: 217 pass on SQLite; on Postgres 216 pass and 1 is skipped. `tests/test_whatsapp.py` has 42 new tests:
  - phone clean-up, Indian number grouping, text and both links, Telugu/Hindi encoding;
  - message checks, defaults, save/reset owner-only, preview, settings checks;
  - member language, UPI line, bad phone;
  - due days, catch-up, gym-time days, logging, the hide tick box;
  - reminder round order, offer round (audience, already sent, new-members-only, the code line);
  - welcome after approve, receipt, left / no plan refused;
  - constant query count on Today, history, merge;
  - the demo's default messages match the server's;
  - migration 0008 up, down and up, and the refusal to go back.
- Migration 0008 on a copy of the audit DB: 8 members, 7 payments, ₹20,500 unchanged; down and up OK.
- Frontend: type check, real build and demo build pass. In the demo at 360px: Today's reminder count, the hide tick box, the full round (sent, skipped, not sent; the count drops from 3 to 2), a member's History line, changing a member to Telugu (the reminder switches to Telugu), the WhatsApp messages page (refused word, inserting a word, save, back to the original), an offer round, and the receipt page. No console errors.

### Notes
- WhatsApp can't tell the app whether you pressed send. "Opened" is recorded the moment WhatsApp opens; Sent / Not sent is your answer in the round.
- Old browsers' saved demo data has no messages; "Reset demo" shows the sample reminder.

### Checker fixes (after the review)
The checker found nothing that must be fixed. Fixed from its "should fix" list:
- **Hide box:** someone reminded 2 days ago who is due again today now still shows with "Hide people reminded in the last 2 days" ticked (new test).
- **Show 20 more** with the box ticked no longer skips people after you tap Remind on rows above.
- **Reminder round:** if "Sent ✓" or "Not sent" can't be saved (no internet), the person stays on screen with "Couldn't save … Try again / Move on". A failed "WhatsApp opened" record is retried when you answer. Closing the round after opening WhatsApp refreshes Today.
- **Message history:** a receipt message can only be recorded for that member's own receipt, and only for an offer that exists (new test).
- **The "app" word check** now refuses only words that point to the members' app ("in the app", "our app", "gym app"). "Pay by any UPI app" and "UPI యాప్" are fine (new tests). Wording saved while the members' app was on falls back to the original when it's off (new test).
- **Live preview** on WhatsApp messages: a slow, older answer can't overwrite a newer one, and preview errors are kept apart from save errors.
- Also: Today's "Send today's reminders (N)" goes down when you tap Remind on a due row. A Remind button never opens the previous person's message while the next one loads, and "Can't reach the server" on it can be tapped to try again. "Tell members" is hidden on new-members-only offers (nobody can get them). The greyed WhatsApp icon on Members opens Edit details. Saving no reminder days asks first. Demo: month names, round order and the message checks match the server.

Not changed:
- Going back from migration 0008 refuses when messages were logged or wording edited, but drops members' WhatsApp language and changed reminder days without asking. Migration 0008 is already pushed, so I didn't edit it; going back is only for a failed deploy.
- Reminders quote the member's own plan price even if that plan was switched off.
- Unsaved edits on WhatsApp messages are lost if you leave the page.

---

## Prompt 5 report: the owner's Today screen

### What changed
- **Tabs (owner):** Today · Members · Payments · Machine · More.
  - More holds Plans and prices, Offers and discounts, Gym details and UPI, Bring in existing members, and **Change history**.
  - Workout plans show only while the members' app is on. Team is hidden (the page still works at `/team`).
  - Staff and trainer tabs are unchanged.
- **Today, top to bottom:**
  - Warnings: machine never connected; **"Fingerprint machine offline since 10:42 am"** after 10 minutes without a word; the go-live note.
  - Two buttons: **+ Add member**, and **Renew a member** (type 2 letters, a mobile, a member ID or a machine ID; people who left are hidden).
  - Waiting for approval (only when something waits).
  - Four tiles, each opening the matching list: Active members · Ending in 7 days · Ended in last 30 days · Collected today. They match the Members filters exactly (tested).
  - Who tried to enter with an expired plan today.
  - **Renew soon:** closest to the end date first (ends today, then ended yesterday / ends tomorrow, ...). Each row has **Remind** (WhatsApp) and **Renew**. The first 20 show, then "Show 20 more".
  - Money and visits, folded away. The money chart says imported register members are not counted. Visit bars show their count without hovering.
- **Members:**
  - Filters are kept in the link, so the Today tiles open them, and a new **Active** filter means paid up, including people ending soon.
  - Sort by name or by paid-till date.
  - On a phone each row shows the member ID, plan, paid-till date and whether a fingerprint is saved, with **Call** and **WhatsApp** buttons.
- **A member's page:**
  - Shows paid-till date, machine ID and fingerprint right under the name.
  - Buttons: Renew, Remind on WhatsApp, Call, Check in, Edit.
  - A new **History** list replaces the payments list: payments (undone ones too), the register entry, paid-till changes with the reason, left/back, new machine ID, merges, visits per month, and the joining day.
  - The admission form is folded away.
- **Change history page** (owner only): who changed what and why, newest first, with "Show what changed". Health notes are never shown in it.
- **Reminder text** no longer says "renew in the app"; it says "at the reception".
- **Phone app:** a 512px icon, a service worker (it saves the app's screens only, never member data or money; page loads still go to the internet first), an "Add to home screen" hint on Android, and a "You're offline" banner.
- **Speed:** Today and the Members list used to run one extra database query per member (to check for a fingerprint). Now they run the same number of queries for 20 members or 200 (tested), and Today takes about 30 ms with 500 members on SQLite and on Postgres. New index on memberships (migration 0007).
- **Text fixes** from Prompt 1: Settings, Offers and Workouts no longer mention the member app.

### How it was tested
- Backend: 174 pass on SQLite; on Postgres 173 pass and 1 is skipped. `tests/test_dashboard.py` has 12 new tests:
  - figures equal the member filters;
  - Renew soon order and paging;
  - Collected today equals the Payments total, and undone payments and imports add ₹0;
  - months counted in gym time (23:50 vs 00:10 IST);
  - query count is constant;
  - 500 members in under 0.5 s;
  - machine offline after 10 minutes;
  - member history and the register entry;
  - Change history is owner only, paged, with no health notes;
  - migration 0007 up, down and up again.
- Migration 0007 on a copy of the audit DB: 8 members, 7 payments, ₹20,500 unchanged; down and up OK.
- Frontend: type check, real build and demo build pass. In the demo at 360px: Today, renewing from "Renew soon" (the row leaves the list), the More sheet, Members with "ended in last 30 days", a member's History, and Change history.

### Notes
- The machine's "online" window is now 10 minutes everywhere (it was 5). This also affects the go-live checklist.
- No screenshots tool was added. Playwright would add about 150 MB, so I'm asking first (question 52).

### Checker fixes (after the review)
- **Must fix:** on a member's page the plain WhatsApp button filled in "your membership ends on … please renew" even for paid-up members and people with no plan. Now it says just "Hi Ravi, ". The renewal text is used only when the plan is ending soon or has ended and the person hasn't left.
- Renew soon: members with the same name and end date (a double import) are now always in the same order, so "Show 20 more" never repeats or skips anyone (new test).
- Today: renewing someone picked with "Renew a member" no longer lowers the "people" count when they weren't in the list. "Show more" no longer overwrites newer figures.
- A member's History reloads after Check in now and after Edit details. A UPI payment that is waiting or not received is titled "UPI ₹1,000", not "Paid".
- Members: when opened from "Ended in last 30 days", the chip reads "Ended in 30 days 3", matching the tile. The desktop list shows "Fingerprint ✓" too.
- The offline banner no longer covers the top bar on phones. The screen-reader alert for "machine offline" no longer hides that it is a link.
- Service worker: the saved page is refreshed on every visit, so offline opens the latest version, and only JS/CSS files are saved.
- Demo: the change history now also records different prices, renewals from the old end date, plans, offers and settings. A paid-till change that fails is no longer recorded. Renew soon order and the 12-month visit window match the real app.
- Still different in the demo: switching a member on or off and the register import aren't recorded in its change history, and its register entry uses the period's creation time.

---

## Prompt 4 report: renewals, receipts, money

### What changed
- **Plans run in calendar months.** Monthly from 15 Jan ends on 14 Feb. If the date doesn't exist in that month, it ends on the month's last day (31 Jan → 28 Feb, 31 Mar → 30 Apr). Short plans like a 15-day trial still count days.
  - Migration 0006 switched only the 4 standard plans (name and length must both match) and logged each one. Existing periods keep their dates.
  - The Plans page has Months (1, 2, 3, 6, 12) or Days.
- **The server works out every date.** The renew and approve screens show "till 14 Feb" from the server, so a screen can never disagree with what gets saved.
- **Renew:**
  - Plan buttons show the price and the end date.
  - If someone's plan already ended, the owner can pick "Start today" (default) or "Continue from 25 Nov". Continuing is refused if that plan would already be over. It's logged.
  - After saving: "Vikram is paid till 24 Dec 2026 · Receipt R2612-00010" with "Open receipt".
- **A different price always needs a reason** (at least 3 letters), at the desk and when approving a QR form. Fixed a bug: typing the full price while an offer was running gave the offer price anyway.
- **"Recorded by mistake?"** (owner only, within 24 hours):
  - It's on the member's payment list. It says what is removed and that they may lose fingerprint access, and needs a reason.
  - The payment is never deleted. It's marked "Recorded by mistake", its period is cancelled, and the money stops counting.
  - The receipt number is never reused. The transaction ID is freed (kept in the note and the log) so it can go on the right member.
  - It's refused if a later renewal exists ("Undo the later renewal first (R…)"), and after 24 hours (use "Change paid-till date" instead).
  - The machine is updated by the sync mode rules: add-only never removes anyone.
- **Receipts:** each payment has a receipt page (gym name, address, phone, member and code, plan, period, price, discount or offer, how paid, UTR, date). "Print / Save as PDF" prints it cleanly. No member phone number on it. An undone payment shows "CANCELLED, recorded by mistake".
- **Payments page:**
  - Today / This week (starts Monday) / This month / Dates, and All / UPI / Cash.
  - Owner: totals (Total, UPI, Cash, Discounts given) and "Cash in hand today".
  - "Download for Excel" (a real .xlsx) and a CSV link.
  - The UPI "to confirm" list only shows when a member's UPI payment is waiting (the member app is off, so normally never).
- **Downloads:** columns are Receipt, Date, Time, Member code, Member, Plan, From, To, List price, Discount, Offer, Custom reason, Amount, Method, UTR, Source, Recorded by, Status.
  - Members brought in from the register appear as ₹0 "Opening balance" rows, not counted.
  - A total row is at the end.
  - Text that starts with "=" can't run as a formula.
- **Days are counted by when the money was confirmed**, the same as the dashboard.
- **Each payment knows where it came from:** desk, QR form, or member app (older payments filled in from history).
- Phone tap targets: small buttons and text boxes are now 44px tall on phones.

### How it was tested
- 154 backend tests pass on SQLite; on Postgres 153 pass and 1 is skipped. 27 new tests in `test_money.py`:
  - month ends and leap years
  - only standard plans converted
  - quotes carry dates
  - continue from old end
  - reason needed
  - full price beats an offer
  - undo: reverses the period, frees the UTR, 24 hours, owner only, later renewal, machine by mode
  - receipt
  - filters and totals
  - CSV and Excel (formulas defused)
  - payment source
  - offer use excludes undone payments
  - migration backfill, and the downgrade refuses after an undo
- Demo at 360px:
  - Renewed lapsed Vikram with "Continue from 25 Nov" → till 24 Dec, receipt R2612-00010.
  - Opened the receipt.
  - Undid it with a reason → marked "Recorded by mistake", Vikram back to expired.
  - Payments totals.
  - Plans form.

### Notes
- The demo can't make the Excel file (it says "Use CSV"). The real app does.
- The demo was reset (new version), so earlier demo changes are gone.
- With months, renewals end 1–3 days differently from a 30-day paper register during the parallel run.
- Someone who joins on the 31st moves to the 1st after their first month.
- Migration 0006 tested up → down → up on a copy of the audit database: 8 members and 7 payments (₹20,500) unchanged; the 4 plans became 1/3/6/12 months.

### Checker fixes (after the review)
- **Undoing a "wrong member" payment now stops their machine add** if it hasn't gone to the machine yet. Nothing is deleted from the machine; an add that was already sent stays (the sync mode rules handle it).
- **The reason for an undo can't be blank** (spaces don't count), and the payment's old note is kept, not overwritten.
- **Migration 0006:** a member's UPI payment still waiting is marked as from the member app. Undoing the migration is refused if you made a month plan other than the 4 standard ones (it would change its length).
- **Downloads:** an undone payment is listed with its Amount cell empty and "Recorded by mistake (₹1,000): why" in Status, so adding up the column in Excel stays right. The Excel file has real dates (they sort) and no stray apostrophes.
- **Undo after "Change paid-till date"** now says "Their paid-till date was changed after this payment" instead of pointing to a renewal that doesn't exist.
- **One money change per member at a time:** an undo and a renewal at the same moment can't leave a gap.
- **Small fixes:**
  - The renew screen never shows old dates while new ones load.
  - The QR approve screen says when a backdated plan would already be over.
  - The register importer matches "2 months" to a 2-month plan.
  - The Plans form shows any month count.
  - The demo download matches the real one.
- **Tests:** 8 new tests (35 in `test_money.py`).

---

## Prompt 3 report: add a member by QR, with owner approval

### What changed
- **Nobody becomes a member until you approve.** "Add member" shows a QR. The visitor fills the form on their own phone. You see their details, take the money, and tap "Approve & add member".
- **One QR per visitor.**
  - Each QR is a new random link that works for 20 minutes. Only a hash of it is stored.
  - A new QR cancels the previous unfilled one. Unfilled links are deleted after a week.
  - After you approve or reject, the link stops working.
- **The visitor's form** (`/join/<link>`):
  - It's in English, Telugu or Hindi. The rules always show in English.
  - Name, mobile and sex are required. Everything else is optional, so it's quick to fill.
  - A typed name replaces the drawn signature. The selfie is left off until photo storage exists.
  - After sending, they see "Show this screen at the reception" with a request number. They can tap "Edit my details" until you decide.
  - The form shows a clear message for an expired link or no internet, and keeps what they typed.
- **Your screen:**
  - The QR has a 20:00 countdown. You can make a new QR, show or copy the link, or share it on WhatsApp.
  - "Fill it myself" is for visitors without a smartphone.
  - When they send the form, your phone beeps and the approve view opens.
- **Approve view:**
  - Edit name, mobile, sex, date of birth and address.
  - If the phone already belongs to a member, it says "Renew Ravi instead?" with one tap. Families sharing a phone can still be added as new members.
  - Pick the plan (offers already applied), UPI or cash, and the transaction ID.
  - The start date can go back up to a month.
  - Owner only: a custom price with a reason.
  - It shows "Valid till … · ₹…", then Approve or Reject (asks why).
- **After approval:** "Sneha is a member now (M0011). Ask them to put a finger on the machine: User ID 31." If the machine is read-only, it says to add that ID by hand. It shows "Fingerprint saved" when the machine sends it.
- **Approval is one step:** member, payment, receipt, machine queue and audit row are saved together or not at all.
- **Today:** a "Waiting for approval" card, plus a badge on the Today tab.
- **Settings:** the terms are editable. Each save makes a new version, so you always know which text a member agreed to. If the rules change while someone is filling the form, they're asked to read them again.
- **The member's admission card** shows the typed signature and emergency contact. It also shows the health note, labelled "Health (private)": owner only, trainers don't see it.
- **Duplicate UTR message:** "This transaction ID was already used for Ravi Kumar on 12 Nov 2026."
- **Audit:** `join_approve`, `join_reject`, `join_cancel`, `terms_change`.
- **Migration 0004:**
  - Adds the `join_requests` and `terms_versions` tables (version 1 = the 13 rules from the paper form).
  - Adds 3 member columns.
  - Undoing it refuses if any form was filled in.

### How it was tested
- 119 backend tests pass on SQLite. The Postgres run is in the notes below.
- 20 new tests cover:
  - the token is hashed and single-use
  - 20-minute expiry
  - the old-link purge
  - the public page leaks nothing
  - validation, including `<` `>`
  - rate limits
  - approve creates everything
  - **approve rolls back fully** if the receipt step fails
  - renewing on a matching phone
  - shared family phones
  - the UTR message
  - custom price owner-only
  - the machine queue by sync mode
  - terms versions
- Migration 0004: upgrade → downgrade → upgrade on a copy of the audit database (8 members, unchanged).
- Demo at 360px:
  - Today shows the waiting card and badge.
  - Approve shows the success screen with User ID 31.
  - New QR, then "pretend a visitor filled it", opens the approve view.
  - The visitor page: typed a name, switched to Telugu (the name was kept), sent it, and got the Telugu thank-you screen.

### Notes
- The Telugu and Hindi wording is my first draft. Someone must check it before launch.
- Rate limits are still kept in the server's memory. That works on one server; Prompt 7 moves them to the database.
- `PUBLIC_BASE_URL` isn't set up yet. The QR uses the address the owner's browser is on, so the owner must open the real site, not a preview link.

### Checker fixes (after the review)
- **A second person on the same QR can't replace the first.** The first send gives that phone a private key; only that phone can edit. Anyone else gets "ask at the reception for a new QR".
- **Approving refuses stale details.** If the visitor edits while you're looking, Approve says "They changed their details just now" and the screen reloads with a yellow note.
- **Closing the sheet no longer cancels a QR.** Someone may still be typing on their phone. "New QR" only cancels a QR nobody has opened.
- **The visitor's 20 minutes start when they open the link** (at most 40 minutes after the QR was made), and the page shows "Please send within 18:42".
- **"Fill it myself" never loses typing.** It stays filled when you switch tabs or the QR runs out, and it saves through the owner's login (not the visitor's rate limit).
- **You can clear the transaction ID** the visitor typed; your field wins.
- **A backdated start can't make a plan that is already over.** For example, a 1-day pass dated 2 days back is refused.
- **A custom price needs a reason** (the server refuses without one; the button stays grey until you write it).
- **Small fixes:** the QR stops checking once it runs out; the fingerprint check stops after 5 minutes; opening a waiting form that fails shows "Try again / Close"; no double QR in development; tab buttons are 44px tall on phones; after a rules change the visitor must tick "I accept" again; a demo renewal keeps the member's admission card.
- **Migration 0005** adds 3 columns to `join_requests` (opened time, edit key hash, save count). Tested up → down → up on a copy of the audit database (8 members, unchanged). Undoing it is safe: a visitor just can't edit a sent form from their phone any more.
- **Tests:** 127 pass on SQLite; on Postgres 126 pass and 1 is skipped (a SQLite-only check). 9 new tests cover all of the above.

---

## Prompt 2 report: existing members and the machine

### What changed

**1. Machine sync modes**
- The gym now has a sync mode:
  - `off` (default): the app only reads the machine.
  - `add_only`: paid members are added; nobody is removed.
  - `full`: ended plans are also removed.
- Leaving `off` needs the machine to have been read first. `full` needs the word FULL typed. Each change is logged with a reason.
- A command waiting from an earlier mode is held, not sent, if the current mode doesn't allow it.
- **Rule 3 is enforced in code:** a delete is queued only in `full` and only with a saved fingerprint. The app never writes to or deletes a machine ID that someone else holds on the machine (found while testing: the machine's own ADMIN was ID 1, the same as member M0001).

**2. Reading the machine**
- The first time an approved machine connects, the app asks it for every user and fingerprint (read-only).
- Everyone is kept in a mirror list, matched to members by machine ID **only when the names agree** (or when the app put them there itself).
- On the Machine page the owner can:
  - match people,
  - say "Not them" (the member then gets a new free ID),
  - mark staff and old users "Not a member".
- Fingerprints of matched members are saved as backups.

**3. Machine IDs**
- Every member has a machine ID (`device_pin`). Existing members keep their old one (= their number).
- New members get the next ID above everything in the app and on the machine.
- The member page shows the ID. Search finds members by machine ID.

**4. Bringing in existing members**
- Members → "Bring in existing members". Two ways in:
  - an Excel/CSV file (our template or the gym's own register; column names are recognised), or
  - typing them in.
- Every row is checked first and nothing is saved. Then all rows are saved, or none.
- The checks cover:
  - day-first dates (31-12-2026, 31/12/26, Excel dates)
  - Excel turning phone numbers into 9.87E+09
  - unknown plans
  - one machine ID used twice
  - a member already in the app (their details are updated; paid plans made in the app are never touched)
- Imported plans carry no money: they never count as collected, and these people get no login.

**5. Owner fixes** (owner only, each logged with a reason)
- Change paid-till date: a paid plan is never stretched; extra days are a separate no-money period.
- Member left / bring back (replaces the old "Disable account" tick box).
- Merge two records of the same person: everything moves; the duplicate is switched off, never deleted. (Not in the demo.)

**6. Go-live checklist** (Machine → Go-live checklist)
- The steps:
  - machine connected
  - people read
  - members brought in
  - everyone matched
  - no ID clashes
  - paid members on the machine
- The mode switch shows who `full` would remove today.
- The Machine page also shows today's mismatches: people who punched but aren't members, and members who got in on an ended plan.
- The dashboard shows a yellow note while the mode isn't `full`.

**7. Shared family phones**
- Two members may share one mobile number. The app shows a heads-up, not a block.
- Owner and staff logins stay unique, and the owner can still log in when a family member uses the owner's number.

**8. Audit log**
- Logged changes:
  - payment confirm/reject
  - custom price
  - plan, offer and settings changes
  - sync mode
  - machine user match/unmatch/ignore
  - import
  - end date, left/back, merge
  - new machine ID
  - switching a member off or on

### How it was tested
- 91 backend tests pass on SQLite. On Postgres, 89 pass and 1 is skipped (SQLite-only); 24 of them are new in `tests/test_import_machine.py`.
- Migration 0003 goes up and down. The downgrade refuses if members share a phone, because the old schema can't hold that.
- `npm run build` and the demo build pass.
- Clicked through at 360px wide on the upgraded audit database, with a simulated machine:
  - adding the machine
  - the read
  - matching
  - "Not them"
  - the go-live checklist
  - a typed-in import matched to machine ID 11
  - changing a paid-till date
  - the dashboard note
- Collection stayed at ₹20,500 after the import.
- Demo: the machine page and the sample register import both work.

### Notes
- The planner's brief asked for a 5-step import wizard. I made it 3 stages (choose → check → done) because it's simpler on a phone. Say if you want the longer one.
- The QR join form still refuses a phone that's already used. Prompt 3 reworks the join form.

### Checker fixes (after the review)
- The app never writes to a machine it hasn't read yet. It also never writes to an ID that someone else holds on the machine.
- When a member's machine ID changes, or two members are merged, any command still waiting under the old ID is cancelled. A stale "delete" can no longer reach the machine.
- Machine admins keep their admin rights when updated, and are never removed.
- Re-importing:
  - can change a machine ID, if the old one isn't on the machine; the check shows "Machine ID changes from X to Y".
  - never undoes a paid-till date you corrected in the app.
  - writes one audit row per changed member.
- Import now has "save the good rows, leave out the red". The summary says how many members still need a fingerprint saved.
- Import date warnings:
  - Old dates are flagged only if more than 6 months ago.
  - Dates more than a year ahead get a warning.
  - ALL-CAPS names become "Ravi Kumar".
- "Add as member" on the Machine page opens the import form with the machine ID and name filled in.
- The edit screen says "Also used by X. Fine for family." when a phone is shared.
- Undoing migration 0003 now refuses if it would lose machine, audit or import data.
- Not done yet: a result CSV after import, and a spot-check step. They're small and can come later if you want them.

---

## Prompt 1 report

### What changed

**1. Migrations (Alembic)**
- `backend/migrations/` has two migrations:
  - `0001_baseline`: the schema exactly as the app used to create it.
  - `0002_utc_time_and_counters`: UTC timestamps plus the counters table.
- `backend/app/manage.py` has four commands:
  - `init`: migrate, then the first time only create the gym settings, the owner and the 4 plans.
  - `migrate`
  - `create-owner`
  - `reset-owner-password`
- Passwords are typed at a hidden prompt.
- Startup no longer writes anything to the database (`main.py`).
- An old database made by the previous version is recognised, marked as the baseline, and upgraded with all its data kept. I tried this on the audit's database: 7 members kept, times converted, numbering continued.

**2. Time**
- Every stored time is now UTC with a time zone. A time without a zone is refused, so the old mix can't come back (`models.UTCDateTime`).
- The following use the gym's day (midnight to midnight in India), not the server's:
  - "Today"
  - this month's revenue
  - payment date filters
  - the CSV export (DD-MM-YYYY HH:MM, gym time)
  - attendance
  - machine punches
- The machine's clock is gym time, so punches are converted to UTC when saved.
- Existing values were converted by who wrote them:
  - Times the database wrote were already UTC.
  - Times the app wrote were Indian time and became UTC.
- The screens always show gym time, even on a phone set to another time zone.

**3. Config safety**
- `ENV=development|production`.
- Production refuses to start with:
  - a weak or example `JWT_SECRET`
  - SQLite
  - an empty `CORS_ORIGINS`
- `OWNER_PASSWORD` is no longer used at startup; there is no built-in `admin123`.
- `.env.example` documents every setting.
- Docker runs `manage init` before the API.

**4. Member app switched off** (`MEMBER_APP_ENABLED=false`)
- `/api/me` answers "Member app coming soon".
- A member who signs in sees "The member app is coming soon. Please contact the front desk."
- The "first password is your mobile number" hint is gone.
- The member screens never load.
- All member code is kept.
- The demo matches: member logins are removed from the demo's "Try it as" list.

**5. Safe numbering**
- Receipts are `R{yy}{mm}-{00001}`, with no gaps, restarting each April (Indian financial year).
- Member codes come from a counter too.
- Both continue above the numbers already given out, so nothing repeats.

### How it was tested
- **SQLite:** 67 backend tests pass (15 new ones in `tests/test_foundations.py`).
- **Postgres:** all tests also pass on a real Postgres (66 pass; 1 skipped is SQLite-only).
- **What the new tests cover:**
  - upgrade, then downgrade, then upgrade
  - migrations match the models exactly
  - an old database is adopted, its India-time values are converted and back again
  - payments at 23:50 and 00:10 India time land on the right day
  - 20 confirmations at the same moment get receipts 1–20 with no gaps
  - numbering restarts each April
  - member app off and on
  - production settings checks
- **Builds:** `npm run build` and the demo build pass.
- **Clicked through on the upgraded audit database:**
  - Payments list
  - Dashboard (₹19,700 unchanged)
  - a new cash payment (receipt R2611-00007 continues the sequence)
  - a desk check-in (shows 9:13 am gym time)
  - a member sign-in (refused with the friendly message)
  - the demo

### Notes and limits
- I numbered the migrations 0001 and 0002, so Prompt 2's schema changes will be **0003**. The plan calls them 0002.
- Counters use one `UPDATE … RETURNING` statement. It locks the row the same way `SELECT … FOR UPDATE` would, and works on both Postgres and SQLite.
- Text that still mentions the member app is left for its own prompt, as the plan says:
  - "Renew in the app" (Prompt 6)
  - the empty "Payments to confirm" card (Prompt 4)
  - Offers / Settings / Workouts hints (Prompt 5)
- The commits are on the branch `claude/repo-review-63ec0c`, **not on `main`**. Say if you want them merged into `main`.

---

## Skipped (not owner)

- Staff can't use the new owner tools (import, go-live, merge, end date). That's on purpose for now.
- Member-app text and screens are untouched.
- Prompt 3:
  - Trainers never see the health note. There's no trainer view of it.
  - A new QR cancels only that person's own unfilled QR. There are no staff-wide rules.
  - There are no limits on what staff may approve. Staff can approve; only the custom price is owner-only.
  - The "Send welcome on WhatsApp" button moves to Prompt 6.
- Prompt 4:
  - No "by staff" filter on screen; "Recorded by" is only in the downloads.
  - Staff can't undo payments.
  - The member-app UPI queue stays hidden unless something waits.
  - Member-app plan wording is untouched.
  - "Share receipt on WhatsApp" moves to Prompt 6. The dashboard "collected today" redesign is Prompt 5.
- Prompt 5:
  - Staff Today keeps "In the gym today" as its fourth tile. The staff and trainer tabs are unchanged (staff keep the Check in tab, with no Machine tab).
  - There is no trainer home page and no staff filter in Change history.
  - The Team page is hidden from the owner's menu; it still opens at `/team`.
- Prompt 6:
  - Staff can use Remind, the reminder round and the offer round (the wording and days are owner only). There is no per-staff limit.
  - Members can't choose their own language or stop reminders; there is no "stop" reply handling (that needs the WhatsApp Cloud API).

- Prompt 7:
  - Staff and trainers have no "Sign-in and security" page (the server allows them to see and end their own sign-ins). They can't make a recovery code; the owner resets their password.
  - No email or SMS password reset.
  - Staff are not made to change the password the owner set at their next sign-in (plan item 5). See question 74.

- Prompt 8:
  - The Machine page is owner only, so staff see none of it (no refused list, Retry or Test one member).
  - No alerts to staff or trainers about refused changes; the member app has no "you're on the machine" status.

- Prompt 9:
  - Nothing for staff, trainers or members: hosting is the same for everyone.

- Prompt 10:
  - OWNER_GUIDE.md is for the owner only. There is no guide for staff, trainers or members.

---

## What I need from you

**1 Dec 2026: Teja accepted the suggested defaults** for every question below that has one. The app already
works that way, so nothing changed in the code. In particular:
- keep building on this branch and merge to `main` at go-live (8);
- start the machine on "Add paid members", removals only after two weeks (12);
- calendar months (29); a 24-hour undo (30); no GST line (35); English messages by default (58); 30-day sign-in (70);
- the security headers stay fully on (97).

Not built, because nobody said yes: Sentry error reports (90), a weekly members list (91), eslint (94), slower machine
check-ins (93).

Done: screenshots for the owner guide from the demo (95), in `docs/screens/`, made by `scripts/owner_guide_screens.mjs`.

**Decided 1 Dec 2026:** Supabase, not Neon (87); the free month runs on free plans only, and Supabase's free
database stays on with the machine connected, so Neon's hour limit no longer matters (93); the code lives in the
private repository `saitejacodes/gymapp` (89: private; backups stay encrypted GitHub artifacts). See DEPLOY.md,
"The free month".

**Still open, they need real answers:** 1 (register), 2 (machine model), 3 (prices), 4 (address and phones),
5 (Terms & Conditions), 9 (who else is on the machine), 81 (test member), 88 (how the machine connects, after
the photo of its menu), 89 (who keeps the backup key), 92 (after the trial), 98 (real phones), 99 (day 15).

**Needed before go-live:**

1. **The Excel or register of current members.** Even 5 sample rows (fake numbers are fine) are enough to match the import template. For each member I need:
   - name
   - phone
   - machine user ID, if written down
   - plan
   - paid-till date
2. **The BioMax model number** and a photo of the machine's **Comm / Cloud Server** menu.
3. **Real plan prices** for Monthly, Quarterly, Half-yearly and Yearly, and: does a month mean a **calendar month** (15 Jan → 14 Feb) or **30 days**?

**Needed later:**

4. **Address and phone numbers for the app:** "Plot No.591, Vinayaka Hills, Phase-2, Almasguda" with 9666497747 / 9666645114 (paper form), or the B.N Reddy Nagar address (currently in the app)?
5. **The full Terms & Conditions.** Lines 8–15 are partly hidden in the photo.
6. **Message languages:** English only, or Telugu and Hindi too? Who checks the translations?
7. **Database and backups:** Neon or Supabase (I recommend Neon)? Where should daily backups go: Google Drive, Cloudflare R2, or a private GitHub repo?
8. **Branch:** should I merge this branch into `main` now, or keep working on the branch until the owner dashboard is ready?

**From Prompt 2:**

9. **Who else is on the machine?** Staff, trainers, the owner, old members? They show as "not matched" until you mark them.
10. **Is typing FULL clear enough** as the last safety step before the app starts removing people from the machine?
11. **The register's "amount paid"** is kept in the member's notes only ("Last paid ₹1000, from the register"). Should it show anywhere else?
12. **Start mode:** I recommend `add_only` first for a week, then `full`. OK?
13. **Machine admins** (the owner, trainers set as admin on the machine): right now the app never removes them and keeps their admin rights when it updates them. Should it ever add or remove admins?
14. **Re-importing the register:** if you already corrected someone's paid-till date in the app, a second import leaves that date alone and tells you. OK, or should the register win?
15. **Do machine IDs ever start with 0** (like 007)? The app keeps them exactly as written, so 007 and 7 are different people.
16. **Reasons:** "Bring back" and "Give a new machine ID" now need a short reason, like "Member left". Should changing the machine sync mode need one too? (It's optional now.)

### From Prompt 3 (QR add member)
17. **Selfie:** skip the photo on the form until photo storage is set up? (Default: skipped.)
18. **Signature:** OK to replace the drawn signature with "type your full name"? (Default: typed name.)
19. **Start date:** how far back may you date a joining? (Default: up to 31 days.)
20. **Editing:** may a visitor keep editing their details until you decide, or only for 20 minutes? (Default: until you decide.)
21. **Required fields:** only name, mobile and sex are required on the form, so it's quick. Should date of birth, address or father's name be required too?
22. **Translations:** who checks the Telugu and Hindi before launch?
23. **Terms:** please send the full terms. Lines 8–15 were partly hidden in the photo. You can also paste them into Settings yourself.
24. **Extras:** do you want these now?
    - a logo upload in Settings (today it uses the SV logo file)
    - a fixed public web address for the QR (planned for Prompt 9)
25. **Friends joining together:** each person needs their own QR (tap "New QR" for the next friend). OK, or should one QR work for several people?
26. **Backdated start:** up to 31 days back, but never if the plan would already be over by today. OK?
27. **Rejected forms** hold a phone number and maybe a health note. How long should they be kept? (Default: kept, like the audit log. I suggest deleting them after 90 days.)
28. **Visitor time:** 20 minutes from when they open the link (at most 40 minutes after the QR was made). Enough?

### From Prompt 4 (money)
29. **Month length:** if someone pays Monthly on 15 Jan, should it end on 14 Feb (calendar month, what I built) or after 30 days (13 Feb)? Someone joining on 31 Jan would end on 28 Feb. (Same as question 3.)
30. **Undo window:** you can undo a payment entered by mistake within 24 hours. Is one day enough?
31. **Wrong amount found later:** if you notice after a day that you wrote ₹1,000 but took ₹800, do you need to fix the amount too? (Default: no; dates can be fixed with "Change paid-till date".)
32. **Late comers:** may you sometimes count a returning member's new plan from their old end date? (Default: allowed for the owner, refused if that plan would already be over.)
33. **Receipt:** should it show the member's phone number? (Default: no.)
34. **Printer:** do you have a small receipt printer at the desk, or will you share receipts as a PDF?
35. **GST:** is the gym GST-registered? Should receipts show GST? (Default: no GST line.)
36. **Desk cash:** do you pay any expenses out of the desk cash? ("Cash in hand today" only counts cash collected.)
37. **Week:** does "This week" start on Monday?
38. **Excel:** should the download also list the members brought in from the register (₹0, not counted)? (Default: yes.)
39. **Extras:** do you want any of these? An expense / cash-out entry, money corrections after 24 hours, a small thermal-printer layout, an end-of-day cash count.
40. **Receipt numbers** restart every 1 April (R2604-00001). Is that what your accountant expects?
41. **Charging more than the plan price:** do you ever add a joining/admission fee or personal training? Right now the app refuses an amount above the plan price.
42. **Part payments:** do members ever pay part now and the rest later? There is no "balance due" yet.
43. **Undone payments in Excel:** listed with the paid ones (amount left empty, what I built), on a separate sheet, or left out?

### From Prompt 5 (Today screen)
44. **Renew soon order:** I put the people closest to their end date first, on either side (ends today, then ended yesterday / ends tomorrow). Should people whose plan already ended come first instead?
45. **Hand check-in:** I took the Check in tab off the owner's tabs. It stays on each member's page and in "See today's check-ins". Do you still check people in by hand, or does everyone use the fingerprint machine?
46. **Extra features:** workout plans and the entrance QR screen stay hidden while the members' app is off, because both only work through that app. Do you want switches for them in Settings anyway?
47. **Change history:** owner only, called "Change history". OK?
48. **App icon:** I enlarged the current logo to 512px and it looks soft. Can you send a sharp logo, at least 512×512? (Same as question 24.)
49. **Install hint:** on Android, Today shows "Add this app to your home screen" until you tap Not now. OK?
50. **Machine offline warning:** shown after 10 minutes without a word from the machine, and the Machine page now uses the same 10 minutes (it was 5). Is 10 minutes right?
51. **Visits in member history:** one line per month ("Came 12 times in Nov 2026"). Or every single visit?
52. **Screenshots:** the plan asks for automatic screenshots. That needs Playwright, a new tool of about 150 MB. Add it (demo data only, saved in `docs/screens/`), or skip it?
53. **Desk staff and change reasons:** staff can open a member's History, so they see why a paid-till date was changed (e.g. "gave 10 days for illness"). The full Change history page is owner only. Should staff see those reasons, or only the owner?

### From Prompt 6 (WhatsApp)
54. **Missed reminder days:** if nobody sent the 3-days-before reminder, it stays due for 2 more days, then waits for the next reminder day. OK?
55. **Counting as reminded:** a reminder counts as done when WhatsApp opens, unless you tap "Not sent". OK, or only after "Sent ✓"?
56. **Price in reminders:** reminders say "pay ₹1,000", with any running automatic offer taken off. Keep the price in, or leave it out?
57. **Offer audience:** "Tell members" goes to people whose plan ends in the next 30 days or ended in the last 90. Right window?
58. **Default language:** English for everyone, changeable per member and in WhatsApp messages. Or Telugu by default?
59. **Welcome message:** it gives their member ID, plan, end date and timings, and asks them to put a finger on the machine at the reception. Should it also give the machine user ID?
60. **Receipt message:** it gives the receipt number and amount but no link, since receipts need a login. OK, or do you want a public receipt link?
61. **Message history:** the full text of every message is kept forever. Delete after a year?
62. **Last-day reminder:** there is none on the last day (0). Add 0 to "days before"?
63. **Automatic sending later:** sending without tapping needs the WhatsApp Cloud API and a separate WhatsApp Business number (not your personal one), plus Meta-approved message wording. Do you want that later, and which number would it use?
64. **No UPI ID yet:** the gym's UPI ID starts empty, and the default "before the end" message names it. Until it's added in Gym details, those reminders show "Add UPI ID first" instead of opening WhatsApp. OK, or should they leave the UPI part out?
65. **Dates in Telugu and Hindi messages** show the month in English ("14 Dec 2026"). OK?
66. **Offer rounds:** someone marked "Not sent" shows again the next time you tap "Tell members". OK?
67. **Hide box:** I made people who are due again today always show, even with "Hide people reminded in the last 2 days" ticked. OK?

### From Prompt 7 (sign-in)
68. **Sign-in problem:** have you or the staff hit the "signed out" or "wrong password" problem lately? Any detail helps me check it's fixed.
69. **After the deploy** every phone and computer must sign in once. OK? Pick a quiet time.
70. **How long a sign-in lasts:** 30 days from the last use, so a phone used daily stays signed in. OK, or shorter for the front-desk computer?
71. **Recovery code:** you make it on Sign-in and security and write it in the register book. If both the password and the code are lost, I reset it with a command on the server. OK?
72. **Email reset:** do you want "send a reset link to my email" later? It needs an email account for sending.
73. **Lockout:** 5 wrong tries on one number = wait 15 minutes. That also means someone who knows your number could keep you waiting; your recovery code still works then. OK?
74. **Staff passwords:** when you reset a staff password, or someone still has an old short one, should the app make them pick their own at the next sign-in? (Now it doesn't.)
75. **Device list:** it shows the browser and phone type, not the place or internet address. Enough?
76. **Failed sign-ins:** do you want to see a count of wrong tries on Sign-in and security (for example "3 wrong tries yesterday")?

### From Prompt 8 (fingerprint machine)
77. **Machine model:** I built everything that doesn't depend on the model. Please still send the model number and a photo of the Comm / Cloud Server menu (question 2), so I can check the error codes and options against its manual.
78. **Debug log:** on go-live day it keeps names and machine IDs for 7 days, with fingerprint data blanked. OK?
79. **Refused changes:** after 3 failed tries a change shows only on the Machine page. Should Today show a warning too?
80. **Door lock:** is the machine wired to a door lock or turnstile, or does it only record attendance?
81. **Go-live day:** who is the test member? And is it OK to skip the "Full" removal test if the preview would remove anyone real that day?
82. **Machine clock:** is it set to the right time (IST)? Should the app ever set it? (beyond the plan)
83. **Faces or cards:** does the machine also read faces or cards, or only fingerprints? Face data is saved differently.
84. **Fake punches:** anyone who knows the machine's serial number could send made-up punches. Add a secret check later? (beyond the plan)
85. **Refused adds:** when the machine keeps refusing to add a paid member, the app tries again by itself every hour. OK, or should it wait for your Retry?
86. **Removals:** should the app only remove someone it has actually seen on the machine (after Read users)? That is safer, but people the app added itself would stay on the machine after their plan ends, until the next Read users.

### From Prompt 9 (hosting)
87. **Neon or Supabase:** Neon (recommended: 1 GB, wakes by itself, 6 hours of restore) or Supabase? Who makes the account, you or the owner?
88. **How the machine connects:** depends on the model (question 2). If it only speaks plain HTTP, choose: (b1) buy the gym's domain and put it on Cloudflare (free, about ₹800 a year for the domain), or (b2) a small VPS (about ₹700 a month). DEPLOY.md section 6.
89. **Where backups go:** now they are encrypted GitHub artifacts, kept 30 days. Is the repository private? Keep it like this, or copy them to Google Drive or Cloudflare R2? Who keeps the backup key?
90. **Error reports:** add Sentry (free) for the server and the web app, with names and phone numbers removed? It needs an account. (in the plan, not built)
91. **Weekly members list:** the plan says a weekly members CSV for the owner. A "Download members" button is easy; emailing it needs a mail service. Which one? (not built)
92. **After the free trial:** Vercel Pro (about $20 a month) or the VPS (about ₹700 a month)? Who pays?
93. **Neon's free hours run out:** the machine checks in every 10 seconds, so the database never sleeps. Neon's free plan would stop it around the middle of each month. Pay for Neon (usage-based), use the VPS (Postgres included, about ₹700 a month), or have the app tell the machine to check in less often (a change beyond the plan; changes would then reach the machine a few minutes later)? DEPLOY.md, "Before choosing Neon's free plan".

### From Prompt 10 (final check)
94. **Code checker for the web app:** eslint isn't set up. Add it (new dev packages and a config file), or keep relying on the strict TypeScript check?
95. **Screenshots for the owner guide:** take them from the demo (demo data only) with the Chrome on the laptop, saved in `docs/screens/`. OK?
96. **Telugu owner guide:** will you send the Telugu text, and who checks it?
97. **Security headers:** the new Content-Security-Policy blocks anything not from our own site. Keep it fully on from day one (it passed in the demo)? A report-only first week would also need a small endpoint to collect the reports (beyond the plan). It also hides Vercel's own toolbar on Preview deploys; the app is unaffected.
98. **Real-phone rehearsal:** who brings the phones (Android, iPhone, an old Android) for the Preview test, and when?
99. **Day 15:** who reads the two weeks of machine notes with the owner, and who decides to switch to "Add and remove"?
