import { useState } from "react";
import { Link } from "react-router-dom";
import { addDaysISO, api, downloadFile, fmtDate, fmtTime, inr, todayISO, type Payment, type PaymentSummary } from "../api";
import { useAuth } from "../auth";
import { useApi } from "../hooks";
import { Button, Empty, Field, PageTitle, Segmented, Spinner, useToast } from "../ui";

type Range = "today" | "week" | "month" | "pick";
type Method = "" | "upi" | "cash";

/** Gym-local [start, end] of a range. The week starts on Monday. */
function bounds(r: Range, pick: { start: string; end: string }) {
  const t = todayISO();
  if (r === "today") return { start: t, end: t };
  if (r === "week") return { start: addDaysISO(t, -((new Date(t + "T00:00:00Z").getUTCDay() + 6) % 7)), end: t };
  if (r === "month") return { start: t.slice(0, 8) + "01", end: t };
  return pick;
}

export default function Payments() {
  const { user } = useAuth();
  const owner = user?.role === "owner";
  const toast = useToast();
  const [range, setRange] = useState<Range>("today");
  const [pick, setPick] = useState({ start: todayISO(), end: todayISO() });
  const [method, setMethod] = useState<Method>("");
  const [confirming, setConfirming] = useState(false);
  const b = bounds(range, pick);
  const qs = `start=${b.start}&end=${b.end}${method ? `&method=${method}` : ""}`;
  const { data, error, reload } = useApi<Payment[]>(`/api/payments?status=verified,void&${qs}&limit=1000`);
  const { data: sum, reload: reloadSum } = useApi<PaymentSummary>(owner ? `/api/payments/summary?${qs}` : null);
  // members paying by UPI in the app: only shown when something is waiting
  const { data: pending, reload: reloadPending } = useApi<Payment[]>("/api/payments?status=pending&limit=100");

  const name = (ext: string) => `payments_${b.start}_to_${b.end}.${ext}`;
  const download = (ext: "csv" | "xlsx") =>
    downloadFile(`/api/payments/export.${ext}?${qs}`, name(ext)).catch((e) => toast(e.message));

  return (
    <div>
      <PageTitle>Payments</PageTitle>
      {!!pending?.length && (
        <button onClick={() => setConfirming(!confirming)} aria-expanded={confirming}
          className="mb-4 flex min-h-[48px] w-full items-center justify-between rounded-lg bg-plate-yellow-soft px-4 font-semibold text-[#6b5100]">
          <span>{pending.length} UPI payment{pending.length > 1 ? "s" : ""} to confirm</span><span aria-hidden>{confirming ? "▴" : "▾"}</span>
        </button>
      )}
      {confirming && !!pending?.length && <ToConfirm list={pending} onChanged={() => { reloadPending(); reload(); reloadSum(); }} />}

      <div className="mb-3 space-y-2">
        <Segmented label="When" value={range} onChange={setRange}
          options={[{ value: "today", label: "Today" }, { value: "week", label: "This week" }, { value: "month", label: "This month" }, { value: "pick", label: "Dates" }]} />
        {range === "pick" && (
          <div className="grid max-w-[420px] grid-cols-2 gap-2">
            <Field label="From"><input className="input" type="date" value={pick.start} max={pick.end} onChange={(e) => setPick({ ...pick, start: e.target.value || pick.start })} /></Field>
            <Field label="To"><input className="input" type="date" value={pick.end} min={pick.start} max={todayISO()} onChange={(e) => setPick({ ...pick, end: e.target.value || pick.end })} /></Field>
          </div>
        )}
        <Segmented label="Paid by" value={method} onChange={setMethod}
          options={[{ value: "", label: "All" }, { value: "upi", label: "UPI" }, { value: "cash", label: "Cash" }]} />
      </div>

      {owner && sum && (
        <section aria-label="Totals" className="mb-4 space-y-2">
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
            {([["Total", sum.total], ["UPI", sum.upi], ["Cash", sum.cash], ["Discounts given", sum.discounts]] as const).map(([l, v]) => (
              <div key={l} className="rounded-lg border border-line bg-white px-4 py-3">
                <div className="text-[13px] text-muted">{l}</div>
                <div className="h-display tabular text-[26px] font-semibold leading-tight">{inr(v)}</div>
              </div>
            ))}
          </div>
          <p className="tabular text-sm"><strong>Cash in hand today {inr(sum.cash_today)}</strong> <span className="text-muted">· {sum.count} payment{sum.count === 1 ? "" : "s"} in this range</span></p>
          <div className="flex flex-wrap items-center gap-3">
            <Button variant="line" onClick={() => download("xlsx")}>Download for Excel</Button>
            <button className="min-h-[44px] px-2 text-sm font-semibold text-plate-blue underline" onClick={() => download("csv")}>CSV</button>
          </div>
        </section>
      )}

      {!data ? <Spinner error={error} retry={reload} /> : (
        <div className="overflow-hidden rounded-xl border border-line bg-white">
          {data.map((p) => {
            const voided = p.status === "void";
            return (
              <div key={p.id} className={`border-b border-[#eceeea] px-4 py-3.5 last:border-b-0 ${voided ? "bg-[#fbf6f6]" : ""}`}>
                <div className="flex items-baseline justify-between gap-3">
                  <Link to={`/members/${p.member_id}`} className="min-w-0 truncate font-semibold text-ink">{p.member_name}</Link>
                  <span className={`h-display tabular text-[24px] font-semibold leading-none ${voided ? "text-muted line-through" : ""}`}>{inr(p.amount)}</span>
                </div>
                <div className="text-sm text-muted">
                  {p.plan_name} · {p.method === "upi" ? "UPI" : "Cash"} · {fmtDate(p.verified_at ?? p.created_at, true)}, {fmtTime(p.verified_at ?? p.created_at!)}
                  {p.discount > 0 && <span className="text-plate-green"> · {p.discount_note}, {inr(p.discount)} off</span>}
                </div>
                {voided && <div className="text-sm font-semibold text-[#a51f30]">Recorded by mistake: {p.void_reason}</div>}
                <div className="tabular mt-0.5 flex flex-wrap items-center gap-x-3 text-sm">
                  {p.utr && <span>UTR <span className="font-semibold tracking-wide">{p.utr}</span></span>}
                  {p.receipt_no && <Link to={`/receipts/${p.receipt_no}`} className="inline-flex min-h-[36px] items-center font-semibold text-plate-blue pointer-coarse:min-h-[44px]">Receipt {p.receipt_no}</Link>}
                </div>
              </div>
            );
          })}
          {!data.length && <Empty>No payments in these dates.</Empty>}
        </div>
      )}
    </div>
  );
}

function ToConfirm({ list, onChanged }: { list: Payment[]; onChanged: () => void }) {
  const toast = useToast();
  const [busy, setBusy] = useState<number | null>(null);
  async function act(p: Payment, ok: boolean) {
    setBusy(p.id);
    try {
      await api(`/api/payments/${p.id}/${ok ? "verify" : "reject"}`, { method: "POST", body: ok ? undefined : { note: "Payment not received" } });
      toast(ok ? `Confirmed. ${p.member_name}'s plan is updated.` : "Marked as not received.");
      onChanged();
    } catch (e) { toast((e as Error).message); } finally { setBusy(null); }
  }
  return (
    <div className="mb-5 overflow-hidden rounded-xl border border-line bg-white">
      <p className="px-4 pt-3 text-sm text-muted">Open the bank app, find the UTR number, then confirm.</p>
      {list.map((p) => (
        <div key={p.id} className="border-b border-[#eceeea] px-4 py-3.5 last:border-b-0">
          <div className="flex items-baseline justify-between gap-3">
            <span className="font-semibold">{p.member_name}</span>
            <span className="h-display tabular text-[22px] font-semibold">{inr(p.amount)}</span>
          </div>
          <div className="tabular text-sm">{p.plan_name} · UTR <span className="font-semibold tracking-wide">{p.utr}</span></div>
          <div className="mt-3 flex gap-2">
            <Button size="sm" busy={busy === p.id} onClick={() => act(p, true)} className="flex-1">Money received, confirm</Button>
            <Button size="sm" variant="red" disabled={busy === p.id} onClick={() => act(p, false)}>Not received</Button>
          </div>
        </div>
      ))}
    </div>
  );
}
