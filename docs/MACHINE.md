# The fingerprint machine

How the app talks to the gym's fingerprint machine, what can go wrong, and the 15-minute check to do on go-live day.

**Model:** still pending. Teja needs to send the model number and a photo of the machine's **Comm / Cloud Server** menu (questions 2 and 77). Everything below works on eSSL / ZKTeco machines with ADMS ("Cloud Server"). Check it on the real unit before go-live.

---

## How it works

The machine calls the app over the internet. The gym needs no static IP and no PC.

| The machine sends | When | What the app does |
|---|---|---|
| `GET /iclock/cdata?SN=…` | when it starts, and now and then | Replies with options. A machine the owner hasn't added is kept as "trying to connect" and ignored. |
| `POST /iclock/cdata?SN=…&table=ATTLOG` | after each punch | Saves the punch and marks attendance for a paid member. |
| `POST /iclock/cdata?SN=…&table=OPERLOG` | after someone is enrolled or changed | Updates our copy of who is on the machine, and keeps fingerprint backups for members. |
| `POST /iclock/cdata?SN=…&table=USERINFO` / `FINGERTMP` / `BIODATA` | answering "Read users" | Same as OPERLOG; firmware differs in which one it uses. |
| `GET /iclock/getrequest?SN=…` | every ~10 seconds | Gets at most 20 waiting changes (add, fingerprint, remove, read). |
| `POST /iclock/devicecmd?SN=…` | after each change | Reports how each change went (a return code). |

**Details the app handles:**
- **Too big:** an upload over 10 MB is refused, and the machine then keeps sending the same batch. If punches stop arriving and the debug log shows "Too large", tell Teja.
- **Time:** the machine sends gym time (IST) with no time zone. The app stores UTC, and the attendance day is the gym's day. A punch at 00:30 counts for that morning, not the evening before.
- **Names:** sent as UTF-8, or as GBK on older Chinese firmware. Both are read correctly.
- **Punches sent twice:** a machine re-sends a batch it isn't sure we got. A punch we already hold (same machine, ID and second) is skipped.

## What the app may change on the machine

Three sync modes, set on **Machine → Go-live checklist**:

| Mode | What it does |
|---|---|
| **Off** (start) | Only reads the machine. |
| **Add paid members** | Adds paid members and restores their saved fingerprints. Never removes anyone. |
| **Full** | Also removes people whose plan ended, but **only** under all the conditions below. |

**Rule 3:** a person is removed only when every one of these holds:
- the mode is Full;
- they are a member in the app, and the app holds their fingerprint backup;
- their plan has really ended (not renewed meanwhile);
- they are not a machine admin;
- nobody else holds that machine ID on the machine: it is theirs, or the app put them there itself.

People on the machine who aren't members (staff, old members, anyone unmatched) are never removed.

This is checked twice: when the removal is queued, and again the moment before it is sent. Adds are checked again too, so an add queued while the machine was offline isn't sent if the plan ended meanwhile. If anything changed in between, it is not sent; it is marked "Not sent: removing them is no longer safe".

## When the machine refuses a change

Each change is sent at most **3 times**:
- A change the machine was busy for waits 5 minutes before its next try.
- A change the machine never confirms (it rebooted, the network dropped) is sent again after 10 minutes, and that counts as a try.
- Some answers stop the tries at once, because sending the same thing again won't help.

After the last try, the hourly check queues it again on its own. A paid member doesn't stay off the machine, and someone whose removal failed is removed later (Rule 3 still applies).

| Code | What the owner sees | Tried again? |
|---|---|---|
| 0 or more | (done) | — |
| -1 | The machine didn't accept the details | no |
| -2 | The machine couldn't read the details | no |
| -3 | The machine couldn't save it | yes |
| -9, -11, -12 | Fingerprint data was not accepted | no |
| -10 | This person isn't on the machine | a removal counts as done |
| -1001 | The machine is full | no |
| -1002 | This machine doesn't support that | no |
| -1004, -1006 | Machine error (data too long) | no |
| -1003, -1005 | The machine was busy | yes |
| anything else | Machine error (code) | yes |
| no answer | The machine never answered | yes |

The meanings come from the ZKTeco "PUSH SDK" communication protocol as commonly documented for ADMS firmware. I couldn't check them against a manual for the gym's model, because the model isn't known yet. **Confirm them against the real model's manual on go-live day**, and correct this table if they differ.

After the last try, the change shows on **Machine → Changes the machine refused**, with a **Retry** button.
- Retry checks again that the change is still right. A removal goes out only if Rule 3 still holds; an add only if the member is still paid.
- If not, it says why, for example "Not needed any more: their plan is paid again."
- Changes the app cancelled itself (replaced by a newer one, payment undone, no longer safe) are not listed. Neither is anything that is no longer needed or has since gone through. Each change shows once, with its latest try.

## Test one member

**Machine → Test one member**:
1. Pick a paid member.
2. The app sends them (and any saved fingerprints) to the machine.
3. It watches for up to 2 minutes and then says "Done. Ask Ravi to put a finger on the machine." or "Didn't work: The machine is full."

It only ever adds. It never removes anyone and never changes the sync mode. While sync is Off it is switched off.

## Recording what a new machine sends (ICLOCK_DEBUG)

On go-live day, set `ICLOCK_DEBUG=1` on the server.
- The app then keeps every request a machine sends and its reply, for 7 days.
- Fingerprint data is blanked to its length (`TMP=<1184 chars>`); names and machine IDs are kept.
- Machine PINs and card numbers are hidden too, and only machines the owner added are logged.
- Afterwards, export the log. The export swaps every name for "PERSON 1", "PERSON 2"… and every machine ID for a made-up one, always the same fake for the same person.
- Save the bodies under `backend/tests/fixtures/iclock/` as test cases (one file per table; first line `# … table=ATTLOG`). `test_recorded_bodies_parse` then checks them on every test run. **Read the file before committing it**: no real name, phone number or ID may go into the repository.
- Turn the flag off again when done.

```bash
python -m app.manage iclock-log --out machine-day1.jsonl
```

`--keep-names` keeps the real names and IDs, for looking at a problem yourself. Never commit that file.

The files there now are **samples, not from the gym**.

## HTTP or HTTPS

Many of these machines can only send plain HTTP on port 80. Vercel redirects all plain HTTP to HTTPS, and the machine won't follow that redirect. [DEPLOY.md, "The fingerprint machine"](DEPLOY.md#6-the-fingerprint-machine) has the three options: the machine uses HTTPS, a Cloudflare domain that accepts HTTP, or a small VPS.

The Machine page shows the address to type into the machine. It comes from the server setting `PUBLIC_MACHINE_HOST` (and `PUBLIC_MACHINE_PORT`, `PUBLIC_MACHINE_HTTPS`). On a live server without that setting, the page says "Server address not set up yet. Ask Teja." instead of guessing.

## If the model has no ADMS / Cloud Server menu

The app can't talk to it directly. Options, in order:
1. A firmware update from the eSSL dealer that adds ADMS.
2. Swap for a model that has it (most eSSL / ZKTeco models from the last few years do).
3. Keep the machine standalone and enter attendance with QR check-in only.

Ask Teja before choosing.

---

## Go-live day: the 15-minute check

Do this with one test member. You need the owner's phone and someone at the machine.

1. **Before:** sync mode is **Off**, and the register import is done.
2. **Wi-Fi:** connect the machine to the gym Wi-Fi (or a LAN cable).
3. **On the machine:** Menu → Comm → Cloud Server Setting (or ADMS):
   - Server address: the address shown on the Machine page;
   - port and HTTPS: as shown on the Machine page (usually port 80, HTTPS off).
4. **In the app:** on Machine, "A machine with serial … is trying to connect" appears within a minute. Tap **Add this machine**.
5. **Read users:** tap it and wait a minute. The count "N people on it" must match the machine's own user count (Menu → System Info).
6. **Match people:** under "People on the machine", match each person to a member, or tap **Not a member** (staff, old members). The Go-live checklist shows what's left.
7. **Add the test member:**
   1. Make a test member: Monthly, paid in cash.
   2. Switch sync to **Add paid members**. This sends **every** paid member who isn't on the machine yet, not only the test member; that is expected. Then tap **Test one member** and pick the test member. Wait for "Done".
   3. Enrol a finger for them on the machine.
   4. They punch; **Latest punches** shows "Checked in".
8. **Removal (only if safe today):**
   1. Change the test member's end date to yesterday.
   2. Open the Go-live checklist. **Only if the preview "would remove today" lists nobody but the test member**, switch to **Full** (type FULL).
   3. Within a minute the test member is removed and their punch is refused.
   4. Switch back to **Add paid members**, then renew the test member. Their fingerprint comes back on the machine with no re-enrolment.

   If the preview lists anyone real, skip this step and do it another day.
9. **Clean up:** mark the test member "Member left", and delete them on the machine by hand.

If any step fails:
- look at **Changes the machine refused** and **Latest punches**;
- turn on `ICLOCK_DEBUG` and send the exported log.
