# Status and what I need from Teja

- **Updated:** 30 Nov 2026
- **Branch:** `claude/repo-review-63ec0c` (pushed to GitHub)
- **Plan:** `docs/PRODUCTION_PLAN.md`
- **Audit:** `docs/AUDIT.md`

| Prompt | State | Commit |
|---|---|---|
| 0. Audit | Done | `0c9e6d0`, `72bd023` |
| 1. Foundations | Done | `1f655af` |
| 2. Existing members + machine | Next: waiting for you to paste it | — |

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
