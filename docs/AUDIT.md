# Audit: owner dashboard, before production work

Prompt 0 of `docs/PRODUCTION_PLAN.md`. This step is read-only: the only file added is this one.

**Update, 30 Nov 2026:** re-checked against the updated plan. The only change that affects this audit is Prompt 7.3 (rate-limit counts move into the database); row 7.3 and the rate-limit risk are updated. The "Already decided" list and the paper joining form are unchanged. The 6 local commits are now pushed to `origin/claude/repo-review-63ec0c`.

- **Date:** 30 Nov 2026
- **Branch:** `claude/repo-review-63ec0c`
- **HEAD:** `c872932`

## How this was checked

### Git
- `git status`: clean on this branch, apart from the local, untracked `.claude/` folder.
- The main checkout has two local changes that are not on this branch:
  - an uncommitted `.gitignore` edit;
  - an untracked `vercel.json`, which builds the demo only.
- **5 commits not pushed to origin:**
  - `39eaed1` QR admission form
  - `648c623` phone screens
  - `653a44e` simplified UI
  - `2c766f9` owner hardening
  - `c872932` production plan
- Branches: only `main` and this branch. No stashes.

### The QR "join" flow exists only locally (commit `39eaed1`, not pushed)

**Files:**
- `backend/app/routers/join.py`
- `frontend/src/pages/Join.tsx`
- `frontend/src/components/AddMemberModal.tsx`
- `frontend/src/components/AdmissionCard.tsx`
- `frontend/src/components/SignaturePad.tsx`
- `frontend/src/terms.ts`
- `backend/tests/test_join.py`
- Changes in `models.py`, `schemas.py` and `demo/server.ts`

**How complete:** the form, terms, photo and drawn signature all work. But it is the wrong shape for Prompt 3: there is no approval step, the link is reusable, and many fields are mandatory (see B1).

### Backend
- `python -m pytest -q`: **52 passed**, 1 warning (starlette TestClient deprecation).

### Frontend
- `npm ci`: OK. There is a warning about fsevents install scripts.
- `npm run build`: **passes, 0 TypeScript errors.**
  - Main bundle: 266.8 kB (84.7 kB gzip).
- The demo build (`VITE_DEMO=1`) passes too.
  - Main bundle: 286.9 kB (91.1 kB gzip).
  - The demo opens logged in as the owner.

### Click-through
Run against a local SQLite database with 7 made-up members. Every owner screen was opened at 1280px and at 360px:
- Today, Members, Member detail, Add member (QR), Payments, Check in
- Workouts, Offers, Plans, Machine, Team, Settings, Kiosk, Change password

**Results at 360px:**
- No screen scrolls sideways.
- The bottom tab bar works.
- Many controls are under the 44px tap height (see B8).

---

## A. Working and production-ready

| Feature | Where | Evidence |
|---|---|---|
| Owner login with +91 field, show/hide password, `next` redirect (same-site only) | `pages/Login.tsx:31-66` | Click-through |
| Password change logs out other devices, keeps this one | `auth.py` (`pv` claim), `routers/auth.py` change_password | `test_owner.py`, `test_safety.py` |
| Failed-login limit (5 per phone, 30 per IP, 15 min) | `ratelimit.py:54-55`, `routers/auth.py:22-25` | `test_safety.py` |
| Refuses to start on Postgres with a default `JWT_SECRET` or `OWNER_PASSWORD` | `config.py:29`, `main.py:26-28` | `test_safety.py` |
| Server-side pricing, offers, owner custom price with reason | `pricing.py`, `schemas.py:234-244` | `test_offers_device.py`, `test_flows.py` |
| Desk payment blocked while a UPI payment is pending | `routers/members.py` record_desk_payment | `test_owner.py` |
| Duplicate UTR / phone gives a friendly 409, not a 500 | `models.py:100`, `main.py:58-62` | `test_safety.py` |
| Input length limits on every field, 10-digit phone | `schemas.py` `_phone`, `_text`, `_name` | `test_safety.py` |
| CSV export: UTF-8 BOM, formula-injection guard | `routers/payments.py:81-90` | `test_safety.py` |
| Members list: search, filter chips, cards on phone | `pages/Members.tsx` | Click-through at 360px |
| Member detail: status gauge, renew, check in, WhatsApp, payments, visits, admission card | `pages/MemberDetail.tsx` | Click-through |
| Plans and prices, Offers (with quick-start templates) | `pages/Plans.tsx`, `pages/Offers.tsx` | Click-through |
| Settings with UPI QR preview | `pages/Settings.tsx` | Click-through |
| Kiosk rotating check-in QR (HMAC, 30s window) | `services.py:114-125`, `pages/Kiosk.tsx` | `test_flows.py` |
| ADMS: punches to attendance, fingerprint template backup, command queue with resend | `device.py` | `test_offers_device.py` |
| Fingerprint delete blocked when there is no template backup | `device.py:79-82` | `test_offers_device.py` |
| Loading skeletons and a "Retry" on error | `ui.tsx:204-220` | Click-through |
| Docker / Caddy / nightly backup (VPS path) | `docker-compose.yml`, `frontend/Caddyfile` | Read only, not run |
| Demo mode mirrors the API | `frontend/src/demo/server.ts` | Demo click-through |

---

## B. Exists but broken or half-done

1. **The QR join flow skips the owner.**
   - The person becomes a member the moment they submit (`routers/join.py:28-52`).
   - The link is a 30-minute HMAC token that anyone can reuse (`services.py:129-144`), not a single-use stored token.
   - The flow creates a member login with password = phone (`join.py:41`). The member app is off in this phase.
   - Photo and signature are required base64 blobs stored in the DB (`models.py:48-49`). The plan wants a typed name.
   - **To reproduce:** Members, then Add member, then open the link twice. Both submissions create members.
2. **Owner is logged out on any network blip.**
   - `auth.tsx:19`: `.catch(() => tokenStore.set(null))` runs on any `/me` failure.
   - **To reproduce:** load the app with the API stopped.
3. **"Payments to confirm" card is always on the dashboard and always empty.**
   - It is only fed by the member app, which is off (`pages/Dashboard.tsx:108-109`).
4. **Text tells people to use a member app that is switched off:**
   - Reminder text "Renew in the app" (`Dashboard.tsx:30-31`)
   - Login hint "New members: your first password…" (`Login.tsx:64`)
   - "in the member app" (`Offers.tsx:56`)
   - "in their app" (`Settings.tsx:37`, `Workouts.tsx:30,74`)
5. **Payment date filters and the CSV mix time zones.**
   - Filters compare `created_at` (DB `now()`, UTC on Postgres) with local-date bounds (`routers/payments.py:31-33`).
   - The CSV mixes `verified_at` (naive IST) with `created_at`.
6. **Dashboard N+1.** The blocked-punch loop runs one `db.get(Member)` per punch (`routers/dashboard.py:90-96`). The whole member table is also loaded into Python on every dashboard call (`dashboard.py:27-32`).
7. **Reads write to the DB.**
   - `get_gym` inserts and commits on a read (`services.py:23-30`).
   - `/auth/me` runs a bcrypt check on every call to decide `must_change_password` (`serializers.py:11`).
8. **Tap targets under 44px at 360px.** Seen on:
   - Filter chips (Members, Payments tabs)
   - Remind / Start plan buttons (Today)
   - Edit / Pause (Offers, Plans)
   - The "Needs your attention" rows (Machine)
   - Most text inputs (about 40px)
9. **Machine page setup text shows the dev address** ("Server address localhost:5173, port 80"). It reads `window.location`, so on Vercel it would point the machine at an HTTPS-only host.
10. **`/api/health` does not touch the database** (`main.py:65-67`), so an uptime monitor would not notice a dead DB.
11. **Staff, trainers, Workouts and Kiosk are still in the owner nav.** The plan says the owner is the only login.
12. **Password minimum is 6 characters** (`schemas.py:81,93,105,127,157`). The plan says 8, and not equal to the phone number.

---

## C. Missing for the owner-dashboard launch (every item in Prompts 1–10)

### Prompt 1: Foundations

| # | Item | Status | Reference |
|---|---|---|---|
| 1.1 | Alembic, baseline migration, `manage init` / `create-owner`, no `create_all` | Missing | `main.py:29` create_all; README:94 |
| 1.2 | Timezone-aware UTC timestamps, `today_local`, IST formatting in the frontend | Missing | `services.py:16` naive IST; `models.py` `server_default=func.now()` |
| 1.3 | `ENV=production` guard (secret ≥32 characters, no SQLite, CORS set), `OWNER_PASSWORD` not used at startup | Partial | `config.py:29` checks weak secrets only; `main.py:34` still uses `OWNER_PASSWORD` |
| 1.4 | `MEMBER_APP_ENABLED` switch | Missing | `App.tsx:39-44` still routes members; `Login.tsx:64` |
| 1.5a | Receipt counter, gap-free per financial year | Partial | `services.py:85`: unique (uses payment id) but not gap-free per FY |
| 1.5b | Member code from a counter | Partial | `services.py:90-95`: safe (`tmp-` then `M{id}`), but not a counter |

### Prompt 2: Existing members and the machine

| # | Item | Status | Reference |
|---|---|---|---|
| 2.1 | `device_pin`, membership/member `source`, member-level phone, `device_users`, `device_sync_mode`, `audit_log` | Missing | `device.py:33` `pin_of` = id; `models.py:17` unique phone |
| 2.2 | Read users and fingerprints from the machine (read-only commands) | Missing | Only passive OPERLOG capture (`device.py:6`) |
| 2.3 | Import wizard (CSV/XLSX, quick entry, from machine, dry run, idempotent) | Missing | — |
| 2.4 | Change end date, member left / re-enable, merge | Partial | Disable via `is_active` exists (`routers/members.py:131`); no end-date change, no merge, no reasons |
| 2.5 | Go-live checklist screen | Missing | — |
| 2.6 | Trial-mode banner, mismatch report | Missing | — |
| 2.7 | Tests for import and sync modes | Missing | — |
| 2.8 | Demo machine users and sample CSV | Missing | — |

### Prompt 3: QR Add member

| # | Item | Status | Reference |
|---|---|---|---|
| 3.1 | `join_requests` table | Missing | Member created directly (`join.py:41-51`) |
| 3.2 | Single-use 32-byte hashed token, 20 min | Partial | 30-minute reusable HMAC token (`services.py:129-144`) |
| 3.3 | Public GET with plans and prices, 410 when expired | Partial | `/api/join/check` returns valid + gym name only |
| 3.4 | Public POST validation (UTR optional, age plausible, …) | Partial | `schemas.py` JoinIn; photo/signature required |
| 3.5 | Owner polling list with warnings | Missing | — |
| 3.6 | Approve with plan, method, start date, custom price | Missing | Owner uses the separate "Start plan" step instead |
| 3.7 | Reject / cancel | Missing | — |
| 3.8 | UTR optional and unique with a friendly message | Partial | Unique (`models.py:100`); message is generic (`main.py:61`) |
| 3.9 | Expiry on read, purge after 7 days | Missing | — |
| 3.UI-a | Join page: language toggle | Missing | — |
| 3.UI-b | Join page: paper-form field order | Partial | `pages/Join.tsx` |
| 3.UI-c | Join page: success screen | Partial | `pages/Join.tsx` |
| 3.UI-d | Join page: expired and offline screens | Partial | `pages/Join.tsx` |
| 3.UI-e | Join page: noindex | Missing | `pages/Join.tsx` |
| 3.UI-f | Owner side: full-screen sheet | Partial | `AddMemberModal.tsx`: modal with QR and a "fill it here" fallback |
| 3.UI-g | Owner side: approve view, success screen with machine ID | Missing | — |
| 3.UI-h | Owner side: "Waiting for approval" card and nav badge | Partial | "New joins" card exists (`Dashboard.tsx`) |

### Prompt 4: Renewals and money

| # | Item | Status | Reference |
|---|---|---|---|
| 4.1 | Calendar-month plan length | Missing | `services.py:81` `duration_days`; decision for Teja |
| 4.2 | Renew: 4 plan buttons, new end date shown before confirming | Partial | `RenewModal.tsx` has plan, method, optional UTR; end-date preview to check |
| 4.3 | Void within 24 hours | Missing | — |
| 4.4 | Receipt page and share | Missing | Receipt number only |
| 4.5 | Payments filters, totals, cash in hand | Partial | API has start/end (`payments.py:25-40`); UI has status tabs only |
| 4.6 | Hide the member-UPI queue when the member app is off | Missing | `Dashboard.tsx:108` |
| 4.7 | Tests for the above | Missing | — |

### Prompt 5: Owner dashboard

| # | Item | Status | Reference |
|---|---|---|---|
| 5.1 | Nav: Today · Members · Payments · Machine · More; hide staff | Partial | Bottom bar exists; Check in is a tab instead of Machine; Team visible |
| 5.2 | Today screen order | Partial | `Dashboard.tsx`: close, but has the empty UPI card |
| 5.3 | Members: search by member or machine ID, "Left" chip, sort, fingerprint ✓ | Partial | `Members.tsx` |
| 5.4 | Member detail: timeline, change end date, left | Partial | `MemberDetail.tsx` |
| 5.5 | Loading/empty/error states, optimistic UI, toasts | Partial | `ui.tsx:204` skeletons; no optimistic rollback |
| 5.6 | Dashboard under 300 ms at 500 members, index, no N+1 | Missing | `dashboard.py:27-32,90-96` |
| 5.7 | PWA: service worker, install hint, offline banner | Partial | `manifest.webmanifest` only |
| 5.8 | Accessibility AA | Partial | Labels present; tap sizes fail (B8) |
| 5.9 | Screenshots at 360 and 1280 | Partial | Taken by hand for this audit |

### Prompt 6: WhatsApp

| # | Item | Status | Reference |
|---|---|---|---|
| 6.1 | Editable templates in 3 languages | Missing | Hard-coded `Dashboard.tsx:27-32` |
| 6.2 | Optional UPI pay link | Missing | — |
| 6.3 | `message_log`, "Reminded 2 days ago" | Missing | — |
| 6.4 | Reminder round | Missing | — |
| 6.5 | Reminder rules (7/3/1 days before, 1/3/7 after) | Missing | Single `expiry_alert_days` setting |
| 6.6 | Phone normalisation, "Fix phone number" | Partial | `schemas.py` `_phone` on input; link builder assumes clean data (`api.ts:129`) |
| 6.7 | wa.me on phone, WhatsApp Web on desktop | Partial | Always wa.me (`api.ts:130`) |
| 6.8 | Tests | Missing | — |

### Prompt 7: Login

| # | Item | Status | Reference |
|---|---|---|---|
| 7.1 | Only log out on a 401 | Missing | `auth.tsx:19` |
| 7.2 | Access token plus refresh cookie, sessions table | Missing | 30-day JWT in localStorage (`config.py:8`) |
| 7.3 | 5 per phone / 20 per IP, counts in the database (shared with the join endpoints), logged, generic message | Partial | 5 / 30, kept in server memory, not logged (`ratelimit.py:54-55`). The updated plan moves the counts into a DB table. |
| 7.4 | Login page | Done | `Login.tsx:59-66` (also 7.7) |
| 7.5 | Staff reset, forced change, 8-character rule | Partial | 6-character minimum; forced change by default-password check |
| 7.6 | Route × role 403 test, no money to staff | Partial | Some role tests; owner-only money in `dashboard.py:60` |
| 7.7 | Safe `next` redirect | Done | `Login.tsx:31-32` |
| 7.8 | Remove 9999999999/admin123 from prod paths and docs | Partial | Blocked on Postgres; still the default in `config.py:9-10` and README:69 |

### Prompt 8: Fingerprint machine

| # | Item | Status | Reference |
|---|---|---|---|
| 8.1 | `docs/MACHINE.md` model research | Missing | Needs the model number |
| 8.2 | Both upload formats, GBK names, IST to UTC, duplicates | Partial | OPERLOG form only (`device.py:5-6`) |
| 8.3 | Machine page: status, queue, retry, read button, sync mode | Partial | Status, attention list and punches exist |
| 8.4 | 15-minute go-live script | Partial | README draft |
| 8.5 | Recorded-body tests, raw debug log | Missing | — |

### Prompt 9: Database and hosting

| # | Item | Status | Reference |
|---|---|---|---|
| 9.1 | Neon pooled URL, NullPool, `sslmode` | Missing | `db.py` default pool |
| 9.2 | Neon dev branch | Missing | — |
| 9.3 | Encrypted off-site daily backup | Missing | Same-server backup only (`docker-compose.yml:49-65`) |
| 9.4 | Supabase variant | Missing | — |
| 9.5 | Vercel web + API on one domain | Missing | Untracked demo-only `vercel.json` in the main checkout |
| 9.6 | Env vars, preview vs production | Missing | — |
| 9.7 | Machine over plain HTTP (Vercel forces HTTPS) | Missing | Caddy serves `/iclock` on :80 (README:62); no Vercel answer |
| 9.8 | Hobby-plan note | Missing | Report only |
| 9.9 | `PUBLIC_BASE_URL` | Missing | — |
| 9.10 | DB health check, uptime monitor, Sentry | Partial | `/api/health` exists but has no DB check |
| 9.11 | `docs/DEPLOY.md` | Missing | — |

### Prompt 10: Final check

| # | Item | Status | Reference |
|---|---|---|---|
| 10.1 | Tests, build, lint, audits | Partial | Tests and build pass; no ruff, eslint, pip-audit or npm audit run |
| 10.2 | Security review | Missing | — |
| 10.3 | Data-safety review, restore drill | Missing | — |
| 10.4 | Rehearsal on preview | Missing | — |
| 10.5 | `OWNER_GUIDE.md` | Missing | — |
| 10.6 | `GO_LIVE.md` | Missing | — |
| 10.7 | Final report | Missing | — |

**Totals (86 items):**
- Done: 2
- Partial: 34
- Missing: 50

---

## D. Bugs and risks found while reading

### Checked from the plan's list

| Risk | Verdict | Evidence |
|---|---|---|
| `auth.tsx` clears the token on any `/me` failure | **Confirmed** | `frontend/src/auth.tsx:19` |
| Receipt number counts rows and can collide | **Refuted** | `services.py:85` uses the payment id (unique). Not gap-free per financial year, which Prompt 1 wants. |
| Member code `max(id)+1` race | **Refuted** | `services.py:90-95` writes a temporary code, flushes, then sets `M{id:04d}` |
| `func.now()` UTC vs naive IST `now_local()` | **Confirmed** | `models.py:22,86,104,131,162,187`; `services.py:16-17`; `routers/payments.py:31-33`; dashboard revenue |
| `create_all` on start, no Alembic | **Confirmed** | `main.py:29`; README:94 |
| Default JWT secret and `admin123`; nothing stops production | **Partly refuted** | `config.py:7,10` defaults remain, but `production_problems()` (`config.py:29`, `main.py:26-28`) refuses to start on a non-SQLite DB. `OWNER_PASSWORD` is still read at every start (`main.py:34`). README:69 still documents it. |
| No login rate limit | **Refuted** | `ratelimit.py:54-55`, `routers/auth.py:22-24`. It is in memory, so it does nothing across serverless instances (Vercel). The updated plan (Prompt 7.3) moves it into the database. |
| "Renew in the app" text | **Confirmed** | `pages/Dashboard.tsx:30-31` |
| `duration_days` vs calendar months | **Confirmed, decision for Teja** | `models.py:66`, `services.py:81`, `main.py` `DEFAULT_PLANS` |
| `User.phone` globally unique | **Confirmed** | `models.py:17`; also blocks the join flow (`join.py:38`) |
| `pin_of()` = DB id collides with existing machine users | **Confirmed** | `device.py:33-34` |
| `sweep()` deletes expired members from the machine | **Confirmed** | `device.py:85-91`, called on every poll (`device.py:232`). Only guarded by "has a template backup" (`device.py:79-82`); no sync mode. |
| MemberApp, `/api/me` and member login reachable | **Confirmed** | `App.tsx:39-44`; `routers/me.py`; `Login.tsx:64` |
| CSV has no UTF-8 BOM | **Refuted** | `routers/payments.py:81` |

### Other risks found
- **R1.** The QR join creates members with no owner approval and a reusable link (`join.py:28-52`, `services.py:129-144`). Anyone who saw the QR in the last 30 minutes can add members. The rate limit is 10 per IP per 10 minutes.
- **R2.** Photos and signatures are stored as base64 text in the members table (`models.py:48-49`). This bloats every member query and backup, and goes past Vercel's 4.5 MB body limit if photos are large.
- **R3.** The machine is identified by serial number only. Anyone who knows or guesses a registered serial can post punches or fetch queued commands (`device.py`, `/iclock/*`).
- **R4.** The in-memory rate limiter and the device "unknown serials" cap reset on every serverless cold start.
- **R5.** Backups sit on the same server as the database (`docker-compose.yml:49-65`). Losing the disk loses both.
- **R6.** Dashboard cost grows with the member count (`dashboard.py:27-32`) and has an N+1 (`dashboard.py:90-96`).
- **R7.** The Machine page shows `window.location` as the server address. On Vercel that is an HTTPS host the machine probably cannot reach.
- **R8.** The address and phone in config and `.env.example` don't match the paper form (decision 9).
- **R9.** Plan prices are placeholders (`main.py` `DEFAULT_PLANS`).
- **R10.** The 5 unpushed commits, including the whole QR flow, exist only on this laptop. One disk failure loses them.

### Top 10 risks, most serious first
1. **The sweep deletes fingerprints.** Once real members are in, `sweep()` on every machine poll removes anyone the DB thinks is expired. Paper dates may be wrong, and there is no sync mode (`device.py:85-91,232`).
2. **Machine ID collisions.** `pin_of()` uses our DB id, which will collide with the 80–100 existing BioMax user IDs. New members would overwrite existing people on the machine (`device.py:33-34`).
3. **No migrations.** The first schema change on real data has no safe path (`main.py:29`).
4. **Time zones.** Payments, "today's revenue" and the CSV can be off by 5.5 hours on Postgres (`models.py` `func.now()` vs `services.py:16`).
5. **QR join skips approval** and its link is reusable (`join.py:28-52`).
6. **Network blip logs out the owner** (`auth.tsx:19`).
7. **Vercel and the machine.** Vercel forces HTTPS; the machine likely needs plain HTTP. The current machine path (Caddy on :80) only works on the VPS.
8. **Families can't share a phone.** `User.phone` is unique (`models.py:17`), which blocks both import and QR join.
9. **Unpushed work.** 5 commits, including the QR flow, exist only locally.
10. **Weak backups.** They are on the same server, with no restore drill (`docker-compose.yml:49-65`).

---

## E. Questions for Teja

1. What are the real prices for Monthly, Quarterly, Half-yearly and Yearly? Does a month mean a calendar month (15 Jan to 14 Feb) or 30 days?
2. What is the BioMax model number? Please send a photo of its Comm / Cloud Server menu.
3. Can you send a photo of the paper register (renewals and paid-till dates), and the Excel file if the gym has one?
4. Neon or Supabase? Where should daily backups go: Google Drive, R2 or a private repo?
5. Messages in English only, or Telugu and Hindi too? Who checks the translations?
6. What is the full Terms & Conditions text? The photo cuts part of it off.
7. Which address and phone numbers should the app use? The paper form says Almasguda, 9666497747 / 9666645114; `.env.example` says B.N Reddy Nagar.
8. ~~Can I push the local commits?~~ Done: pushed to the branch `claude/repo-review-63ec0c`.
9. Should the photo and drawn signature on the join form stay (optional), or go, in favour of the plan's typed name?
