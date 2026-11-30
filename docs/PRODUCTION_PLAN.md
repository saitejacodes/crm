# SV Fitness Gym — Owner Dashboard: Production Plan & Prompt List

How to use this file:
1. Put it in the repo as `docs/PRODUCTION_PLAN.md` and commit it.
2. In Claude Code (Opus), paste **Prompt 0** first. Do not paste the next prompt until the previous one is done, tested, committed, and you have read its report.
3. Each prompt starts with "Read docs/PRODUCTION_PLAN.md (Context + Rules sections) first." That way every session has the full context even after `/clear`.

---

## CONTEXT (every prompt depends on this)

**The business**
- Client: SV Fitness Gym, B.N Reddy Nagar, Hyderabad. It has been running for about two years. It already has about 80–100 active members (about 150 total on the books) who are on a paper register and enrolled on a **BioMax fingerprint machine**. Desk staff currently add members and change expiry dates **by hand on the machine**.
- The gym wants the app to **manage existing members more easily**, not to grow membership. The app must fit how the gym already works, or the owner and staff will not use it.
- **Scope right now: the OWNER dashboard only.** The members' app (`frontend/src/member/*`, `/api/me/*`) stays in the codebase but is **switched off** for this phase. It comes back only after the owner is using the owner dashboard every day.
- **The owner is also the desk staff:** one person runs the reception, so there is one login at launch.
- The owner mostly works from his **phone** at the reception. Every owner screen must work well on a 360px-wide Android phone, with big tap targets and as few fields as possible.
- Payments: **UPI QR at reception** (money goes straight to the gym's UPI ID, and the owner sees the instant notification on his phone) or **cash**. **No Razorpay or any other payment gateway**, because the fees are too costly.
- Plans the gym sells: **Monthly, Quarterly, Half-yearly, Yearly.** The real prices must come from the owner (the seeded 1000/2700/5000/9000 are placeholders).
- Owner-controlled discounts for festivals, New Year and the gym's anniversary (the Offers feature already exists).

**How a new member joins in real life (this is the flow to build)**
1. A visitor walks in and asks about joining. The owner explains plans and prices. Many visitors only ask and leave, so **nothing is created for them**.
2. Only when the visitor says "I'll join today" does the owner tap **Add member**. A **QR code** appears on the owner's screen.
3. The visitor scans the QR with their own phone and fills a short **basic-info form** themselves (the owner no longer types it or hands over his computer).
4. The visitor pays **at the same moment** via the reception UPI QR (or cash). The **UTR / transaction ID field is OPTIONAL**, never mandatory: typing a 12-digit UTR or an alphanumeric ID is not customer friendly, and the owner already gets the payment notification on his phone.
5. The submitted form appears on the owner's screen as **"Waiting for approval"**. The owner checks the details and the payment notification, then taps **Approve**, choosing the plan with one tap (Monthly / Quarterly / Half-yearly / Yearly). The expiry date is calculated automatically from the plan.
6. On approval the app creates the member, gives them a **machine user ID**, and pushes name + ID + access to the BioMax machine. The fingerprint itself **cannot** come through a form or a phone: the member places their finger on the machine **once**, and the owner picks that user ID on the machine. After that, renewals update access automatically and the member never re-enrols.

**Renewal rule:** a renewal extends from the **current expiry date**, not from today, so nobody loses days. If the plan already lapsed, it starts today.

**The fingerprint machine:** a BioMax unit, exact model **not yet confirmed** (it shows cloud icons, and the owner says it can connect to the internet). The code in `backend/app/device.py` already speaks the eSSL / ZKTeco **ADMS push protocol** (`/iclock/*`). It has never been tested on the real unit. Most of these machines speak **plain HTTP** only.

**The codebase today (github.com/saitejacodes/crm, last pushed commit `8d7e2a1`, 12 Nov 2026)**
- Backend: FastAPI + SQLAlchemy 2 + Pydantic 2 + PyJWT + bcrypt (`backend/app`). Routers: auth, plans, members, payments, attendance, dashboard, me, offers, devices (+ `/iclock`). 32 pytest tests pass.
- Frontend: React 19 + Vite + Tailwind 4 + react-router 7 (`frontend/src`). Pages: Dashboard, Members, MemberDetail, Payments, Attendance, Workouts, Offers, Plans, Machine, Team, Settings, Kiosk, Login, ChangePassword. A demo mode (`VITE_DEMO=1`) runs a fake in-browser server (`frontend/src/demo/server.ts`).
- Deploy files: docker-compose (Postgres + API + Caddy + backup) for a VPS.
- **The QR self-signup flow may exist only on Teja's laptop**: the pushed code has no public join endpoint, and `AddMemberModal.tsx` is still the old staff-typed form. Prompt 0 must find out which version is real.

**Target deployment (decided in this plan, see Prompt 9)**
- Database: **Neon Postgres** (free tier). Supabase also works because the app only needs plain Postgres, but read the comparison in Prompt 9.
- Web + API: **Vercel** for the trial, on a gym-name subdomain, for the first 2–3 months.
- The fingerprint endpoint `/iclock/*` probably needs **plain HTTP**, which Vercel cannot serve (Vercel force-redirects all HTTP to HTTPS with a 308, and this can't be turned off). Prompt 9 handles this.
- Budget: hosting ₹0 during the free trial. Buy a paid server only after the owner approves and actually uses the app.

---

## RULES FOR EVERY PROMPT (Claude Code must follow these)

1. **Read before writing.** Read every file you are about to change, plus its callers. Never rebuild a file from memory.
2. **Real data is sacred.** From the moment real members are imported, never run anything that deletes, truncates, re-creates tables, or re-seeds. No `create_all` on startup in production. Every schema change is an **Alembic migration** that you test upgrade **and** downgrade on a copy of the data.
3. **The machine is sacred.** Never queue a `DATA DELETE USERINFO` command unless the gym setting `device_sync_mode` is `full` **and** we hold a fingerprint backup for that person. Unknown machine users (people on the machine but not in our DB) must **never** be deleted by the app.
4. **Money is computed on the server only.** The client never sends a final amount, except the owner-only custom price, which needs a reason and is logged.
5. **Time:** store all timestamps as timezone-aware **UTC**. Calculate "today", plan dates and reports in **Asia/Kolkata**. Store plan start/end as `DATE` in gym local time. No mixing of naive local times with DB `now()`.
6. **Keep the owner UI simple:** one primary action per screen, plain language (no "UTR verification pending" jargon on buttons), Indian formats (₹1,000, 30 Nov 2026, 10-digit phone), works at 360px, tap targets at least 44px, and nothing that needs a mouse hover.
7. **Every change keeps or adds tests.** `python -m pytest -q` and `npm run build` (which runs `tsc --noEmit`) must pass before you say a step is done. Add tests for every business rule you touch.
8. **Keep the demo working.** If you change an API, update `frontend/src/demo/server.ts` the same way so the demo link still shows the real flow. If a demo feature can't be kept, say so in the report.
9. **Commit per step** with a clear message. Never commit `.env`, secrets, real member data or database dumps.
10. **End every prompt with a report:** what changed (files), what you tested and how, what you could not do and why, and any decision Teja must make. If a decision is not settled, **ask Teja; don't guess.**

---

## PROMPT 0 — Audit: what exists, what's done, what's missing (NO CODE CHANGES)

```
Read docs/PRODUCTION_PLAN.md fully (Context + Rules). This step is READ-ONLY: do not edit any file except creating docs/AUDIT.md.

1. Git state: run git status, git log --oneline -20, git branch -a, git stash list. Tell me whether there are uncommitted or unpushed changes, especially any QR self-signup / "join" flow (search for: join, signup, sign-up, self, qr, token, approve, pending member, request). Compare local HEAD with origin. If the QR flow exists only locally, list its files and how complete it is.

2. Run everything and record the results:
   - backend: pip install -r requirements.txt pytest httpx; python -m pytest -q (record the pass/fail count)
   - frontend: npm ci; npm run build (record TypeScript errors, warnings, bundle size)
   - start the API (uvicorn app.main:app) and the web (npm run dev), log in as the owner, and click through EVERY owner screen at desktop width and at 360px width (use Playwright screenshots). Note anything broken, confusing, slow or ugly.
   - also run the demo build (VITE_DEMO=1) and check it.

3. Write docs/AUDIT.md with these sections:
   A. "Working and production-ready": feature, file, evidence (test name or screenshot).
   B. "Exists but broken or half-done": what's wrong, exact file:line, how to reproduce.
   C. "Missing for the owner-dashboard launch": go through EVERY item in Prompts 1–10 of PRODUCTION_PLAN.md and mark it Done / Partial / Missing, with file references.
   D. "Bugs and risks found while reading": check AT LEAST these, and confirm or refute each one with file:line:
      - auth.tsx: on app load, ANY failure of /api/auth/me (including no internet) clears the token, so a network blip logs the owner out.
      - services.next_receipt_no counts rows, so two payments at the same moment can get the same receipt number (unique constraint error), and numbering restarts wrongly after any delete.
      - services.next_member_code uses max(id)+1 before insert, so it can race.
      - models use server_default=func.now() (DB clock, UTC on Postgres) while services.now_local() writes naive IST, so payment dates, "today's revenue" and the CSV export can be off by 5.5 hours.
      - main.init_db() calls Base.metadata.create_all() on every start, and there is no Alembic.
      - config.py has a default JWT secret "dev-secret-change-me" and owner password "admin123", and nothing stops production from starting with them.
      - No login rate limiting or lockout.
      - Dashboard reminderText() says "Renew in the app", but the member app is off in this phase.
      - Plans use duration_days (30/90/180/365), while the gym on paper most likely counts calendar months (joined 15 Jan, so monthly ends 14 Feb). Flag this as a decision for Teja.
      - User.phone is globally unique, so two members who share a family phone cannot both be added.
      - device.pin_of() uses our DB id as the machine user ID. That collides with the user IDs ALREADY on the gym's BioMax machine for the existing 80–100 members.
      - device.sweep() runs from device polls and would DELETE expired members from the machine once they exist in our DB. That is dangerous during import, when paper expiry dates may be wrong.
      - MemberApp, /api/me and the member login are reachable, but the member app is out of scope right now.
      - CSV export has no UTF-8 BOM, so ₹ and Telugu names may break in Excel.
      - Anything else you find.
   E. "Questions for Teja": a short numbered list.
4. Show me the summary table from section C and the top 10 risks from D, then STOP and wait for me.
```

---

## PROMPT 1 — Foundations: migrations, time, config safety, scope switch

```
Read docs/PRODUCTION_PLAN.md (Context + Rules) and docs/AUDIT.md first.

1. Alembic
   - Add alembic to backend/requirements.txt. Create backend/alembic.ini and backend/migrations/ with env.py reading DATABASE_URL from app.config.
   - Create a baseline migration "0001_baseline" matching the CURRENT models exactly (autogenerate, then read it by hand and fix it).
   - Remove Base.metadata.create_all() from startup. Replace init_db() with an explicit, idempotent command: `python -m app.manage init` (runs migrations, creates gym_settings if missing, creates the owner if no owner exists, seeds the 4 plans ONLY if the plans table is empty). Startup must never write to the DB.
   - Add `python -m app.manage create-owner` and `reset-owner-password` (interactive, no password in shell history).
   - Tests use the migrations too (conftest runs `alembic upgrade head` on a fresh SQLite/Postgres DB). Add a test that runs upgrade → downgrade → upgrade.

2. Time handling
   - All DateTime columns become timezone-aware (DateTime(timezone=True)) storing UTC. Set defaults in Python (datetime.now(timezone.utc)), not server_default=func.now().
   - services: now_utc(), today_local() (Asia/Kolkata date), local_day_bounds(date) -> (utc_start, utc_end). Use them everywhere: dashboard revenue (today, this month, last 6 months), payments date filters, CSV export, attendance days, punches, the kiosk, the device sweep.
   - API responses send ISO timestamps with offset. Frontend fmtDate/fmtTime format them in Asia/Kolkata explicitly (Intl with timeZone: "Asia/Kolkata"), so a phone set to another timezone still shows gym time.
   - Migration converts existing naive values (treat created_at as UTC and verified_at/check_in_at/punched_at as IST). Add tests around midnight IST (23:50 and 00:10).

3. Config safety
   - Settings gets ENV=development|production. In production, refuse to start (clear error) if JWT_SECRET is the default or shorter than 32 chars, if DATABASE_URL is SQLite, or if CORS_ORIGINS is empty. OWNER_PASSWORD is only used by `manage create-owner`, never at startup.
   - Add .env.example entries for every setting with comments. Add a Settings test.

4. Scope switch: member app off
   - Add setting MEMBER_APP_ENABLED (default false). When false: /api/me/* returns 403 "Member app coming soon", a member login gets a friendly "The member app is coming soon. Please contact the front desk." (don't issue a token), the Login page hides "New members: your first password is your mobile number", and App.tsx never routes to MemberApp. Keep all member code; don't delete it.
   - Owner/staff features must not depend on the member app (the QR join form in Prompt 3 is a separate public page, not the member app).

5. Fix the races found in the audit
   - Receipt numbers: a `counters` table (name PK, value) updated with SELECT … FOR UPDATE on Postgres (and a safe fallback for SQLite tests). Format R{yy}{mm}-{00001}, sequence per financial year (April–March, India), never reused. Test 20 concurrent verifications → 20 unique, gap-free numbers.
   - Member codes: assign after flush from a counter as well (M0001…). Existing codes never change.

Run all tests + build, commit "foundations: alembic, utc time, prod config guard, member app switch, safe counters", report.
```

---

## PROMPT 2 — Existing gym data: importing the 80–100 current members and linking the machine

This is the most important prompt. The gym is not new: real people are training there today with expiry dates on paper and fingerprints on the BioMax machine. Go-live must not lock anyone out, delete anyone's fingerprint or make them re-enrol.

```
Read docs/PRODUCTION_PLAN.md (Context + Rules) and docs/AUDIT.md first. Rules 2 and 3 apply strictly here.

GOAL: on go-live day the owner can get every current member into the app in about an hour, matched to their EXISTING machine user ID, with their CURRENT paid-till date, without collecting money again, without counting it as new revenue, and without the machine deleting or changing anyone until the owner says so.

1. Data model changes (Alembic migration 0002)
   - Member.device_pin: String(20), unique, nullable. This is the user ID on the BioMax machine. device.pin_of() returns member.device_pin, never member.id. New members get the next free PIN = max(numeric PINs in our DB ∪ PINs seen on the machine) + 1, so they never collide with existing machine users. Backfill: existing rows (test/demo data) get device_pin = str(id).
   - Membership.source: "app" | "import" | "adjustment" (default "app"). Imported periods have amount=0, list_price=NULL, and are EXCLUDED from all revenue figures, charts and the CSV revenue total (the CSV shows them with source "Opening balance").
   - Member.phone moves to a member-level field. User.phone uniqueness stays for owner/staff/trainer only. Members may share a phone (families). Show a warning "Another member uses this number: <name>" but allow it. (Member login is off this phase. Note in the report how member login will pick between members sharing a phone later.)
   - Member.source: "import" | "qr_join" | "desk", plus imported_at.
   - New table device_users: device_id, pin, name, privilege, has_fingerprint, template_count, raw, last_seen_at, member_id (nullable FK), unique(device_id, pin). This is our mirror of who is on the machine.
   - GymSettings.device_sync_mode: "off" | "add_only" | "full" (default "off"):
       off      = never send commands to the machine (we only READ users, fingerprints and punches)
       add_only = we may add/update users and restore fingerprints, but NEVER delete
       full     = also remove expired/disabled members (only if we hold their fingerprint backup, the existing rule)
     device.queue()/sync_member()/sweep() must respect this. Tests for each mode, including: in "off" and "add_only", an expired member is NEVER deleted.
   - audit_log table: at, user_id, action, entity, entity_id, before JSON, after JSON, reason. Write to it for: import, end-date adjustment, custom price, approve/reject join, payment confirm/reject, member disable/enable, plan/price change, offer change, sync mode change, settings change.

2. Reading the existing machine (no writes)
   - On ADMS handshake/registration, and from a button on the Machine page ("Read all users from machine"), queue the read-only commands DATA QUERY USERINFO and DATA QUERY FINGERTMP (and BIODATA where supported). Parse what the machine posts back (USER / FP / BIODATA lines in OPERLOG or table=USERINFO / FINGERTMP uploads; handle both forms, since firmware differs) into device_users, and store fingerprint templates as FingerTemplate rows once a device user is linked to a member (keep unlinked templates in device_users.raw until then).
   - These read commands are allowed even in sync mode "off". They are the ONLY commands allowed in "off".
   - The Machine page shows: machine online/offline, last seen, the number of users on the machine, how many have fingerprints, and a table of machine users (PIN, name on machine, fingerprint yes/no, linked member or "Not linked").
   - If the model turns out not to support ADMS, everything below must still work with manual entry of the machine user ID (step 3, option B).

3. Import screen: Owner → Members → "Bring in existing members" (a step-by-step wizard)
   Step 1, Prepare: explains in two sentences what will happen. Download a CSV/Excel template with columns:
     name*, phone*, machine_user_id, plan* (Monthly/Quarterly/Half-yearly/Yearly), paid_till* (DD-MM-YYYY), joined_on (DD-MM-YYYY), sex, father_or_husband_name, dob, height_cm, weight_kg, address, preferred_timing, purpose, last_amount_paid, notes
     Only the starred columns are required: the owner can fill the rest later from the paper forms.   Step 2, Choose a way:
     A. Upload the filled CSV/XLSX (accept both; parse dates DD-MM-YYYY, DD/MM/YYYY, YYYY-MM-DD; phones with +91, spaces or dashes; trim; title-case names).
     B. Quick entry on the phone: one member per screen, with a big form (name, phone, machine user ID chosen from the unlinked machine-user list with search, plan as 4 buttons, paid-till date picker, Save & next). Built for the owner sitting with the paper register.
     C. Start from the machine: the list of machine users (from step 2); for each, tap and fill phone + plan + paid-till.
   Step 3, Check (dry run, nothing saved yet): a table with a status per row: OK / Warning / Error.
     Errors: missing name/phone/paid_till, bad phone, unknown plan, machine user ID already linked to another member, duplicate row in the file.
     Warnings: phone shared with another member, paid_till more than 13 months away or more than 6 months in the past, machine user ID not found on the machine, name on machine differs a lot from the name in the file (show both), an existing member with the same phone + similar name (possible duplicate, offer "skip" or "update").
     The owner can fix a row inline or exclude it. Show totals: "84 ready, 3 warnings, 2 errors".
   Step 4, Import: one transaction. Each member gets User/Member (source=import), a Membership(source=import, status=active, start = paid_till − plan length + 1 day, end = paid_till, amount=0), and a device_pin link + device_users.member_id. If any row fails, nothing is saved and the error is shown. Idempotent: re-running the same file updates instead of duplicating (match on device_pin, else phone + name).
   Step 5, Result: "84 members added. 79 linked to the machine. 5 not on the machine yet: they need to enrol a finger." Offer to download the result CSV.

4. Owner tools needed for real-world corrections (owner only, every use logged with a required reason)
   - "Change end date" on a member: pick a new paid-till date (creates an "adjustment" membership row or edits the import row; never edits a paid "app" row silently).
   - NO pause / freeze feature: the gym does not freeze memberships. Don't build it. If a member was away, the owner uses "Change end date" with a reason.
   - "Member left": disable (keep history), and re-enable later.
   - Merge duplicate members (keeps payments and attendance; owner picks which name/phone to keep).

5. Go-live checklist screen: Machine page → "Go live with the machine"
   1) machine online, 2) users read from the machine, 3) X of Y machine users linked (list the unlinked ones, each with "link to member" or "ignore: staff/old member"), 4) a spot-check of 5 random members (owner confirms the paid-till date looks right), 5) choose the sync mode. Recommend "add_only" for the first 2 weeks, then "full" after the owner confirms that nobody wrong was blocked. Switching to "full" shows exactly who would be removed today and needs a typed confirmation.

6. Parallel-run support (the first 2 weeks)
   - The dashboard shows a yellow banner "Trial mode: machine sync is add-only" while not "full".
   - Daily "Mismatch report" on the Machine page: punches from machine users not linked to any member, members marked expired who still punched in, members we think are active but have no machine user.

7. Tests: CSV parsing (all date and phone formats), the dry-run rules, idempotent re-import, revenue excluding imports, PIN allocation never colliding, every sync mode, end-date adjustment and audit log, merge.

8. Update demo/server.ts with a sample machine user list and a sample CSV so the wizard can be shown in the demo.

Commit, then report with screenshots of each wizard step at 360px.
```

---

## PROMPT 3 — The QR "Add member" flow (visitor fills, owner approves)

```
Read docs/PRODUCTION_PLAN.md (Context + Rules), docs/AUDIT.md, and any QR/join code found in Prompt 0. If a local version exists, build on it and make it meet this spec. Don't start a second implementation.

BACKEND
1. Table join_requests: id, token_hash, created_by (owner/staff), created_at, expires_at, status (open | submitted | approved | rejected | expired | cancelled), the submitted fields (name, phone, gender, dob, address, emergency_contact_name, emergency_contact_phone, preferred_plan_id nullable, utr nullable, notes nullable), submitted_at, decided_by, decided_at, member_id (after approval), reject_reason, client_ip, user_agent.
2. POST /api/join-requests (owner/staff): creates a request with a random 32-byte token (store only its hash), valid for 20 minutes, single use. Returns the join URL https://<domain>/join/<token> and the id. Starting a new request cancels that staff user's previous open, unsubmitted one.
3. GET /api/public/join/<token>: returns only the gym name, logo, the active plan names + prices (+ any running automatic offer) and the form schema. It returns 410 "This link has expired. Please ask at the reception for a new QR." if expired/used/cancelled. It must NOT reveal any other member data.
4. POST /api/public/join/<token>: validates (name 2–80 chars; Indian mobile 10 digits starting 6–9, accept +91/spaces; dob optional and the age must be plausible; UTR optional, 6–30 chars [A-Za-z0-9] when given; length limits on everything; reject HTML). Marks it submitted. A token can be submitted ONCE, but allow "Edit my details" until the owner decides. Rate limit: 10 submits per IP per 10 minutes, and 30 public GETs per IP per minute.
5. GET /api/join-requests?status=submitted (owner/staff) and GET /api/join-requests/<id>. The owner screen polls every 3 seconds while the QR is open (or use SSE if simple). The response includes warnings: "phone already belongs to <member> (M0042)", meaning this may be a returning member, so offer "renew that member instead".
6. POST /api/join-requests/<id>/approve (owner/staff) body: { plan_id, method: "upi"|"cash", utr?: string, start_date?: date (default today, owner may pick, e.g. joined yesterday), fields the owner corrected, custom_amount + reason (owner only) }.
   In ONE transaction: create User+Member (source=qr_join, phone rules from Prompt 2), allocate device_pin, create Membership + Payment (status verified, receipt number), mark the request approved, write audit_log, and queue the machine add (respecting device_sync_mode). If the phone matches an existing member and the owner chose "renew existing", renew that member instead of creating a new one.
   Response: the member, the receipt, and "machine_user_id" so the UI can say "Ask them to put their finger on the machine: User ID 123".
7. POST /api/join-requests/<id>/reject { reason } and POST …/cancel.
8. The UTR is optional everywhere: payments with no UTR are fine. When a UTR is given it must be unique (409 with "This transaction ID was already used for <member> on <date>").
9. Cleanup: requests expire automatically (computed on read, no cron needed). Purge unsubmitted ones after 7 days.

PUBLIC FORM (frontend route /join/:token, outside the login, no app chrome, mobile-first, fast on 4G, works without an installed app)
- Header: gym logo + name. Language toggle: English / తెలుగు / हिंदी (put all strings in a small i18n file; ask Teja to check the Telugu/Hindi wording before launch).
- The fields MIRROR THE GYM'S EXISTING PAPER JOINING FORM (see "The gym's paper joining form" section at the end of this file), in the same order, so the owner sees the same information he is used to:
  1. Name*
  2. Father's name / Husband's name
  3. Date of birth (date picker; Age is calculated and shown, not typed)
  4. Sex*: Male / Female (2 big buttons, as on paper)
  5. Mobile number* (numeric keypad, +91 fixed)
  6. Residential address (multi-line)
  7. Height (cm) and Weight (kg): numeric, optional
  8. Educational qualification: optional
  9. Purpose of joining: chips (Weight loss / Weight gain / Fitness / Strength / Cardio / Other + text), optional
  10. Preferred timings: Morning / Evening chips (gym hours from Settings), optional
  11. Date of joining: hidden; set by the owner at approval (default today)
  12. Photo: optional "Take a selfie". If storage isn't set up yet, the owner can add it later from the member page. Photos go to object storage (Vercel Blob / Cloudflare R2 / Supabase Storage), never into the database; resize to at most 600px JPEG on the phone before upload.
  13. Emergency contact name + number (not on paper, but useful; optional)
  14. "Which plan are you joining?" (4 big cards with prices; optional, because the owner picks the final plan)
  15. "Paid by UPI? Transaction ID (optional)" with the help text "You can skip this. The reception will confirm your payment."
  16. TERMS & CONDITIONS: the gym's full T&C text (editable by the owner in Settings; ENGLISH ONLY, shown in English even when the form language is Telugu/Hindi; seed it from the paper form), shown in a scrollable box, then the checkbox "I have read and accept the terms & conditions" + "Type your full name as your signature". Store the accepted T&C version id, the typed name and the timestamp; this replaces the paper "Applicant Signature". The T&C includes the health line, so add an optional "Any health problem the trainer should know about? (e.g. heart condition, BP, recent injury)" field: show it only to owner/trainer, keep it out of exports and WhatsApp messages, and let the member leave it empty.
  17. Consent line under the button: "SV Fitness Gym stores these details only to manage your membership."
- Submit → a success screen: "Thanks <first name>! Show this screen at the reception. Your details are waiting for approval." plus a big tick and the request number.
- Expired link screen, and a no-internet message with retry. Keep entered values if submit fails.
- No personal data in the URL beyond the token. noindex meta.

OWNER UI
- "Add member" (Dashboard + Members) opens a full-screen sheet on the phone:
  Tab 1 (default) "Scan to fill": a big QR (at least 260px, high contrast, gym logo in the centre), a countdown "Valid for 19:42", "New QR" and "Show link" (copy / share on WhatsApp, for when the camera can't scan). Below it, live status: "Waiting for them to fill…" → when submitted, it slides to the approve view automatically, with a soft sound + vibration.
  Tab 2 "Fill it myself": the existing manual form (for people without a smartphone), with the same approve step at the end.
- Approve view: the submitted details (editable), any warnings, plan as 4 big buttons showing the price (with the offer price struck through if an offer runs), "Paid by" UPI / Cash buttons, UTR (optional), start date (default today), owner-only "Custom price" (amount + reason), a summary "Valid till 29 Dec 2026 · ₹1,000", and one big "Approve & add member" button + a smaller "Reject".
- After approval: the success screen "Rahul is a member now (M0153). Ask him to put a finger on the machine: User ID 153." with buttons "Send welcome on WhatsApp" (Prompt 6) and "Done". When the machine reports the fingerprint enrolment, show "Fingerprint saved" live if the screen is still open.
- The Dashboard "Waiting for approval" card lists submitted requests (in case the owner closed the sheet). There is a badge count in the nav.

TESTS: token single-use / expiry / cancellation, rate limits, validation, approve creates everything atomically (fail one step → nothing saved), duplicate phone → renew path, optional UTR, unique UTR when given, receipt numbering, audit log, machine command queued only per sync mode, the public GET leaks nothing.
Update demo/server.ts so the demo shows the QR flow (in the demo, a "Simulate visitor" button fills the form).
Commit, report with phone screenshots of the public form and each owner step.
```

---

## PROMPT 4 — Renewals, payments and the owner's money view

```
Read docs/PRODUCTION_PLAN.md (Context + Rules) first.

1. Plan length: implement what Teja decided in the audit questions. Default recommendation: plans have duration_months (1/3/6/12) and the end date = start + N calendar months − 1 day (15 Jan → 14 Feb; 31 Jan → 28/29 Feb). Keep duration_days for custom plans (e.g. a 15-day trial). Migration converts the 4 standard plans. Test month-end and leap-year edge cases.
2. Renew flow (MemberDetail → "Renew"): plan as 4 big buttons, UPI/Cash, UTR optional, the new end date shown BEFORE confirming ("Adds after the current end date 14 Dec, so it's valid till 13 Jan"), owner custom price with a reason. If lapsed, the owner may choose "start from today" (default) or "continue from the old end date" (for someone who was away but owes the gap; this is the owner's call). Fix the RenewModal date preview to use the same server rule (fetch a preview from the API, so the client never re-implements date math).
3. Undo: the owner can void a payment recorded by mistake within 24 hours (reason required, logged). Voiding reverses the membership period and re-syncs the machine (respecting sync mode). After 24 hours, only a correcting entry is allowed.
4. Receipts: a printable/shareable receipt page /receipts/:no (gym name, address, phone, member, plan, period, amount, discount + offer, method, UTR, receipt number, date). "Share receipt on WhatsApp" sends a short text with the key details (Prompt 6). Optional PDF via the browser print stylesheet.
5. Payments page (owner): filters Today / This week / This month / Custom range, and by method (UPI / Cash) and staff. Totals at the top: total, UPI, cash, discounts given. "Cash in hand today" (for the end-of-day cash count). The CSV export gets a UTF-8 BOM, DD-MM-YYYY dates, IST times, and separate columns for list price, discount, offer, custom reason, source, recorded by. Add an .xlsx export if simple (openpyxl).
6. The member-submitted "UPI payments to confirm" queue: in this phase it only appears if the member app is on. Hide it otherwise, so the owner doesn't see a permanently empty card.
7. Tests for all of the above.
Commit, report.
```

---

## PROMPT 5 — Owner dashboard: simplify and make it the owner's daily screen

```
Read docs/PRODUCTION_PLAN.md (Context + Rules) first. Use the frontend-design approach: calm, high-contrast, big numbers, the gym's logo/colours, no clutter.

1. Navigation (owner, the only user at launch): Today · Members · Payments · Machine · More (Plans & prices, Offers, Settings, Import, Audit log). Staff and trainers stay hidden. On the phone: a bottom tab bar with 4 tabs + More. On desktop: the sidebar. Hide Workouts and the Kiosk/QR check-in from the owner nav for this phase (keep the code; Settings has "Show extra features" toggles).
2. "Today" screen, top to bottom, on a 360px phone:
   a. One big primary button "Add member" (opens the Prompt 3 sheet) + a secondary "Renew a member" (a search-first picker: type 2 letters of the name/phone/ID, tap, renew).
   b. "Waiting for approval" (QR joins), only shown when not empty.
   c. Four figures: Active members · Expiring in 7 days · Expired in the last 30 days · Collected today (₹, owner only). Each one is tappable and opens the filtered member list.
   d. "Renew soon" list: name, plan, "ends in 3 days" / "ended 5 days ago", a "Remind" WhatsApp button (Prompt 6) showing "Reminded 2 days ago" when already sent, and "Renew". Sorted by urgency. Pagination after 20.
   e. "Tried to enter with an expired plan" (from machine punches), only when not empty.
   f. "Running offers" strip, only when not empty.
   g. Collections chart (last 6 months, owner only) and check-ins (last 14 days), below the fold. They must label imported opening balances as excluded.
   h. Trial-mode banner (Prompt 2) and "Machine offline since 10:42" warning when the machine hasn't polled in 10 minutes.
3. Members list: search-first (name, phone, member ID, machine ID); filter chips Active / Ending soon / Expired / No plan / Left; sort by end date; on the phone, cards instead of a wide table; show a "Fingerprint ✓" badge. A "Call" and a "WhatsApp" icon on each card.
4. Member detail: the big status gauge, paid till, plan, machine user ID + fingerprint state, and the actions Renew / Remind / Change end date / Left. Then a timeline of payments, periods, adjustments and visits.
5. Loading, empty and error states on every screen (skeletons, not spinners only; friendly empty text; "Couldn't load. Retry" on failure). Optimistic UI for approve/renew with a rollback on error. Toasts in plain language.
6. Performance: the dashboard endpoint must answer in under 300 ms with 500 members (add an index on memberships(member_id, status, end_date), compute statuses in SQL or cache per request, no N+1 — the blocked-punches loop currently does db.get per punch, so fix it). Test with a seeded 500-member DB.
7. PWA: manifest (gym name, icon, theme colour), installable on Android, a service worker that caches the app shell only (never API data), an "Install app" hint for the owner, and an offline banner.
8. Accessibility: labels on all inputs, focus states, colour contrast AA, status never shown by colour alone.
9. Playwright screenshots of every owner screen at 360px and 1280px in the report.
Commit, report.
```

---

## PROMPT 6 — WhatsApp reminders and messages (free, one tap)

```
Read docs/PRODUCTION_PLAN.md (Context + Rules) first.

Fully automatic WhatsApp needs the WhatsApp Business (Meta Cloud) API, which charges per message and needs Meta business verification. That is NOT for this phase. Build excellent ONE-TAP messages using click-to-chat links (https://wa.me/91XXXXXXXXXX?text=...): the owner taps, WhatsApp opens with the message ready, and he presses send. Design the code so the Cloud API can be plugged in later behind the same "send" function.

1. Message templates in Settings (owner can edit; each has English + Telugu + Hindi variants; a per-member language preference defaults to the gym default):
   - reminder_before ("Hi {first_name}, your {gym_name} {plan} plan ends on {end_date}. Renew at the reception or pay ₹{price} by UPI to {upi_id}. Thank you!")
   - reminder_expired ("Hi {first_name}, your {gym_name} membership ended on {end_date}. We miss you! Renew any time at the reception.")
   - welcome (after approval: member ID, valid till, gym timings, "put your finger on the machine once to enrol")
   - receipt (receipt number, amount, plan, valid till)
   - offer (for running offers)
   Placeholders: {first_name} {name} {member_code} {plan} {end_date} {days_left} {price} {offer_name} {offer_price} {upi_id} {gym_name} {gym_phone} {timings} {receipt_no} {amount}. Validate templates on save (unknown placeholders = error) and show a live preview. NEVER say "renew in the app" while the member app is off.
2. A UPI pay link in the reminder: optional; include the upi://pay?pa=…&am=…&tn=<member code> link only if the owner enables it (some phones don't make upi:// clickable inside WhatsApp, so keep the UPI ID in the text too).
3. Reminder tracking: table message_log (member_id, kind, sent_by, opened_at, channel="wa_link"). Clicking "Remind" logs it before opening WhatsApp. The UI shows "Reminded today / 2 days ago", and the dashboard list can hide members reminded in the last 2 days (toggle).
4. "Reminder round" mode: Dashboard → "Send today's reminders (12)". It walks through the list one by one: shows the message, "Open WhatsApp", and on return, "Sent ✓ / Skip / Next". (WhatsApp does not allow bulk sends through links, so this is the fastest legal way.)
5. Reminder rules in Settings: remind at 7, 3 and 1 days before, and 1, 3 and 7 days after expiry (editable). The Today list shows who is due a reminder today according to these rules.
6. Phone handling: strip spaces/dashes/+91/leading 0; refuse to build a link for an invalid number and show "Fix phone number" instead.
7. Open the link correctly: on Android/iOS use wa.me (opens the app); on desktop, open WhatsApp Web in a new tab. Test the encoding of ₹, Telugu, emojis and line breaks.
8. Tests for template rendering, placeholder validation, phone normalisation, reminder-due rules and the log.
Commit, report.
```

---

## PROMPT 7 — Login and account fixes

```
Read docs/PRODUCTION_PLAN.md (Context + Rules) first. Before changing anything, ask me which login problem I personally hit, if it isn't covered below, and reproduce it.

1. Stay logged in reliably: in auth.tsx, only clear the token when /api/auth/me returns 401. On a network error or 5xx, keep the token, show "Can't reach the server. Retry", and retry. Test this with the network offline.
2. Sessions: move from a 30-day JWT in localStorage to an access token (about 1 hour) + a refresh token in an httpOnly, Secure, SameSite=Lax cookie (30 days, rotated on use, stored hashed in a sessions table with device name/IP/last used). Add a User.token_version: changing the password, disabling the user or "Log out of all devices" bumps it and kills every session. If cookies are a problem on the chosen host (API and web on different domains), keep both on the same domain (/api on the same origin, see Prompt 9) rather than weakening this.
3. Brute force: limit failed logins to 5 per phone per 15 minutes and 20 per IP per 15 minutes, then "Too many attempts. Try again in 15 minutes." The audit found a limiter already exists but keeps its counts in server memory, which resets on every Vercel cold start and isn't shared between instances. Move the counts into the database (a login_attempts table, or a generic rate_limits table also used by the public join endpoints in Prompt 3), with old rows cleaned up automatically. Log failed logins. Use the same generic error message for a wrong phone and a wrong password.
4. Login page: a phone field with a fixed "+91" prefix and a numeric keypad (accepts a pasted +91 / 0 / spaces), a show/hide password eye, Enter to submit, a disabled button while busy, autocomplete attributes so Android/Chrome save the password, the gym logo, and no member hints in this phase. "Forgot password?" → "Ask the owner to reset it" for staff; for the owner: the manage command, plus an optional recovery code shown once at setup (store a hash) or an email reset if Teja configures SMTP (ask).
5. Owner can reset staff passwords (exists, but check it). Staff are forced to change their password on first login (must_change_password flag). Password rules: at least 8 characters, not equal to the phone number, not in a small common-password list.
6. Roles: verify every owner-only endpoint returns 403 for staff and trainers (add a parametrised test over all routes), and that the money figures never reach staff in any response (dashboard, payments, exports).
7. Redirect after login keeps the page the owner was on (`next`), only for same-site paths.
8. Remove the default owner 9999999999/admin123 from production paths entirely (Prompt 1 covers startup; also check README and docs).
Commit, report.
```

---

## PROMPT 8 — Fingerprint machine: make it real

```
Read docs/PRODUCTION_PLAN.md (Context + Rules), backend/app/device.py and the tests first. Teja will give you the BioMax model number and a photo of its Comm / Cloud Server settings menu. If you don't have them, ask before going further.

1. Research the exact model: does it support ADMS / "Cloud Server" push? HTTP only, or HTTPS too? Domain name or IP only? Custom port? Which firmware? Record the findings in docs/MACHINE.md with sources. If it doesn't support ADMS, document the options (firmware update, the BioMax/eSSL cloud software API if any, a cheap Windows/Raspberry Pi bridge at the gym using the pull SDK, or keeping manual machine entry with the app as the source of truth plus a daily "changes to make on the machine" list) and STOP for my decision.
2. Harden the ADMS code: handle both the OPERLOG-embedded and the table=USERINFO/FINGERTMP/BIODATA upload formats; GBK/UTF-8 names; timezone (the machine's clock is IST, so convert to UTC on store); duplicate punches; ATTLOG stamps; the command result codes (log failures with the meaning of the code); retry failed commands at most 3 times, then flag them on the Machine page; never send more than 20 commands per poll.
3. Machine page: a live status, last seen, queue length, failed commands with "Retry", latest punches with the result (ok / expired / unknown), a "Read users from machine" button, the sync mode switch (Prompt 2), and a "Test this member" button (pushes one member and shows the result).
4. Write the exact 15-minute on-site test script for go-live day (README already has a draft; update it for sync modes and the import): connect the machine to the gym Wi-Fi, set the server address, check it appears online, read users, link users, enrol one test person, test add_only, then test full with one test person only.
5. Tests with recorded real request bodies from the machine (Teja captures them on day 1 from the API log; add a debug flag that logs raw /iclock bodies to a table for 7 days).
Commit, report.
```

---

## PROMPT 9 — Database + hosting: Neon (or Supabase) and Vercel, done properly

```
Read docs/PRODUCTION_PLAN.md (Context + Rules) and docs/MACHINE.md first.

DATABASE (decision: Neon Postgres free tier; Supabase works too, see the comparison below)
1. Use psycopg (v3) or keep psycopg2. Read DATABASE_URL from env; for serverless, use Neon's POOLED connection string (-pooler host) with sslmode=require, and SQLAlchemy poolclass=NullPool (or pool_size=1, max_overflow=0) when running on Vercel. For migrations, use the DIRECT (non-pooled) URL: DATABASE_URL_DIRECT.
2. A Neon "dev" branch for testing migrations against a copy of production data before running them on main.
3. Backups beyond Neon's short free restore window: a GitHub Actions workflow (cron daily 02:00 IST) runs pg_dump against the direct URL, gzips it, encrypts it with age/gpg (key in repo secrets), and uploads it to a private destination Teja chooses (Google Drive via rclone, Cloudflare R2 free tier, or a private GitHub release in a private repo). Keep 30 days. Also a weekly members CSV emailed/available to the owner. Document a restore drill and actually test a restore into a Neon branch.
4. If Teja chooses Supabase instead: same code, just use the Supabase Postgres connection string (the transaction pooler on port 6543 for the app, the direct/session connection for migrations), disable prepared statements if using psycopg3 with the transaction pooler, keep our own auth (don't mix in Supabase Auth now), and keep the GitHub Actions backup (the Supabase free tier has no backups). Note that a free Supabase project pauses after about a week of low activity; the machine's polling normally keeps it active, but add an uptime ping too.

HOSTING
5. Web: deploy the Vite frontend to Vercel. Serve the API on the SAME domain under /api (Vercel FastAPI/Python function via vercel.json rewrites) so the refresh-token cookie is first-party and there's no CORS. Make sure there are no background threads/tasks (the sweep already runs lazily from device polls; also expose a protected POST /api/cron/sweep and call it from Vercel Cron or GitHub Actions hourly as a safety net). Cold start must stay under about 2 s: lazy imports, no create_all.
6. Environment variables on Vercel: ENV=production, DATABASE_URL (pooled), DATABASE_URL_DIRECT, JWT_SECRET, CORS_ORIGINS, MEMBER_APP_ENABLED=false, GYM_TIMEZONE. Separate Preview and Production values. A Preview deploy must NEVER point at the production database.
7. THE FINGERPRINT MACHINE PROBLEM: Vercel redirects every HTTP request to HTTPS (308) and this can't be disabled. Most BioMax/eSSL machines push over plain HTTP and don't follow redirects. Depending on docs/MACHINE.md:
   a. The machine supports HTTPS + a domain: point it at https://<vercel-domain>/iclock. Done.
   b. HTTP only: put the /iclock traffic on a host that accepts plain HTTP:
      - Option 1 (cheap, recommended once the owner approves): a custom domain on Cloudflare (free plan) with "Always Use HTTPS" OFF for iclock.<domain>; Cloudflare accepts HTTP from the machine and forwards it to the origin over HTTPS.
      - Option 2: a small VPS running only the API (the existing docker-compose + Caddy already serves /iclock on port 80).
      Document the steps for both and implement whichever Teja picks.
   During the free trial, the dashboard works on Vercel even before the machine is connected (sync mode "off").
8. Note for Teja (put this in the report): Vercel's free Hobby plan is meant for personal, non-commercial use. A paying client's production app should move to Vercel Pro or the VPS once the trial ends. Check Vercel's current terms.
9. Domain: start with <gymname>.vercel.app; later sv-fitness-gym.in or similar. CORS, cookie domain and the join QR URL all come from one PUBLIC_BASE_URL setting.
10. Monitoring: /api/health checks the DB; a free uptime monitor (UptimeRobot/BetterStack) emails Teja if it's down; Sentry (free) for backend + frontend errors with personal data scrubbed (no phones/names in events).
11. A deploy checklist in docs/DEPLOY.md: migrate (direct URL) → deploy → smoke test (login, dashboard, QR join on a real phone over 4G, renew, receipt, WhatsApp link, machine status) → rollback steps (Vercel instant rollback; migrations must be backward-compatible for one release).
Commit, report.
```

**Neon vs Supabase, short version (for Teja):** the app only needs plain Postgres, because it has its own login, so Supabase's extra features (Auth, Storage, realtime) wouldn't be used. Neon's free tier gives 1 GB, scales to zero and wakes automatically, and lets you restore to any point in the last 6 hours. Supabase's free tier gives 500 MB, pauses after about a week of low activity (you resume it by hand), and has no backups. **Pick Neon** unless you specifically want Supabase's table editor or file storage (for member photos later). Either way, keep the daily GitHub Actions backup.

---

## PROMPT 10 — Final production check (do this last, with fresh eyes)

```
Read docs/PRODUCTION_PLAN.md and every docs/*.md. Act as a strict reviewer who did NOT write this code.

1. Run all tests, the build, a type check, ruff/eslint, and pip-audit / npm audit (fix high/critical).
2. Security review: auth on every route (generate the route × role matrix from FastAPI and test it), the public join endpoints (no data leak, rate limits, token entropy, expiry), SQL injection (no raw SQL with f-strings), XSS (no dangerouslySetInnerHTML with user data), the CSV injection guard (prefix cells starting with = + - @ with '), secrets not in the repo or the frontend bundle, security headers (CSP, HSTS, X-Content-Type-Options, frame-ancestors none), cookies Secure/HttpOnly/SameSite.
3. Data-safety review: no code path can delete a member, payment or machine user without the rules in Rules 2–3; the migrations are reversible; the backup + restore drill was actually run.
4. Real-life rehearsal on the deployed preview with a copy of the data:
   - import a 100-row CSV with realistic messy data (shared phones, bad dates, Telugu names);
   - 3 QR joins on real phones (Android Chrome, iPhone Safari, an old Android), one with no UTR;
   - 5 renewals (early, on the day, lapsed), 1 custom price, 1 void;
   - the reminder round for 10 members;
   - the owner on a 4G phone: every action under 2 taps from Today, every screen under 2 s.
5. Write docs/OWNER_GUIDE.md: a one-page guide for the owner in simple English (plus Telugu if Teja provides it), with screenshots: add a member with the QR, approve, renew, remind, check the money, what to do if the machine is offline.
6. Write docs/GO_LIVE.md: the day-by-day plan: day 0 import + machine read (sync "off"), days 1–14 parallel run with paper + "add_only", day 15 review the mismatch report with the owner → "full", day 30 check-in with the owner.
7. Final report: everything done, what's left, known limits, monthly running cost (₹0 trial; what costs money after), and a list of things for the members' app phase.
```

---

## Decisions Teja should settle with the owner (Claude Code will ask about these)
1. The real prices for Monthly / Quarterly / Half-yearly / Yearly, and whether a month means a calendar month or 30 days.
2. The BioMax model number + a photo of its Comm / Cloud Server menu.
3. Paper register format, so the import template matches it. (The joining form is known, see the section at the end; still need a photo of the register/book where renewals and paid-till dates are written, if there is one.)
4. (Decided) The owner IS the desk staff: one person runs the reception. See "Already decided" below.
5. Message languages: English only, or Telugu/Hindi too? Who checks the translations?
6. Neon or Supabase (recommendation: Neon), and where daily backups go (Google Drive, R2, or a private repo).
7. After the trial: the Cloudflare + own domain option, or a small VPS, for the machine connection.

8. The full Terms & Conditions text (part of it is hidden in the photo Teja shared). The T&C stays in English only (decided).
9. Gym address and phones for the app: the paper form says "Plot No.591, Vinayaka Hills, Phase-2, Almasguda, R.R. Dist." with 9666497747 and 9666645114, but the repo's .env.example has a B.N Reddy Nagar address and only 9666645114. Which is correct?

Already decided:
- The gym does NOT pause or freeze memberships, so there is no pause feature.
- The Terms & Conditions are in English only. Don't translate them.
- The owner and the desk staff are the SAME person. At launch there is exactly ONE login: the owner. Don't build anything new for staff or trainer accounts; hide "Staff and trainers" from the nav (keep the code and the role checks working, so a staff login can be added later). Don't show "Recorded by <staff>" columns or staff filters in the owner UI for now. Any "owner/staff" in the prompts above means the owner.

---

## The gym's paper joining form (from a photo Teja shared)

Header: SV FITNESS GYM, Fitness & Cardio Centre, Ladies & Gents. Plot No.591 Vinayaka Hills, Phase-2, Almasguda, R.R. Dist. Cell: 9666497747, 9666645114.

Fields, in this order: Name · Father's Name/Husband's Name · Date of Birth · Age · Educational Qualification · Purpose of Joining · Date of Joining · Preferred Timings · Residential Address · Phone · Sex (Male / Female) · Height (cms) · Weight (kgs) · a photo box. (The handwritten number in the photo box is NOT used by the app; ignore it.)

Terms & Conditions (items 8–15 are partly hidden in the photo; get the full text from the owner):
1. Dress code: track / T-shirt & lower is a must.
2. Chewing tobacco, gutkhas, bubblegum is strictly prohibited.
3. Payment should be made within the due date.
4. If any damage is caused by the person or a person related to him, or anyone handling the instrument, he will be held responsible for that damage and charged for replacement.
5. Passing comments & disturbing others will lead to cancellation of membership without any prior notice.
6. Membership fee is not refundable.
7. During festivals / Sundays only the morning session will be kept open.
8. Management has the right to change the fee structure.
9. Cardiac patients must consult the doctor and should follow their suggestions; if not, we are not responsible.
10. Membership: the applicant should sign the application after abiding by the above.
11. Management is not responsible for any kind of health hazards during the time spent in the gym.
12. Health problems should be informed to the instructor before joining, else management is not responsible.
13. If members are waiting for an opportunity on the joggers, make way for others after fifteen minutes.
Ends with: Applicant Signature · SV Fitness Gym Signature.

Use for the app:
- The QR join form fields (Prompt 3) and the import columns (Prompt 2) follow this form.
- Seed the T&C text in Settings from this list (marked "please confirm" until the owner checks the hidden lines).
- Rule 7 means the gym timings in Settings need a "Sundays & festivals: morning only" line, and the WhatsApp templates should use {timings}.
- Rule 6 ("not refundable") means the void action in Prompt 4 is for MISTAKES only. Label it "Recorded by mistake", not "Refund".
- Rule 3 ("payment within due date") matches the reminder rules in Prompt 6.
- Update GYM_ADDRESS / GYM_PHONE defaults once Teja confirms decision 9.
