# Deploying: Supabase + Vercel (and the VPS option)

How the app goes live, what each setting means, and how to roll back. Nothing here has been run against a
real Supabase or Vercel account yet. Do each step yourself and tick it off.

**Decided (question 87): Supabase.** The repository is `github.com/saitejacodes/gymapp` (private).

## The free month

The first month costs ₹0. Pay only after the owner says yes.

| Part | Free choice |
|---|---|
| Website and API | Vercel Hobby, at `svfitness.vercel.app` |
| Database | Supabase free plan, Mumbai |
| Backups and the hourly check | GitHub Actions (private repository) |
| Uptime alerts | UptimeRobot free |
| Domain | none yet: the `.vercel.app` address is free |

Why Supabase and not Neon: the machine checks in every 10 seconds, so the database never sleeps. Neon's free
plan (100 compute-hours a month) would stop around day 16. Supabase's free database runs all the time on shared
compute. Its limits: 500 MB (plenty for one gym), it pauses after a week with no activity (the machine and the
uptime monitor keep it active), and it has no backups of its own (the daily GitHub backup covers that).

The machine joins the free month only if its menu has HTTPS and takes a domain name (section 6a). Otherwise
the owner uses the app without the machine for the month, and it is connected after paying (section 6b).

**After the month:** the domain `svfitness.in` (about ₹500–1,000 a year), then either Vercel Pro (about $20 a
month) plus Supabase Pro, or one VPS with everything (about ₹700 a month). Vercel's free Hobby plan is for
personal, non-commercial use: fine for a short trial, not for the paying gym.

## What runs where

| Part | Where | Notes |
|---|---|---|
| Web app (React) | Vercel | static files from `frontend/dist` |
| API (`/api/*`) | Vercel, same domain | one Python function, `api/index.py`. Same domain keeps the sign-in cookie first-party, with no CORS. |
| Machine (`/iclock/*`) | Vercel, or see "The fingerprint machine" | the machine may need plain HTTP, which Vercel can't serve |
| Database | Supabase Postgres, Mumbai (`ap-south-1`) | Vercel's function runs in `bom1` (Mumbai), next to it |
| Hourly machine check | GitHub Actions, `.github/workflows/cron-sweep.yml` | a safety net; the machine's own polls also run it |
| Daily backup | GitHub Actions, `.github/workflows/backup.yml` | encrypted, kept 30 days |

## 1. Supabase (database)

1. Sign in with GitHub (use the gym's Google/GitHub account). Make two projects, both in **Mumbai
   (ap-south-1)**, each with a long database password (save both in a password manager):
   - `svfitness`: the real one.
   - `svfitness-test`: Preview deploys and migration tests. The free plan allows two projects.
2. In each project: **Connect** (top of the dashboard). Copy two addresses:
   - **Transaction pooler** (port **6543**): the app uses this. Goes in `DATABASE_URL`.
   - **Session pooler** (port **5432**): migrations and backups use this. Goes in `DATABASE_URL_DIRECT`.
   Both look like `postgresql://postgres.<project-id>:<password>@aws-0-ap-south-1.pooler.supabase.com:<port>/postgres`.
   If the password has symbols like `@`, `#` or `/`, pick one without them (they break the address).
   Don't use the "Direct connection" (`db.<project-id>.supabase.co`): it only works over IPv6, which Vercel
   and GitHub Actions don't have. The app refuses to start if the two addresses are swapped.
3. Don't turn on Supabase Auth, Storage or the Data API: the app has its own sign-in and only needs Postgres.
4. Do steps 1 and 2 of "First deploy" (migrate) before importing the project on Vercel: Vercel deploys as soon
   as a project is imported.

To test a new migration first: run it against `svfitness-test` and check the app on a Preview deploy, then do
production.

## 2. Vercel (web + API)

1. **Add New → Project**, import `saitejacodes/gymapp`, and name the project **`svfitness`** so the address is
   `svfitness.vercel.app` (if Vercel adds letters, add `svfitness.vercel.app` under Settings → Domains). (It deploys at once. Until the environment variables
   are set it fails to start, which is expected; redeploy after step 2.) Leave the root directory as the repository root:
   `vercel.json` there builds the frontend and the Python function.
2. Environment variables. Set **Production** and **Preview** separately. A Preview deploy must NEVER point at
   the production database.

| Variable | Production | Preview |
|---|---|---|
| `ENV` | `production` | `production` |
| `DATABASE_URL` | `svfitness`, transaction pooler (6543) | `svfitness-test`, transaction pooler |
| `DATABASE_URL_DIRECT` | `svfitness`, session pooler (5432) | `svfitness-test`, session pooler |
| `JWT_SECRET` | `openssl rand -hex 32` | a different one |
| `PUBLIC_BASE_URL` | `https://svfitness.vercel.app` (later the gym's domain) | the branch address, `https://<project>-git-<branch>-<team>.vercel.app` |
| `TRUSTED_PROXY_HEADER` | `x-real-ip` | `x-real-ip` |
| `PRODUCTION_DB_HOST` | `db.<svfitness project id>.supabase.co` (only used to recognise it) | the same value |
| `CRON_SECRET` | `openssl rand -hex 32` (same value as the GitHub secret) | leave empty |
| `GYM_TIMEZONE` | `Asia/Kolkata` | `Asia/Kolkata` |
| `MEMBER_APP_ENABLED` | `false` | `false` |
| `PUBLIC_MACHINE_HOST` | see "The fingerprint machine" | leave empty |
| `PUBLIC_MACHINE_PORT` | `80`, or `443` with HTTPS | |
| `PUBLIC_MACHINE_HTTPS` | `1` only if the machine uses HTTPS | |

Vercel's form ticks every environment by default. Untick **Preview** for each production value. As a safety
net, `PRODUCTION_DB_HOST` is set everywhere, and a Preview deploy pointing at that project refuses to start.

`CORS_ORIGINS` isn't needed: it defaults to `PUBLIC_BASE_URL`. The QR join link also comes from
`PUBLIC_BASE_URL`, so changing the domain later is one setting.

3. Check a Preview deploy before the first production one: `/api/health`, a sign-in, and
   `/iclock/cdata?SN=test` (it should answer `OK`, and the serial shows on the Machine page as trying to connect).

## 3. First deploy, in this order

1. **Migrate and set up**, from a laptop with the repository and Python 3.12 or newer:
   ```bash
   cd backend
   pip install -r requirements.txt
   DATABASE_URL='<pooled>' DATABASE_URL_DIRECT='<direct>' python -m app.manage init
   ```
   It applies the migrations through the direct address and, the first time only, creates the gym
   settings, the 4 plans and the owner login. It asks for the owner's password at a hidden prompt.
   It never deletes anything, so running it again is safe.
2. **Deploy** on Vercel.
3. Open `https://svfitness.vercel.app/api/health`. It must say `"ok": true` and `"schema": "current"`.
   - `"schema": "behind"` (503): the code is newer than the database. Run step 1 again.
   - `"schema": "not_set_up"` (503): step 1 was never run against this database.
   - `"db": "down"` (503): wrong `DATABASE_URL`, or the Supabase project is paused (Supabase → Restore project).

## 4. Smoke test (every deploy)

On the owner's phone, over mobile data (not the gym Wi-Fi):
- [ ] Sign in; the dashboard loads.
- [ ] Add member by QR: scan the code with another phone over 4G, fill the form, approve it.
- [ ] Renew a member with cash; the receipt opens.
- [ ] A WhatsApp reminder link opens WhatsApp with the message ready.
- [ ] Machine page: the server address is shown, the machine shows as connected (once set up).
- [ ] Sign out, sign in again.

## 5. Rolling back

- **Code:** Vercel → Deployments → the last good one → **Instant Rollback**. Takes seconds.
- **Database:** migrations must work with the previous release's code for one release (add columns, don't
  rename or drop them in the same release). Then a code rollback never needs a database rollback.
- **Data lost or broken:** Supabase's free plan has no backups of its own, so restore the latest daily backup
  (section 8; at most a day lost). Supabase Pro adds its own daily backups.

## 6. The fingerprint machine

Vercel redirects every plain HTTP request to HTTPS (308), and that can't be switched off. Many eSSL / BioMax
machines only send plain HTTP and don't follow redirects. Which option applies depends on the machine model
(question 2). Look at its **Comm → Cloud Server** menu:

**a. The menu has "HTTPS" and takes a domain name.** Set `PUBLIC_MACHINE_HOST=svfitness.vercel.app`,
`PUBLIC_MACHINE_PORT=443`, `PUBLIC_MACHINE_HTTPS=1`. The machine points straight at Vercel. Done.

**b1. HTTP only: a domain on Cloudflare (free). Recommended.**
1. Buy the gym's domain, and put its DNS on Cloudflare (free plan).
2. In Vercel, add the domains `<domain>` and `iclock.<domain>` to the project.
3. In Cloudflare DNS, the main domain points at Vercel **DNS only (grey cloud)**, so Vercel still sees each
   visitor's own address for sign-in limits. Only `iclock` is a CNAME to `cname.vercel-dns.com`, **proxied
   (orange cloud)**.
4. SSL/TLS mode **Full (strict)**, and **Always Use HTTPS** off (it only affects the proxied `iclock` host;
   Vercel still sends the main site to HTTPS itself).
5. Set `PUBLIC_MACHINE_HOST=iclock.<domain>`, port 80, HTTPS off.

Cloudflare takes the machine's plain HTTP and passes it on to Vercel over HTTPS. **Check on the day** that
Vercel issues its certificate for `iclock.<domain>` while it is behind Cloudflare. If it doesn't, turn the
orange cloud off for a minute, let Vercel issue it, then turn it back on.

**b2. HTTP only: a small VPS.** Run the existing `docker-compose.yml` (README, "Running it on a server").
Caddy already serves `/iclock/*` on port 80 without a redirect. Either everything moves to the VPS, or the
VPS runs only the API for the machine and points at the same Supabase database.

Until the machine is connected, the dashboard works on Vercel as it is (sync mode "Off").

**Upload size:** Vercel accepts at most 4.5 MB per request. A machine that sends all its users and
fingerprints in one go (Read users) with more than about 1,500 fingerprints would be refused. The gym's
100 members are far below that.

## 7. The hourly machine check

Scheduled GitHub workflows run only from the default branch (`main`), so these start once this work is merged.

The machine's own polls already run the check every hour. If the machine is offline, nothing needs adding
anyway, so this is only a safety net. In GitHub → the repository → Settings → Secrets and variables → Actions:
- variable `APP_URL` = `https://svfitness.vercel.app`
- secret `CRON_SECRET` = the same value as on Vercel

Then Actions → "hourly machine check" → **Run workflow** once. It should end with `{"ok": true, ...}`.

GitHub pauses scheduled workflows in a repository with no commits for 60 days. If that happens, Actions shows
a banner with an **Enable** button.

## 8. Backups

Supabase's free plan keeps no backups, so this daily copy is the only one. Set it up before real members go in.

**One-time setup** (on Teja's laptop, `brew install age`):
```bash
age-keygen -o gym-backup-key.txt
```
It prints a public key (`age1...`). Keep `gym-backup-key.txt` offline (a password manager, and a USB stick).
Without it the backups can't be opened, and it is never stored on GitHub.

GitHub secrets: `DATABASE_URL_DIRECT` (`svfitness`, session pooler) and `BACKUP_AGE_RECIPIENT` (the `age1...` key).
Like the hourly check, it only runs once the variable `APP_URL` is set (section 7). Then run it once by hand:
Actions → "daily backup" → **Run workflow**.

Every day at 02:00 IST, `.github/workflows/backup.yml` dumps the database, compresses and encrypts it, and keeps
it as a workflow artifact for 30 days (Actions → "daily backup" → a run → Artifacts). Moving the copies to
Google Drive or Cloudflare R2 instead is question 89.

**Restore drill (once a month, and before go-live):**
1. Download the newest backup from Actions, and unzip it.
2. On a laptop: `brew install postgresql@17 age`, start it (`brew services start postgresql@17`), and make an
   empty database: `createdb restore_test`. (Needs psql 17.6 or newer.)
3. Run:
   ```bash
   RESTORE_URL='postgresql://localhost/restore_test' AGE_KEY_FILE=gym-backup-key.txt \
     scripts/restore_drill.sh gym-2026-12-01.sql.gz.age
   ```
   It refuses any database that already has tables, which is the real protection. It also refuses
   production if `DATABASE_URL` is set in that terminal.
4. It prints the counts and the money total. Run `python -m app.manage summary` against production and
   compare. Payments and members may differ by what happened since 02:00, nothing more.
5. Delete it: `dropdb restore_test`.

## 9. Monitoring

- **Uptime:** a free UptimeRobot (or BetterStack) monitor on `https://svfitness.vercel.app/api/health`, every
  15 minutes, emailing Teja. A 503 means down. Each check runs a small database query, which should count as
  activity, so the free Supabase project doesn't pause while the machine isn't connected yet. Watch for
  Supabase's "project will be paused" email in the first week.
- **Error reports (Sentry):** not added yet. It needs an account; question 90.

## Neon instead of Supabase

Same code. Neon project in Singapore (then set the Vercel region back to `sin1` in `vercel.json`), Postgres 17.
`DATABASE_URL` is the pooled address (host with `-pooler`), `DATABASE_URL_DIRECT` the direct one, both ending
with `?sslmode=require`; `PRODUCTION_DB_HOST` is the `main` branch's host; Preview uses a `dev` branch. The free
plan's 100 compute-hours a month run out around day 16 once the machine is connected (question 93).

## Changing the domain later

1. Add the domain in Vercel.
2. Change `PUBLIC_BASE_URL` (and `PUBLIC_MACHINE_HOST` if the machine uses it), then redeploy.
3. Join links already sent to visitors point at the old address. Send them a new one.
4. Everyone signs in once more: the sign-in cookie belongs to the old address.
