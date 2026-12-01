# Gym Manager

One app for running a gym: members, plans, UPI QR payments, offers, attendance (fingerprint machine, QR, desk), trainers' workout plans, and an owner dashboard. Owners, desk staff and trainers use the web panel. Members use the same site on their phones, and it can be installed to the home screen.

## What each person can do

| | Owner | Desk staff | Trainer | Member |
|---|---|---|---|---|
| See today's dashboard, renewals due | Yes, with money figures | Yes, no money figures | | |
| Add and edit members, record cash and UPI payments | Yes | Yes | | |
| Confirm or reject members' UPI payments | Yes | Yes | | |
| Create festival, New Year and anniversary offers | Yes | | | |
| Give a custom price (with a reason) | Yes | | | |
| Change plans and prices, staff accounts, settings | Yes | | | |
| Fingerprint machine setup | Yes | | | |
| Download payments for Excel | Yes | | | |
| Write workout and diet plans | Yes | Yes | For their own members | Reads their own |
| Pay by UPI QR, check in by QR, see history | | | | Yes |

## How the main flows work

**Payment by UPI QR.** The member picks a plan in the app. The server works out the price, applying any running offer or a code they enter. The app shows a UPI QR with that exact amount, plus a button that opens GPay, PhonePe or Paytm. After paying, the member types the 12-digit UTR. Staff check it in the bank app and tap **Confirm**. The membership extends (a renewal adds on after the current end date, so no days are lost) and the fingerprint machine is updated automatically. There are no payment gateway fees, because money goes straight to the gym's UPI ID.

**Offers.** Only the owner creates them. Each offer has a percent or rupee discount, start and end dates, optional plan limits, an optional code, and an optional "new members only" setting. Offers without a code apply automatically during their dates. If several apply, the member gets the biggest discount. Every payment records the list price, the discount and the offer name, and these columns are in the Excel export.

**Fingerprint machine (eSSL / ZKTeco with ADMS, also called "Cloud Server").** The machine connects out to the server, so the gym needs no static IP and no PC.
- Members keep the user ID they already have on the machine. New members get the next free ID.
- Paid members are added; their fingerprints are kept as backups and pushed back after a renewal, so nobody re-enrols.
- Removing people whose plan ended happens only in "Full" mode, only with a fingerprint backup, and never for people who aren't members.
- Every punch becomes attendance.

Full details, error codes and the go-live check: [docs/MACHINE.md](docs/MACHINE.md).

**QR check-in.** Open `/kiosk` on any old tablet or phone at the entrance. It shows a code that changes every minute. Members scan it with their camera and are checked in, so a screenshot shared at home won't work. Expired members are told to renew.

## Before going live: test with the real machine

The machine code follows the standard ADMS push protocol and is covered by tests, but it hasn't been tried on the gym's actual unit. Follow the 15-minute check in [docs/MACHINE.md](docs/MACHINE.md#go-live-day-the-15-minute-check).

## Going live on Supabase + Vercel

The planned setup: Supabase Postgres (Mumbai) for the database, Vercel for the site and API, GitHub Actions for backups. The first month runs on free plans.
Step by step, including the fingerprint machine and rolling back: [docs/DEPLOY.md](docs/DEPLOY.md).

## Running it on a server instead (about ₹700 a month)

Everything runs on one small VPS with Docker: PostgreSQL, the API, and Caddy, which provides HTTPS and serves the site.

1. Buy a small VPS (2 vCPU / 4 GB RAM, Ubuntu) and a domain. Point the domain's A record to the server's IP.
2. On the server:
   ```bash
   curl -fsSL https://get.docker.com | sh
   git clone <this repo> gym && cd gym
   cp .env.example .env && nano .env   # fill in domain, passwords, owner phone
   docker compose up -d --build
   ```
   On every start the API container first runs `python -m app.manage init`: it applies database migrations and, the first time only, creates the gym settings, the 4 plans and the owner login from `OWNER_PHONE` / `OWNER_PASSWORD`. It never deletes or re-creates anything, so it is safe on every deploy.
3. Open `https://your-domain`. Sign in with the owner phone and password from `.env`. Then go to **Settings** and enter the gym name and UPI ID. After that you can remove `OWNER_PASSWORD` from `.env`; to change the owner password later, run `docker compose exec api python -m app.manage reset-owner-password`.
4. Backups: the `backup` service saves the database to `./backups` every day and keeps 14 days. Copy that folder off the server weekly (for example to Google Drive or Cloudflare R2) so a server failure can't lose everything.

Port 80 must stay open: fingerprint machines usually send data over plain HTTP, and `/iclock/*` is served there without a redirect.

## Development

```bash
# API
cd backend && pip install -r requirements.txt pytest httpx
python -m app.manage init                # creates gym.db (SQLite) and asks for the owner phone + password
uvicorn app.main:app --reload            # startup never writes to the database
python -m pytest -q tests                # set TEST_DATABASE_URL to run on Postgres

# Web
cd frontend && npm install && npm run dev   # http://localhost:5173, proxies /api to :8000
```

API docs: `http://localhost:8000/docs`. The member app (`/api/me/*` and `frontend/src/member/`) is switched off in this phase; set `MEMBER_APP_ENABLED=true` to turn it back on.

### Database changes
Every schema change is an Alembic migration in `backend/migrations/versions/`. Never edit an old one.
```bash
cd backend
alembic revision --autogenerate -m "what changed"   # then read and fix the generated file by hand
python -m app.manage migrate                        # apply (also part of `init`)
alembic downgrade -1                                # undo the last one
```

### Layout
```
backend/app/
  main.py          startup (checks settings only)
  manage.py        init / migrate / create-owner / reset-owner-password
  models.py        tables
  services.py      membership dates, status, receipts, rotating check-in code
  pricing.py       offers and discounts (server-side only)
  device.py        fingerprint machine protocol and add/remove rules
  routers/         auth, members, plans, payments, attendance, offers, devices, dashboard, me
frontend/src/
  pages/           owner / staff / trainer screens
  member/          member phone app
  ui.tsx           buttons, status pills, plate gauge, modal, toast
```

### Known limits in v1
- Reminders open WhatsApp with the message filled in, and staff press send. Fully automatic WhatsApp messages need the WhatsApp Business API, which costs extra per message.
- iPhone users use the website (installable from Safari's "Add to Home Screen"). The native app is the next phase.
