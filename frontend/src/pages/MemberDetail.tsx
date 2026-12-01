import { useState, type FormEvent, type ReactNode } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { api, fmtDate, fmtTime, inr, todayISO, type Admission, type Attendance, type Member, type Membership, type Payment, type TimelineItem, type User, whatsappLink, type Workout } from "../api";
import { useAuth } from "../auth";
import AdmissionCard from "../components/AdmissionCard";
import MemberPicker from "../components/MemberPicker";
import WhatsAppButton, { needsReminder } from "../components/RemindButton";
import RenewModal from "../components/RenewModal";
import { useSharedPhone } from "../components/SharedPhone";
import { useApi } from "../hooks";
import { Button, ErrorText, Field, Modal, Panel, PlateGauge, Spinner, StatusPill, useDocTitle, useToast } from "../ui";

export default function MemberDetail() {
  const { id } = useParams();
  const { user } = useAuth();
  const toast = useToast();
  const staff = user?.role === "owner" || user?.role === "staff";
  const owner = user?.role === "owner";
  const [tool, setTool] = useState<null | "end" | "left" | "back" | "merge-pick" | Member>(null);
  const { data: m, error, reload } = useApi<Member>(`/api/members/${id}`);
  const { data: memberships, reload: reloadMs } = useApi<Membership[]>(`/api/members/${id}/memberships`);
  const { data: history, error: histErr, reload: reloadPay } = useApi<TimelineItem[]>(staff ? `/api/members/${id}/timeline` : null);
  const { data: visits, reload: reloadVisits } = useApi<Attendance[]>(`/api/members/${id}/attendance`);
  const { data: workout } = useApi<Workout>(`/api/members/${id}/workout`);
  const { data: admission } = useApi<Admission>(`/api/members/${id}/admission`);
  const { data: gym } = useApi<{ gym_name: string; member_app?: boolean }>("/api/public/gym");
  const [renew, setRenew] = useState(false);
  const [undo, setUndo] = useState<Payment | null>(null);
  const [params, setParams] = useSearchParams();
  const editing = staff && params.get("edit") === "1";
  const setEditing = (on: boolean) => setParams(on ? { edit: "1" } : {}, { replace: true });

  useDocTitle(m?.name);
  if (!m) return <Spinner error={error} retry={reload} />;
  const current = memberships?.find((x) => x.status === "active" && x.end_date === m.end_date) ?? memberships?.find((x) => x.status === "active");
  const totalDays = current?.start_date && current.end_date
    ? Math.round((new Date(current.end_date).getTime() - new Date(current.start_date).getTime()) / 86400000) + 1 : 30;
  const month = todayISO().slice(0, 7);
  const upcoming = memberships?.filter((x) => x.status === "active" && x.start_date && x.start_date > todayISO()) ?? [];
  const planLabel = (m.plan ?? "None") + (upcoming.length ? `, then ${upcoming.map((u) => u.plan_name).join(", then ")} from ${fmtDate(upcoming[upcoming.length - 1].start_date)}` : "");
  const monthVisits = visits?.filter((v) => v.day.startsWith(month)).length ?? 0;
  const inToday = visits?.some((v) => v.day === todayISO());

  const afterTool = (msg: string) => { setTool(null); toast(msg); reload(); reloadMs(); reloadPay(); reloadVisits(); };

  async function checkIn() {
    try {
      await api(`/api/attendance/manual/${m!.id}`, { method: "POST" });
      toast(`${m!.name} checked in.`);
      reloadVisits(); reloadPay();
    } catch (e) { toast((e as Error).message); }
  }

  return (
    <div className="space-y-5">
      <Link to="/members" className="inline-block text-sm font-semibold text-muted hover:text-ink">Back to members</Link>
      <div className="flex flex-wrap items-start gap-6">
        <div className="flex w-full flex-col items-center gap-4 rounded-[10px] border border-line bg-white p-5 text-center sm:p-6 md:w-[340px]">
          <PlateGauge status={m.status} daysLeft={m.days_left} totalDays={totalDays} className="h-[132px] w-[132px] md:h-[200px] md:w-[200px]" />
          <div>
            <div className="h-display text-[30px] font-bold leading-tight">{m.name}</div>
            <div className="text-sm text-muted">{m.code}, member since {fmtDate(m.joined_on)}</div>
          </div>
          {m.is_active ? <StatusPill m={m} /> : <span className="text-sm font-semibold text-[#a51f30]">Left the gym</span>}
          <div className="space-y-0.5 text-sm">
            <div>{m.end_date ? <>Paid till <strong>{fmtDate(m.end_date)}</strong>{m.plan ? ` · ${m.plan}` : ""}</> : "No plan yet"}</div>
            <div className="text-muted">{m.device_pin ? `Machine ID ${m.device_pin}` : "No machine ID yet"} · {m.has_fingerprint ? "Fingerprint saved ✓" : "Fingerprint not saved yet"}</div>
          </div>
          <div className="flex w-full flex-col gap-2">
            {staff && <Button onClick={() => setRenew(true)}>Renew</Button>}
            <div className="grid grid-cols-2 gap-2">
              {staff && needsReminder(m)
                ? <WhatsAppButton key={`${m.phone}/${m.msg_lang}`} query={`kind=reminder&member_id=${m.id}`} label="Remind on WhatsApp" className="col-span-2" onLogged={reloadPay} />
                : whatsappLink(m.phone, `Hi ${m.name.split(" ")[0]}, `)
                  ? <a href={whatsappLink(m.phone, `Hi ${m.name.split(" ")[0]}, `)!} target="_blank" rel="noopener" className="inline-flex min-h-[44px] items-center justify-center rounded-md border border-[#cfd3ce] bg-white px-3.5 text-sm font-semibold text-ink hover:border-ink hover:text-ink">WhatsApp</a>
                  : <span className="inline-flex min-h-[44px] items-center justify-center rounded-md border border-line px-3 text-center text-[13px] text-muted">Mobile number looks wrong</span>}
              <a href={`tel:${m.phone}`} className={`inline-flex min-h-[44px] items-center justify-center rounded-md border border-[#cfd3ce] bg-white px-3.5 text-sm font-semibold text-ink hover:border-ink hover:text-ink ${needsReminder(m) ? "col-span-2" : ""}`}>Call</a>
            </div>
            {staff && <Button variant="line" className="min-h-[44px]" onClick={checkIn} disabled={inToday}>{inToday ? "Checked in today" : "Check in now"}</Button>}
            {staff && <Button variant="ghost" className="min-h-[44px]" onClick={() => setEditing(true)}>Edit details</Button>}
          </div>
          {owner && (
            <div className="flex w-full flex-wrap justify-center gap-x-4 gap-y-1 border-t border-[#eceeea] pt-3 text-sm">
              {m.status !== "new" && <button className="min-h-[44px] font-semibold text-muted hover:text-ink" onClick={() => setTool("end")}>Change paid-till date</button>}
              {m.is_active ? <button className="min-h-[44px] font-semibold text-muted hover:text-ink" onClick={() => setTool("left")}>Member left</button>
                : <button className="min-h-[44px] font-semibold text-muted hover:text-ink" onClick={() => setTool("back")}>Bring back</button>}
              <button className="min-h-[44px] font-semibold text-muted hover:text-ink" onClick={() => setTool("merge-pick")}>Added twice? Merge</button>
            </div>
          )}
        </div>

        <div className="flex min-w-0 flex-1 basis-[420px] flex-col gap-5">
          <Panel title="Details">
            <dl className="grid grid-cols-[repeat(auto-fit,minmax(180px,1fr))] gap-x-6 gap-y-3.5">
              {[
                ["Phone", m.phone], ["Current plan", planLabel], ["Paid till", m.end_date ? fmtDate(m.end_date) : "—"],
                ...(m.trainer_name ? [["Trainer", m.trainer_name]] : []), ["Visits this month", `${monthVisits}${inToday ? ", in today" : ""}`],
                ["Emergency contact", m.emergency_contact || "Not added"],
              ].map(([k, v]) => (
                <div key={k}><dt className="text-[13px] text-muted">{k}</dt><dd>{v}</dd></div>
              ))}
            </dl>
            {m.notes && <p className="mt-4 rounded-md bg-chalk px-3 py-2 text-sm">{m.notes}</p>}
          </Panel>

          {staff && (
            <Panel title="History" pad={false}>
              {!history ? <div className="p-5"><Spinner error={histErr} retry={reloadPay} rows={2} /></div>
                : !history.length ? <p className="px-6 py-5 text-muted">Nothing yet.</p>
                : history.map((h, i) => <HistoryRow key={i} h={h} owner={owner} onUndo={setUndo} />)}
            </Panel>
          )}

          <details className="group rounded-[10px] border border-line bg-white">
            <summary className="flex min-h-[56px] cursor-pointer list-none items-center justify-between px-5">
              <span className="h-display text-[22px] font-semibold">Admission form</span>
              <span className="text-sm font-semibold text-plate-blue group-open:hidden">Show</span>
              <span className="hidden text-sm font-semibold text-plate-blue group-open:inline">Hide</span>
            </summary>
            <div className="border-t border-[#eceeea] p-5">{admission ? <AdmissionCard a={admission} /> : <Spinner />}</div>
          </details>

          {gym?.member_app && (
            <Panel title="Workout and diet plan" aside={<Link to={`/workouts?member=${m.id}`}>Edit plan</Link>}>
              <p className="whitespace-pre-line leading-relaxed text-[#1f4255]">{workout?.workout || "No plan yet."}</p>
              {workout?.diet && <p className="mt-3 whitespace-pre-line text-sm text-muted">Diet: {workout.diet}</p>}
            </Panel>
          )}
        </div>
      </div>

      {undo && <UndoPaymentModal m={m} p={undo} onClose={() => setUndo(null)}
        onDone={(msg) => { setUndo(null); toast(msg); reload(); reloadMs(); reloadPay(); }} />}
      {renew && <RenewModal member={m} onClose={() => setRenew(false)}
        onDone={(msg) => { setRenew(false); toast(msg); reload(); reloadMs(); reloadPay(); }} />}
      {tool === "end" && <EndDateModal m={m} onClose={() => setTool(null)} onDone={afterTool} />}
      {tool === "left" && <LeftModal m={m} onClose={() => setTool(null)} onDone={afterTool} />}
      {tool === "back" && <BackModal m={m} onClose={() => setTool(null)} onDone={afterTool} />}
      {tool === "merge-pick" && <MemberPicker title="Merge with" sub={`The other record of ${m.name}. Its payments and visits move here.`} exclude={m.id}
        onClose={() => setTool(null)} onPick={(o) => setTool(o)} />}
      {tool && typeof tool === "object" && <MergeModal m={m} other={tool} onClose={() => setTool(null)} onDone={afterTool} />}
      {editing && <EditMember m={m} onClose={() => setEditing(false)} onSaved={() => { setEditing(false); reload(); reloadPay(); toast("Details saved."); }} />}
    </div>
  );
}

const MSG: Record<string, string> = { reminder_before: "reminder", reminder_expired: "reminder (plan ended)", welcome: "welcome", receipt: "receipt", offer: "offer" };
const JOINED: Record<string, string> = { qr_join: "from the QR form", desk: "added at the desk", import: "brought in from the register" };
const when = (at: string) => `${fmtDate(at)}, ${fmtTime(at)}`;
const day = (v: unknown) => (typeof v === "string" && v ? fmtDate(v) : "—");

/** One line of a member's history: what happened, in words. */
function HistoryRow({ h, owner, onUndo }: { h: TimelineItem; owner: boolean; onUndo: (p: Payment) => void }) {
  let title = "", sub = "", extra: ReactNode = null;
  if (h.kind === "payment") {
    const p = h.payment, voided = p.status === "void";
    title = `${p.status === "pending" || p.status === "rejected" ? "UPI" : "Paid"} ${inr(p.amount)}${p.plan_name ? ` · ${p.plan_name}` : ""}`;
    sub = `${when(p.verified_at ?? p.created_at!)} · ${p.method === "upi" ? "UPI" : "Cash"}${p.period_start ? ` · ${fmtDate(p.period_start, true)} to ${fmtDate(p.period_end)}` : ""}`
      + (p.status === "pending" ? " · Waiting to be confirmed" : p.status === "rejected" ? " · Not received" : "")
      + (p.discount > 0 ? ` · ${p.discount_note}, ${inr(p.discount)} off` : "");
    extra = (
      <>
        {voided && <div className="text-[13px] font-semibold text-[#a51f30]">Recorded by mistake: {p.void_reason}</div>}
        <div className="flex flex-wrap gap-x-4">
          {p.receipt_no && <Link to={`/receipts/${p.receipt_no}`} className="inline-flex min-h-[44px] items-center text-[13px] font-semibold">Receipt {p.receipt_no}</Link>}
          {owner && p.can_void && <button onClick={() => onUndo(p)} className="min-h-[44px] text-[13px] font-semibold text-[#a51f30]">Recorded by mistake?</button>}
        </div>
      </>
    );
    return (
      <div className="border-b border-[#eceeea] px-5 py-3 last:border-b-0">
        <div className={`font-semibold ${voided ? "text-muted line-through" : ""}`}>{title}</div>
        <div className="text-[13px] text-muted">{sub}</div>
        {extra}
      </div>
    );
  }
  if (h.kind === "message") {
    title = `WhatsApp: ${MSG[h.message_kind] ?? "message"}${h.receipt_no ? ` ${h.receipt_no}` : ""}${h.offer_name ? ` · ${h.offer_name}` : ""}`;
    sub = `${when(h.at)} · ${h.who} · ${h.status === "sent" ? "sent" : "WhatsApp opened"}`;
  }
  if (h.kind === "register") { title = "Brought in from the register"; sub = `${when(h.at)} · paid till ${fmtDate(h.paid_till)}`; }
  if (h.kind === "visits") {
    const [y, mo] = h.month.split("-").map(Number);
    title = `Came ${h.count} time${h.count === 1 ? "" : "s"} in ${new Date(Date.UTC(y, mo - 1, 1)).toLocaleDateString("en-IN", { month: "short", year: "numeric", timeZone: "UTC" })}`;
  }
  if (h.kind === "joined") { title = `Joined · ${JOINED[h.source] ?? "added at the desk"}`; sub = fmtDate(h.on); }
  if (h.kind === "change") {
    const b = h.before ?? {}, a = h.after ?? {};
    title = h.action === "end_date_change" ? `Paid-till date changed from ${day(b.paid_till)} to ${day(a.paid_till)}`
      : h.action === "member_left" ? "Marked as left"
      : h.action === "member_back" ? "Brought back"
      : h.action === "machine_id_change" ? `New machine ID ${a.pin ?? "—"} (was ${b.pin ?? "—"})`
      : h.action === "member_merge" ? `Merged with ${String(a.switched_off ?? "another record")}`
      : h.action === "member_update" ? (a.is_active ? "Switched on" : "Switched off")
      : h.action === "import_update" ? "Updated from the register" : "Changed";
    sub = `${when(h.at)} · ${h.who}`;
    if (h.reason) extra = <div className="text-[13px]">Why: {h.reason}</div>;
  }
  return (
    <div className="border-b border-[#eceeea] px-5 py-3 last:border-b-0">
      <div className="font-semibold">{title}</div>
      {sub && <div className="text-[13px] text-muted">{sub}</div>}
      {extra}
    </div>
  );
}

function EditMember({ m, onClose, onSaved }: { m: Member; onClose: () => void; onSaved: () => void }) {
  const { data: trainers } = useApi<User[]>("/api/users?role=trainer");
  const [f, setF] = useState({
    name: m.name, phone: m.phone, emergency_contact: m.emergency_contact ?? "", address: m.address ?? "",
    trainer_id: m.trainer_id ? String(m.trainer_id) : "", notes: m.notes ?? "", password: "", msg_lang: m.msg_lang ?? "",
  });
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const shared = useSharedPhone(m.id);
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });
  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true); setErr("");
    try {
      await api(`/api/members/${m.id}`, {
        method: "PATCH",
        body: { ...f, trainer_id: f.trainer_id ? Number(f.trainer_id) : null, password: f.password || undefined, msg_lang: f.msg_lang || null },
      });
      onSaved();
    } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  }
  return (
    <Modal title={`Edit ${m.name}`} onClose={onClose}>
      <form onSubmit={submit} className="space-y-3.5">
        <div className="grid grid-cols-2 gap-3">
          <Field label="Full name"><input className="input" value={f.name} onChange={set("name")} /></Field>
          <Field label="Mobile number"><input className="input" value={f.phone} onChange={set("phone")} onBlur={() => shared.check(f.phone)} inputMode="tel" /></Field>
        </div>
        {shared.note}
        <Field label="Emergency contact"><input className="input" value={f.emergency_contact} onChange={set("emergency_contact")} placeholder="Name and number" /></Field>
        <Field label="Address"><input className="input" value={f.address} onChange={set("address")} /></Field>
        <Field label="Trainer">
          <select className="input" value={f.trainer_id} onChange={set("trainer_id")}>
            <option value="">No trainer</option>
            {trainers?.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
          </select>
        </Field>
        <Field label="WhatsApp language">
          <select className="input" value={f.msg_lang} onChange={set("msg_lang")}>
            <option value="">Same as the gym</option>
            <option value="en">English</option>
            <option value="te">తెలుగు (Telugu)</option>
            <option value="hi">हिन्दी (Hindi)</option>
          </select>
        </Field>
        <Field label="Notes for staff"><textarea className="input" rows={2} value={f.notes} onChange={set("notes")} /></Field>
        <Field label="Reset password" hint="Leave empty to keep their current password."><input className="input" value={f.password} onChange={set("password")} /></Field>
        <ErrorText>{err}</ErrorText>
        <div className="flex justify-end gap-2"><Button type="button" variant="ghost" onClick={onClose}>Cancel</Button><Button type="submit" busy={busy}>Save details</Button></div>
      </form>
    </Modal>
  );
}

function useSubmit(run: () => Promise<string>, onDone: (msg: string) => void) {
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true); setErr("");
    try { onDone(await run()); } catch (x) { setErr((x as Error).message); } finally { setBusy(false); }
  }
  return { err, busy, submit };
}

type ToolProps = { m: Member; onClose: () => void; onDone: (msg: string) => void };

/** Owner only, within 24 hours: a payment entered by mistake (wrong member, entered twice). Kept, marked void. */
function UndoPaymentModal({ m, p, onClose, onDone }: ToolProps & { p: Payment }) {
  const [reason, setReason] = useState("");
  const { err, busy, submit } = useSubmit(async () => {
    await api(`/api/payments/${p.id}/void`, { body: { reason } });
    return `Payment ${p.receipt_no} undone.`;
  }, onDone);
  return (
    <Modal title="Undo this payment?" onClose={onClose}
      sub={`${inr(p.amount)} ${p.method === "upi" ? "UPI" : "cash"}, receipt ${p.receipt_no}`}>
      <form onSubmit={submit} className="space-y-3.5">
        <ul className="list-disc space-y-1 pl-5 text-[15px]">
          <li>The {p.plan_name} plan{p.period_start ? `, ${fmtDate(p.period_start, true)} to ${fmtDate(p.period_end)},` : ""} is removed.</li>
          <li>The money is not counted. The receipt stays, marked "recorded by mistake".</li>
          <li>If nothing else covers today, {m.name.split(" ")[0]} may lose fingerprint access.</li>
        </ul>
        <Field label="Why" hint="Kept in the log, for example: wrong member, entered twice.">
          <input className="input" value={reason} onChange={(e) => setReason(e.target.value)} minLength={3} maxLength={200} required autoFocus />
        </Field>
        <ErrorText>{err}</ErrorText>
        <div className="flex justify-end gap-2">
          <Button type="button" variant="ghost" onClick={onClose}>Keep it</Button>
          <Button type="submit" variant="red" busy={busy} disabled={reason.trim().length < 3}>Yes, undo this payment</Button>
        </div>
      </form>
    </Modal>
  );
}

function EndDateModal({ m, onClose, onDone }: ToolProps) {
  const [date, setDate] = useState(m.end_date ?? todayISO());
  const [reason, setReason] = useState("");
  const { err, busy, submit } = useSubmit(async () => {
    await api(`/api/members/${m.id}/end-date`, { body: { paid_till: date, reason } });
    return `Paid till is now ${fmtDate(date)}.`;
  }, onDone);
  return (
    <Modal title="Change paid-till date" sub={`Now ${fmtDate(m.end_date)}. No money is added or taken.`} onClose={onClose}>
      <form onSubmit={submit} className="space-y-3.5">
        <Field label="Paid till"><input className="input" type="date" value={date} onChange={(e) => setDate(e.target.value)} required /></Field>
        <Field label="Why" hint="Kept in the log, for example: register says 20th."><input className="input" value={reason} onChange={(e) => setReason(e.target.value)} minLength={3} maxLength={200} required /></Field>
        <ErrorText>{err}</ErrorText>
        <div className="flex justify-end gap-2"><Button type="button" variant="ghost" onClick={onClose}>Cancel</Button><Button type="submit" busy={busy}>Save date</Button></div>
      </form>
    </Modal>
  );
}

function LeftModal({ m, onClose, onDone }: ToolProps) {
  const [reason, setReason] = useState("");
  const { err, busy, submit } = useSubmit(async () => {
    await api(`/api/members/${m.id}/left`, { body: { reason } });
    return `${m.name} is marked as left. Their record is kept.`;
  }, onDone);
  return (
    <Modal title={`${m.name} left?`} sub="They move to the Left list. Payments and visits are kept, and you can bring them back any time." onClose={onClose}>
      <form onSubmit={submit} className="space-y-3.5">
        <Field label="Why"><input className="input" value={reason} onChange={(e) => setReason(e.target.value)} placeholder="e.g. moved to another city" minLength={3} maxLength={200} required /></Field>
        <ErrorText>{err}</ErrorText>
        <div className="flex justify-end gap-2"><Button type="button" variant="ghost" onClick={onClose}>Cancel</Button><Button type="submit" variant="red" busy={busy}>Mark as left</Button></div>
      </form>
    </Modal>
  );
}

function BackModal({ m, onClose, onDone }: ToolProps) {
  const [reason, setReason] = useState("");
  const { err, busy, submit } = useSubmit(async () => {
    await api(`/api/members/${m.id}/back`, { body: { reason } });
    return `${m.name} is back.`;
  }, onDone);
  return (
    <Modal title={`Bring ${m.name} back?`} sub="They show in the members list again. Record a payment to give them a plan." onClose={onClose}>
      <form onSubmit={submit} className="space-y-3.5">
        <Field label="Why"><input className="input" value={reason} onChange={(e) => setReason(e.target.value)} placeholder="e.g. rejoined, marked left by mistake" minLength={3} maxLength={200} required /></Field>
        <ErrorText>{err}</ErrorText>
        <div className="flex justify-end gap-2"><Button type="button" variant="ghost" onClick={onClose}>Cancel</Button><Button type="submit" busy={busy}>Bring back</Button></div>
      </form>
    </Modal>
  );
}

function MergeModal({ m, other, onClose, onDone }: ToolProps & { other: Member }) {
  const nav = useNavigate();
  const [f, setF] = useState({ name_from: "this", phone_from: "this", machine_id_from: m.device_pin ? "this" : "other", reason: "" });
  const { err, busy, submit } = useSubmit(async () => {
    await api(`/api/members/${m.id}/merge`, { body: { other_id: other.id, ...f } });
    nav(`/members/${m.id}`);
    return `Merged. ${other.code} is switched off; everything is under ${m.code} now.`;
  }, onDone);
  const choice = (k: "name_from" | "phone_from" | "machine_id_from", label: string, a: string | null, b: string | null) => (
    <fieldset>
      <legend className="label">{label}</legend>
      <div className="grid grid-cols-2 gap-2">
        {([["this", a], ["other", b]] as const).map(([v, text]) => (
          <label key={v} className={`flex min-h-[44px] cursor-pointer items-center gap-2 rounded-md border px-3 text-sm ${f[k] === v ? "border-rubber" : "border-line"}`}>
            <input type="radio" name={k} checked={f[k] === v} onChange={() => setF({ ...f, [k]: v })} />{text || "none"}
          </label>
        ))}
      </div>
    </fieldset>
  );
  return (
    <Modal title="Merge two records" sub={`Keep ${m.code}. ${other.code} (${other.name}) is switched off, not deleted.`} onClose={onClose}>
      <form onSubmit={submit} className="space-y-3.5">
        {choice("name_from", "Name", m.name, other.name)}
        {choice("phone_from", "Mobile", m.phone, other.phone)}
        {choice("machine_id_from", "Machine ID", m.device_pin, other.device_pin)}
        <Field label="Why"><input className="input" value={f.reason} onChange={(e) => setF({ ...f, reason: e.target.value })} placeholder="e.g. added twice by mistake" minLength={3} maxLength={200} required /></Field>
        <ErrorText>{err}</ErrorText>
        <div className="flex justify-end gap-2"><Button type="button" variant="ghost" onClick={onClose}>Cancel</Button><Button type="submit" busy={busy}>Merge</Button></div>
      </form>
    </Modal>
  );
}
