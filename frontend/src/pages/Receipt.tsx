import { Link, useNavigate, useParams } from "react-router-dom";
import { fmtDate, fmtTime, inr, type Receipt as R } from "../api";
import WhatsAppButton from "../components/RemindButton";
import { useApi } from "../hooks";
import { Button, Spinner, useDocTitle } from "../ui";

/** One receipt on its own page: fits a phone, prints on A4 or saves as a PDF from the print dialog. */
export default function Receipt() {
  const { no = "" } = useParams();
  const nav = useNavigate();
  const { data: r, error, reload } = useApi<R>(`/api/payments/receipt/${encodeURIComponent(no)}`);
  useDocTitle(r ? `Receipt ${r.receipt_no}` : "Receipt");
  if (!r) return <div className="p-6"><Spinner error={error} retry={reload} /></div>;
  const voided = r.status === "void";
  const rows: [string, string][] = [
    ["Member", `${r.member_name} (${r.member_code})`],
    ["Plan", r.plan_name ?? "—"],
    ["Period", r.period_start ? `${fmtDate(r.period_start)} to ${fmtDate(r.period_end)}` : "—"],
    ...(r.discount ? [
      ["Plan price", inr(r.list_price ?? r.amount + r.discount)],
      [r.offer_name ? `Offer: ${r.offer_name}` : `Discount${r.custom_reason ? `: ${r.custom_reason}` : ""}`, `− ${inr(r.discount)}`],
    ] as [string, string][] : []),
    ["Paid by", r.method === "upi" ? `UPI${r.utr ? `, ${r.utr}` : ""}` : "Cash"],
    ["Date", r.paid_at ? `${fmtDate(r.paid_at)}, ${fmtTime(r.paid_at)}` : "—"],
  ];
  return (
    <div className="min-h-dvh bg-chalk px-4 py-6 print:bg-white print:p-0">
      <div data-noprint className="mx-auto mb-4 flex max-w-[420px] gap-2">
        <Button variant="ghost" onClick={() => (history.length > 1 ? nav(-1) : nav("/payments"))}>Back</Button>
        <Button className="flex-1" onClick={() => window.print()}>Print / Save as PDF</Button>
      </div>
      {!voided && (
        <div data-noprint className="mx-auto mb-4 max-w-[420px]">
          <WhatsAppButton query={`kind=receipt&receipt_no=${encodeURIComponent(r.receipt_no)}`} extra={{ receipt_no: r.receipt_no }}
            label="Share on WhatsApp" className="w-full" />
        </div>
      )}
      <article className="mx-auto max-w-[420px] rounded-xl border border-line bg-white p-6 print:border-0">
        {voided && (
          <p role="alert" className="mb-4 rounded-md bg-[#fbe9eb] px-3 py-2 text-center font-semibold text-[#a51f30]">
            CANCELLED, recorded by mistake{r.void_reason ? `: ${r.void_reason}` : ""}
          </p>
        )}
        <header className="flex items-center gap-3 border-b border-line pb-4">
          <img src="/logo.png" alt="" width={44} height={44} className="h-11 w-11 rounded-full object-contain" />
          <div className="min-w-0">
            <h1 className="h-display text-[22px] font-bold leading-tight">{r.gym_name}</h1>
            {r.gym_address && <p className="text-[13px] text-muted">{r.gym_address}</p>}
            {r.gym_phone && <p className="tabular text-[13px] text-muted">{r.gym_phone}</p>}
          </div>
        </header>
        <div className="flex items-baseline justify-between py-4">
          <span className="text-muted">Receipt</span>
          <span className="tabular font-semibold">{r.receipt_no}</span>
        </div>
        <dl className="space-y-2.5">
          {rows.map(([k, v]) => (
            <div key={k} className="flex justify-between gap-4">
              <dt className="text-muted">{k}</dt><dd className="tabular text-right">{v}</dd>
            </div>
          ))}
        </dl>
        <div className={`mt-4 flex items-baseline justify-between border-t border-line pt-4 ${voided ? "line-through" : ""}`}>
          <span className="font-semibold">Amount received</span>
          <span className="h-display tabular text-[30px] font-bold">{inr(r.amount)}</span>
        </div>
      </article>
      <p data-noprint className="mt-4 text-center text-sm"><Link to="/payments">All payments</Link></p>
    </div>
  );
}
