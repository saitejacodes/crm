# Go-live plan

From the first deploy to day 30. Tick each box. Details are in [DEPLOY.md](DEPLOY.md) and
[MACHINE.md](MACHINE.md).

## Before day 0: answers needed

Questions 1 (register), 2 (machine model), 3 (prices), 4 (address and phones) and 88, 92 (hosting) in
[STATUS.md](STATUS.md). The machine can't be connected without the model (question 2). Hosting is decided for the free month:
Supabase + Vercel (DEPLOY.md, "The free month").

## Deploy day

- [ ] Supabase projects `svfitness` and `svfitness-test` in Mumbai (DEPLOY §1)
- [ ] `python -m app.manage init` against `svfitness`, owner password set (DEPLOY §3)
- [ ] Vercel project with Production and Preview variables; Preview on the `dev` branch only (DEPLOY §2)
- [ ] `/api/health` says `"schema": "current"`
- [ ] Hourly check: `APP_URL` and `CRON_SECRET` set, one manual run OK (DEPLOY §7)
- [ ] Backup: age key made and stored offline, secrets set, one manual run OK, **restore drill done** (DEPLOY §8)
- [ ] Uptime monitor on `/api/health`, every 15 minutes (DEPLOY §9)
- [ ] Smoke test (DEPLOY §4)

## Rehearsal on the Preview, with real phones

On the Preview address, against `svfitness-test` (never production):
- [ ] 3 QR joins: Android Chrome, iPhone Safari, an old Android. One of them pays UPI and gives no transaction ID.
- [ ] 5 renewals: early, on the end day, ended last week (Start today), ended last week (count from the old end), and one by UPI.
- [ ] 1 custom price with a reason; 1 payment undone.
- [ ] The reminder round for 10 members.
- [ ] The owner, on 4G: every screen opens in under 2 seconds, and adding, approving, renewing and reminding each start from Today in at most 2 taps.

## Day 0: bring in the gym (sync Off)

- [ ] Prices and plans set (**Plans and prices**); gym details and UPI ID set.
- [ ] Register imported (**Bring in existing members**). Fix the red rows and import again, or save the good rows now and bring the red ones in later.
- [ ] Machine connected and added; **Read users**; the count matches the machine's own user count.
- [ ] Everyone on the machine matched to a member, or marked **Not a member**.
- [ ] The owner has made a recovery code and written it down.

Sync stays **Off**: the app only reads the machine.

## Days 1–14: run alongside the paper register

- [ ] Switch sync to **Add paid members** (it never removes anyone).
- [ ] The 15-minute machine check with one test member (MACHINE.md, "Go-live day").
- [ ] The owner keeps writing the paper register too.
- [ ] Every evening: on the **Machine** page, the **Today on the machine** box lists people who got in without a paid plan, and people on the machine the app doesn't know. Fix what is wrong in the app (a missed renewal, a wrong end date). No box means nothing is wrong. The list is per day, so look daily and note what you find.
- [ ] Teja looks at **Changes the machine refused** every few days.

## Day 15: decide on Full

- [ ] Teja and the owner go through the two weeks of notes together.
- [ ] Open the **Go-live checklist** (from the Machine page). Read **These N people would be removed today**: every name on it must really have ended.
- [ ] Only then switch to **Add and remove** (type FULL). If any name is wrong, stay on Add paid members and look again in a week.

## Day 30: check-in

- [ ] Ask the owner what was hard or slow.
- [ ] Restore drill again (DEPLOY §8).
- [ ] Supabase and Vercel usage pages: still within the free plans?
- [ ] Decide what happens after the trial (questions 92–93).
- [ ] Stop the paper register only if the owner is happy.

## If something goes wrong

- Wrong code deployed: Vercel **Instant Rollback** (DEPLOY §5).
- Data broken: restore the latest daily backup (DEPLOY §8).
- The machine refusing changes: **Machine → Changes the machine refused**, then MACHINE.md.
