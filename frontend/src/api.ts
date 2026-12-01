export type Role = "owner" | "staff" | "trainer" | "member";

export interface User {
  id: number; name: string; phone: string; email: string | null; role: Role; is_active: boolean;
  member_id: number | null;
}
export type MemberStatus = "active" | "expiring" | "expired" | "new";
export interface Member {
  id: number; user_id: number; code: string; name: string; phone: string; email: string | null;
  gender: string | null; dob: string | null; address: string | null; emergency_contact: string | null;
  joined_on: string; trainer_id: number | null; trainer_name: string | null; notes: string | null;
  is_active: boolean; device_enabled: boolean | null; device_pin: string | null; source: "desk" | "qr_join" | "import"; has_fingerprint: boolean; admission_done: boolean; msg_lang?: "en" | "te" | "hi" | null; status: MemberStatus; end_date: string | null; days_left: number | null; plan: string | null;
}
export interface Plan { id: number; name: string; duration_days: number; duration_months: number | null; price: number; description: string | null; is_active: boolean }
/** "1 month", "3 months", "15 days": month plans run 15 Jan to 14 Feb. */
export const planLength = (p: { duration_days: number; duration_months?: number | null }) =>
  p.duration_months ? `${p.duration_months} month${p.duration_months > 1 ? "s" : ""}` : `${p.duration_days} days`;
export interface Membership { id: number; plan_id: number; plan_name: string; start_date: string | null; end_date: string | null; amount: number; list_price: number | null; discount: number; discount_note: string | null; status: string; created_at: string | null; source?: "app" | "import" | "adjustment" }
export interface Payment {
  id: number; member_id: number; member_name: string; member_code: string; amount: number; method: string;
  utr: string | null; status: "pending" | "verified" | "rejected" | "void"; note: string | null; receipt_no: string | null;
  plan_name: string | null; list_price: number | null; discount: number; discount_note: string | null;
  created_at: string | null; verified_at: string | null; source: "desk" | "join" | "member_upi";
  period_start: string | null; period_end: string | null; can_void: boolean; void_reason: string | null; voided_at: string | null;
}
/** One line of a member's history, newest first (GET /api/members/:id/timeline). */
export type TimelineItem = { at: string } & (
  | { kind: "payment"; payment: Payment }
  | { kind: "register"; paid_till: string; plan: string }
  | { kind: "change"; action: string; before: Record<string, unknown> | null; after: Record<string, unknown> | null; reason: string | null; who: string }
  | { kind: "visits"; month: string; count: number }
  | { kind: "joined"; on: string; source: Member["source"] }
  | { kind: "message"; message_kind: MsgKind; status: "opened" | "sent"; receipt_no: string | null; offer_name: string | null; who: string }
);
/** One row of the change history (owner only). */
export interface AuditEntry {
  id: number; at: string; who: string; action: string; entity: string; entity_id: number | null;
  member: { id: number; code: string; name: string } | null; reason: string | null;
  before: Record<string, unknown> | null; after: Record<string, unknown> | null;
}
export interface PaymentSummary { total: number; upi: number; cash: number; discounts: number; count: number; cash_today: number }
export interface Receipt {
  receipt_no: string; status: Payment["status"]; gym_name: string; gym_address: string | null; gym_phone: string | null;
  member_name: string; member_code: string; plan_name: string | null; period_start: string | null; period_end: string | null;
  list_price: number | null; discount: number; offer_name: string | null; custom_reason: string | null; amount: number;
  method: string; utr: string | null; paid_at: string | null; void_reason: string | null;
}
export interface Offer {
  id: number; name: string; kind: "percent" | "flat"; value: number; starts_on: string; ends_on: string;
  plan_ids: number[]; code: string | null; new_members_only: boolean; is_active: boolean;
  state: "running" | "upcoming" | "ended" | "paused"; times_used: number;
}
/** A plan's price today and the dates it would run, both worked out on the server. */
export interface Quote {
  plan_id: number; plan_name: string; duration_days: number; duration_months: number | null; list_price: number; discount: number;
  price: number; offer_name: string | null; start_date: string | null; end_date: string | null;
}
export interface Device {
  id: number; serial: string; name: string; is_active: boolean; last_seen: string | null; online: boolean; pending_commands: number;
  users_on_machine: number; with_fingerprint: number; linked: number; unlinked: number;
}
/** What the app may do to the machine: off = only read it, add_only = add paid members, full = also remove. */
export type SyncMode = "off" | "add_only" | "full";
export interface MachineUser {
  id: number; device_id: number; pin: string; name: string | null; privilege: number; has_fingerprint: boolean;
  template_count: number; last_seen_at: string | null; ignored: boolean; member: { id: number; code: string; name: string } | null;
}
export interface RemovalPreview { member_id: number; code: string; name: string; pin: string | null; end_date: string | null; why: string }
export interface SyncModeInfo { mode: SyncMode; users_read: boolean; would_remove_today: RemovalPreview[]; cannot_remove_no_backup: number }
export interface ImportRow {
  row: number; name: string; phone: string; machine_user_id: string | null; machine_name: string | null; plan: string | null;
  paid_till: string | null; action: "add" | "update"; member_id: number | null; errors: string[]; warnings: string[];
}
export interface ImportCheck { rows: ImportRow[]; totals: { rows: number; add: number; update: number; errors: number; warnings: number }; machine_read: boolean }
export interface Punch { id: number; pin: string; member_id: number | null; member_name: string | null; member_code: string | null; punched_at: string; result: "ok" | "expired" | "unknown" | "disabled" }
export interface Attendance { id: number; member_id: number; member_name: string; member_code: string; day: string; check_in_at: string; method: string }
export interface Workout { member_id: number; workout: string; diet: string; trainer_id: number | null; trainer_name: string | null; updated_at: string | null }
export interface Admission {
  member_id: number; code: string; name: string; phone: string; guardian_name: string | null; dob: string | null;
  qualification: string | null; purpose: string | null; preferred_timings: string | null; address: string | null;
  gender: string | null; height_cm: number | null; weight_kg: number | null; photo: string | null; signature: string | null;
  joined_on: string; terms_accepted_at: string | null; signed_name: string | null; emergency_contact: string | null;
  health_note: string | null;
}
export interface PublicPlan { id: number; name: string; duration_days: number; duration_months: number | null; price: number; offer_price: number | null; offer_name: string | null }
export interface PublicJoin {
  gym_name: string; logo: string; timings: string; plans: PublicPlan[]; terms: { version: number; text: string };
  state: "open" | "submitted"; expires_at: string; seconds_left: number;
}
export type JoinState = "open" | "submitted" | "approved" | "rejected" | "cancelled" | "expired";
export interface PhoneMatch { member_id: number; code: string; name: string; status: MemberStatus; end_date: string | null }
export interface JoinRequest {
  id: number; request_no: number; state: JoinState; seconds_left: number; created_at: string; expires_at: string;
  submitted_at: string | null; member_id: number | null; reject_reason: string | null;
  name: string | null; phone: string | null; gender: "male" | "female" | null; dob: string | null; guardian_name: string | null;
  address: string | null; height_cm: number | null; weight_kg: number | null; qualification: string | null; purpose: string | null;
  preferred_timings: "Morning" | "Evening" | null; emergency_contact_name: string | null; emergency_contact_phone: string | null;
  preferred_plan_id: number | null; preferred_plan: string | null; utr: string | null; health_note: string | null;
  signed_name: string | null; terms_version_id: number | null; edits: number; opened: boolean;
  warnings: { phone_match?: PhoneMatch[]; utr_used?: string; name_vs_signature?: string };
}
export interface Approved {
  member: Member; receipt_no: string; machine_user_id: string; sync_mode: SyncMode; valid_till: string | null; amount: number;
  renewed?: boolean;
}
export type MsgKind = "reminder_before" | "reminder_expired" | "welcome" | "receipt" | "offer";
export type MsgLang = "en" | "te" | "hi";
/** One WhatsApp message ready to open, worked out on the server. */
export interface Prepared {
  kind: MsgKind; lang: MsgLang; member_id: number; channel: "wa_link"; text: string | null; phone: string | null;
  links: { app: string; web: string } | null; problem: null | "phone" | "upi_id"; problem_text: string | null;
  last_reminded_at: string | null;
}
/** A "Renew soon" row: the member plus their reminder, ready to open. */
export type RenewRow = Member & { remind: Prepared; last_reminded_at: string | null; due_today: boolean };
export interface GymSettings { gym_name: string; upi_id: string; upi_payee_name: string; phone: string; address: string; timings: string; expiry_alert_days: number }

const BASE = import.meta.env.VITE_API_URL ?? "";
const TOKEN_KEY = "gym_token";

export const tokenStore = {
  get: () => { try { return localStorage.getItem(TOKEN_KEY); } catch { return null; } },
  set: (t: string | null) => {
    try { t ? localStorage.setItem(TOKEN_KEY, t) : localStorage.removeItem(TOKEN_KEY); } catch { /* private mode */ }
  },
};

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

function errorText(body: unknown): string {
  const d = (body as { detail?: unknown })?.detail;
  if (typeof d === "string") return d;
  if (d && typeof d === "object" && typeof (d as { message?: unknown }).message === "string") return (d as { message: string }).message;
  if (Array.isArray(d) && d.length) {
    const e = d[0] as { loc?: string[]; msg?: string };
    const field = e.loc?.[e.loc.length - 1];
    return `${field ? field.replace(/_/g, " ") + ": " : ""}${(e.msg ?? "invalid").replace(/^Value error, /, "")}`;
  }
  return "Something went wrong";
}

export const IS_DEMO = import.meta.env.VITE_DEMO === "1";

/** Link inside the "new member" QR. The demo build uses hash routes. */
export const joinUrl = (token: string) => {
  const t = encodeURIComponent(token);
  return IS_DEMO ? `${location.origin}${location.pathname}#/join/${t}` : `${location.origin}/join/${t}`;
};

export async function api<T = unknown>(path: string, opts: { method?: string; body?: unknown; keepalive?: boolean } = {}): Promise<T> {
  if (IS_DEMO) {
    const { demoApi } = await import("./demo/server");
    try {
      return (await demoApi(opts.method ?? (opts.body !== undefined ? "POST" : "GET"), path, opts.body as Record<string, unknown> | undefined, tokenStore.get())) as T;
    } catch (e) {
      if (e instanceof ApiError && e.status === 401 && tokenStore.get()) { tokenStore.set(null); window.location.hash = "#/login"; window.location.reload(); }
      throw e;
    }
  }
  const headers: Record<string, string> = {};
  const t = tokenStore.get();
  if (t) headers.Authorization = `Bearer ${t}`;
  if (opts.body !== undefined) headers["Content-Type"] = "application/json";
  let res: Response;
  try {
    res = await fetch(BASE + path, {
      method: opts.method ?? (opts.body !== undefined ? "POST" : "GET"),
      headers, body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined, keepalive: opts.keepalive,
    });
  } catch {
    throw new ApiError(0, "Can't reach the server. Check your internet.");
  }
  if (res.status === 401 && t) {
    tokenStore.set(null);
    window.location.href = "/login";
  }
  const body = res.headers.get("content-type")?.includes("json") ? await res.json() : await res.text();
  if (!res.ok) throw new ApiError(res.status, errorText(body));
  return body as T;
}

export async function downloadFile(path: string, filename: string) {
  if (IS_DEMO) {
    const text = await api<string>(path);
    const url = URL.createObjectURL(new Blob([text], { type: "text/csv" }));
    Object.assign(document.createElement("a"), { href: url, download: filename }).click();
    return;
  }
  const res = await fetch(BASE + path, { headers: { Authorization: `Bearer ${tokenStore.get()}` } });
  if (!res.ok) throw new ApiError(res.status, "Download failed");
  const url = URL.createObjectURL(await res.blob());
  const a = Object.assign(document.createElement("a"), { href: url, download: filename });
  a.click();
  URL.revokeObjectURL(url);
}

export const inr = (n: number) => "₹" + n.toLocaleString("en-IN");
/** Everything is shown in gym time, even on a phone set to another time zone.
 *  The API sends moments as UTC with an offset, and plain dates (plan start/end) as YYYY-MM-DD. */
export const GYM_TZ = "Asia/Kolkata";
/** "14 Feb 2027"; `short` leaves the year off ("14 Feb"). */
export const fmtDate = (d: string | null | undefined, short = false) =>
  !d ? "—" : d.length === 10
    // a plain calendar date: no time zone to convert
    ? new Date(d + "T00:00:00Z").toLocaleDateString("en-IN", { day: "numeric", month: "short", year: short ? undefined : "numeric", timeZone: "UTC" })
    : new Date(d).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: short ? undefined : "numeric", timeZone: GYM_TZ });
/** A calendar date moved by whole days (only for labels; period dates come from the server). */
export const addDaysISO = (d: string, n: number) => {
  const x = new Date(d + "T00:00:00Z");
  x.setUTCDate(x.getUTCDate() + n);
  return x.toISOString().slice(0, 10);
};
export const fmtTime = (d: string) => new Date(d).toLocaleTimeString("en-IN", { hour: "numeric", minute: "2-digit", timeZone: GYM_TZ });
/** Today's date at the gym, YYYY-MM-DD. */
export const todayISO = () => new Intl.DateTimeFormat("en-CA", { timeZone: GYM_TZ }).format(new Date());
/** The hour (0-23) at the gym right now. */
export const gymHour = () => Number(new Intl.DateTimeFormat("en-GB", { hour: "numeric", hourCycle: "h23", timeZone: GYM_TZ }).format(new Date()));

/** A 10-digit mobile from what is stored (+91, 0091, 91, a leading 0, spaces and dashes removed), or null.
 *  The same rule as messaging.wa_phone on the server. */
export function waPhone(raw: string | null | undefined): string | null {
  let d = (raw ?? "").replace(/\D/g, "");
  for (const p of ["0091", "91", "0"]) if (d.length > 10 && d.startsWith(p)) d = d.slice(p.length);
  return /^[6-9]\d{9}$/.test(d) ? d : null;
}
/** Phones and tablets open the WhatsApp app; computers open WhatsApp Web. */
export const isPhone = () => /Android|iPhone|iPad|iPod/i.test(navigator.userAgent)
  || (/Macintosh/.test(navigator.userAgent) && navigator.maxTouchPoints > 1);
/** A chat with this person, with the text typed in. Null when the number can't be a mobile. */
export function whatsappLink(phone: string, text: string): string | null {
  const p = waPhone(phone);
  if (!p) return null;
  const q = encodeURIComponent(text);
  return isPhone() ? `https://wa.me/91${p}?text=${q}` : `https://web.whatsapp.com/send?phone=91${p}&text=${q}`;
}
/** Share text with anyone (WhatsApp asks who). */
export const shareLink = (text: string) =>
  isPhone() ? `https://wa.me/?text=${encodeURIComponent(text)}` : `https://web.whatsapp.com/send?text=${encodeURIComponent(text)}`;

export function ageFrom(dob: string | null | undefined): number | null {
  if (!dob) return null;
  const b = new Date(dob + "T00:00:00"), n = new Date();
  let a = n.getFullYear() - b.getFullYear();
  if (n.getMonth() < b.getMonth() || (n.getMonth() === b.getMonth() && n.getDate() < b.getDate())) a--;
  return Number.isFinite(a) ? a : null;
}
