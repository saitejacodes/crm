# Status and what I need from Teja

- **Updated:** 30 Nov 2026
- **Branch:** `claude/repo-review-63ec0c` (pushed to GitHub)
- **Plan:** `docs/PRODUCTION_PLAN.md`
- **Audit:** `docs/AUDIT.md`

| Prompt | State | Commit |
|---|---|---|
| 0. Audit | Done | `0c9e6d0`, `72bd023` |
| 1. Foundations | Done | `1f655af` |
| 2. Existing members + machine | Done (checker review running) | `47e6257`, `b0dc7ae`, `d792852` |
| 3. QR add member with approval | Next | — |

Working mode: a planner agent writes each prompt's brief from the plan, I build and test it, a checker agent reviews it against Rules 1–10. **Owner only**: staff, trainer and member-app items are listed under "Skipped (not owner)". Questions are collected at the end of this file.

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

---

## What I need from you

**Needed for Prompt 2 (the next one):**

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
