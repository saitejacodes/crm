import { useState } from "react";
import { Link } from "react-router-dom";
import { api, fmtDate, fmtTime, GYM_TZ, gymHour, inr, whatsappLink, type Member } from "../api";
import { useAuth } from "../auth";
import AddMemberSheet from "../components/AddMemberSheet";
import FindMember from "../components/FindMember";
import RenewModal from "../components/RenewModal";
import { useApi } from "../hooks";
import { Button, Empty, Panel, PlateDot, Spinner, statusText, useToast } from "../ui";
import type { Payment } from "../api";

interface Dash {
  gym_name: string; total_members: number; checkins_today: number; pending_payments: number; new_this_month: number;
  counts: Record<"active" | "expiring" | "expired" | "new", number>;
  expiring: Member[]; recently_expired: Member[];
  waiting_approval: { id: number; name: string; phone: string; submitted_at: string; preferred_plan: string | null }[];
  revenue_by_month?: { month: string; amount: number }[]; revenue_this_month?: number; revenue_today?: number;
  attendance_14d: { day: string; count: number }[];
  blocked_punches_today: { member_id: number; name: string; code: string; phone: string; at: string }[];
  running_offers: { id: number; name: string; ends_on: string; code: string | null }[];
  machine: { sync_mode: "off" | "add_only" | "full"; has_device: boolean };
}

function greeting() {
  const h = gymHour();
  return h < 12 ? "Good morning" : h < 17 ? "Good afternoon" : "Good evening";
}

export function reminderText(m: Member, gym: string) {
  const first = m.name.split(" ")[0];
  return m.status === "expired"
    ? `Hi ${first}, your ${gym} membership ended on ${fmtDate(m.end_date)}. Renew in the app to keep training.`
    : `Hi ${first}, your ${gym} membership ends on ${fmtDate(m.end_date)}. Renew in the app in two taps.`;
}

export default function Dashboard() {
  const { user } = useAuth();
  const toast = useToast();
  const { data, error, reload } = useApi<Dash>("/api/dashboard");
  const { data: pending, reload: reloadPending } = useApi<Payment[]>("/api/payments?status=pending&limit=50");
  const [adding, setAdding] = useState<true | number | false>(false); // true = new QR, number = a waiting form
  const [busyId, setBusyId] = useState<number | null>(null);

  async function act(p: Payment, ok: boolean) {
    setBusyId(p.id);
    try {
      await api(`/api/payments/${p.id}/${ok ? "verify" : "reject"}`, { body: ok ? undefined : { note: "Payment not received" }, method: "POST" });
      toast(ok ? `Confirmed. ${p.member_name}'s membership is updated.` : `Marked as not received. ${p.member_name} can pay again.`);
      reload(); reloadPending();
    } catch (e) { toast((e as Error).message); } finally { setBusyId(null); }
  }

  if (!data) return <Spinner error={error} retry={reload} rows={5} />;
  const due = [...data.expiring, ...data.recently_expired];
  const figures = [
    { v: data.counts.active + data.counts.expiring, l: "Active members" },
    { v: data.checkins_today, l: "In the gym today" },
    { v: data.counts.expiring, l: "Ending soon" },
    user?.role === "owner" ? { v: inr(data.revenue_this_month ?? 0), l: "Collected this month" } : { v: data.pending_payments, l: "Payments to confirm" },
  ];
  const revMax = Math.max(1, ...(data.revenue_by_month ?? []).map((r) => r.amount));
  const visMax = Math.max(1, ...data.attendance_14d.map((r) => r.count));

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <div className="text-sm text-muted">{new Date().toLocaleDateString("en-IN", { weekday: "long", day: "numeric", month: "long", timeZone: GYM_TZ })}</div>
          <h1 className="h-display text-[34px] font-bold leading-[1.05] sm:text-[40px]">{greeting()}, {user?.name.split(" ")[0]}</h1>
        </div>
        <Button onClick={() => setAdding(true)} className="max-sm:w-full">+ Add new member</Button>
      </div>

      <FindMember onChange={() => { reload(); reloadPending(); }} />

      {user?.role === "owner" && data.machine.has_device && data.machine.sync_mode !== "full" && (
        <Link to="/machine/go-live" className="block rounded-[10px] bg-plate-yellow-soft px-5 py-3.5 text-[#6b5100] hover:text-[#6b5100]">
          <span className="font-semibold">{data.machine.sync_mode === "off" ? "The app is only reading the fingerprint machine." : "The app adds paid members to the machine, but removes nobody."}</span>{" "}
          People whose plan ended can still get in. <span className="font-semibold underline">Go-live checklist</span>
        </Link>
      )}

      {data.waiting_approval.length > 0 && (
        <Panel title="Waiting for approval" aside="From the QR form" pad={false}>
          {data.waiting_approval.map((w) => (
            <button key={w.id} onClick={() => setAdding(w.id)}
              className="flex min-h-[56px] w-full flex-wrap items-center gap-x-3 gap-y-1 border-b border-[#eceeea] px-5 py-3 text-left last:border-b-0 hover:bg-[#fafbf9]">
              <span className="min-w-[160px] flex-1">
                <span className="block font-semibold">{w.name}</span>
                <span className="block text-sm text-muted">{w.phone} · sent at {fmtTime(w.submitted_at)}{w.preferred_plan ? ` · wants ${w.preferred_plan}` : ""}</span>
              </span>
              <span className="font-semibold text-plate-blue">Check and approve</span>
            </button>
          ))}
        </Panel>
      )}

      {data.blocked_punches_today.length > 0 && (
        <div className="rounded-xl border border-[#efc3c9] bg-plate-red-soft px-4 py-3 text-[#a51f30]">
          <span className="font-semibold">Tried to enter with an expired plan today: </span>
          {data.blocked_punches_today.map((b, i) => (
            <span key={b.member_id}>{i ? ", " : ""}<Link to={`/members/${b.member_id}`} className="font-semibold text-[#a51f30] underline">{b.name}</Link> at {fmtTime(b.at)}</span>
          ))}
        </div>
      )}

      <div className="grid grid-cols-2 overflow-hidden rounded-xl border border-line bg-white lg:grid-cols-4">
        {figures.map((f, i) => (
          <div key={f.l} className={`px-5 py-4 ${i % 2 ? "" : "border-r"} ${i < 2 ? "border-b lg:border-b-0" : ""} border-[#eceeea] lg:border-r lg:last:border-r-0`}>
            <div className="h-display tabular text-[32px] font-semibold leading-tight">{f.v}</div>
            <div className="text-sm text-muted">{f.l}</div>
          </div>
        ))}
      </div>

      <div className="grid items-start gap-6 lg:grid-cols-2">
        <Panel title="Payments to confirm" aside={pending?.length ? `${pending.length} waiting` : undefined} pad={false}>
          {!pending?.length ? <Empty>Nothing to confirm. When a member pays by UPI from their phone, it shows up here.</Empty> : <>
            <p className="border-b border-[#eceeea] bg-[#fafbf9] px-5 py-2.5 text-[13px] text-muted">Open the bank app, find the UTR number, then tap Confirm.</p>
            {pending.map((p) => (
              <div key={p.id} className="border-b border-[#eceeea] px-5 py-4 last:border-b-0">
                <div className="flex items-baseline justify-between gap-3">
                  <div className="font-semibold">{p.member_name}</div>
                  <div className="h-display tabular text-[26px] font-semibold leading-none">{inr(p.amount)}</div>
                </div>
                <div className="text-sm text-muted">{p.plan_name} plan{p.discount ? `, ${p.discount_note}` : ""}</div>
                <div className="tabular mt-0.5 text-sm">UTR <span className="font-semibold tracking-wide">{p.utr}</span></div>
                <div className="mt-3 flex gap-2">
                  <Button size="sm" busy={busyId === p.id} onClick={() => act(p, true)} className="flex-1 sm:flex-none">Money received, confirm</Button>
                  <Button size="sm" variant="red" disabled={busyId === p.id} onClick={() => act(p, false)}>Not received</Button>
                </div>
              </div>
            ))}
          </>}
        </Panel>

        <Panel title="Renewals due" aside="Ending soon and lapsed" pad={false}>
          {!due.length ? <Empty>Nobody is due right now.</Empty> : due.map((m) => (
            <div key={m.id} className="flex items-center gap-3 border-b border-[#eceeea] px-5 py-3 last:border-b-0">
              <PlateDot status={m.status} size={14} />
              <Link to={`/members/${m.id}`} className="min-w-0 flex-1 text-ink hover:text-ink">
                <span className="block font-semibold">{m.name}</span>
                <span className={`block text-sm ${m.status === "expired" ? "text-[#a51f30]" : "text-muted"}`}>{statusText(m)}</span>
              </Link>
              <a className="inline-flex min-h-[34px] items-center gap-1.5 rounded-md border border-[#cfd3ce] bg-white px-3 text-sm font-semibold text-ink hover:border-ink hover:text-ink"
                href={whatsappLink(m.phone, reminderText(m, data.gym_name))} target="_blank" rel="noopener">Remind<span className="max-sm:hidden">on WhatsApp</span></a>
            </div>
          ))}
        </Panel>
      </div>

      {data.running_offers.length > 0 && (
        <p className="text-sm text-muted">
          <span className="font-semibold text-[#14663b]">Offers running: </span>
          {data.running_offers.map((o) => `${o.name}${o.code ? ` (code ${o.code})` : ""} till ${fmtDate(o.ends_on)}`).join(" · ")}
        </p>
      )}

      <details className="group rounded-xl border border-line bg-white">
        <summary className="flex cursor-pointer list-none items-center justify-between px-5 py-4">
          <span className="h-display text-2xl font-semibold">{data.revenue_by_month ? "Money and visits, by month" : "Visits, last 14 days"}</span>
          <span className="text-sm font-semibold text-plate-blue group-open:hidden">Show</span>
          <span className="hidden text-sm font-semibold text-plate-blue group-open:inline">Hide</span>
        </summary>
        <div className="grid gap-8 border-t border-[#eceeea] p-5 lg:grid-cols-2">
          {data.revenue_by_month && (
            <div>
              <div className="mb-3 text-sm font-semibold text-muted">Collected each month</div>
              <div className="flex h-[160px] items-end gap-3.5">
                {data.revenue_by_month.map((r, i, a) => (
                  <div key={r.month} className="flex h-full flex-1 flex-col items-center justify-end gap-1.5">
                    <span className="tabular text-[13px] text-muted">{r.amount >= 1000 ? (r.amount / 1000).toFixed(1) + "k" : r.amount}</span>
                    <div className="w-full max-w-[46px] rounded-t" title={inr(r.amount)}
                      style={{ height: Math.max(2, (r.amount / revMax) * 110), background: i === a.length - 1 ? "#22679a" : "#bcd6ea" }} />
                    <span className="text-[13px] text-muted">{r.month.split(" ")[0]}</span>
                  </div>
                ))}
              </div>
            </div>
          )}
          <div>
            <div className="mb-3 text-sm font-semibold text-muted">Check-ins, last 14 days</div>
            <div className="flex h-[160px] items-end gap-1.5">
              {data.attendance_14d.map((r, i, a) => (
                <div key={r.day} className="flex h-full flex-1 flex-col items-center justify-end gap-1.5">
                  <div className="w-full rounded-t-[3px]" title={`${fmtDate(r.day)}: ${r.count}`}
                    style={{ height: Math.max(2, (r.count / visMax) * 125), background: i === a.length - 1 ? "#1b8a4f" : "#c5dfd0" }} />
                  <span className="text-xs text-muted">{new Date(r.day + "T00:00:00").toLocaleDateString("en-IN", { weekday: "narrow" })}</span>
                </div>
              ))}
            </div>
          </div>
        </div>
      </details>

      {adding !== false && <AddMemberSheet requestId={adding === true ? undefined : adding}
        onClose={(changed) => { setAdding(false); if (changed) reload(); }} />}
    </div>
  );
}
