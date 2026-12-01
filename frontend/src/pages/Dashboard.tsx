import { useState } from "react";
import { Link } from "react-router-dom";
import { api, fmtDate, fmtTime, GYM_TZ, gymHour, inr, todayISO, type Member, type Payment, type RenewRow } from "../api";
import { useAuth } from "../auth";
import AddMemberSheet from "../components/AddMemberSheet";
import MemberPicker from "../components/MemberPicker";
import ReminderRound from "../components/ReminderRound";
import WhatsAppButton, { remindedText } from "../components/RemindButton";
import RenewModal from "../components/RenewModal";
import { useApi } from "../hooks";
import { InstallHint } from "../pwa";
import { Button, Empty, Panel, PlateDot, Spinner, statusText, useToast } from "../ui";

interface Dash {
  gym_name: string; alert_days: number; total_members: number; checkins_today: number; pending_payments: number;
  new_this_month: number;
  counts: Record<"active" | "expiring" | "expired" | "new" | "expired_30d", number>;
  renew_soon: RenewRow[]; renew_soon_total: number; reminders_due: number;
  waiting_approval: { id: number; name: string; phone: string; submitted_at: string; preferred_plan: string | null }[];
  revenue_by_month?: { month: string; amount: number }[]; revenue_this_month?: number; revenue_today?: number;
  attendance_14d: { day: string; count: number }[];
  blocked_punches_today: { member_id: number; name: string; code: string; phone: string; at: string }[];
  running_offers: { id: number; name: string; ends_on: string; code: string | null }[];
  machine: { sync_mode: "off" | "add_only" | "full"; has_device: boolean; last_seen: string | null; offline: boolean };
}

function greeting() {
  const h = gymHour();
  return h < 12 ? "Good morning" : h < 17 ? "Good afternoon" : "Good evening";
}

/** "10:42 am" today, "30 Nov, 10:42 am" on another day. */
function since(at: string) {
  const day = new Intl.DateTimeFormat("en-CA", { timeZone: GYM_TZ }).format(new Date(at));
  return day === todayISO() ? fmtTime(at) : `${fmtDate(at, true)}, ${fmtTime(at)}`;
}

export default function Dashboard() {
  const { user } = useAuth();
  const owner = user?.role === "owner";
  const toast = useToast();
  const [hide, setHide] = useState(() => { try { return localStorage.getItem("hide_reminded") === "1"; } catch { return false; } });
  const { data, error, reload: reloadDash, setData } = useApi<Dash>(`/api/dashboard${hide ? "?hide_reminded=true" : ""}`);
  const [round, setRound] = useState(false);
  const [remindedHere] = useState(() => new Set<number>());
  const reload = () => { remindedHere.clear(); reloadDash(); };
  // members paying UPI from their own phone: only fetched when the server says something waits
  const { data: pending, reload: reloadPending } = useApi<Payment[]>(data?.pending_payments ? "/api/payments?status=pending&limit=50" : null);
  const [adding, setAdding] = useState<true | number | false>(false); // true = new QR, number = a waiting form
  const [picking, setPicking] = useState(false);
  const [renewing, setRenewing] = useState<Member | null>(null);
  const [busyId, setBusyId] = useState<number | null>(null);
  const [moreBusy, setMoreBusy] = useState(false);

  async function act(p: Payment, ok: boolean) {
    setBusyId(p.id);
    try {
      await api(`/api/payments/${p.id}/${ok ? "verify" : "reject"}`, { body: ok ? undefined : { note: "Payment not received" }, method: "POST" });
      toast(ok ? `Confirmed. ${p.member_name}'s membership is updated.` : `Marked as not received. ${p.member_name} can pay again.`);
      reload(); reloadPending();
    } catch (e) { toast((e as Error).message); } finally { setBusyId(null); }
  }

  async function showMore() {
    if (!data) return;
    setMoreBusy(true);
    try {
      // with the box ticked, rows reminded on this screen have left the server's list but are still shown here
      const offset = data.renew_soon.filter((x) => !(hide && remindedHere.has(x.id))).length;
      const r = await api<{ items: RenewRow[]; total: number }>(`/api/dashboard/renew-soon?offset=${offset}&limit=20${hide ? "&hide_reminded=true" : ""}`);
      setData((d) => d && { ...d, renew_soon: [...d.renew_soon, ...r.items.filter((x) => !d.renew_soon.some((y) => y.id === x.id))], renew_soon_total: r.total });
    } catch (e) { toast((e as Error).message); } finally { setMoreBusy(false); }
  }

  function renewed(msg: string) {
    // the row leaves the list now; the full numbers come back from the server a moment later
    const id = renewing?.id;
    setData((d) => d && d.renew_soon.some((m) => m.id === id)
      ? { ...d, renew_soon: d.renew_soon.filter((m) => m.id !== id), renew_soon_total: Math.max(0, d.renew_soon_total - 1) } : d);
    setRenewing(null);
    toast(msg);
    reload();
  }

  if (!data) return <Spinner error={error} retry={reload} rows={5} />;
  const m = data.machine;
  const figures: { v: string | number; l: string; to: string }[] = [
    { v: data.counts.active + data.counts.expiring, l: "Active members", to: "/members?f=active" },
    { v: data.counts.expiring, l: `Ending in ${data.alert_days} days`, to: "/members?f=expiring" },
    { v: data.counts.expired_30d, l: "Ended in last 30 days", to: "/members?f=expired&within=30" },
    owner ? { v: inr(data.revenue_today ?? 0), l: "Collected today", to: "/payments" }
      : { v: data.checkins_today, l: "In the gym today", to: "/attendance" },
  ];
  const left = data.renew_soon_total - data.renew_soon.length;
  const revMax = Math.max(1, ...(data.revenue_by_month ?? []).map((r) => r.amount));
  const visMax = Math.max(1, ...data.attendance_14d.map((r) => r.count));

  return (
    <div className="space-y-5">
      <div>
        <div className="text-sm text-muted">{new Date().toLocaleDateString("en-IN", { weekday: "long", day: "numeric", month: "long", timeZone: GYM_TZ })}</div>
        <h1 className="h-display text-[32px] font-bold leading-[1.05] sm:text-[40px]">{greeting()}, {user?.name.split(" ")[0]}</h1>
      </div>

      {owner && m.has_device && !m.last_seen && (
        <Link to="/machine" className="block rounded-[10px] bg-plate-yellow-soft px-4 py-3 text-[#6b5100] hover:text-[#6b5100]">
          <span aria-hidden>⚠ </span>The fingerprint machine hasn't connected yet. <span className="font-semibold underline">Machine</span>
        </Link>
      )}
      {m.offline && m.last_seen && (
        <Link to={owner ? "/machine" : "/attendance"} className="block rounded-[10px] bg-plate-red-soft px-4 py-3 text-[#a51f30] hover:text-[#a51f30]">
          <span role="alert"><span aria-hidden>⚠ </span><strong>Fingerprint machine offline since {since(m.last_seen)}.</strong> Check its power and internet.</span>
        </Link>
      )}
      {owner && m.has_device && m.sync_mode !== "full" && (
        <Link to="/machine/go-live" className="block rounded-[10px] bg-plate-yellow-soft px-4 py-3 text-[#6b5100] hover:text-[#6b5100]">
          <span className="font-semibold">{m.sync_mode === "off" ? "The app is only reading the fingerprint machine." : "The app adds paid members to the machine, but removes nobody."}</span>{" "}
          People whose plan ended can still get in. <span className="font-semibold underline">Go-live checklist</span>
        </Link>
      )}
      {owner && <InstallHint />}

      <div className="grid gap-2 sm:grid-cols-2 sm:max-w-[560px]">
        <Button size="lg" onClick={() => setAdding(true)} className="w-full">+ Add member</Button>
        <Button variant="line" onClick={() => setPicking(true)} className="min-h-[52px] w-full">Renew a member</Button>
      </div>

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

      <div className="grid grid-cols-2 gap-2 lg:grid-cols-4">
        {figures.map((f) => (
          <Link key={f.l} to={f.to} aria-label={`${f.l}: ${f.v}. Show them.`}
            className="flex min-h-[88px] flex-col justify-between rounded-xl border border-line bg-white px-4 py-3 text-ink hover:border-[#b7bdb9] hover:text-ink">
            <span className="h-display tabular text-[30px] font-semibold leading-tight">{f.v}</span>
            <span className="flex items-center justify-between gap-2 text-sm text-muted">{f.l}<span aria-hidden className="text-lg leading-none">›</span></span>
          </Link>
        ))}
      </div>

      {data.blocked_punches_today.length > 0 && (
        <div className="rounded-xl border border-[#efc3c9] bg-plate-red-soft px-4 py-3 text-[#a51f30]">
          <span className="font-semibold">Tried to enter with an expired plan today: </span>
          {data.blocked_punches_today.map((b, i) => (
            <span key={b.member_id}>{i ? ", " : ""}<Link to={`/members/${b.member_id}`} className="font-semibold text-[#a51f30] underline">{b.name}</Link> at {fmtTime(b.at)}</span>
          ))}
        </div>
      )}

      {data.reminders_due > 0 && (
        <Button size="lg" variant="dark" onClick={() => setRound(true)} className="w-full sm:max-w-[560px]">
          Send today's reminders ({data.reminders_due})
        </Button>
      )}

      <Panel title="Renew soon" aside={`${data.renew_soon_total} ${data.renew_soon_total === 1 ? "person" : "people"}`} pad={false}>
        <label className="flex min-h-[48px] cursor-pointer items-center gap-3 border-b border-[#eceeea] bg-[#fafbf9] px-4 text-sm sm:px-5">
          <input type="checkbox" className="h-5 w-5" checked={hide}
            onChange={(e) => { remindedHere.clear(); setHide(e.target.checked); try { localStorage.setItem("hide_reminded", e.target.checked ? "1" : "0"); } catch { /* private mode */ } }} />
          Hide people reminded in the last 2 days
        </label>
        {!data.renew_soon.length ? <Empty>{hide ? "Everyone due was reminded in the last 2 days." : "Nobody is due right now."}</Empty> : <>
          {data.renew_soon.map((x) => (
            <div key={x.id} className="flex flex-wrap items-center gap-x-3 gap-y-2 border-b border-[#eceeea] px-4 py-3 last:border-b-0 sm:px-5">
              <PlateDot status={x.status} size={12} />
              <Link to={`/members/${x.id}`} className="min-w-0 flex-1 text-ink hover:text-ink">
                <span className="block truncate font-semibold">{x.name}</span>
                <span className={`block text-sm ${x.status === "expired" ? "text-[#a51f30]" : "text-muted"}`}>{x.plan ? `${x.plan} · ` : ""}{statusText(x)}</span>
                {(x.due_today || x.last_reminded_at) && (
                  <span className={`block text-[13px] ${x.due_today ? "font-semibold text-[#14663b]" : "text-muted"}`}>
                    {x.due_today ? "Reminder due today" : remindedText(x.last_reminded_at)}
                  </span>
                )}
              </Link>
              <span className="flex gap-2">
                <WhatsAppButton prepared={x.remind} label="Remind"
                  onOpened={() => { remindedHere.add(x.id); setData((d) => d && { ...d, reminders_due: d.reminders_due - (x.due_today ? 1 : 0),
                    renew_soon: d.renew_soon.map((y) => y.id === x.id ? { ...y, due_today: false, last_reminded_at: new Date().toISOString() } : y) }); }} />
                <Button size="sm" className="min-h-[44px]" onClick={() => setRenewing(x)}>Renew</Button>
              </span>
            </div>
          ))}
          {left > 0 && (
            <button onClick={showMore} disabled={moreBusy} className="min-h-[48px] w-full border-t border-[#eceeea] font-semibold text-plate-blue disabled:opacity-50">
              {moreBusy ? "Loading…" : `Show ${Math.min(20, left)} more`}
            </button>
          )}
        </>}
      </Panel>

      {!!pending?.length && <Panel title="Payments to confirm" aside={`${pending.length} waiting`} pad={false}>
        <>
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
        </>
      </Panel>}

      {data.running_offers.length > 0 && (
        <p className="text-sm text-muted">
          <span className="font-semibold text-[#14663b]">Offers running: </span>
          {data.running_offers.map((o) => `${o.name}${o.code ? ` (code ${o.code})` : ""} till ${fmtDate(o.ends_on)}`).join(" · ")}
        </p>
      )}

      <details className="group rounded-xl border border-line bg-white">
        <summary className="flex min-h-[56px] cursor-pointer list-none items-center justify-between px-5">
          <span className="h-display text-[22px] font-semibold">{data.revenue_by_month ? "Money and visits" : "Visits"}</span>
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
                    <div className="w-full max-w-[46px] rounded-t"
                      style={{ height: Math.max(2, (r.amount / revMax) * 110), background: i === a.length - 1 ? "#22679a" : "#bcd6ea" }} />
                    <span className="text-[13px] text-muted">{r.month.split(" ")[0]}</span>
                  </div>
                ))}
              </div>
              <p className="mt-3 text-[13px] text-muted">Only money taken in this app. Members brought in from the register are not counted.</p>
            </div>
          )}
          <div>
            <div className="mb-3 flex flex-wrap items-baseline justify-between gap-2">
              <span className="text-sm font-semibold text-muted">Check-ins, last 14 days · in the gym today: <span className="tabular text-ink">{data.checkins_today}</span></span>
              <Link to="/attendance" className="inline-flex min-h-[44px] items-center text-sm font-semibold">See today's check-ins</Link>
            </div>
            <div className="flex h-[160px] items-end gap-1">
              {data.attendance_14d.map((r, i, a) => (
                <div key={r.day} className="flex h-full min-w-0 flex-1 flex-col items-center justify-end gap-1">
                  <span className="tabular text-[11px] text-muted">{r.count || ""}</span>
                  <div className="w-full rounded-t-[3px]"
                    style={{ height: Math.max(2, (r.count / visMax) * 110), background: i === a.length - 1 ? "#1b8a4f" : "#c5dfd0" }} />
                  <span className="text-xs text-muted">{new Date(r.day + "T00:00:00").toLocaleDateString("en-IN", { weekday: "narrow" })}</span>
                </div>
              ))}
            </div>
          </div>
        </div>
      </details>

      {picking && <MemberPicker title="Renew a member" sub="Type 2 letters of the name, or the mobile, member ID or machine ID."
        minChars={2} hideLeft onClose={() => setPicking(false)} onPick={(x) => { setPicking(false); setRenewing(x); }} />}
      {round && <ReminderRound query="kind=reminders" title="Today's reminders"
        onClose={(changed) => { setRound(false); if (changed) reload(); }} />}
      {renewing && <RenewModal member={renewing} onClose={() => setRenewing(null)} onDone={renewed} />}
      {adding !== false && <AddMemberSheet requestId={adding === true ? undefined : adding}
        onClose={(changed) => { setAdding(false); if (changed) reload(); }} />}
    </div>
  );
}
