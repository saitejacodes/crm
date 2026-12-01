/* In-browser stand-in for the FastAPI backend, used only by the demo build.
   It follows the same rules: stacked renewals, offers (best discount wins, codes, new-members-only),
   owner-only custom price, rotating check-in code, fingerprint add/remove with saved templates. */
import { ApiError } from "../api";
import { TERMS } from "../terms";
import DEFAULTS from "./messageDefaults.json";

type Role = "owner" | "staff" | "trainer" | "member";
interface U { id: number; name: string; phone: string; email: string | null; pw: string; role: Role; is_active: boolean;
  /** raised when every sign-in must end; missing in older saved demos */ tv?: number; recovery?: { code: string; at: string } | null }
/** one signed-in browser (the demo keeps its "cookie" in localStorage) */
interface DS { id: number; user_id: number; device: string; created_at: string; last_used_at: string; revoked: boolean; secret: string }
interface Adm { guardian_name: string | null; qualification: string | null; purpose: string | null; preferred_timings: string | null; height_cm: number | null; weight_kg: number | null;
  photo: string | null; signature: string | null; terms_accepted_at: string; signed_name?: string | null; health_note?: string | null }
/** a QR join request: the visitor's form, waiting for the owner (demo keeps the token itself; the server keeps a hash) */
interface JR { id: number; token: string; by: number; created_ms: number; expires_ms: number; status: "open" | "submitted" | "approved" | "rejected" | "cancelled";
  f: Record<string, unknown>; signed_name: string | null; terms_version: number | null; submitted_at: string | null; member_id: number | null; reject_reason: string | null;
  opened_ms?: number | null; edit_key?: string | null; edits?: number }
interface M { id: number; user_id: number; code: string; gender: string | null; dob: string | null; address: string | null; emergency_contact: string | null; joined_on: string; trainer_id: number | null; notes: string | null; device_enabled: boolean | null; fp: boolean; adm?: Adm;
  pin: string | null; source: "desk" | "qr_join" | "import"; lang?: Lang | null }
interface P { id: number; name: string; duration_days: number; duration_months?: number | null; price: number; description: string | null; is_active: boolean }
interface MS { id: number; member_id: number; plan_id: number; start_date: string | null; end_date: string | null; amount: number; list_price: number; discount: number; offer_id: number | null; discount_note: string | null; status: string; created_at: string; source?: "app" | "import" | "adjustment" }
interface PAY { id: number; member_id: number; membership_id: number; amount: number; method: string; utr: string | null; status: string; note: string | null; receipt_no: string | null; created_at: string; verified_at: string | null;
  source?: "desk" | "join" | "member_upi"; verified_by?: number | null; voided_at?: string | null; void_reason?: string | null }
interface A { id: number; member_id: number; day: string; check_in_at: string; method: string }
interface O { id: number; name: string; kind: "percent" | "flat"; value: number; starts_on: string; ends_on: string; plan_ids: number[]; code: string | null; new_members_only: boolean; is_active: boolean }
interface PU { id: number; pin: string; member_id: number | null; punched_at: string; result: string }
/** someone on the fingerprint machine, as the machine reported them */
interface DU { id: number; pin: string; name: string; privilege: number; fp: boolean; member_id: number | null; ignored: boolean }
type Mode = "off" | "add_only" | "full";
type Kind = "reminder_before" | "reminder_expired" | "welcome" | "receipt" | "offer";
type Lang = "en" | "te" | "hi";
interface ML { id: number; member_id: number; kind: Kind; lang: Lang; status: "opened" | "sent" | "skipped"; text: string; sent_by: number;
  opened_at: string; outcome_at: string | null; receipt_no: string | null; offer_id: number | null }
interface DB {
  v: number; seq: number; receipt_seq: number; users: U[]; members: M[]; plans: P[]; ms: MS[]; pays: PAY[]; att: A[]; offers: O[];
  workouts: Record<number, { workout: string; diet: string; trainer_id: number | null; updated_at: string }>;
  device: { serial: string; name: string; added: boolean } | null; punches: PU[]; du: DU[]; sync_mode: Mode;
  /** changes the machine refused (Machine page); made on first look */
  refused?: { id: number; member_id: number; what: string; meaning: string; attempts: number; at: string }[];
  jr: JR[]; terms: { version: number; text: string };
  /** the change history (added later; older saved demos start without it) */
  log?: { id: number; at: string; user_id: number | null; action: string; entity: string; entity_id: number | null;
    before: Record<string, unknown> | null; after: Record<string, unknown> | null; reason: string | null }[];
  /** WhatsApp (added later; older saved demos start without them) */
  msgs?: ML[]; tpl?: Record<string, string>; sessions?: DS[]; msgSet?: { msg_lang: Lang; before: number[]; after: number[]; upi: boolean };
  gym: { gym_name: string; upi_id: string; upi_payee_name: string; phone: string; address: string; timings: string; expiry_alert_days: number };
}

const KEY = "sv_gym_demo_db_v5";  // v5: month plans, gap-free receipts, payments can be undone
const pad = (n: number) => String(n).padStart(2, "0");
const iso = (d: Date) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
/** Gym wall-clock (IST) for a moment, read with the UTC getters. */
const gymClock = (ms = Date.now()) => new Date(ms + 330 * 60000);
const gymISO = (g: Date) => `${g.getUTCFullYear()}-${pad(g.getUTCMonth() + 1)}-${pad(g.getUTCDate())}`;
const today = () => gymISO(gymClock());
const addDays = (s: string, n: number) => { const [y, m, d] = s.split("-").map(Number); return iso(new Date(y, m - 1, d + n)); };
const diff = (s: string) => { const [y, m, d] = s.split("-").map(Number); const [ty, tm, td] = today().split("-").map(Number); return Math.round((Date.UTC(y, m - 1, d) - Date.UTC(ty, tm - 1, td)) / 86400000); };
const stamp = (day: string, h: number, mi: number) => `${day}T${pad(h)}:${pad(mi)}:00+05:30`;
const atStamp = (ms: number) => { const g = gymClock(ms); return `${gymISO(g)}T${pad(g.getUTCHours())}:${pad(g.getUTCMinutes())}:${pad(g.getUTCSeconds())}+05:30`; };
const nowStamp = () => atStamp(Date.now());
/** Mirrors MEMBER_APP_ENABLED on the server: the member app is off in this phase. */
export const MEMBER_APP = false;
const fail = (status: number, msg: string): never => { throw new ApiError(status, msg); };

/* ---------------- seed ---------------- */
function seed(): DB {
  const t = today();
  const db: DB = {
    v: 4, receipt_seq: 0, seq: 100, users: [], members: [], plans: [], ms: [], pays: [], att: [], offers: [], workouts: {}, punches: [], du: [], sync_mode: "off",
    jr: [], terms: { version: 1, text: TERMS.join("\n") },
    device: { serial: "CQZ7232460123", name: "Entrance", added: true },
    gym: { gym_name: "SV Fitness Gym", upi_id: "svfitness@okaxis", upi_payee_name: "SV Fitness Gym", phone: "9666645114", address: "Shivaji Marg, Vinayaka Hills, Vignanapuri Teachers Colony, B.N Reddy Nagar, Hyderabad 500112", timings: "Mon to Sat 5 AM to 9 PM, Sun 6 AM to 10 AM", expiry_alert_days: 7 },
  };
  const id = () => ++db.seq;
  const user = (name: string, phone: string, role: Role, pw: string) => { const u: U = { id: id(), name, phone, email: null, pw, role, is_active: true }; db.users.push(u); return u; };
  user("Suresh Reddy", "9000000000", "owner", "owner123");
  user("Meena", "9111111111", "staff", "pass123");
  const arjun = user("Arjun Rao", "9222222222", "trainer", "pass123");
  const kavya = user("Kavya Nair", "9333333333", "trainer", "pass123");
  [["Monthly", 30, 1, 1000], ["Quarterly", 90, 3, 2700], ["Half-yearly", 180, 6, 5000], ["Yearly", 365, 12, 9000]].forEach(([n, d, mo, p]) =>
    db.plans.push({ id: id(), name: n as string, duration_days: d as number, duration_months: mo as number, price: p as number, description: null, is_active: true }));
  const plan = (n: string) => db.plans.find((p) => p.name === n)!;
  const people: [string, string, string | null, U | null, number, boolean][] = [
    ["Ravi Kumar", "9876543210", "Quarterly", arjun, 0, true], ["Priya Sharma", "9845012345", "Monthly", kavya, -27, true],
    ["Mohammed Irfan", "9700123456", "Yearly", arjun, -100, true], ["Anjali Gupta", "9123456780", "Monthly", kavya, -24, true],
    ["Vikram Singh", "9988776655", "Monthly", null, -37, false], ["Sai Charan", "9012345678", "Half-yearly", arjun, -60, true],
    ["Deepika Iyer", "9345678901", null, null, 0, false], ["Rahul Verma", "9567890123", "Quarterly", kavya, -103, true],
    ["Lakshmi Prasad", "9678901234", "Monthly", kavya, -10, true], ["Karthik Menon", "9789012345", "Monthly", arjun, -28, true],
  ];
  let n = 0, r = 0;
  for (const [name, phone, pn, tr, shift, fp] of people) {
    const u = user(name, phone, "member", phone);
    const m: M = { id: ++n, user_id: u.id, code: "M" + String(n).padStart(4, "0"), gender: null, dob: null, address: null, emergency_contact: null,
      joined_on: addDays(t, Math.min(shift, 0) - 5), trainer_id: tr?.id ?? null, notes: null, device_enabled: pn && shift > -40 ? true : null, fp,
      pin: String(20 + n), source: "desk" };
    db.members.push(m);
    if (pn) {
      const p = plan(pn), start = addDays(t, shift);
      const ms: MS = { id: id(), member_id: m.id, plan_id: p.id, start_date: start, end_date: planEnd(p, start), amount: p.price, list_price: p.price, discount: 0, offer_id: null, discount_note: null, status: "active", created_at: stamp(start, 8, 30) };
      db.ms.push(ms);
      const payId = id(); r++;
      db.pays.push({ id: payId, member_id: m.id, membership_id: ms.id, amount: p.price, method: r % 2 ? "upi" : "cash", utr: r % 2 ? `43${String(1000000000 + r * 7919)}` : null, status: "verified", note: null, receipt_no: `R${start.slice(2, 4)}${start.slice(5, 7)}-${String(++db.receipt_seq).padStart(5, "0")}`, created_at: stamp(start, 8, 30), verified_at: stamp(start, 8, 31), source: "desk", verified_by: 1 });
    }
  }
  const mem = (name: string) => db.members.find((m) => db.users.find((u) => u.id === m.user_id)!.name === name)!;
  // 14 days of attendance
  let s = 7;
  const rnd = () => (s = (s * 9301 + 49297) % 233280) / 233280;
  const regulars = ["Ravi Kumar", "Priya Sharma", "Mohammed Irfan", "Anjali Gupta", "Sai Charan", "Lakshmi Prasad", "Karthik Menon"].map(mem);
  for (let d = 13; d >= 1; d--) {
    const day = addDays(t, -d);
    for (const m of regulars) if (rnd() > 0.35) db.att.push({ id: id(), member_id: m.id, day, check_in_at: stamp(day, [6, 6, 7, 18, 19][Math.floor(rnd() * 5)], Math.floor(rnd() * 60)), method: rnd() > 0.3 ? "finger" : "qr" });
  }
  for (const [nm, h, mi] of [["Mohammed Irfan", 6, 2], ["Sai Charan", 6, 15], ["Ravi Kumar", 6, 41], ["Lakshmi Prasad", 7, 20]] as [string, number, number][]) {
    const m = mem(nm);
    db.att.push({ id: id(), member_id: m.id, day: t, check_in_at: stamp(t, h, mi), method: "finger" });
    db.punches.push({ id: id(), pin: m.pin!, member_id: m.id, punched_at: stamp(t, h, mi), result: "ok" });
  }
  const vik = mem("Vikram Singh");
  db.punches.push({ id: id(), pin: vik.pin!, member_id: vik.id, punched_at: stamp(t, 7, 5), result: "expired" });
  // who is on the machine: the members it already knows, plus people the app has never heard of
  for (const m of db.members) if (m.device_enabled) db.du.push({ id: id(), pin: m.pin!, name: db.users.find((u) => u.id === m.user_id)!.name.toUpperCase().slice(0, 24), privilege: 0, fp: m.fp, member_id: m.id, ignored: false });
  for (const [pin, name, pri, fp] of [["1", "ADMIN", 14, true], ["11", "SRINIVAS K", 0, true], ["12", "NAGARAJU", 0, true], ["15", "PADMA", 0, false]] as [string, string, number, boolean][])
    db.du.push({ id: id(), pin, name, privilege: pri, fp, member_id: null, ignored: false });
  db.punches.push({ id: id(), pin: "12", member_id: null, punched_at: stamp(t, 6, 30), result: "unknown" });
  // workouts
  db.workouts[mem("Ravi Kumar").id] = { workout: "Mon: Chest and triceps, bench 4x8\nTue: Back and biceps, deadlift 3x5\nWed: Legs, squat 4x6\nThu: Shoulders\nFri: Arms and core\nSat: 30 min cardio\nSun: Rest", diet: "140 g protein a day. Eggs and paneer at breakfast.", trainer_id: arjun.id, updated_at: stamp(addDays(t, -9), 10, 0) };
  db.workouts[mem("Priya Sharma").id] = { workout: "Mon: Full body circuit, 3 rounds\nTue: 25 min incline walk\nWed: Full body circuit, 3 rounds\nThu: 25 min incline walk\nFri: Full body circuit, 3 rounds\nSat: Yoga or a long walk\nSun: Rest", diet: "Two litres of water a day. Dal and sprouts at lunch.", trainer_id: kavya.id, updated_at: stamp(addDays(t, -10), 10, 0) };
  // offers
  db.offers.push({ id: id(), name: "Diwali Offer", kind: "percent", value: 20, starts_on: addDays(t, -3), ends_on: addDays(t, 4), plan_ids: [plan("Quarterly").id, plan("Half-yearly").id, plan("Yearly").id], code: null, new_members_only: false, is_active: true });
  db.offers.push({ id: id(), name: "Gym Anniversary", kind: "flat", value: 500, starts_on: addDays(t, -1), ends_on: addDays(t, 6), plan_ids: [], code: "SV5YRS", new_members_only: false, is_active: true });
  db.offers.push({ id: id(), name: "New Year Offer", kind: "percent", value: 25, starts_on: `${t.slice(0, 4)}-12-28`, ends_on: `${Number(t.slice(0, 4)) + 1}-01-10`, plan_ids: [], code: null, new_members_only: false, is_active: true });
  // the owner reminded Anjali on WhatsApp two days ago
  db.msgs = [{ id: id(), member_id: mem("Anjali Gupta").id, kind: "reminder_before", lang: "en", status: "sent", text: "Hi Anjali, your plan ends soon.",
    sent_by: db.users[0].id, opened_at: new Date(Date.now() - 2 * 86400000).toISOString(), outcome_at: null, receipt_no: null, offer_id: null }];
  // someone filled the QR form a few minutes ago and is waiting at the desk
  db.jr.push({ id: id(), token: "seed-waiting", by: 1, created_ms: Date.now() - 6 * 60000, expires_ms: Date.now() + 14 * 60000, status: "submitted",
    f: { name: "Sneha Patel", phone: "9440123456", gender: "female", dob: "2001-07-21", guardian_name: "Ramesh Patel", address: "Vinayaka Hills, Almasguda",
      height_cm: 162, weight_kg: 58, qualification: "B.Sc", purpose: "Fitness", preferred_timings: "Evening", emergency_contact_name: "Ramesh Patel",
      emergency_contact_phone: "9440000022", preferred_plan_id: plan("Monthly").id, utr: null, health_note: null },
    signed_name: "Sneha Patel", terms_version: 1, submitted_at: atStamp(Date.now() - 4 * 60000), member_id: null, reject_reason: null });
  return db;
}

let db: DB = load();
function load(): DB {
  try { const raw = localStorage.getItem(KEY); if (raw) { const d = JSON.parse(raw) as DB; if (d.v === 4) return d; } } catch { /* storage blocked */ }
  return seed();
}
function save() { try { localStorage.setItem(KEY, JSON.stringify(db)); } catch { /* in-memory only */ } }
export function resetDemo() { db = seed(); save(); }

/* ---------------- domain rules (mirror backend/app/services.py, pricing.py, device.py) ---------------- */
const nid = () => ++db.seq;
const userOf = (m: M) => db.users.find((u) => u.id === m.user_id)!;
const planOf = (id: number) => db.plans.find((p) => p.id === id)!;
const memberById = (id: number) => db.members.find((m) => m.id === id) ?? fail(404, "Member not found");
const msOf = (m: M) => db.ms.filter((x) => x.member_id === m.id);

function status(m: M) {
  const t = today();
  const active = msOf(m).filter((x) => x.status === "active" && x.end_date);
  const cover = active.filter((x) => x.start_date! <= t && t <= x.end_date!);
  const cur = cover.length ? cover.sort((a, b) => b.end_date!.localeCompare(a.end_date!))[0] : active.sort((a, b) => b.end_date!.localeCompare(a.end_date!))[0];
  if (!cur) return { status: "new" as const, end_date: null, days_left: null, plan: null };
  let end = cur.end_date!;
  for (;;) { const nx = active.find((x) => x.start_date === addDays(end, 1)); if (!nx) break; end = nx.end_date!; }
  const left = diff(end);
  const st = cur.start_date! > t ? "active" : left < 0 ? "expired" : left <= db.gym.expiry_alert_days ? "expiring" : "active";
  return { status: st as "active" | "expiring" | "expired", end_date: end, days_left: left, plan: planOf(cur.plan_id).name };
}
function memberOut(m: M) {
  const u = userOf(m), tr = m.trainer_id ? db.users.find((x) => x.id === m.trainer_id) : null;
  return { id: m.id, user_id: u.id, code: m.code, name: u.name, phone: u.phone, email: u.email, gender: m.gender, dob: m.dob, address: m.address,
    emergency_contact: m.emergency_contact, joined_on: m.joined_on, trainer_id: m.trainer_id, trainer_name: tr?.name ?? null, notes: m.notes,
    is_active: u.is_active, device_enabled: m.device_enabled, device_pin: m.pin, source: m.source, has_fingerprint: m.fp, admission_done: !!m.adm, msg_lang: m.lang ?? null, ...status(m) };
}
function admOut(m: M) {
  const u = userOf(m), a = m.adm;
  return { member_id: m.id, code: m.code, name: u.name, phone: u.phone, dob: m.dob, address: m.address, gender: m.gender, joined_on: m.joined_on,
    guardian_name: a?.guardian_name ?? null, qualification: a?.qualification ?? null, purpose: a?.purpose ?? null, preferred_timings: a?.preferred_timings ?? null,
    height_cm: a?.height_cm ?? null, weight_kg: a?.weight_kg ?? null, photo: a?.photo ?? null, signature: a?.signature ?? null, terms_accepted_at: a?.terms_accepted_at ?? null,
    signed_name: a?.signed_name ?? null, emergency_contact: m.emergency_contact, health_note: a?.health_note ?? null };
}
const userOut = (u: U) => ({ id: u.id, name: u.name, phone: u.phone, email: u.email, role: u.role, is_active: u.is_active, member_id: db.members.find((m) => m.user_id === u.id)?.id ?? null });
const msOut = (x: MS) => ({ ...x, source: x.source ?? "app", plan_name: planOf(x.plan_id).name });
const ownerId = () => db.users.find((x) => x.role === "owner")?.id ?? null;
function logIt(userId: number | null, action: string, entity: string, entityId: number | null,
  before: Record<string, unknown> | null, after: Record<string, unknown> | null, reason: string | null = null) {
  (db.log ??= []).push({ id: nid(), at: nowStamp(), user_id: userId, action, entity, entity_id: entityId, before, after, reason: reason || null });
}
function payOut(p: PAY) {
  const m = memberById(p.member_id), ms = db.ms.find((x) => x.id === p.membership_id);
  return { ...p, member_name: userOf(m).name, member_code: m.code, plan_name: ms ? planOf(ms.plan_id).name : null, list_price: ms?.list_price ?? null,
    discount: ms?.discount ?? 0, discount_note: ms?.discount_note ?? null, source: p.source ?? "desk", period_start: ms?.start_date ?? null,
    period_end: ms?.end_date ?? null, can_void: voidBlocker(p) === null, void_reason: p.void_reason ?? null, voided_at: p.voided_at ?? null };
}
/* ---- plan length and undo (mirrors services.plan_end / period_start / void_blocker) ---- */
function planEnd(p: P, start: string) {
  if (!p.duration_months) return addDays(start, p.duration_days - 1);
  const [y, m, d] = start.split("-").map(Number);
  const t = m - 1 + p.duration_months, ty = y + Math.floor(t / 12), tm = t % 12;
  const last = new Date(Date.UTC(ty, tm + 1, 0)).getUTCDate();
  return d <= last ? addDays(`${ty}-${pad(tm + 1)}-${pad(d)}`, -1) : `${ty}-${pad(tm + 1)}-${pad(last)}`;
}
function periodStart(p: P, end: string) {
  if (!p.duration_months) return addDays(end, -(p.duration_days - 1));
  const [y, m, d] = addDays(end, 1).split("-").map(Number);
  const t = m - 1 - p.duration_months, ty = y + Math.floor(t / 12), tm = ((t % 12) + 12) % 12;
  const guess = `${ty}-${pad(tm + 1)}-${pad(Math.min(d, new Date(Date.UTC(ty, tm + 1, 0)).getUTCDate()))}`;
  for (const off of [0, 1, -1, 2, 3]) if (planEnd(p, addDays(guess, off)) === end) return addDays(guess, off);
  return guess;
}
function voidBlocker(p: PAY): string | null {
  if (p.status !== "verified") return "Only a confirmed payment can be undone.";
  if (!p.verified_at || Date.now() - Date.parse(p.verified_at) > 86400000) return 'A payment can only be undone within 24 hours. To fix dates, use "Change paid-till date".';
  const ms = db.ms.find((x) => x.id === p.membership_id);
  if (ms && ms.status === "active" && ms.start_date) {
    const later = db.ms.filter((x) => x.member_id === p.member_id && x.status === "active" && x.id !== ms.id && x.start_date! > ms.start_date!)
      .sort((a, b) => a.start_date!.localeCompare(b.start_date!))[0];
    if (later && (later.source === "adjustment" || later.source === "import")) return "Their paid-till date was changed after this payment, so it can't be undone here.";
    if (later) { const r = db.pays.find((x) => x.membership_id === later.id)?.receipt_no; return `Undo the later renewal first${r ? ` (${r})` : ""}.`; }
  }
  return null;
}
/** When a new period would run (mirrors services.next_period). */
function nextPeriod(memberId: number | null, p: P, from?: string | null, fromOld = false): [string, string] {
  const t = today();
  const latest = memberId ? db.ms.filter((x) => x.member_id === memberId && x.status === "active").map((x) => x.end_date!).sort().pop() : undefined;
  if (fromOld) {
    if (!latest) fail(400, "They have no earlier plan to continue from.");
    if (latest! >= t) fail(400, "Their plan is still running, so the new one already starts after it.");
    const s = addDays(latest!, 1);
    if (planEnd(p, s) < t) fail(400, "That period is already over. Start from today instead.");
    return [s, planEnd(p, s)];
  }
  let s = from || t;
  if (latest && latest >= s) s = addDays(latest, 1);
  return [s, planEnd(p, s)];
}
const attOut = (a: A) => { const m = memberById(a.member_id); return { ...a, member_name: userOf(m).name, member_code: m.code }; };

function applies(o: O, p: P, m: M | null, d: DB = db) {
  const t = today();
  if (!o.is_active || t < o.starts_on || t > o.ends_on) return false;
  if (o.plan_ids.length && !o.plan_ids.includes(p.id)) return false;
  if (o.new_members_only && m && d.ms.some((x) => x.member_id === m.id && x.status === "active")) return false;
  return true;
}
type Q = { price: number; discount: number; offer_id: number | null; offer_name: string | null };
function quote(d: DB, p: P, m: M | null, code: string | null): Q {
  const cands = d.offers.filter((o) => !o.code);
  if (code) {
    const c = d.offers.find((o) => o.code === code.trim().toUpperCase());
    if (!c || !applies(c, p, m, d)) fail(400, "This offer code isn't valid for this plan today");
    cands.push(c!);
  }
  let best: { d: number; o: O } | null = null;
  for (const o of cands) if (applies(o, p, m, d)) {
    const dd = Math.max(0, Math.min(p.price, o.kind === "percent" ? Math.floor((p.price * o.value) / 100) : o.value));
    if (!best || dd > best.d) best = { d: dd, o };
  }
  return best && best.d > 0 ? { price: p.price - best.d, discount: best.d, offer_id: best.o.id, offer_name: best.o.name } : { price: p.price, discount: 0, offer_id: null, offer_name: null };
}
function activate(ms: MS, from?: string | null, fromOld = false) {
  [ms.start_date, ms.end_date] = nextPeriod(ms.member_id, planOf(ms.plan_id), from, fromOld);
  ms.status = "active";
}
function verify(p: PAY, from?: string | null, by?: number, fromOld = false) {
  const ms = db.ms.find((x) => x.id === p.membership_id);
  if (ms) activate(ms, from, fromOld);
  p.status = "verified"; p.verified_at = nowStamp(); p.verified_by = by ?? null;
  p.receipt_no = `R${today().slice(2, 4)}${today().slice(5, 7)}-${String(++db.receipt_seq).padStart(5, "0")}`;  // gap-free, like the server
  syncDevice(memberById(p.member_id));
}
const nextPin = () => String(Math.max(0, ...db.members.map((x) => Number(x.pin) || 0), ...db.du.map((x) => Number(x.pin) || 0)) + 1);
const wantsAccess = (m: M) => userOf(m).is_active && ["active", "expiring"].includes(status(m).status);
function syncDevice(m: M): string {
  if (!db.device?.added) return "no_device";
  if (db.sync_mode === "off") return "sync_off";
  if (!m.pin) return "no_pin";
  const want = wantsAccess(m);
  if (want && m.device_enabled !== true) { m.device_enabled = true; return "enabled"; }
  if (!want && m.device_enabled === true) {
    if (db.sync_mode === "add_only") return "kept_add_only";
    if (!m.fp) return "needs_fingerprint_backup"; m.device_enabled = false; return "disabled";
  }
  return "unchanged";
}
function newMembership(m: M, p: P, q: Q, statusVal: string): MS {
  const ms: MS = { id: nid(), member_id: m.id, plan_id: p.id, start_date: null, end_date: null, amount: q.price, list_price: p.price, discount: q.discount, offer_id: q.offer_id, discount_note: q.offer_name, status: statusVal, created_at: nowStamp() };
  db.ms.push(ms);
  return ms;
}
function deskPayment(m: M, b: { plan_id: number; method: string; utr?: string | null; code?: string | null; amount?: number; discount_reason?: string | null; from_old_end?: boolean }, by: U, from?: string | null, source: PAY["source"] = "desk") {
  const p = db.plans.find((x) => x.id === Number(b.plan_id)) ?? fail(404, "Plan not found");
  if (b.from_old_end && by.role !== "owner") fail(403, "Only the owner can count a plan from the old end date.");
  if (db.pays.some((x) => x.member_id === m.id && x.status === "pending"))
    fail(409, `${userOf(m).name} has a UPI payment waiting. Confirm or reject it under Payments first.`);
  const utr = b.method === "upi" && b.utr ? String(b.utr).replace(/\s/g, "").toUpperCase() : null;
  const used = utr ? db.pays.find((x) => x.utr === utr) : undefined;
  if (used) fail(409, utrUsed(used));
  let q: Q = quote(db, p, m, b.code ?? null);
  if (b.amount !== undefined && b.amount !== null) {  // a typed price always wins, even the full price
    if (by.role !== "owner") fail(403, "Only the owner can give a custom discount. Use an offer instead.");
    if (String(b.discount_reason ?? "").trim().length < 3) fail(422, "write why you are giving a different price (at least 3 letters)");
    if (b.amount > p.price) fail(400, "Amount can't be more than the plan price");
    q = { price: b.amount, discount: p.price - b.amount, offer_id: null, offer_name: p.price - b.amount ? String(b.discount_reason).trim() : null };
  }
  const ms = newMembership(m, p, q, "pending");
  const pay: PAY = { id: nid(), member_id: m.id, membership_id: ms.id, amount: q.price, method: b.method, utr, status: "pending", note: null, receipt_no: null, created_at: nowStamp(), verified_at: null, source };
  db.pays.push(pay);
  const oldEnd = b.from_old_end ? status(m).end_date : null;
  verify(pay, from, by.id, !!b.from_old_end);
  if (b.from_old_end) logIt(by.id, "renew_from_old_end", "payment", pay.id, { old_end: oldEnd }, { start: ms.start_date, end: ms.end_date, plan: p.name });
  if (b.amount !== undefined && b.amount !== null) logIt(by.id, "custom_price", "payment", pay.id, { list_price: p.price }, { amount: q.price, plan: p.name, member_id: m.id }, String(b.discount_reason ?? "").trim());
  return pay;
}
const fmtD = (d: string) => new Date(d.slice(0, 10) + "T00:00:00").toLocaleDateString("en-GB", { day: "2-digit", month: "short", year: "numeric" });
const utrUsed = (p: PAY) => `This transaction ID was already used for ${userOf(memberById(p.member_id)).name} on ${fmtD(p.created_at)}.`;
function checkIn(m: M, method: string, at = nowStamp()) {
  if (!userOf(m).is_active) fail(403, "Account disabled. Please contact the front desk.");
  if (["expired", "new"].includes(status(m).status)) fail(402, "Membership expired. Please renew to check in.");
  const ex = db.att.find((a) => a.member_id === m.id && a.day === at.slice(0, 10));
  if (ex) return { a: ex, created: false };
  const a: A = { id: nid(), member_id: m.id, day: at.slice(0, 10), check_in_at: at, method };
  db.att.push(a);
  return { a, created: true };
}
const kioskToken = (offset = 0) => { const w = Math.floor(Date.now() / 60000) - offset; let h = 2166136261; for (const c of `sv-${w}`) { h ^= c.charCodeAt(0); h = Math.imul(h, 16777619); } return (h >>> 0).toString(16).padStart(8, "0") + w.toString(16); };

/* demo-only hooks for the Demo panel */
export function demoPunch(memberId: number) {
  const m = memberById(memberId), at = nowStamp(), st = status(m).status;
  const result = !userOf(m).is_active ? "disabled" : ["expired", "new"].includes(st) ? "expired" : "ok";
  db.punches.push({ id: nid(), pin: m.pin ?? String(m.id), member_id: m.id, punched_at: at, result });
  if (result === "ok") checkIn(m, "finger", at);
  if (m.device_enabled === null) m.device_enabled = true;
  save();
  return { name: userOf(m).name, result };
}
export const demoToken = () => kioskToken();
export const demoMembers = () => db.members.map((m) => ({ id: m.id, name: userOf(m).name, phone: userOf(m).phone, status: status(m).status }));

/* ---------------- router ---------------- */
/* ---------------- signing in (mirror backend/app/auth.py and routers/auth.py) ---------------- */
const COOKIE = "sv_demo_refresh";  // stands in for the HttpOnly cookie
const cookie = { get: () => { try { return localStorage.getItem(COOKIE); } catch { return null; } },
  set: (v: string | null) => { try { v ? localStorage.setItem(COOKIE, v) : localStorage.removeItem(COOKIE); } catch { /* private mode */ } } };
const failures = new Map<string, number>();  // in memory: a reload forgets them (the real app keeps them 15 minutes)
const COMMON_PW = ["12345678", "123456789", "1234567890", "password", "password1", "password123", "qwerty123", "iloveyou", "11111111",
  "00000000", "87654321", "abcd1234", "admin123", "admin@123", "welcome1", "welcome123", "gym12345", "gym@1234", "india123", "omsairam"];
function pwProblem(phone: string, pw: string) {
  if (pw.length < 8) return "Use at least 8 characters.";
  if (pw === phone) return "Don't use your mobile number as the password.";
  const low = pw.toLowerCase();
  if (COMMON_PW.includes(low) || ["change-me", "dev-secret", "admin123", "password", "123456"].some((w) => low.includes(w)) || new Set(pw).size === 1)
    return "That password is too easy to guess. Pick another.";
  return null;
}
function deviceLabel(ua: string) {
  const b = /Edg\//.test(ua) ? "Edge" : /SamsungBrowser/.test(ua) ? "Samsung Internet" : /Chrome\/|CriOS/.test(ua) ? "Chrome" : /Firefox\/|FxiOS/.test(ua) ? "Firefox" : /Safari\//.test(ua) ? "Safari" : "";
  const o = /Android/.test(ua) ? "Android" : /iPhone/.test(ua) ? "iPhone" : /iPad/.test(ua) ? "iPad" : /Windows/.test(ua) ? "Windows" : /Macintosh/.test(ua) ? "Mac" : /Linux/.test(ua) ? "Linux" : "";
  return !b && !o ? "Unknown device" : `${b || "Browser"} on ${o || "a computer"}`;
}
const secret = () => Math.random().toString(36).slice(2) + Math.random().toString(36).slice(2);
const access = (u: U, sid: number) => `demo:${u.id}:${sid}:${u.tv ?? 0}`;
function signIn(u: U) {
  const sessions = (db.sessions ??= []);
  if (u.role === "owner" && !sessions.some((x) => x.user_id === u.id)) // so the owner's list isn't empty
    sessions.push({ id: nid(), user_id: u.id, device: "Chrome on Windows", created_at: atStamp(Date.now() - 6 * 86400000), last_used_at: atStamp(Date.now() - 86400000), revoked: false, secret: secret() });
  const s: DS = { id: nid(), user_id: u.id, device: deviceLabel(navigator.userAgent), created_at: nowStamp(), last_used_at: nowStamp(), revoked: false, secret: secret() };
  sessions.push(s);
  cookie.set(`${s.id}.${s.secret}`);
  return { token: access(u, s.id), user: userOut(u), expires_in: 3600 };
}
function endAll(u: U, keep?: number) {
  u.tv = (u.tv ?? 0) + 1;
  for (const x of db.sessions ?? []) if (x.user_id === u.id && x.id !== keep) x.revoked = true;
}
function cookieSession() {
  const [sid, sec] = (cookie.get() ?? "").split(".");
  return (db.sessions ?? []).find((x) => x.id === Number(sid) && x.secret === sec && !x.revoked) ?? null;
}
function me(token: string | null): U {
  const [tag, id, sid, tv] = (token ?? "").split(":");
  if (tag !== "demo") fail(401, "Not logged in");
  const u = db.users.find((x) => x.id === Number(id));
  if (!u || !u.is_active) fail(401, "Account disabled");
  const s = (db.sessions ?? []).find((x) => x.id === Number(sid));
  if (!s || s.revoked || s.user_id !== u!.id || Number(tv) !== (u!.tv ?? 0)) fail(401, "Session expired, please log in again");
  s!.last_used_at = nowStamp();
  return u!;
}
function authOpen(M_: string, b1: string, b: Body): unknown {
  if (b1 === "login") {
    const ph = cleanPhone(String(b.phone));
    if ((failures.get(ph) ?? 0) >= 5) fail(429, "Too many attempts. Try again in 15 minutes.");
    const u = db.users.filter((x) => x.phone === ph).sort((x, y) => Number(x.role === "member") - Number(y.role === "member") || x.id - y.id)[0];
    if (!u || u.pw !== b.password) { failures.set(ph, (failures.get(ph) ?? 0) + 1); fail(401, "Wrong mobile number or password."); }
    if (!u!.is_active) fail(403, "Your account is disabled. Please contact the gym.");
    if (u!.role === "member" && !MEMBER_APP) fail(403, "The member app is coming soon. Please contact the front desk.");
    failures.delete(ph);
    return signIn(u!);
  }
  if (b1 === "refresh") {
    const s = cookieSession(), u = s && db.users.find((x) => x.id === s.user_id);
    if (!s || !u || !u.is_active || (u.role === "member" && !MEMBER_APP)) { cookie.set(null); fail(401, "Please sign in again."); }
    s!.secret = secret(); s!.last_used_at = nowStamp();
    cookie.set(`${s!.id}.${s!.secret}`);
    return { token: access(u!, s!.id), user: userOut(u!), expires_in: 3600 };
  }
  if (b1 === "logout") { const s = cookieSession(); if (s) s.revoked = true; cookie.set(null); return { ok: true }; }
  if (b1 === "recover" && M_ === "POST") {
    const ph = cleanPhone(String(b.phone)), key = `recover:${ph}`;
    if ((failures.get(key) ?? 0) >= 5) fail(429, "Too many attempts. Try again in 15 minutes.");
    const o = db.users.find((x) => x.phone === ph && x.role === "owner");
    const norm = (c: string) => c.toUpperCase().replace(/[^A-Z0-9]/g, "");
    if (!o || !o.recovery || norm(String(b.code ?? "")) !== norm(o.recovery.code) || !o.is_active) {
      failures.set(key, (failures.get(key) ?? 0) + 1); fail(400, "That mobile number and recovery code don't match.");
    }
    const problem = pwProblem(o!.phone, String(b.new_password ?? ""));
    if (problem) fail(400, problem);
    o!.pw = String(b.new_password); endAll(o!); o!.recovery = null;
    logIt(o!.id, "password_recovered", "user", o!.id, null, null);
    return signIn(o!);
  }
  return undefined;
}
function authSignedIn(M_: string, u: U, token: string | null, b1: string, b2: string, b: Body): unknown {
  const sid = Number((token ?? "").split(":")[2]);
  if (b1 === "me") return userOut(u);
  if (b1 === "password") {
    if (b.old_password !== u.pw) fail(400, "Current password is wrong.");
    const problem = pwProblem(u.phone, String(b.new_password ?? ""));
    if (problem) fail(400, problem);
    u.pw = String(b.new_password); endAll(u, sid); logIt(u.id, "password_change", "user", u.id, null, null);
    return { ok: true, token: access(u, sid) };
  }
  if (b1 === "sessions" && M_ === "GET")
    return (db.sessions ?? []).filter((x) => x.user_id === u.id && !x.revoked).sort((x, y) => y.last_used_at.localeCompare(x.last_used_at))
      .map((x) => ({ id: x.id, device: x.device, created_at: x.created_at, last_used_at: x.last_used_at, this_device: x.id === sid }));
  if (b1 === "sessions" && M_ === "DELETE") {
    const s = (db.sessions ?? []).find((x) => x.id === Number(b2) && x.user_id === u.id && !x.revoked) ?? fail(404, "That sign-in was not found.");
    s.revoked = true; return { ok: true };
  }
  if (b1 === "logout-all") { endAll(u, sid); logIt(u.id, "logout_all", "user", u.id, null, null); return { ok: true, token: access(u, sid) }; }
  if (b1 === "recovery-code") {
    need(u, "owner");
    if (M_ === "GET") return { has_code: !!u.recovery, made_at: u.recovery?.at ?? null };
    if (b.password !== u.pw) fail(400, "Password is wrong.");
    const L = "23456789ABCDEFGHJKMNPQRSTUVWXYZ", raw = Array.from({ length: 12 }, () => L[Math.floor(Math.random() * L.length)]).join("");
    const code = `${raw.slice(0, 4)}-${raw.slice(4, 8)}-${raw.slice(8)}`;
    u.recovery = { code, at: nowStamp() }; logIt(u.id, "recovery_code_made", "user", u.id, null, null);
    return { code };
  }
  return fail(404, "Not found");
}
const need = (u: U, ...roles: Role[]) => { if (!roles.includes(u.role)) fail(403, "You don't have access to this"); };
const STAFF: Role[] = ["owner", "staff"], ALL: Role[] = ["owner", "staff", "trainer"];
const cleanPhone = (v: string) => { let s = (v || "").replace(/\D/g, ""); if (s.length === 12 && s.startsWith("91")) s = s.slice(2); return s; };
const phoneOk = (s: string) => /^[6-9]\d{9}$/.test(s) || fail(422, "phone: enter a 10-digit Indian mobile number");

type Body = Record<string, unknown>;
export async function demoApi(method: string, url: string, body: Body | undefined, token: string | null): Promise<unknown> {
  await new Promise((r) => setTimeout(r, 120));
  const [path, qs] = url.split("?");
  const q = new URLSearchParams(qs ?? "");
  const seg = path.replace(/^\/api\//, "").split("/");
  const out = route(method, seg, q, body ?? {}, token);
  save();
  return JSON.parse(JSON.stringify(out));
}

function route(method: string, s: string[], q: URLSearchParams, b: Body, token: string | null): unknown {
  const [a, b1, b2, b3] = s;
  const M_ = method;
  if (a === "public" && b1 === "gym") return { gym_name: db.gym.gym_name, phone: db.gym.phone, address: db.gym.address, timings: db.gym.timings, member_app: MEMBER_APP };
  if (a === "auth" && ["login", "refresh", "logout", "recover"].includes(b1)) return authOpen(M_, b1, b);
  if (a === "public" && b1 === "join" && b2) return publicJoin(M_, decodeURIComponent(b2), b);
  const u = me(token);
  if (a === "join-requests") { need(u, ...STAFF); return joinRequests(M_, u, b1, b2, q, b); }
  if (a === "settings" && b1 === "terms") {
    if (M_ === "PUT") {
      need(u, "owner");
      const text = String(b.text ?? "").trim().split("\n").map((l) => l.trimEnd()).join("\n");
      if (text.length < 20) fail(422, "text: too short");
      if (text !== db.terms.text) db.terms = { version: db.terms.version + 1, text };
    }
    return db.terms;
  }
  if (a === "auth") return authSignedIn(M_, u, token, b1, b2, b);

  if (a === "users") {
    need(u, ...STAFF);
    if (!b1 && M_ === "GET") return db.users.filter((x) => x.role !== "member" && (!q.get("role") || x.role === q.get("role"))).map(userOut);
    need(u, "owner");
    if (!b1) { const ph = cleanPhone(String(b.phone)); phoneOk(ph); if (db.users.some((x) => x.phone === ph)) fail(409, "This phone number is already registered");
      const problem = pwProblem(ph, String(b.password ?? "")); if (problem) fail(400, problem);
      const nu: U = { id: nid(), name: String(b.name), phone: ph, email: null, pw: String(b.password), role: b.role as Role, is_active: true }; db.users.push(nu); return userOut(nu); }
    const t = db.users.find((x) => x.id === Number(b1)) ?? fail(404, "User not found");
    if (t.id === u.id && b.is_active === false) fail(400, "You can't disable your own account");
    const { password, ...rest } = b as Body & { password?: string };
    if (password) { const problem = pwProblem(t.phone, password); if (problem) fail(400, problem); t.pw = password; endAll(t); }
    const wasActive = t.is_active;
    Object.assign(t, rest);
    if (wasActive && !t.is_active) endAll(t);
    return userOut(t);
  }

  if (a === "plans") {
    if (M_ === "GET") return db.plans.filter((p) => (q.get("include_inactive") === "true" && u.role !== "member") || p.is_active);
    need(u, "owner");
    const mo = b.duration_months ? Number(b.duration_months) : null;
    const data = { name: String(b.name), duration_months: mo, duration_days: mo ? 365 * Math.floor(mo / 12) + 30 * (mo % 12) : Number(b.duration_days),
      price: Number(b.price), description: (b.description as string) || null, is_active: b.is_active !== false };
    if (!(data.duration_days > 0)) fail(422, "set the plan length in months or days");
    if (!b1) { const p = { id: nid(), ...data }; db.plans.push(p); logIt(u.id, "plan_create", "plan", p.id, null, data); return p; }
    const p = db.plans.find((x) => x.id === Number(b1)) ?? fail(404, "Plan not found");
    logIt(u.id, "plan_update", "plan", p.id, { name: p.name, price: p.price, duration_days: p.duration_days, duration_months: p.duration_months ?? null, is_active: p.is_active }, data);
    Object.assign(p, data); return p;
  }

  if (a === "quotes") {
    const m = u.role === "member" ? db.members.find((x) => x.user_id === u.id)! : q.get("member_id") ? memberById(Number(q.get("member_id"))) : null;
    const start = u.role === "member" ? null : q.get("start"), fromOld = u.role !== "member" && q.get("from_old_end") === "true";
    return db.plans.filter((p) => p.is_active).sort((x, y) => x.duration_days - y.duration_days).map((p) => {
      let r; try { r = quote(db, p, m, q.get("code")); } catch { r = quote(db, p, m, null); }
      let se: [string | null, string | null]; try { se = nextPeriod(m?.id ?? null, p, start, fromOld); } catch { se = [null, null]; }
      if (se[1] && se[1] < today()) se = [null, null];  // a backdated start this plan can't cover
      return { plan_id: p.id, plan_name: p.name, duration_days: p.duration_days, duration_months: p.duration_months ?? null, start_date: se[0], end_date: se[1],
        list_price: p.price, discount: r.discount, price: r.price, offer_name: r.offer_name };
    });
  }

  if (a === "offers") {
    need(u, ...STAFF);
    const out = (o: O) => { const t = today(); return { ...o, state: !o.is_active ? "paused" : t < o.starts_on ? "upcoming" : t > o.ends_on ? "ended" : "running", times_used: db.ms.filter((x) => x.offer_id === o.id && x.status === "active").length }; };
    if (M_ === "GET") return [...db.offers].sort((x, y) => y.starts_on.localeCompare(x.starts_on)).map(out);
    need(u, "owner");
    const code = b.code ? String(b.code).trim().toUpperCase() : null;
    if (Number(b.value) <= 0) fail(422, "value: must be more than 0");
    if (b.kind === "percent" && Number(b.value) > 90) fail(422, "Percentage discount can be at most 90%");
    if (String(b.ends_on) < String(b.starts_on)) fail(422, "End date is before the start date");
    if (code && db.offers.some((o) => o.code === code && o.id !== Number(b1))) fail(409, "Another offer already uses this code");
    const data = { name: String(b.name), kind: b.kind as O["kind"], value: Number(b.value), starts_on: String(b.starts_on), ends_on: String(b.ends_on), plan_ids: (b.plan_ids as number[]) ?? [], code, new_members_only: !!b.new_members_only, is_active: b.is_active !== false };
    if (!b1) { const o = { id: nid(), ...data }; db.offers.push(o); logIt(u.id, "offer_create", "offer", o.id, null, data); return out(o); }
    const o = db.offers.find((x) => x.id === Number(b1)) ?? fail(404, "Offer not found");
    logIt(u.id, "offer_update", "offer", o.id, { ...o }, data); Object.assign(o, data); return out(o);
  }

  if (a === "members") {
    need(u, ...ALL);
    if (!b1 && M_ === "GET") {
      let list = db.members.filter((m) => u.role !== "trainer" || m.trainer_id === u.id).map(memberOut);
      const ql = (q.get("q") ?? "").toLowerCase();
      if (ql) list = list.filter((m) => `${m.name} ${m.phone} ${m.code} ${m.device_pin ?? ""}`.toLowerCase().includes(ql));
      return list.sort((x, y) => x.name.localeCompare(y.name));
    }
    if (!b1 && M_ === "POST") {
      need(u, ...STAFF);
      const ph = cleanPhone(String(b.phone)); phoneOk(ph);
      if (String(b.name ?? "").trim().length < 2) fail(422, "name: enter the full name");
      const nu: U = { id: nid(), name: String(b.name).trim(), phone: ph, email: null, pw: (b.password as string) || ph, role: "member", is_active: true };
      db.users.push(nu);
      const num = Math.max(0, ...db.members.map((x) => x.id)) + 1;
      const m: M = { id: num, user_id: nu.id, code: "M" + String(num).padStart(4, "0"), gender: (b.gender as string) || null, dob: null, address: null, emergency_contact: null, joined_on: today(), trainer_id: (b.trainer_id as number) || null, notes: null, device_enabled: null, fp: false, pin: nextPin(), source: "desk" };
      db.members.push(m);
      if (b.plan_id) deskPayment(m, { plan_id: Number(b.plan_id), method: (b.payment_method as string) || "cash", utr: b.utr as string }, u);
      return memberOut(m);
    }
    if (b1 === "phone-check") { need(u, ...STAFF); const ph = cleanPhone(q.get("phone") ?? ""); return db.members.filter((m) => userOf(m).phone === ph && m.id !== Number(q.get("exclude_id"))).map((m) => ({ id: m.id, code: m.code, name: userOf(m).name })); }
    const m = memberById(Number(b1));
    if (u.role === "trainer" && m.trainer_id !== u.id) fail(403, "This member is not assigned to you");
    if (["end-date", "left", "back", "merge", "new-machine-id"].includes(b2)) { need(u, "owner"); return ownerTool(m, b2, b); }
    if (!b2 && M_ === "GET") return memberOut(m);
    if (!b2 && M_ === "PATCH") {
      need(u, ...STAFF);
      const mu = userOf(m);
      if (b.phone) { const ph = cleanPhone(String(b.phone)); phoneOk(ph); mu.phone = ph; }
      if (b.name) mu.name = String(b.name);
      if (b.is_active !== undefined) mu.is_active = !!b.is_active;
      if (b.password) mu.pw = String(b.password);
      for (const k of ["emergency_contact", "address", "notes", "trainer_id"] as const) if (k in b) (m as unknown as Record<string, unknown>)[k] = b[k] || null;
      if ("msg_lang" in b) { if (b.msg_lang && !LANGS.includes(b.msg_lang as Lang)) fail(422, "msg_lang: pick English, Telugu or Hindi"); m.lang = (b.msg_lang as Lang) || null; }
      syncDevice(m);
      return memberOut(m);
    }
    if (b2 === "admission") return admOut(m);
    if (b2 === "memberships") return msOf(m).sort((x, y) => y.id - x.id).map(msOut);
    if (b2 === "payments" && M_ === "GET") { need(u, ...STAFF); return db.pays.filter((p) => p.member_id === m.id).sort((x, y) => y.id - x.id).map(payOut); }
    if (b2 === "payments") { need(u, ...STAFF); return payOut(deskPayment(m, b as never, u)); }
    if (b2 === "timeline") { need(u, ...STAFF); return timeline(m); }
    if (b2 === "attendance") return db.att.filter((x) => x.member_id === m.id).sort((x, y) => y.day.localeCompare(x.day)).map(attOut);
    if (b2 === "workout") {
      if (M_ === "PUT") db.workouts[m.id] = { workout: String(b.workout ?? ""), diet: String(b.diet ?? ""), trainer_id: u.id, updated_at: nowStamp() };
      return workoutOut(m.id);
    }
  }

  if (a === "payments") {
    need(u, ...STAFF);
    // payments in a range: statuses (comma list), method, and the gym day the money counts on
    const paidDay = (p: PAY) => (p.verified_at ?? p.created_at).slice(0, 10);
    const pick = (st: string | null) => {
      const sts = (st ?? "").split(",").filter(Boolean), s0 = q.get("start"), e0 = q.get("end"), meth = q.get("method");
      return db.pays.filter((p) => (!sts.length || sts.includes(p.status)) && (!meth || p.method === meth) && (!s0 || paidDay(p) >= s0) && (!e0 || paidDay(p) <= e0))
        .sort((x, y) => (y.verified_at ?? y.created_at).localeCompare(x.verified_at ?? x.created_at) || y.id - x.id);
    };
    if (b1 === "export.xlsx") fail(501, "The Excel file isn't in the demo. Use CSV.");
    if (b1 === "export.csv") {
      need(u, "owner");
      const cell = (v: unknown) => { const x = v === null || v === undefined ? "" : String(v); const y = /^[=+\-@\t\r]/.test(x) ? "'" + x : x; return /[",\n]/.test(y) ? `"${y.replace(/"/g, '""')}"` : y; };
      const dmy = (d: string | null | undefined) => (d ? `${d.slice(8, 10)}-${d.slice(5, 7)}-${d.slice(0, 4)}` : "");
      let total = 0;
      const rows = pick(q.get("status") ?? "verified,void").map((p) => {
        const o = payOut(p), ms = db.ms.find((x) => x.id === p.membership_id), when = p.verified_at ?? p.created_at;
        const custom = !!ms && ms.discount > 0 && !ms.offer_id;
        if (p.status === "verified") total += p.amount;
        const voided = p.status === "void";
        return [o.receipt_no, dmy(when), when.slice(11, 16), o.member_code, o.member_name, o.plan_name, dmy(ms?.start_date), dmy(ms?.end_date), o.list_price ?? o.amount,
          o.discount, custom ? "" : o.discount_note, custom ? o.discount_note : "", voided ? "" : o.amount, p.method.toUpperCase(), o.utr,
          { desk: "Desk", join: "QR form", member_upi: "Member app" }[o.source], db.users.find((x) => x.id === p.verified_by)?.name,
          voided ? `Recorded by mistake (₹${p.amount.toLocaleString("en-IN")}): ${p.void_reason ?? ""}` : { verified: "Paid", pending: "Waiting", rejected: "Not received" }[p.status] ?? p.status].map(cell).join(",");
      });
      return ["\ufeffReceipt,Date,Time,Member code,Member,Plan,From,To,List price,Discount,Offer,Custom reason,Amount,Method,UTR,Source,Recorded by,Status"]
        .concat(rows, [`Total,,,,,,,,,,,,${total},,,,,`]).join("\n");
    }
    if (b1 === "summary") {
      need(u, "owner");
      const rows = pick("verified"), t = today();
      const sumOf = (xs: PAY[]) => xs.reduce((a, p) => a + p.amount, 0);
      return { total: sumOf(rows), upi: sumOf(rows.filter((p) => p.method === "upi")), cash: sumOf(rows.filter((p) => p.method === "cash")),
        discounts: rows.reduce((a, p) => a + (db.ms.find((x) => x.id === p.membership_id)?.discount ?? 0), 0), count: rows.length,
        cash_today: sumOf(db.pays.filter((p) => p.status === "verified" && p.method === "cash" && (p.verified_at ?? "").slice(0, 10) === t)) };
    }
    if (b1 === "receipt" && b2) {
      const p = db.pays.find((x) => x.receipt_no === decodeURIComponent(b2)) ?? fail(404, "Receipt not found");
      const m = memberById(p.member_id), ms = db.ms.find((x) => x.id === p.membership_id), custom = !!ms && ms.discount > 0 && !ms.offer_id;
      return { receipt_no: p.receipt_no, status: p.status, gym_name: db.gym.gym_name, gym_address: db.gym.address || null, gym_phone: db.gym.phone || null,
        member_name: userOf(m).name, member_code: m.code, plan_name: ms ? planOf(ms.plan_id).name : null, period_start: ms?.start_date ?? null,
        period_end: ms?.end_date ?? null, list_price: ms?.list_price ?? null, discount: ms?.discount ?? 0, offer_name: custom || !ms ? null : ms.discount_note,
        custom_reason: custom ? ms!.discount_note : null, amount: p.amount, method: p.method, utr: p.utr, paid_at: p.verified_at, void_reason: p.void_reason ?? null };
    }
    if (!b1) return pick(q.get("status")).slice(0, Number(q.get("limit") ?? 300)).map(payOut);
    const p = db.pays.find((x) => x.id === Number(b1)) ?? fail(404, "Payment not found");
    if (b2 === "void") {
      need(u, "owner");
      const why = String(b.reason ?? "").trim(); if (why.length < 3) fail(422, "reason: write a few words");
      const blocked = voidBlocker(p); if (blocked) fail(409, blocked);
      const ms = db.ms.find((x) => x.id === p.membership_id);
      const utr = p.utr;
      Object.assign(p, { status: "void", voided_at: nowStamp(), void_reason: why, utr: null,
        note: [`Recorded by mistake: ${why}${utr ? ` (UTR ${utr})` : ""}`, p.note].filter(Boolean).join("; ") });
      if (ms) ms.status = "cancelled";
      logIt(u.id, "payment_void", "payment", p.id, { status: "verified", amount: p.amount }, { status: "void" }, why);
      const vm = memberById(p.member_id);
      // wrong member: an add the machine hasn't taken yet never goes out
      if (!wantsAccess(vm) && !db.du.some((x) => x.member_id === vm.id)) vm.device_enabled = null;
      syncDevice(vm);
      return payOut(p);
    }
    if (p.status !== "pending") fail(400, `Payment is already ${p.status}`);
    if (b2 === "verify") verify(p, null, u.id);
    if (b2 === "reject") { p.status = "rejected"; p.note = (b.note as string) || "Payment not received"; p.verified_at = nowStamp(); const ms = db.ms.find((x) => x.id === p.membership_id); if (ms) ms.status = "cancelled"; }
    return payOut(p);
  }

  if (a === "attendance") {
    need(u, ...ALL);
    if (b1 === "kiosk-token") { need(u, ...STAFF); return { token: kioskToken(), rotates_in_seconds: 60, gym_name: db.gym.gym_name }; }
    if (b1 === "manual") { need(u, ...STAFF); return attOut(checkIn(memberById(Number(b2)), "manual").a); }
    const day = q.get("day") || today();
    return db.att.filter((x) => x.day === day).sort((x, y) => y.check_in_at.localeCompare(x.check_in_at)).map(attOut);
  }

  if (a === "dashboard") {
    need(u, ...STAFF);
    const hide = q.get("hide_reminded") === "true";
    if (b1 === "renew-soon") { const due = renewSoon(hide), off = Number(q.get("offset") ?? 0); return { items: withRemind(due.slice(off, off + Number(q.get("limit") ?? 20))), total: due.length }; }
    return dashboard(u, hide);
  }
  if (a === "messages") return messagesRoute(M_, u, b1, b2, b3, q, b);
  if (a === "audit") { need(u, "owner"); return auditList(q); }
  if (a === "import") { need(u, "owner"); return importRoute(b1, b); }
  if (a === "settings") {
    if (M_ === "PUT") { need(u, "owner"); if (b.upi_id && !String(b.upi_id).includes("@")) fail(422, "UPI ID looks wrong (should be like name@bank)");
      const g = db.gym as Record<string, unknown>, changed = Object.keys(b).filter((k) => k in g && g[k] !== b[k]);
      if (changed.length) logIt(u.id, "settings_change", "gym_settings", 1, Object.fromEntries(changed.map((k) => [k, g[k]])), Object.fromEntries(changed.map((k) => [k, b[k]])));
      Object.assign(db.gym, b); }
    return db.gym;
  }

  if (a === "devices") {
    need(u, ...STAFF);
    const dev = () => db.device ? [{ id: 1, serial: db.device.serial, name: db.device.name, is_active: db.device.added, last_seen: nowStamp(), online: true, pending_commands: 0,
      users_on_machine: db.du.length, with_fingerprint: db.du.filter((x) => x.fp).length, linked: db.du.filter((x) => x.member_id).length, unlinked: db.du.filter((x) => !x.member_id && !x.ignored).length }] : [];
    if (!b1 && M_ === "GET") return dev();
    if (b1 === "punches") return [...db.punches].sort((x, y) => y.punched_at.localeCompare(x.punched_at)).slice(0, 30).map((p) => {
      const m = p.member_id ? memberById(p.member_id) : null; return { ...p, member_name: m ? userOf(m).name : null, member_code: m?.code ?? null };
    });
    if (b1 === "attention") {
      const cannot = [], notEn = [];
      for (const m of db.members) {
        const want = userOf(m).is_active && ["active", "expiring"].includes(status(m).status);
        const row = { id: m.id, code: m.code, name: userOf(m).name, pin: m.pin ?? "" };
        if (!want && m.device_enabled && !m.fp) cannot.push(row);
        if (want && !m.fp) notEn.push(row);
      }
      return { cannot_block: cannot, not_enrolled: notEn };
    }
    need(u, "owner");
    if (b1 === "setup") return { host: "iclock.svfitness.example", port: 80, https: false, ready: true, production: false };
    if (b1 === "commands") {
      const m0 = db.members.find((m) => status(m).status === "active");
      db.refused ??= m0 ? [{ id: 900001, member_id: m0.id, what: "Add to machine", meaning: "The machine is full", attempts: 1, at: atStamp(Date.now() - 3 * 3600000) }] : [];
      const out = (r: NonNullable<DB["refused"]>[number]) => {
        const m = memberById(r.member_id);
        return { id: r.id, machine: db.device?.name ?? "Entrance", what: r.what, status: "failed", attempts: r.attempts, meaning: r.meaning, at: r.at,
          member: m ? { id: m.id, code: m.code, name: userOf(m).name } : null };
      };
      if (b3 === "retry" && M_ === "POST") {
        const r = db.refused.find((x) => x.id === Number(b2)) ?? fail(409, "This change isn't stuck.");
        if (db.sync_mode === "off") fail(409, "Not needed any more: machine sync is off.");
        db.refused = db.refused.filter((x) => x !== r);
        return { ...out(r), status: "pending", meaning: "" };
      }
      const ids = q.get("ids");
      if (ids) return ids.split(",").map((i) => ({ id: Number(i), machine: db.device?.name ?? "Entrance", what: "Add to machine", status: "done", attempts: 1, meaning: "", at: nowStamp(), member: null }));
      return db.refused.map(out);
    }
    if (b1 === "test-member" && M_ === "POST") {
      if (db.sync_mode === "off") fail(400, "Machine sync is off. Switch to 'Add paid members' in the Go-live checklist first.");
      const m = memberById(Number(b.member_id)) ?? fail(404, "Member not found");
      if (!["active", "expiring"].includes(status(m).status) || !userOf(m).is_active) fail(400, `${userOf(m).name}'s plan isn't paid. Test with a member who has paid.`);
      if (!m.pin) fail(400, `${userOf(m).name} has no machine ID.`);
      m.device_enabled = true;
      logIt(u.id, "machine_test_member", "member", m.id, null, { machines: 1 });
      return { command_ids: m.fp ? [nid(), nid()] : [nid()], fingerprints: m.fp ? 1 : 0 };
    }
    const machine = machineRoute(M_, b1, b2, b3, q, b);
    if (machine !== undefined) return machine;
    if (b1 === "sync") { const c: Record<string, number> = {}; for (const m of db.members) { const r = syncDevice(m); c[r] = (c[r] ?? 0) + 1; } return c; }
    if (M_ === "POST" && !b1) { db.device = { serial: String(b.serial), name: String(b.name || "Entrance"), added: true }; for (const m of db.members) syncDevice(m); return dev()[0]; }
    if (M_ === "DELETE") { if (db.device) db.device.added = false; return { ok: true }; }
  }

  if (a === "me") {
    if (!MEMBER_APP) fail(403, "Member app coming soon");
    need(u, "member");
    const m = db.members.find((x) => x.user_id === u.id)!;
    if (!b1) return memberOut(m);
    if (b1 === "memberships") return msOf(m).sort((x, y) => y.id - x.id).map(msOut);
    if (b1 === "admission") return admOut(m);
    if (b1 === "attendance") return db.att.filter((x) => x.member_id === m.id).sort((x, y) => y.day.localeCompare(x.day)).map(attOut);
    if (b1 === "workout") return workoutOut(m.id);
    if (b1 === "upi") {
      const p = db.plans.find((x) => x.id === Number(b2)) ?? fail(404, "Plan not found");
      const r = quote(db, p, m, q.get("code"));
      const g = db.gym, note = `${m.code} ${p.name}`;
      return { link: `upi://pay?pa=${encodeURIComponent(g.upi_id)}&pn=${encodeURIComponent(g.upi_payee_name || g.gym_name)}&am=${r.price}.00&cu=INR&tn=${encodeURIComponent(note)}`,
        amount: r.price, list_price: p.price, discount: r.discount, offer_name: r.offer_name, upi_id: g.upi_id, payee: g.upi_payee_name || g.gym_name, note };
    }
    if (b1 === "payments" && M_ === "GET") return db.pays.filter((p) => p.member_id === m.id).sort((x, y) => y.id - x.id).map(payOut);
    if (b1 === "payments") {
      const p = db.plans.find((x) => x.id === Number(b.plan_id)) ?? fail(404, "Plan not found");
      const utr = String(b.utr ?? "").replace(/\s/g, "").toUpperCase();
      if (db.pays.some((x) => x.utr === utr)) fail(409, "This UTR / reference number was already submitted");
      if (db.pays.some((x) => x.member_id === m.id && x.status === "pending")) fail(409, "You already have a payment waiting for verification");
      const r = quote(db, p, m, (b.code as string) ?? null);
      const ms = newMembership(m, p, r, "pending");
      const pay: PAY = { id: nid(), member_id: m.id, membership_id: ms.id, amount: r.price, method: "upi", utr, status: "pending", note: null, receipt_no: null, created_at: nowStamp(), verified_at: null, source: "member_upi" };
      db.pays.push(pay);
      return payOut(pay);
    }
    if (b1 === "checkin") {
      const t = String(b.token ?? "");
      if (t !== kioskToken(0) && t !== kioskToken(1)) fail(400, "This QR code has expired. Please scan the screen again.");
      const r = checkIn(m, "qr");
      return { created: r.created, attendance: attOut(r.a) };
    }
  }
  return fail(404, "Not found");
}

function workoutOut(memberId: number) {
  const w = db.workouts[memberId];
  const tr = w?.trainer_id ? db.users.find((x) => x.id === w.trainer_id) : null;
  return { member_id: memberId, workout: w?.workout ?? "", diet: w?.diet ?? "", trainer_id: w?.trainer_id ?? null, trainer_name: tr?.name ?? null, updated_at: w?.updated_at ?? null };
}

/** Ending within the alert days, or ended in the last 30: closest to the end date first, either side. */
function renewSoon(hide = false) {
  const outs = db.members.filter((m) => userOf(m).is_active).map(memberOut);
  const last = lastReminders(), cutoff = addDays(today(), -HIDE_DAYS);
  return outs.filter((o) => !(hide && last.has(o.id) && gymDay(last.get(o.id)!) >= cutoff && !(o.end_date && isDue(o.end_date, last.get(o.id))))).filter((o) => o.status === "expiring" || (o.status === "expired" && o.days_left! >= -30))
    .sort((x, y) => Math.abs(x.days_left!) - Math.abs(y.days_left!) || Number(x.status === "expired") - Number(y.status === "expired") || (x.name.toLowerCase() < y.name.toLowerCase() ? -1 : x.name.toLowerCase() > y.name.toLowerCase() ? 1 : 0) || x.id - y.id);
}
function dashboard(u: U, hide = false) {
  const t = today();
  const outs = db.members.filter((m) => userOf(m).is_active).map(memberOut);
  const counts = { active: 0, expiring: 0, expired: 0, new: 0, expired_30d: 0 };
  outs.forEach((o) => { counts[o.status]++; if (o.status === "expired" && o.days_left! >= -30) counts.expired_30d++; });
  const due = renewSoon(hide);
  const last = lastReminders();
  const data: Record<string, unknown> = {
    gym_name: db.gym.gym_name, alert_days: db.gym.expiry_alert_days, total_members: outs.length, counts,
    checkins_today: db.att.filter((a) => a.day === t).length,
    pending_payments: db.pays.filter((p) => p.status === "pending").length,
    renew_soon: withRemind(due.slice(0, 20)), renew_soon_total: due.length,
    reminders_due: outs.filter((o) => o.end_date && isDue(o.end_date, last.get(o.id))).length,
    waiting_approval: db.jr.filter((j) => j.status === "submitted").sort((a, b) => a.submitted_at!.localeCompare(b.submitted_at!)).slice(0, 20)
      .map((j) => ({ id: j.id, name: j.f.name, phone: j.f.phone, submitted_at: j.submitted_at, preferred_plan: j.f.preferred_plan_id ? planOf(Number(j.f.preferred_plan_id)).name : null })),
    new_this_month: db.members.filter((m) => m.joined_on.slice(0, 7) === t.slice(0, 7) && m.source !== "import").length,
    // the demo machine is always connected
    machine: { sync_mode: db.sync_mode, has_device: !!db.device?.added, last_seen: db.device?.added ? nowStamp() : null, offline: false },
    blocked_punches_today: [...new Map(db.punches.filter((p) => p.result !== "ok" && p.result !== "unknown" && p.punched_at.startsWith(t)).map((p) => {
      const m = memberById(p.member_id!); return [m.id, { member_id: m.id, name: userOf(m).name, code: m.code, phone: userOf(m).phone, at: p.punched_at }];
    })).values()],
    running_offers: db.offers.filter((o) => o.is_active && o.starts_on <= t && t <= o.ends_on).map((o) => ({ id: o.id, name: o.name, ends_on: o.ends_on, code: o.code })),
    attendance_14d: Array.from({ length: 14 }, (_, i) => { const d = addDays(t, i - 13); return { day: d, count: db.att.filter((a) => a.day === d).length }; }),
  };
  if (u.role === "owner") {
    const [ty, tm] = today().split("-").map(Number);
    const months = Array.from({ length: 6 }, (_, i) => new Date(ty, tm - 1 - 5 + i, 1));
    data.revenue_by_month = months.map((d) => {
      const key = `${d.getFullYear()}-${pad(d.getMonth() + 1)}`;
      return { month: d.toLocaleDateString("en-IN", { month: "short", year: "numeric" }), amount: db.pays.filter((p) => p.status === "verified" && p.verified_at?.startsWith(key)).reduce((s, p) => s + p.amount, 0) };
    });
    data.revenue_this_month = (data.revenue_by_month as { amount: number }[])[5].amount;
    data.revenue_today = db.pays.filter((p) => p.status === "verified" && p.verified_at?.startsWith(t)).reduce((s, p) => s + p.amount, 0);
  }
  return data;
}

const TIMELINE = ["end_date_change", "member_left", "member_back", "machine_id_change", "member_merge", "member_update", "import_update"];
function timeline(m: M) {
  const names = Object.fromEntries(db.users.map((x) => [x.id, x.name]));
  const endOfDay = (d: string) => `${d}T23:59:59+05:30`;
  const items: { at: string; kind: string; [k: string]: unknown }[] = [];
  for (const p of db.pays.filter((x) => x.member_id === m.id)) items.push({ at: p.verified_at ?? p.created_at, kind: "payment", payment: payOut(p) });
  for (const x of msOf(m).filter((x) => x.source === "import")) items.push({ at: x.created_at, kind: "register", paid_till: x.end_date, plan: planOf(x.plan_id).name });
  for (const r of db.log ?? []) if (r.entity === "member" && r.entity_id === m.id && TIMELINE.includes(r.action))
    items.push({ at: r.at, kind: "change", action: r.action, before: r.before, after: r.after, reason: r.reason, who: r.user_id ? names[r.user_id] ?? "System" : "System" });
  for (const x of (db.msgs ?? []).filter((x) => x.member_id === m.id && x.status !== "skipped"))
    items.push({ at: x.opened_at, kind: "message", message_kind: x.kind, status: x.status, receipt_no: x.receipt_no,
      offer_name: x.offer_id ? db.offers.find((o) => o.id === x.offer_id)?.name ?? null : null, who: names[x.sent_by] ?? "System" });
  const months = new Map<string, number>();
  for (const a of db.att.filter((x) => x.member_id === m.id && x.day >= `${iso(new Date(Number(today().slice(0, 4)), Number(today().slice(5, 7)) - 12, 1))}`)) months.set(a.day.slice(0, 7), (months.get(a.day.slice(0, 7)) ?? 0) + 1);
  for (const [month, count] of months) {
    const [y, mo] = month.split("-").map(Number);
    const last = iso(new Date(y, mo, 0));
    items.push({ at: endOfDay(last < today() ? last : today()), kind: "visits", month, count });
  }
  items.push({ at: `${m.joined_on}T00:00:00+05:30`, kind: "joined", on: m.joined_on, source: m.source });
  const ms = (s: string) => new Date(s).getTime();
  return items.sort((x, y) => ms(y.at) - ms(x.at)).slice(0, 100);
}
function auditList(q: URLSearchParams) {
  const before = Number(q.get("before_id") ?? 0), limit = Math.min(100, Number(q.get("limit") ?? 50));
  const names = Object.fromEntries(db.users.map((x) => [x.id, x.name]));
  const rows = [...(db.log ?? [])].sort((x, y) => y.id - x.id).filter((r) => !before || r.id < before);
  const memberOf = (r: NonNullable<DB["log"]>[number]) => {
    const id = r.entity === "member" ? r.entity_id : r.entity === "payment" ? db.pays.find((p) => p.id === r.entity_id)?.member_id
      : r.entity === "join_request" ? (r.after?.member_id as number | undefined) : null;
    const m = id ? db.members.find((x) => x.id === id) : null;
    return m ? { id: m.id, code: m.code, name: userOf(m).name } : null;
  };
  const strip = (d: Record<string, unknown> | null) => d && Object.fromEntries(Object.entries(d).filter(([k]) => k !== "health_note"));
  return { more: rows.length > limit, items: rows.slice(0, limit).map((r) => ({ ...r, who: r.user_id ? names[r.user_id] ?? "System" : "System",
    member: memberOf(r), before: strip(r.before), after: strip(r.after) })) };
}

/* ---------------- existing members and the machine (mirror routers/imports.py, devices.py, members.py) ---------------- */
function duOut(x: DU) {
  const m = x.member_id ? db.members.find((y) => y.id === x.member_id) : null;
  return { id: x.id, device_id: 1, pin: x.pin, name: x.name, privilege: x.privilege, has_fingerprint: x.fp, template_count: x.fp ? 1 : 0,
    last_seen_at: nowStamp(), ignored: x.ignored, member: m ? { id: m.id, code: m.code, name: userOf(m).name } : null };
}
function removalPreview() {
  const would = [], latestEnd = (m: M) => msOf(m).filter((x) => x.status === "active").map((x) => x.end_date!).sort().pop() ?? null;
  let noBackup = 0;
  for (const m of db.members) {
    if (!(m.device_enabled === true && m.pin && !wantsAccess(m))) continue;
    if (!m.fp) { noBackup++; continue; }
    would.push({ member_id: m.id, code: m.code, name: userOf(m).name, pin: m.pin, end_date: latestEnd(m), why: userOf(m).is_active ? "plan ended" : "account switched off" });
  }
  return { would, noBackup };
}
function machineRoute(M_: string, b1: string, b2: string, b3: string, q: URLSearchParams, b: Body): unknown {
  if (b1 === "sync-mode") {
    if (M_ === "PUT") {
      const mode = b.mode as Mode;
      if (!["off", "add_only", "full"].includes(mode)) fail(422, "mode: pick off, add_only or full");
      if (mode !== "off" && (!db.device?.added || !db.du.length)) fail(400, "Read the users from the machine first.");
      if (mode === "full" && String(b.confirm ?? "").trim().toUpperCase() !== "FULL") fail(400, "Type FULL to confirm.");
      logIt(ownerId(), "sync_mode_change", "gym_settings", 1, { mode: db.sync_mode }, { mode }, (b.reason as string) ?? null);
      db.sync_mode = mode;
      const c: Record<string, number> = {};
      if (mode !== "off") for (const m of db.members) { const r = syncDevice(m); c[r] = (c[r] ?? 0) + 1; }
      return { mode, sweep: c };
    }
    const p = removalPreview();
    return { mode: db.sync_mode, users_read: db.du.length > 0, would_remove_today: p.would, cannot_remove_no_backup: p.noBackup };
  }
  if (b2 === "read-users") return { queued: 0 };  // the demo machine has already been read
  if (b1 === "users" && !b2) {
    const show = q.get("show") ?? "all", ql = (q.get("q") ?? "").trim().toLowerCase();
    return db.du.filter((x) => (show === "all" || (show === "linked") === !!x.member_id) && (!ql || `${x.pin} ${x.name}`.toLowerCase().includes(ql)))
      .sort((x, y) => Number(x.pin) - Number(y.pin)).map(duOut);
  }
  if (b1 === "users") {
    const du = db.du.find((x) => x.id === Number(b2)) ?? fail(404, "Machine user not found");
    if (b3 === "link") {
      const m = memberById(Number(b.member_id));
      const other = db.members.find((x) => x.pin === du.pin && x.id !== m.id);
      if (other) fail(409, `Machine ID ${du.pin} is already ${userOf(other).name} (${other.code})`);
      for (const x of db.du) if (x.member_id === m.id && x.id !== du.id) x.member_id = null;
      m.pin = du.pin; m.device_enabled = true; m.fp = m.fp || du.fp;
      du.member_id = m.id; du.ignored = false;
    }
    if (b3 === "unlink" && du.member_id) { const m = memberById(du.member_id); du.member_id = null; if (m.pin === du.pin) { m.pin = null; m.device_enabled = null; m.pin = nextPin(); syncDevice(m); } }
    if (b3 === "ignore") du.ignored = !!b.ignored;
    return duOut(du);
  }
  if (b1 === "go-live") {
    const on = new Set(db.du.map((x) => x.pin)), paid = db.members.filter(wantsAccess);
    const p = removalPreview();
    return { mode: db.sync_mode, machine_added: !!db.device?.added, machine_online: !!db.device?.added, users_read: db.du.length > 0,
      users_on_machine: db.du.length, unlinked_on_machine: db.du.filter((x) => !x.member_id && !x.ignored).length,
      members: db.members.length, imported: db.members.filter((m) => m.source === "import").length, paid_now: paid.length,
      paid_not_on_machine: paid.filter((m) => !m.pin || !on.has(m.pin)).map((m) => ({ id: m.id, code: m.code, name: userOf(m).name, pin: m.pin })),
      would_add: paid.filter((m) => m.pin && !on.has(m.pin)).length, would_remove_today: p.would, cannot_remove_no_backup: p.noBackup,
      id_clashes: db.members.flatMap((m) => { const du = db.du.find((x) => x.pin === m.pin && x.member_id !== m.id); return du ? [{ member_id: m.id, code: m.code, name: userOf(m).name, pin: m.pin!, machine_name: du.name }] : []; }) };
  }
  if (b1 === "mismatch") {
    const day = q.get("day") || today(), ps = db.punches.filter((p) => p.punched_at.startsWith(day)).sort((x, y) => x.punched_at.localeCompare(y.punched_at));
    const unknown = new Map<string, { pin: string; machine_name: string | null; punches: number; first: string; last: string }>();
    const expired = new Map<number, { member_id: number; code: string; name: string; pin: string; why: string; punches: number; last: string }>();
    for (const p of ps) {
      if (!p.member_id) {
        const e = unknown.get(p.pin) ?? { pin: p.pin, machine_name: db.du.find((x) => x.pin === p.pin)?.name ?? null, punches: 0, first: p.punched_at, last: p.punched_at };
        e.punches++; e.last = p.punched_at; unknown.set(p.pin, e);
      } else if (p.result === "expired" || p.result === "disabled") {
        const m = memberById(p.member_id);
        const e = expired.get(m.id) ?? { member_id: m.id, code: m.code, name: userOf(m).name, pin: p.pin, why: p.result === "disabled" ? "account switched off" : "plan ended", punches: 0, last: p.punched_at };
        e.punches++; e.last = p.punched_at; expired.set(m.id, e);
      }
    }
    return { day, punches: ps.length, unknown_on_machine: [...unknown.values()], got_in_without_plan: [...expired.values()] };
  }
  return undefined;
}

function ownerTool(m: M, tool: string, b: Body): unknown {
  const reason = String(b.reason ?? "").trim();
  if ((tool === "new-machine-id" || tool === "back") && reason.length < 3) fail(422, "reason: write a few words");
  if (tool === "new-machine-id") { const old = m.pin; for (const x of db.du) if (x.member_id === m.id) x.member_id = null; m.pin = null; m.device_enabled = null; m.pin = nextPin(); syncDevice(m); logIt(ownerId(), "machine_id_change", "member", m.id, { pin: old }, { pin: m.pin }, reason); return memberOut(m); }
  if (tool === "merge") fail(501, "Merging isn't in the demo. In the real app it moves payments and visits and switches the duplicate off.");
  if (tool !== "back" && reason.length < 3) fail(422, "reason: write a few words");
  if (tool === "left") { if (!userOf(m).is_active) fail(400, "Already marked as left."); userOf(m).is_active = false; syncDevice(m); logIt(ownerId(), "member_left", "member", m.id, { is_active: true }, { is_active: false }, reason); }
  if (tool === "back") { if (userOf(m).is_active) fail(400, "Already active."); userOf(m).is_active = true; syncDevice(m); logIt(ownerId(), "member_back", "member", m.id, { is_active: false }, { is_active: true }, reason); }
  if (tool === "end-date") {
    const want = String(b.paid_till);
    const was = status(m).end_date;
    const active = msOf(m).filter((x) => x.status === "active" && x.end_date).sort((x, y) => x.end_date!.localeCompare(y.end_date!) || x.id - y.id);
    const last = active.pop() ?? fail(400, "No plan yet. Record a payment, or bring them in from the register.");
    if (want < last.start_date!) fail(400, `Can't be before this period started (${last.start_date}).`);
    if (last.source === "import" || last.source === "adjustment" || want < last.end_date!) last.end_date = want;
    else if (want > last.end_date!) db.ms.push({ ...last, id: nid(), start_date: addDays(last.end_date!, 1), end_date: want, amount: 0, list_price: 0, discount: 0, offer_id: null, discount_note: null, source: "adjustment", created_at: nowStamp() });
    logIt(ownerId(), "end_date_change", "member", m.id, { paid_till: was }, { paid_till: want }, reason);
    syncDevice(m);
  }
  return memberOut(m);
}

/* importer: the demo reads CSV and typed rows (the real app also reads Excel) */
const HEAD: Record<string, string> = { name: "name", "member name": "name", phone: "phone", mobile: "phone", "mobile no": "phone", "mobile number": "phone",
  machine_user_id: "machine_user_id", "machine id": "machine_user_id", "user id": "machine_user_id", plan: "plan", package: "plan",
  paid_till: "paid_till", "paid till": "paid_till", "valid till": "paid_till", expiry: "paid_till", joined_on: "joined_on", "joining date": "joined_on" };
const PLAN_DAYS: Record<string, number> = { monthly: 30, "1 month": 30, quarterly: 90, "3 months": 90, "half yearly": 180, "half-yearly": 180, "6 months": 180, yearly: 365, annual: 365, "12 months": 365 };
export const SAMPLE_CSV = () => {
  const d = (n: number) => { const x = addDays(today(), n); return `${x.slice(8, 10)}-${x.slice(5, 7)}-${x.slice(0, 4)}`; };
  return `Name,Mobile No,Machine ID,Package,Valid Till\nSrinivas K,9849012345,11,Monthly,${d(12)}\nNagaraju,9849054321,12,3 months,${d(40)}\nPadma,9849054321,15,Monthly,${d(-6)}\nRavi Teja,98490 11223,,Yearly,${d(200)}\n`;
};
function parseDay(v: string): string | null {
  const s = v.trim();
  if (!s) return null;
  let m = s.match(/^(\d{4})-(\d{1,2})-(\d{1,2})$/);
  if (m) return `${m[1]}-${pad(+m[2])}-${pad(+m[3])}`;
  m = s.match(/^(\d{1,2})[-/.](\d{1,2})[-/.](\d{2}|\d{4})$/);
  if (!m || +m[2] > 12 || +m[1] > 31) throw new Error(`'${s}' is not a date (write it like 31-12-2026)`);
  const y = m[3].length === 2 ? 2000 + +m[3] : +m[3];
  const out = `${y}-${pad(+m[2])}-${pad(+m[1])}`;
  if (new Date(out + "T00:00:00Z").getUTCDate() !== +m[1]) throw new Error(`'${s}' is not a date (write it like 31-12-2026)`);
  return out;
}
function importRows(b: Body): Record<string, string>[] {
  if (Array.isArray(b.rows)) return (b.rows as Record<string, string>[]).map((r) => Object.fromEntries(Object.entries(r).map(([k, v]) => [k, String(v ?? "")])));
  if (!b.content_b64) fail(400, "Choose a file or type the members in.");
  if (/\.xlsx?$/i.test(String(b.filename ?? ""))) fail(400, "The demo reads CSV files only. The real app also reads Excel.");
  let text = "";
  try { text = new TextDecoder().decode(Uint8Array.from(atob(String(b.content_b64)), (c) => c.charCodeAt(0))); } catch { fail(400, "Couldn't read the file. Try choosing it again."); }
  const lines = text.replace(/^\ufeff/, "").split(/\r?\n/).filter((l) => l.trim());
  const sep = (lines[0] ?? "").includes(";") ? ";" : ",";
  const head = (lines[0] ?? "").split(sep).map((h) => HEAD[h.replace(/\*/g, "").trim().toLowerCase()] ?? "");
  if (!head.includes("name") || !head.includes("phone")) fail(400, "Couldn't find the header row. The first row needs columns called name and phone.");
  return lines.slice(1).map((l) => { const c = l.split(sep), r: Record<string, string> = {}; head.forEach((h, i) => { if (h && !(h in r)) r[h] = (c[i] ?? "").trim(); }); return r; });
}
function importCheck(b: Body) {
  const raw = importRows(b);
  if (!raw.length) fail(400, "There are no members in this file.");
  const pins = new Map<string, number>(), phones = new Map<string, number>();
  for (const r of raw) { if (r.machine_user_id) pins.set(r.machine_user_id, (pins.get(r.machine_user_id) ?? 0) + 1); const ph = cleanPhone(r.phone ?? ""); phones.set(ph, (phones.get(ph) ?? 0) + 1); }
  const rows = raw.map((r, i) => {
    const errors: string[] = [], warnings: string[] = [];
    const name = (r.name ?? "").replace(/\s+/g, " ").trim(), phone = cleanPhone(r.phone ?? "").replace(/^0(?=\d{10}$)/, ""), pin = (r.machine_user_id ?? "").trim();
    if (name.length < 2) errors.push("Name is missing");
    if (!phone) errors.push("Phone is missing"); else if (!/^[6-9]\d{9}$/.test(phone)) errors.push(`Phone '${r.phone}' is not a 10-digit mobile number`);
    const pl = (r.plan ?? "").trim().toLowerCase(), byName = db.plans.find((p) => p.name.toLowerCase() === pl), plan = byName ?? db.plans.find((p) => p.duration_days === PLAN_DAYS[pl]);
    if (!pl) errors.push("Plan is missing"); else if (!plan) errors.push(`Plan '${r.plan}' doesn't match any plan. Use Monthly, Quarterly, Half-yearly or Yearly`);
    let till: string | null = null;
    try { till = parseDay(r.paid_till ?? ""); if (!till) errors.push("Paid till date is missing"); } catch (e) { errors.push(`Paid till: ${(e as Error).message}`); }
    if (pin && (pins.get(pin) ?? 0) > 1) errors.push(`Machine ID ${pin} is on more than one row`);
    const existing = db.members.find((m) => userOf(m).phone === phone && userOf(m).name.toLowerCase() === name.toLowerCase());
    const pinOwner = pin ? db.members.find((m) => m.pin === pin) : undefined;
    if (pinOwner && pinOwner !== existing) errors.push(`Machine ID ${pin} is already ${userOf(pinOwner).name} (${pinOwner.code})`);
    if (phone && ((phones.get(phone) ?? 0) > 1 || db.members.some((m) => userOf(m).phone === phone && m !== existing))) warnings.push("Shares this phone with another member (family?)");
    if (till && till < today()) warnings.push("Plan already ended: will show as expired");
    const du = pin ? db.du.find((x) => x.pin === pin) : undefined;
    if (pin && !du) warnings.push(`Machine ID ${pin} is not on the machine`);
    if (du && name && du.name.split(" ")[0].toLowerCase() !== name.split(" ")[0].toLowerCase()) warnings.push(`On the machine, ID ${pin} is '${du.name}'`);
    return { row: i + 2, name, phone, machine_user_id: pin || null, machine_name: du?.name ?? null, plan: plan?.name ?? null, plan_id: plan?.id ?? null, paid_till: till,
      action: existing ? "update" : "add", member_id: existing?.id ?? null, errors, warnings };
  });
  const ok = rows.filter((r) => !r.errors.length);
  return { rows, totals: { rows: rows.length, add: ok.filter((r) => r.action === "add").length, update: ok.filter((r) => r.action === "update").length,
    errors: rows.length - ok.length, warnings: rows.filter((r) => r.warnings.length).length }, machine_read: db.du.length > 0 };
}
function importRoute(b1: string, b: Body): unknown {
  if (b1 === "template.csv") return "name*,phone*,machine_user_id,plan*,paid_till*,joined_on,sex,father_or_husband_name,dob,height_cm,weight_kg,address,preferred_timing,purpose,last_amount_paid,notes\nRavi Kumar,9876543210,12,Monthly,31-12-2026,01-06-2025,M,Suresh Kumar,15-08-1995,172,70,Almasguda,6-7 am,Weight loss,1000,";
  const chk = importCheck(b);
  if (b1 === "check") return chk;
  if (chk.totals.errors && !b.skip_errors) fail(400, "Fix the rows marked in red first. Nothing was saved.");
  let added = 0, updated = 0, linked = 0;
  const good = chk.rows.filter((r) => !r.errors.length);
  for (const r of [...good].sort((x, y) => Number(!x.machine_user_id) - Number(!y.machine_user_id))) {
    const p = planOf(r.plan_id!);
    let m: M;
    if (r.member_id) { m = memberById(r.member_id); if (r.machine_user_id && m.pin !== r.machine_user_id) { m.pin = r.machine_user_id; m.device_enabled = null; } updated++; }
    else {
      const nu: U = { id: nid(), name: r.name, phone: r.phone, email: null, pw: "!", role: "member", is_active: true };
      db.users.push(nu);
      const num = Math.max(0, ...db.members.map((x) => x.id)) + 1;
      m = { id: num, user_id: nu.id, code: "M" + String(num).padStart(4, "0"), gender: null, dob: null, address: null, emergency_contact: null,
        joined_on: periodStart(p, r.paid_till!), trainer_id: null, notes: null, device_enabled: null, fp: false, pin: r.machine_user_id ?? nextPin(), source: "import" };
      db.members.push(m); added++;
    }
    const imp = msOf(m).find((x) => x.source === "import");
    const start = periodStart(p, r.paid_till!);
    if (imp) Object.assign(imp, { plan_id: p.id, start_date: start, end_date: r.paid_till });
    else if (!msOf(m).some((x) => x.status === "active" && x.end_date! >= r.paid_till!))
      db.ms.push({ id: nid(), member_id: m.id, plan_id: p.id, start_date: start, end_date: r.paid_till, amount: 0, list_price: 0, discount: 0, offer_id: null, discount_note: null, status: "active", created_at: nowStamp(), source: "import" });
    const du = db.du.find((x) => x.pin === m.pin && !x.member_id);
    if (du) { du.member_id = m.id; m.device_enabled = true; m.fp = m.fp || du.fp; linked++; }
    syncDevice(m);
  }
  const need_fingerprint = good.filter((r) => !(r.member_id ? memberById(r.member_id) : db.members.find((x) => x.pin === r.machine_user_id))?.fp).length;
  return { added, updated, linked_to_machine: linked, skipped: chk.rows.length - good.length, need_fingerprint };
}


/* ---------------- join by QR (mirrors backend/app/routers/join.py) ---------------- */
const GONE = "This link has expired. Please ask at the reception for a new QR.";
const jrState = (j: JR) => (j.status === "open" && Date.now() >= j.expires_ms ? "expired" : j.status);
const secsLeft = (j: JR) => (j.status === "open" ? Math.max(0, Math.round((j.expires_ms - Date.now()) / 1000)) : 0);
const JOIN_FIELDS = ["name", "phone", "gender", "dob", "guardian_name", "address", "height_cm", "weight_kg", "qualification", "purpose",
  "preferred_timings", "emergency_contact_name", "emergency_contact_phone", "preferred_plan_id", "utr", "health_note"];

function jrWarnings(j: JR) {
  const w: Record<string, unknown> = {};
  const same = db.members.filter((m) => userOf(m).phone === j.f.phone);
  if (same.length) w.phone_match = same.map((m) => ({ member_id: m.id, code: m.code, name: userOf(m).name, status: status(m).status, end_date: status(m).end_date }));
  const used = j.f.utr ? db.pays.find((p) => p.utr === j.f.utr) : undefined;
  if (used) w.utr_used = utrUsed(used);
  const norm = (x: unknown) => String(x ?? "").toLowerCase().split(/\s+/).filter(Boolean).join(" ");
  if (j.signed_name && norm(j.signed_name) !== norm(j.f.name)) w.name_vs_signature = `Signed as "${j.signed_name}", but the name is "${j.f.name}".`;
  return w;
}
function jrOut(j: JR) {
  const f = Object.fromEntries(JOIN_FIELDS.map((k) => [k, j.f[k] ?? null]));
  return { ...f, id: j.id, request_no: j.id, state: jrState(j), seconds_left: secsLeft(j), created_at: atStamp(j.created_ms), expires_at: atStamp(j.expires_ms),
    submitted_at: j.submitted_at, member_id: j.member_id, edits: j.edits ?? 0, opened: !!j.opened_ms, reject_reason: j.reject_reason, signed_name: j.signed_name, terms_version_id: j.terms_version,
    preferred_plan: j.f.preferred_plan_id ? planOf(Number(j.f.preferred_plan_id)).name : null, warnings: j.status === "submitted" ? jrWarnings(j) : {} };
}
function cleanJoin(b: Body) {
  const txt = (k: string, max: number) => { const v = String(b[k] ?? "").replace(/\s+/g, " ").trim(); if (/[<>]/.test(v)) fail(422, `Please remove < and > from ${k.replace(/_/g, " ")}`); return v ? v.slice(0, max) : null; };
  const name = txt("name", 80); if (!name || name.length < 2) fail(422, "name: enter the full name");
  const phone = cleanPhone(String(b.phone ?? "")); phoneOk(phone);
  if (b.gender !== "male" && b.gender !== "female") fail(422, "gender: pick male or female");
  const ep = b.emergency_contact_phone ? cleanPhone(String(b.emergency_contact_phone)) : null; if (ep) phoneOk(ep);
  const utr = b.utr ? String(b.utr).replace(/\s/g, "").toUpperCase() : null;
  if (utr && !/^[A-Z0-9]{6,30}$/.test(utr)) fail(422, "utr: transaction ID should be 6 to 30 letters or numbers");
  const num = (k: string, lo: number, hi: number) => { if (b[k] === null || b[k] === undefined || b[k] === "") return null; const n = Number(b[k]); if (!(n >= lo && n <= hi)) fail(422, `${k.replace(/_/g, " ")}: check this number`); return n; };
  return { name, phone, gender: b.gender, dob: b.dob || null, guardian_name: txt("guardian_name", 80), address: txt("address", 300),
    height_cm: num("height_cm", 80, 250), weight_kg: num("weight_kg", 20, 250), qualification: txt("qualification", 80), purpose: txt("purpose", 120),
    preferred_timings: b.preferred_timings || null, emergency_contact_name: txt("emergency_contact_name", 80), emergency_contact_phone: ep,
    preferred_plan_id: b.preferred_plan_id ?? null, utr, health_note: txt("health_note", 300) };
}
const formInfo = () => ({ gym_name: db.gym.gym_name, logo: "/logo.png", timings: db.gym.timings, terms: db.terms,
  plans: db.plans.filter((p) => p.is_active).sort((x, y) => x.duration_days - y.duration_days).map((p) => {
    const q = quote(db, p, null, null);
    return { id: p.id, name: p.name, duration_days: p.duration_days, duration_months: p.duration_months ?? null, price: p.price, offer_price: q.price !== p.price ? q.price : null, offer_name: q.offer_name };
  }) });
const newKey = () => Array.from(crypto.getRandomValues(new Uint8Array(24)), (x) => x.toString(16).padStart(2, "0")).join("");
function saveForm(j: JR, b: Body) {
  if (!b.agree) fail(422, "agree: please accept the terms and conditions");
  const signed = String(b.signed_name ?? "").trim(); if (signed.length < 2) fail(422, "signed name: enter the full name");
  if (Number(b.terms_version) !== db.terms.version) fail(409, "The rules were just updated. Please read them again.");
  j.f = cleanJoin(b); j.signed_name = signed; j.terms_version = db.terms.version; j.edits = (j.edits ?? 0) + 1;
}
function publicJoin(method: string, token: string, b: Body) {
  const j = db.jr.find((x) => x.token === token);
  if (!j || !["open", "submitted"].includes(jrState(j))) fail(410, GONE);
  if (method === "GET") {
    if (j!.status === "open" && !j!.opened_ms) { // their 20 minutes start when they open it (at most 40 after the QR was made)
      j!.opened_ms = Date.now();
      j!.expires_ms = Math.max(j!.expires_ms, Math.min(Date.now() + 20 * 60000, j!.created_ms + 40 * 60000));
    }
    return { ...formInfo(), state: jrState(j!), expires_at: atStamp(j!.expires_ms), seconds_left: secsLeft(j!) };
  }
  // only the phone that sent it may edit it
  if (j!.status === "submitted" && (!b.edit_key || b.edit_key !== j!.edit_key)) fail(410, GONE);
  saveForm(j!, b);
  if (j!.status === "open") { j!.status = "submitted"; j!.submitted_at = nowStamp(); j!.edit_key = newKey(); }
  return { request_no: j!.id, first_name: String(j!.f.name).split(" ")[0], edit_key: j!.edit_key };
}
function joinRequests(method: string, u: U, id: string | undefined, act: string | undefined, q: URLSearchParams, b: Body): unknown {
  if (id === "form") return formInfo();
  if (!id && method === "POST") {
    for (const j of db.jr) if (j.by === u.id && j.status === "open" && !j.opened_ms) j.status = "cancelled";
    db.jr = db.jr.filter((j) => j.submitted_at || !["open", "cancelled"].includes(j.status) || Date.now() - j.created_ms < 7 * 86400000);
    const token = newKey();
    const j: JR = { id: nid(), token, by: u.id, created_ms: Date.now(), expires_ms: Date.now() + 20 * 60000, status: "open", f: {}, signed_name: null,
      terms_version: null, submitted_at: null, member_id: null, reject_reason: null };
    db.jr.push(j);
    return { id: j.id, token, path: `/join/${token}`, expires_at: atStamp(j.expires_ms), seconds_left: secsLeft(j) };
  }
  if (!id) {
    const st = q.get("status");
    return db.jr.filter((j) => (st ? j.status === st : !!j.submitted_at)).sort((x, y) => (y.submitted_at ?? "").localeCompare(x.submitted_at ?? "")).map(jrOut);
  }
  const j = db.jr.find((x) => x.id === Number(id)) ?? fail(404, "Request not found");
  if (!act) return jrOut(j);
  const notYet = () => fail(409, j.status === "open" ? "They haven't sent the form yet." : "Already decided.");
  if (act === "fill") { // the owner types the paper form in; works even after the QR ran out
    if (!["open", "submitted"].includes(j.status)) fail(409, "Already decided.");
    saveForm(j, b);
    if (j.status === "open") { j.status = "submitted"; j.submitted_at = nowStamp(); }
    return jrOut(j);
  }
  if (act === "cancel") { if (j.status !== "open") fail(409, "They already sent the form. Approve or reject it instead."); j.status = "cancelled"; return { ok: true }; }
  if (j.status !== "submitted") notYet();
  if (act === "reject") {
    const why = String(b.reason ?? "").trim(); if (why.length < 2) fail(422, "reason: write a few words");
    j.status = "rejected"; j.reject_reason = why; return jrOut(j);
  }
  if (b.edits !== undefined && b.edits !== null && Number(b.edits) !== (j.edits ?? 0)) fail(409, "They changed their details just now. Check them again before approving.");
  if (b.custom_amount !== undefined && b.custom_amount !== null && String(b.reason ?? "").trim().length < 3) fail(422, "write why you are giving a different price (at least 3 letters)");
  // approve: all or nothing (work on a copy, keep it only if every step passed)
  const before = JSON.stringify(db);
  try {
    const fx = (b.fields ?? {}) as Body;
    for (const [k, v] of Object.entries(fx)) if (v !== null && v !== undefined) j.f[k] = k === "phone" ? cleanPhone(String(v)) : v;
    const t = today(), start = (b.start_date as string) || t;
    if (start > t || start < addDays(t, -31)) fail(400, "Pick a date in the last month.");
    const renewId = b.renew_member_id ? Number(b.renew_member_id) : null;
    if (!renewId && planEnd(planOf(Number(b.plan_id)), start) < t) fail(400, "From that date this plan would already be over. Pick a later start date.");
    let m: M;
    if (renewId) { m = memberById(renewId); if (!userOf(m).is_active) fail(400, `${userOf(m).name} is marked as left. Bring them back first.`); }
    else {
      const nu: U = { id: nid(), name: String(j.f.name), phone: String(j.f.phone), email: null, pw: "!", role: "member", is_active: true };
      db.users.push(nu);
      const num = Math.max(0, ...db.members.map((x) => x.id)) + 1;
      const emergency = [j.f.emergency_contact_name, j.f.emergency_contact_phone].filter(Boolean).join(", ") || null;
      m = { id: num, user_id: nu.id, code: "M" + String(num).padStart(4, "0"), gender: (j.f.gender as string) ?? null, dob: (j.f.dob as string) ?? null,
        address: (j.f.address as string) ?? null, emergency_contact: emergency, joined_on: start, trainer_id: null, notes: null, device_enabled: null, fp: false,
        pin: nextPin(), source: "qr_join" };
      db.members.push(m);
    }
    // a renewal keeps the member's admission card as it is; only a new member gets the form's details
    if (!renewId) m.adm = { ...(m.adm ?? { photo: null, signature: null }), guardian_name: (j.f.guardian_name as string) ?? null,
      qualification: (j.f.qualification as string) ?? null, purpose: (j.f.purpose as string) ?? null, preferred_timings: (j.f.preferred_timings as string) ?? null,
      height_cm: (j.f.height_cm as number) ?? null, weight_kg: (j.f.weight_kg as number) ?? null, terms_accepted_at: j.submitted_at ?? nowStamp(),
      signed_name: j.signed_name, health_note: (j.f.health_note as string) ?? null };
    // the owner's field wins, even when they cleared it; otherwise the ID the visitor typed
    const utr = "utr" in b ? (b.utr as string | null) : (b.method === "upi" ? (j.f.utr as string) : null);
    const pay = deskPayment(m, { plan_id: Number(b.plan_id), method: String(b.method), utr,
      ...(b.custom_amount !== undefined && b.custom_amount !== null ? { amount: Number(b.custom_amount), discount_reason: (b.reason as string) ?? null } : {}) }, u, renewId ? null : start, "join");
    j.status = "approved"; j.member_id = m.id;
    logIt(u.id, "join_approve", "join_request", j.id, null, { member_id: m.id, code: m.code, plan: planOf(Number(b.plan_id)).name });
    return { member: memberOut(m), receipt_no: pay.receipt_no, machine_user_id: m.pin, sync_mode: db.sync_mode, valid_till: status(m).end_date, amount: pay.amount, renewed: !!renewId };
  } catch (e) { db = JSON.parse(before); throw e; }
}

/* ---------------- WhatsApp (mirror backend/app/messaging.py and routers/messages.py) ---------------- */
const KINDS: Kind[] = ["reminder_before", "reminder_expired", "welcome", "receipt", "offer"];
const REMINDERS: Kind[] = ["reminder_before", "reminder_expired"];
const LANGS: Lang[] = ["en", "te", "hi"];
const DEF = DEFAULTS as Record<Kind, Record<Lang, string>>;
const MAX_LEN = 700, CATCH_UP = 2, HIDE_DAYS = 2;
const COMMON = ["first_name", "name", "member_code", "gym_name", "gym_phone", "timings", "upi_id"];
const PH: Record<Kind, string[]> = {
  reminder_before: [...COMMON, "plan", "end_date", "days_left", "price"], reminder_expired: [...COMMON, "plan", "end_date", "days_left", "price"],
  welcome: [...COMMON, "plan", "end_date"], receipt: [...COMMON, "plan", "end_date", "receipt_no", "amount"],
  offer: [...COMMON, "plan", "price", "offer_name", "offer_price", "end_date"],
};
const ALL_WORDS = [...new Set(Object.values(PH).flat())];
const KIND_NAME: Record<Kind, string> = { reminder_before: "before-the-end", reminder_expired: "after-it-ended", welcome: "welcome", receipt: "receipt", offer: "offer" };
// words that send people to the members' app (not "any UPI app")
const APP_WORDS = /\b(our|gym'?s?|members?'?|sv)\s+app\b|\b(in|on|through|via|use|open|download)\s+(the|our)\s+app\b|మా\s*యాప్|జిమ్\s*యాప్|हमारे\s*ऐप|जिम\s*(के\s*)?ऐप/i;
const msgSet = () => db.msgSet ?? { msg_lang: "en" as Lang, before: [7, 3, 1], after: [1, 3, 7], upi: false };
const tplOf = (k: Kind, l: Lang) => db.tpl?.[`${k}/${l}`] ?? DEF[k][l];
const inrDigits = (n: number) => n.toLocaleString("en-IN");
const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const dayText = (d: string | null) => (d ? `${Number(d.slice(8, 10))} ${MON[Number(d.slice(5, 7)) - 1]} ${d.slice(0, 4)}` : "");
const gymDay = (at: string) => gymISO(gymClock(Date.parse(at)));
const render = (body: string, v: Record<string, unknown>) => body.replace(/\{([a-z_]+)\}/g, (_, w) => (v[w] === undefined || v[w] === null ? "" : String(v[w])));

function checkTpl(kind: Kind, body: string) {
  if (!body.trim() || body.length > MAX_LEN) fail(422, `Write the message (up to ${MAX_LEN} letters).`);
  for (const [, w] of body.matchAll(/\{([a-z_]+)\}/g)) {
    if (!ALL_WORDS.includes(w)) fail(422, `{${w}} isn't something the app can fill in. Tap one of the buttons.`);
    if (!PH[kind].includes(w)) fail(422, `{${w}} can only be used in the ${KIND_NAME[KINDS.find((k) => PH[k].includes(w))!]} message.`);
  }
  if (/[{}]/.test(body.replace(/\{[a-z_]+\}/g, ""))) fail(422, "Use { and } only around the words from the list.");
  if (!MEMBER_APP && APP_WORDS.test(body)) fail(422, "The members' app is off, so don't ask people to use the app.");
}

/** When each member was last reminded (a skipped message doesn't count). */
function lastReminders() {
  const out = new Map<number, string>();
  for (const x of db.msgs ?? []) if (REMINDERS.includes(x.kind) && x.status !== "skipped" && (!out.has(x.member_id) || x.opened_at > out.get(x.member_id)!)) out.set(x.member_id, x.opened_at);
  return out;
}
/** Due when the latest reminder day (at most CATCH_UP days old) came after the last reminder. */
function isDue(end: string, last: string | undefined) {
  const t = today(), s = msgSet();
  const ok = [...s.before.map((d) => addDays(end, -d)), ...s.after.map((d) => addDays(end, d))].filter((d) => addDays(t, -CATCH_UP) <= d && d <= t).sort();
  const p = ok[ok.length - 1];
  return !!p && (!last || gymDay(last) < p);
}
const reminderKind = (m: M): Kind => ((status(m).days_left ?? 0) < 0 ? "reminder_expired" : "reminder_before");
const offOf = (o: O, price: number) => Math.max(0, Math.min(price, o.kind === "percent" ? Math.floor(price * o.value / 100) : o.value));

function offerPlan(o: O, m: M) {
  const own = msOf(m).filter((x) => x.status === "active" && x.end_date).sort((a, b) => b.end_date!.localeCompare(a.end_date!))[0];
  if (own && (!o.plan_ids.length || o.plan_ids.includes(own.plan_id))) return planOf(own.plan_id);
  return db.plans.filter((p) => p.is_active && (!o.plan_ids.length || o.plan_ids.includes(p.id))).sort((a, b) => a.duration_days - b.duration_days || a.id - b.id)[0] ?? null;
}

function prepareMsg(m: M, kind: Kind, o: { pay?: PAY; offer?: O; lang?: string | null } = {}) {
  const s = msgSet(), u = userOf(m), st = status(m), g = db.gym;
  const lang: Lang = LANGS.includes(o.lang as Lang) ? (o.lang as Lang) : m.lang ?? s.msg_lang;
  const plan = st.plan ? db.plans.find((p) => p.name === st.plan) ?? null : null;
  const v: Record<string, unknown> = { first_name: u.name.split(" ")[0], name: u.name, member_code: m.code, gym_name: g.gym_name, gym_phone: g.phone,
    timings: g.timings, upi_id: g.upi_id, plan: st.plan ?? "", end_date: dayText(st.end_date), days_left: st.days_left === null ? "" : Math.max(st.days_left, 0) };
  let price: number | null = null;
  if (plan && REMINDERS.includes(kind)) { price = quote(db, plan, m, null).price; v.price = inrDigits(price); }
  if (kind === "receipt" && o.pay) {
    const ms = db.ms.find((x) => x.id === o.pay!.membership_id);
    Object.assign(v, { receipt_no: o.pay.receipt_no ?? "", amount: inrDigits(o.pay.amount), plan: ms ? planOf(ms.plan_id).name : v.plan, end_date: ms?.end_date ? dayText(ms.end_date) : v.end_date });
  }
  if (kind === "offer" && o.offer) {
    const p = offerPlan(o.offer, m) ?? plan;
    if (p) Object.assign(v, { plan: p.name, price: inrDigits(p.price), offer_price: inrDigits(p.price - offOf(o.offer, p.price)) });
    v.offer_name = o.offer.name;
  }
  let body = tplOf(kind, lang);
  if (!MEMBER_APP && APP_WORDS.test(body)) body = DEF[kind][lang]; // saved while the members' app was on
  let text = render(body, v);
  if (kind === "offer" && o.offer?.code) text += `\nCode: ${o.offer.code}`;
  if (REMINDERS.includes(kind) && s.upi && g.upi_id)
    text += `\nPay by UPI: upi://pay?pa=${encodeURIComponent(g.upi_id).replace("%40", "@")}&pn=${encodeURIComponent(g.upi_payee_name || g.gym_name)}${price ? `&am=${price}.00` : ""}&cu=INR&tn=${encodeURIComponent(m.code)}`;
  const last = lastReminders().get(m.id) ?? null;
  const out = { kind, lang, member_id: m.id, channel: "wa_link", text, phone: null as string | null, links: null as { app: string; web: string } | null,
    problem: null as string | null, problem_text: null as string | null, last_reminded_at: last };
  let ph = u.phone.replace(/\D/g, "");
  for (const pre of ["0091", "91", "0"]) if (ph.length > 10 && ph.startsWith(pre)) ph = ph.slice(pre.length);
  if (body.includes("{upi_id}") && !g.upi_id) Object.assign(out, { problem: "upi_id", problem_text: "Add the gym's UPI ID in Gym details first." });
  else if (!/^[6-9]\d{9}$/.test(ph)) Object.assign(out, { problem: "phone", problem_text: `The mobile number ${u.phone} looks wrong.` });
  else { const t = encodeURIComponent(text); Object.assign(out, { phone: ph, links: { app: `https://wa.me/91${ph}?text=${t}`, web: `https://web.whatsapp.com/send?phone=91${ph}&text=${t}` } }); }
  return out;
}

function withRemind(rows: ReturnType<typeof memberOut>[]) {
  const last = lastReminders();
  return rows.map((o) => { const m = memberById(o.id); return { ...o, remind: prepareMsg(m, reminderKind(m)), last_reminded_at: last.get(o.id) ?? null, due_today: !!o.end_date && isDue(o.end_date, last.get(o.id)) }; });
}

function runningOffer(id: number) {
  const o = db.offers.find((x) => x.id === id) ?? fail(404, "Offer not found"), t = today();
  if (!(o.is_active && o.starts_on <= t && t <= o.ends_on)) fail(400, "This offer isn't running today.");
  return o;
}

function msgSettingsOut() {
  const s = msgSet();
  return { msg_lang: s.msg_lang, remind_before: s.before, remind_after: s.after, upi_link: s.upi, has_upi_id: !!db.gym.upi_id, member_app: MEMBER_APP, placeholders: PH,
    templates: KINDS.flatMap((k) => LANGS.map((l) => ({ kind: k, lang: l, body: tplOf(k, l), is_default: !db.tpl?.[`${k}/${l}`], default_body: DEF[k][l] }))) };
}

function messagesRoute(M_: string, u: U, b1: string, b2: string, b3: string, q: URLSearchParams, b: Body): unknown {
  if (b1 === "settings") {
    need(u, "owner");
    if (M_ === "PUT") {
      const okDays = (v: unknown, low: number) => Array.isArray(v) && v.length <= 6 && new Set(v).size === v.length && v.every((d) => Number.isInteger(d) && d >= low && d <= 60);
      if (!okDays(b.remind_before, 0) || !okDays(b.remind_after, 1)) fail(422, "Use numbers from 0 to 60, like 7, 3, 1.");
      if (b.upi_link && !db.gym.upi_id) fail(400, "Add the gym's UPI ID in Gym details first.");
      const old = msgSet();
      const nw = { msg_lang: (LANGS.includes(b.msg_lang as Lang) ? b.msg_lang : "en") as Lang, before: [...(b.remind_before as number[])].sort((x, y) => y - x),
        after: [...(b.remind_after as number[])].sort((x, y) => x - y), upi: !!b.upi_link };
      if (JSON.stringify(old) !== JSON.stringify(nw)) logIt(u.id, "message_settings_change", "gym_settings", 1, { ...old }, { ...nw });
      db.msgSet = nw;
    }
    return msgSettingsOut();
  }
  if (b1 === "templates") {
    need(u, "owner");
    const kind = b2 as Kind, lang = b3 as Lang, key = `${kind}/${lang}`;
    if (!KINDS.includes(kind) || !LANGS.includes(lang)) fail(404, "There's no such message.");
    const old = tplOf(kind, lang);
    if (M_ === "PUT") {
      checkTpl(kind, String(b.body ?? ""));
      (db.tpl ??= {})[key] = String(b.body);
      logIt(u.id, "message_template_change", "message_templates", null, { kind, lang, body: old }, { kind, lang, body: b.body });
    } else if (M_ === "DELETE" && db.tpl?.[key] !== undefined) {
      delete db.tpl[key];
      logIt(u.id, "message_template_change", "message_templates", null, { kind, lang, body: old }, { kind, lang, default: true });
    }
    return { kind, lang, body: tplOf(kind, lang), is_default: !db.tpl?.[key], default_body: DEF[kind][lang] };
  }
  if (b1 === "preview") {
    need(u, "owner");
    const kind = b.kind as Kind; checkTpl(kind, String(b.body ?? ""));
    const plan = db.plans.filter((p) => p.is_active).sort((x, y) => x.duration_days - y.duration_days || x.id - y.id)[0];
    const t = today(), offer = db.offers.find((o) => o.is_active && o.starts_on <= t && t <= o.ends_on);
    const price = plan?.price ?? 1000, off = offer ? offOf(offer, price) : Math.floor(price / 10);
    return { text: render(String(b.body), { first_name: "Ravi", name: "Ravi Kumar", member_code: "M0001", gym_name: db.gym.gym_name, gym_phone: db.gym.phone,
      timings: db.gym.timings, upi_id: db.gym.upi_id || "(your UPI ID)", plan: plan?.name ?? "Monthly", end_date: dayText(addDays(t, 3)), days_left: 3,
      price: inrDigits(price), receipt_no: "R2612-00010", amount: inrDigits(price), offer_name: offer?.name ?? "Festival offer", offer_price: inrDigits(Math.max(0, price - off)) }) };
  }
  need(u, ...STAFF);
  if (b1 === "prepare") {
    let kind = q.get("kind") ?? "", pay: PAY | undefined, memberId = Number(q.get("member_id") ?? 0);
    if (kind === "receipt") {
      pay = db.pays.find((p) => p.receipt_no === (q.get("receipt_no") ?? "")) ?? fail(404, "Receipt not found");
      if (pay.status === "void") fail(409, "This payment was recorded by mistake, so there's no receipt to send.");
      memberId = pay.member_id;
    }
    if (!memberId) fail(400, "Say which member.");
    const m = memberById(memberId);
    if (kind === "reminder") kind = reminderKind(m);
    if (!KINDS.includes(kind as Kind)) fail(422, "Unknown message.");
    if (REMINDERS.includes(kind as Kind)) {
      if (!userOf(m).is_active) fail(400, "They left the gym.");
      if (!status(m).end_date) fail(400, "They have no plan yet.");
    }
    let offer: O | undefined;
    if (kind === "offer") {
      offer = runningOffer(Number(q.get("offer_id") ?? 0));
      const p = offerPlan(offer, m);
      if (!p || !applies(offer, p, m)) fail(400, "This offer isn't running for them today.");
    }
    return prepareMsg(m, kind as Kind, { pay, offer, lang: q.get("lang") });
  }
  if (b1 === "log" && M_ === "POST") {
    memberById(Number(b.member_id));
    if (!KINDS.includes(b.kind as Kind)) fail(422, "Unknown message.");
    if (b.receipt_no && db.pays.find((p) => p.receipt_no === b.receipt_no)?.member_id !== Number(b.member_id)) fail(400, "That receipt is not this member's.");
    if (b.offer_id != null && !db.offers.some((o) => o.id === Number(b.offer_id))) fail(404, "Offer not found");
    const row: ML = { id: nid(), member_id: Number(b.member_id), kind: b.kind as Kind, lang: (b.lang as Lang) ?? "en", status: "opened", text: String(b.text ?? ""),
      sent_by: u.id, opened_at: new Date().toISOString(), outcome_at: null, receipt_no: (b.receipt_no as string) ?? null, offer_id: (b.offer_id as number) ?? null };
    (db.msgs ??= []).push(row);
    return { id: row.id, opened_at: row.opened_at };
  }
  if (b1 === "round") {
    const outs = db.members.filter((m) => userOf(m).is_active).map(memberOut), last = lastReminders(), t = today();
    let chosen: { m: M; p: ReturnType<typeof prepareMsg> }[] = [];
    if (q.get("kind") === "reminders") {
      const due = outs.filter((o) => o.end_date && isDue(o.end_date, last.get(o.id)));
      const order = renewSoon().filter((o) => due.some((d) => d.id === o.id));
      const rest = due.filter((o) => !order.some((x) => x.id === o.id)).sort((x, y) => Math.abs(x.days_left!) - Math.abs(y.days_left!)
        || Number(x.status === "expired") - Number(y.status === "expired") || (x.name.toLowerCase() < y.name.toLowerCase() ? -1 : x.name.toLowerCase() > y.name.toLowerCase() ? 1 : 0) || x.id - y.id);
      chosen = [...order, ...rest].map((o) => { const m = memberById(o.id); return { m, p: prepareMsg(m, reminderKind(m)) }; });
    } else {
      const offer = runningOffer(Number(q.get("offer_id") ?? 0));
      const sent = new Set((db.msgs ?? []).filter((x) => x.offer_id === offer.id && x.status !== "skipped").map((x) => x.member_id));
      const lo = addDays(t, -90), hi = addDays(t, 30);
      for (const o of [...outs].sort((x, y) => (x.end_date ?? "9999").localeCompare(y.end_date ?? "9999") || x.name.localeCompare(y.name) || x.id - y.id)) {
        if (sent.has(o.id) || !o.end_date || o.end_date < lo || o.end_date > hi) continue;
        const m = memberById(o.id), p = offerPlan(offer, m);
        if (!p || !applies(offer, p, m)) continue;
        chosen.push({ m, p: prepareMsg(m, "offer", { offer }) });
      }
    }
    return { total: chosen.length, items: chosen.map(({ m, p }) => { const o = memberOut(m);
      return { member: { id: o.id, code: o.code, name: o.name, plan: o.plan, status: o.status, days_left: o.days_left, end_date: o.end_date }, kind: p.kind, prepared: p }; }) };
  }
  if (b2 === "outcome" && M_ === "POST") {
    const row = (db.msgs ?? []).find((x) => x.id === Number(b1)) ?? fail(404, "Message not found");
    if (row.status !== "opened" || Date.now() - Date.parse(row.opened_at) > 86400000) fail(409, "Too late to change this.");
    row.status = b.status === "sent" ? "sent" : "skipped"; row.outcome_at = new Date().toISOString();
    return { id: row.id, status: row.status };
  }
  return fail(404, "Not found");
}
