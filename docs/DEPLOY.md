# Deploying: Neon + Vercel (and the VPS option)

How the app goes live, what each setting means, and how to roll back. Nothing here has been run against a
real Neon or Vercel account yet. Do each step yourself and tick it off.

## What runs where

| Part | Where | Notes |
|---|---|---|
| Web app (React) | Vercel | static files from `frontend/dist` |
| API (`/api/*`) | Vercel, same domain | one Python function, `api/index.py`. Same domain keeps the sign-in cookie first-party, with no CORS. |
| Machine (`/iclock/*`) | Vercel, or see "The fingerprint machine" | the machine may need plain HTTP, which Vercel can't serve |
| Database | Neon Postgres, Singapore (`ap-southeast-1`) | Vercel's function runs in `sin1` (Singapore), next to it |
| Hourly machine check | GitHub Actions, `.github/workflows/cron-sweep.yml` | a safety net; the machine's own polls also run it |
| Daily backup | GitHub Actions, `.github/workflows/backup.yml` | encrypted, kept 30 days |

**Vercel's free Hobby plan is for personal, non-commercial use.** A paying client's app should move to Vercel
Pro (about $20 a month) or the VPS once the free trial ends. Check Vercel's current terms before going live.

## Before choosing Neon's free plan: compute hours

The machine checks in every 10 seconds, and each check touches the database. So the database never sleeps
while the machine is on. Neon's free plan (as its pricing page said in December 2026) gives 100 compute-hours a
month, enough for about 400 hours awake at the smallest size. A month is 730 hours. **When the hours run out,
Neon stops the database until the next month, around the middle of each month.** That is question 93.
The choices:
- Neon's paid plan (pay for what is used), or
- the VPS, where Postgres runs next to the app (README, "Running it on a server instead"), or
- Neon free for the trial only, before the machine is connected. Check Neon → Usage after the first day.

Vercel's Hobby plan also counts these calls (about 260,000 a month from the machine). Check Vercel → Usage
after the first day too.

## 1. Neon (database)

1. Create a project in region **Asia Pacific (Singapore)**, **Postgres 17** (not 18: the backup uses
   `pg_dump` 17, which can't read an 18 database).
2. From **Connect**, copy two addresses:
   - **Pooled** (the host has `-pooler`): the app uses this. Goes in `DATABASE_URL`.
   - **Direct** (no `-pooler`): migrations and backups use this. Goes in `DATABASE_URL_DIRECT`.
   Both must end with `?sslmode=require`. The app refuses to start if they don't, or if they are swapped.
3. Make a branch called **dev**. Preview deploys and migration tests use it, never `main`.
4. Do steps 1 and 2 of "First deploy" (migrate) before importing the project on Vercel: Vercel deploys as soon
   as a project is imported.

To test a new migration on real data: in Neon, reset the `dev` branch from `main` (a fresh copy), run the
migration against the `dev` direct address, check the app on a Preview deploy, then do production.

## 2. Vercel (web + API)

1. **Add New → Project**, import the GitHub repository. (It deploys at once. Until the environment variables
   are set it fails to start, which is expected; redeploy after step 2.) Leave the root directory as the repository root:
   `vercel.json` there builds the frontend and the Python function.
2. Environment variables. Set **Production** and **Preview** separately. A Preview deploy must NEVER point at
   the production database.

| Variable | Production | Preview |
|---|---|---|
| `ENV` | `production` | `production` |
| `DATABASE_URL` | Neon `main`, pooled | Neon `dev`, pooled |
| `DATABASE_URL_DIRECT` | Neon `main`, direct | Neon `dev`, direct |
| `JWT_SECRET` | `openssl rand -hex 32` | a different one |
| `PUBLIC_BASE_URL` | `https://<name>.vercel.app` (later the gym's domain) | the branch address, `https://<project>-git-<branch>-<team>.vercel.app` |
| `TRUSTED_PROXY_HEADER` | `x-real-ip` | `x-real-ip` |
| `PRODUCTION_DB_HOST` | Neon `main`'s host, e.g. `ep-xxx.ap-southeast-1.aws.neon.tech` | the same value |
| `CRON_SECRET` | `openssl rand -hex 32` (same value as the GitHub secret) | leave empty |
| `GYM_TIMEZONE` | `Asia/Kolkata` | `Asia/Kolkata` |
| `MEMBER_APP_ENABLED` | `false` | `false` |
| `PUBLIC_MACHINE_HOST` | see "The fingerprint machine" | leave empty |
| `PUBLIC_MACHINE_PORT` | `80`, or `443` with HTTPS | |
| `PUBLIC_MACHINE_HTTPS` | `1` only if the machine uses HTTPS | |

Vercel's form ticks every environment by default. Untick **Preview** for each production value. As a safety
net, `PRODUCTION_DB_HOST` is set everywhere, and a Preview deploy whose database is on that host refuses to start.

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
3. Open `https://<name>.vercel.app/api/health`. It must say `"ok": true` and `"schema": "current"`.
   - `"schema": "behind"` (503): the code is newer than the database. Run step 1 again.
   - `"schema": "not_set_up"` (503): step 1 was never run against this database.
   - `"db": "down"` (503): wrong `DATABASE_URL`, or Neon is down.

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
- **Data lost or broken:** Neon restores to any moment in the last 6 hours (free plan): Neon → Branches →
  Restore. Older than that: the daily backup (section 8).

## 6. The fingerprint machine

Vercel redirects every plain HTTP request to HTTPS (308), and that can't be switched off. Many eSSL / BioMax
machines only send plain HTTP and don't follow redirects. Which option applies depends on the machine model
(question 2). Look at its **Comm → Cloud Server** menu:

**a. The menu has "HTTPS" and takes a domain name.** Set `PUBLIC_MACHINE_HOST=<name>.vercel.app`,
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
VPS runs only the API for the machine and points at the same Neon database.

Until the machine is connected, the dashboard works on Vercel as it is (sync mode "Off").

**Upload size:** Vercel accepts at most 4.5 MB per request. A machine that sends all its users and
fingerprints in one go (Read users) with more than about 1,500 fingerprints would be refused. The gym's
100 members are far below that.

## 7. The hourly machine check

Scheduled GitHub workflows run only from the default branch (`main`), so these start once this work is merged.

The machine's own polls already run the check every hour. If the machine is offline, nothing needs adding
anyway, so this is only a safety net. In GitHub → the repository → Settings → Secrets and variables → Actions:
- variable `APP_URL` = `https://<name>.vercel.app`
- secret `CRON_SECRET` = the same value as on Vercel

Then Actions → "hourly machine check" → **Run workflow** once. It should end with `{"ok": true, ...}`.

GitHub pauses scheduled workflows in a repository with no commits for 60 days. If that happens, Actions shows
a banner with an **Enable** button.

## 8. Backups

Neon's free plan only keeps 6 hours of history, so a daily copy goes elsewhere.

**One-time setup** (on Teja's laptop, `brew install age`):
```bash
age-keygen -o gym-backup-key.txt
```
It prints a public key (`age1...`). Keep `gym-backup-key.txt` offline (a password manager, and a USB stick).
Without it the backups can't be opened, and it is never stored on GitHub.

GitHub secrets: `DATABASE_URL_DIRECT` (Neon `main`, direct) and `BACKUP_AGE_RECIPIENT` (the `age1...` key).

Every day at 02:00 IST, `.github/workflows/backup.yml` dumps the database, compresses and encrypts it, and keeps
it as a workflow artifact for 30 days (Actions → "daily backup" → a run → Artifacts). Moving the copies to
Google Drive or Cloudflare R2 instead is question 89.

**Restore drill (once a month, and before go-live):**
1. Download the newest backup from Actions, and unzip it.
2. In Neon, on the **dev** branch: Databases → **New database** (e.g. `restore_test`). A new branch isn't
   empty: it is a copy of its parent, and the drill refuses it.
3. On a laptop with `psql` 17.6 or newer (`brew install postgresql@17`) and `age`, run:
   ```bash
   RESTORE_URL='<the empty branch, direct>' AGE_KEY_FILE=gym-backup-key.txt \
     scripts/restore_drill.sh gym-2026-12-01.sql.gz.age
   ```
   It refuses any database that already has tables, which is the real protection. It also refuses
   production if `DATABASE_URL` is set in that terminal.
4. It prints the counts and the money total. Run `python -m app.manage summary` against production and
   compare. Payments and members may differ by what happened since 02:00, nothing more.
5. Delete the `restore_test` database.

## 9. Monitoring

- **Uptime:** a free UptimeRobot (or BetterStack) monitor on `https://<domain>/api/health`, every 15 minutes
  (more often keeps Neon awake and uses its hours), emailing Teja. A 503 means down. It also keeps a free Supabase project from pausing, if Supabase is used.
- **Error reports (Sentry):** not added yet. It needs an account; question 90.

## Supabase instead of Neon

Same code. Use the **transaction pooler** address (port 6543) as `DATABASE_URL` and the **direct / session**
address as `DATABASE_URL_DIRECT`. Keep the app's own login (don't add Supabase Auth). Keep the GitHub backup:
the free plan has no backups. A free project pauses after about a week without use; the machine's polls and
the uptime monitor keep it awake.

## Changing the domain later

1. Add the domain in Vercel.
2. Change `PUBLIC_BASE_URL` (and `PUBLIC_MACHINE_HOST` if the machine uses it), then redeploy.
3. Join links already sent to visitors point at the old address. Send them a new one.
4. Everyone signs in once more: the sign-in cookie belongs to the old address.
