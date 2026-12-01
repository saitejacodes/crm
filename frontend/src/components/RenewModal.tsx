import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { addDaysISO, api, fmtDate, inr, type Member, type Payment, type Quote } from "../api";
import { useAuth } from "../auth";
import WhatsAppButton from "./RemindButton";
import { useApi } from "../hooks";
import { Button, ErrorText, Field, Modal, Segmented } from "../ui";

/** Renew or add a plan, paid at the desk. Every date shown here comes from the server. */
export default function RenewModal({ member, onClose, onDone }: { member: Member; onClose: () => void; onDone: (msg: string) => void }) {
  const { user } = useAuth();
  const isOwner = user?.role === "owner";
  const lapsed = !!member.end_date && member.status === "expired";
  const [fromOld, setFromOld] = useState<"today" | "old">("today");
  const [code, setCode] = useState("");
  const [applied, setApplied] = useState("");
  const [quotes, setQuotes] = useState<Quote[] | null>(null);
  const [planId, setPlanId] = useState<number | null>(null);
  const [method, setMethod] = useState<"cash" | "upi">("cash");
  const [utr, setUtr] = useState("");
  const [custom, setCustom] = useState(false);
  const [amount, setAmount] = useState("");
  const [reason, setReason] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState<Payment | null>(null);
  const { data: history } = useApi<Payment[]>(`/api/members/${member.id}/payments`);
  const waiting = history?.find((p) => p.status === "pending");

  useEffect(() => {
    let live = true;
    setQuotes(null); // never show the old dates while the new ones load
    const qs = `/api/quotes?member_id=${member.id}${applied ? `&code=${encodeURIComponent(applied)}` : ""}${fromOld === "old" ? "&from_old_end=true" : ""}`;
    api<Quote[]>(qs)
      .then((q) => { if (live) { setQuotes(q); setErr(""); setPlanId((p) => p ?? q[0]?.plan_id ?? null); } })
      .catch((e) => { if (live) setErr(e.message); });
    return () => { live = false; };
  }, [member.id, applied, fromOld]);

  const q = quotes?.find((x) => x.plan_id === planId);
  const finalPrice = custom && amount !== "" ? Number(amount) : q?.price ?? 0;
  const needReason = custom && reason.trim().length < 3;
  const first = member.name.split(" ")[0];

  async function save() {
    if (!q) return;
    setErr(""); setBusy(true);
    try {
      setSaved(await api<Payment>(`/api/members/${member.id}/payments`, {
        body: {
          plan_id: q.plan_id, method, utr: method === "upi" && utr ? utr : null, code: applied || null,
          from_old_end: fromOld === "old",
          ...(custom ? { amount: Number(amount), discount_reason: reason.trim() } : {}),
        },
      }));
    } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  }

  if (saved) return (
    <Modal title="Payment saved" onClose={() => onDone(`${first} is paid till ${fmtDate(saved.period_end)}.`)}>
      <div className="space-y-4 text-center">
        <p className="text-lg"><strong>{first} is paid till {fmtDate(saved.period_end)}</strong></p>
        <p className="tabular text-muted">{inr(saved.amount)} {saved.method === "upi" ? "UPI" : "cash"} · Receipt {saved.receipt_no}</p>
        <div className="grid grid-cols-2 gap-2">
          {saved.receipt_no && <WhatsAppButton query={`kind=receipt&receipt_no=${encodeURIComponent(saved.receipt_no)}`}
            extra={{ receipt_no: saved.receipt_no }} label="Send receipt on WhatsApp" className="col-span-2 min-h-[48px]" />}
          <Link to={`/receipts/${saved.receipt_no}`} className="inline-flex min-h-[48px] items-center justify-center rounded-md border border-[#cfd3ce] bg-white px-4 font-semibold text-ink hover:border-ink">Open receipt</Link>
          <Button className="min-h-[48px]" onClick={() => onDone(`${first} is paid till ${fmtDate(saved.period_end)}.`)}>Done</Button>
        </div>
      </div>
    </Modal>
  );

  const sub = member.status === "active" || member.status === "expiring"
    ? `Adds after the current end date, ${fmtDate(member.end_date)}, so no days are lost.`
    : lapsed ? `Their plan ended on ${fmtDate(member.end_date)}.` : "Starts today.";
  return (
    <Modal title={`Renew ${member.name}`} onClose={onClose} sub={sub}>
      <div className="space-y-4">
        {waiting && (
          <p role="alert" className="rounded-md bg-plate-yellow-soft px-3 py-2.5 text-sm text-[#6b5100]">
            {first} already paid {inr(waiting.amount)} by UPI (UTR {waiting.utr}). Confirm or reject it
            in <Link to="/payments" className="font-semibold text-[#6b5100] underline">Payments</Link> first, so they don't get two plans.
          </p>
        )}
        {lapsed && isOwner && (
          <Segmented label="Count from" value={fromOld} onChange={setFromOld}
            options={[{ value: "today", label: "Start today" }, { value: "old", label: `Continue from ${fmtDate(addDaysISO(member.end_date!, 1), true)}` }]} />
        )}
        <div role="radiogroup" aria-label="Plan" className="grid grid-cols-2 gap-2">
          {quotes?.map((x) => {
            const on = x.plan_id === planId;
            return (
              <button key={x.plan_id} type="button" role="radio" aria-checked={on} disabled={!x.end_date} onClick={() => setPlanId(x.plan_id)}
                className={`min-h-[64px] rounded-lg border-2 px-3.5 py-2.5 text-left disabled:opacity-50 ${on ? "border-plate-blue bg-plate-blue-soft" : "border-line bg-white hover:border-[#b7bdb9]"}`}>
                <span className="block font-semibold">{x.plan_name}</span>
                <span className="tabular block text-sm">
                  {x.discount ? <><s className="text-muted">{inr(x.list_price)}</s> <span className="font-semibold text-plate-green">{inr(x.price)}</span></> : inr(x.price)}
                </span>
                <span className="block text-[13px] text-muted">{x.end_date ? `till ${fmtDate(x.end_date, true)}` : "already over"}</span>
              </button>
            );
          })}
        </div>
        {q?.offer_name && !custom && <p className="rounded-md bg-plate-green-soft px-3 py-2 text-sm text-[#14663b]">{q.offer_name}: {inr(q.discount)} off</p>}

        <Segmented label="Paid by" value={method} onChange={setMethod}
          options={[{ value: "cash", label: "Cash" }, { value: "upi", label: "UPI at desk" }]} />
        {method === "upi" && <Field label="Transaction ID (optional)"><input className="input tabular" value={utr} onChange={(e) => setUtr(e.target.value.replace(/[^A-Za-z0-9]/g, "").slice(0, 30))} /></Field>}

        <details className="rounded-lg border border-line" open={!!applied || custom}>
          <summary className="flex min-h-[44px] cursor-pointer items-center px-3.5 text-sm font-semibold text-muted">{isOwner ? "Offer code or different price" : "Have an offer code?"}</summary>
          <div className="space-y-3 px-3.5 pb-3.5">
            <div className="flex gap-2">
              <input className="input" placeholder="Offer code" value={code} onChange={(e) => setCode(e.target.value.toUpperCase())} />
              <Button variant="line" onClick={() => setApplied(code.trim())} disabled={!code.trim() || code.trim() === applied}>Apply</Button>
            </div>
            {isOwner && (<>
              <label className="flex min-h-[44px] items-center gap-3 text-sm font-medium">
                <input type="checkbox" className="h-5 w-5" checked={custom} onChange={(e) => { setCustom(e.target.checked); setAmount(String(q?.price ?? "")); }} />
                Different price (owner only)
              </label>
              {custom && (
                <div className="grid grid-cols-[110px_1fr] gap-2">
                  <Field label="Amount, ₹"><input className="input tabular" inputMode="numeric" value={amount} onChange={(e) => setAmount(e.target.value.replace(/\D/g, "").slice(0, 6))} /></Field>
                  <Field label="Why (needed)"><input className="input" value={reason} maxLength={120} onChange={(e) => setReason(e.target.value)} placeholder="e.g. couple membership" /></Field>
                </div>
              )}
            </>)}
          </div>
        </details>

        <div className="flex items-baseline justify-between gap-3 rounded-lg bg-chalk px-4 py-3">
          <span>Valid till <strong>{fmtDate(q?.end_date)}</strong></span>
          <span className="h-display tabular text-2xl font-bold">{inr(finalPrice)}</span>
        </div>
        <ErrorText>{err}</ErrorText>
        <Button size="lg" onClick={save} busy={busy} disabled={!q?.end_date || !!waiting || (custom && amount === "") || needReason}>
          Save, {inr(finalPrice)} received
        </Button>
      </div>
    </Modal>
  );
}
