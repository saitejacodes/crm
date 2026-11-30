import { useState } from "react";
import { Link } from "react-router-dom";
import { api, downloadFile, fmtDate, inr, type Payment } from "../api";
import { useAuth } from "../auth";
import { useApi } from "../hooks";
import { Button, Empty, PageTitle, Segmented, Spinner, useToast } from "../ui";

type Tab = "pending" | "verified" | "rejected";

export default function Payments() {
  const { user } = useAuth();
  const toast = useToast();
  const [tab, setTab] = useState<Tab>("pending");
  const { data, error, reload } = useApi<Payment[]>(`/api/payments?status=${tab}`);
  const [busy, setBusy] = useState<number | null>(null);

  async function act(p: Payment, ok: boolean) {
    setBusy(p.id);
    try {
      await api(`/api/payments/${p.id}/${ok ? "verify" : "reject"}`, { method: "POST", body: ok ? undefined : { note: "Payment not received" } });
      toast(ok ? `Confirmed. ${p.member_name}'s membership is updated.` : "Marked as not received.");
      reload();
    } catch (e) { toast((e as Error).message); } finally { setBusy(null); }
  }

  const total = (data ?? []).reduce((a, p) => a + p.amount, 0);

  return (
    <div>
      <PageTitle>Payments</PageTitle>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <Segmented label="Payment status" value={tab} onChange={setTab}
          options={[{ value: "pending", label: "To confirm" }, { value: "verified", label: "Confirmed" }, { value: "rejected", label: "Not received" }]} />
        {tab === "verified" && data && (
          <div className="flex flex-wrap items-center gap-3">
            <span className="text-sm text-muted">{data.length} payments, total {inr(total)}</span>
            {user?.role === "owner" && (
              <Button size="sm" variant="line" onClick={() => downloadFile("/api/payments/export.csv", "payments.csv").catch((e) => toast(e.message))}>
                Download for Excel
              </Button>
            )}
          </div>
        )}
      </div>
      {tab === "pending" && (
        <p className="mb-4 max-w-[70ch] text-sm text-muted">
          Open the bank app, find the UTR number, then tap Confirm. The plan and fingerprint access update straight away.
        </p>
      )}
      {!data ? <Spinner error={error} retry={reload} /> : (<>
        {/* phone: one card per payment, buttons always in view */}
        <div className="overflow-hidden rounded-xl border border-line bg-white md:hidden">
          {data.map((p) => (
            <div key={p.id} className="border-b border-[#eceeea] px-4 py-3.5 last:border-b-0">
              <div className="flex items-baseline justify-between gap-3">
                <Link to={`/members/${p.member_id}`} className="font-semibold text-ink">{p.member_name}</Link>
                <span className="h-display tabular text-[24px] font-semibold leading-none">{inr(p.amount)}</span>
              </div>
              <div className="text-sm text-muted">
                {p.plan_name} plan, {p.method === "upi" ? "UPI" : "cash"}, {fmtDate(p.verified_at ?? p.created_at)}
                {p.discount > 0 && <span className="text-plate-green">, {p.discount_note}</span>}
              </div>
              {(p.utr || p.receipt_no) && (
                <div className="tabular mt-0.5 text-sm">
                  {p.utr && <>UTR <span className="font-semibold tracking-wide">{p.utr}</span></>}
                  {p.receipt_no && <span className="text-muted">{p.utr ? " · " : ""}{p.receipt_no}</span>}
                </div>
              )}
              {p.status === "rejected" && p.note && <div className="text-sm text-[#a51f30]">{p.note}</div>}
              {p.status === "pending" && (
                <div className="mt-3 flex gap-2">
                  <Button size="sm" busy={busy === p.id} onClick={() => act(p, true)} className="flex-1">Money received, confirm</Button>
                  <Button size="sm" variant="red" disabled={busy === p.id} onClick={() => act(p, false)}>Not received</Button>
                </div>
              )}
            </div>
          ))}
          {!data.length && <Empty>{tab === "pending" ? "All caught up. Nothing waiting for you." : "Nothing here yet."}</Empty>}
        </div>

        <div className="hidden overflow-x-auto rounded-[10px] border border-line bg-white md:block">
          <table className="w-full min-w-[720px] border-collapse text-[15px]">
            <thead>
              <tr className="text-left text-sm text-muted">
                <th className="px-5 py-3 font-medium">Member</th><th className="p-3 font-medium">Plan</th>
                <th className="p-3 font-medium">Amount</th><th className="p-3 font-medium">Paid by</th>
                <th className="p-3 font-medium">UTR / receipt</th><th className="p-3 font-medium">Date</th><th className="px-5 py-3" />
              </tr>
            </thead>
            <tbody>
              {data.map((p) => (
                <tr key={p.id} className="border-t border-[#eceeea] hover:bg-[#fafbf9]">
                  <td className="px-5 py-3">
                    <Link to={`/members/${p.member_id}`} className="font-semibold text-ink hover:text-plate-blue">{p.member_name}</Link>
                    <div className="text-[13px] text-muted">{p.member_code}</div>
                  </td>
                  <td className="p-3">{p.plan_name}</td>
                  <td className="p-3">
                    <span className="tabular font-semibold">{inr(p.amount)}</span>
                    {p.discount > 0 && <div className="text-[13px] text-plate-green">{p.discount_note}, {inr(p.discount)} off</div>}
                  </td>
                  <td className="p-3">{p.method === "upi" ? "UPI" : "Cash"}</td>
                  <td className="tabular p-3 text-muted">{[p.receipt_no, p.utr].filter(Boolean).join(", ") || "—"}{p.status === "rejected" && p.note ? ` (${p.note})` : ""}</td>
                  <td className="p-3 text-muted">{fmtDate(p.verified_at ?? p.created_at)}</td>
                  <td className="whitespace-nowrap px-5 py-3 text-right">
                    {p.status === "pending" && (<>
                      <Button size="sm" variant="red" disabled={busy === p.id} onClick={() => act(p, false)}>Not received</Button>{" "}
                      <Button size="sm" busy={busy === p.id} onClick={() => act(p, true)}>Confirm</Button>
                    </>)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {!data.length && <Empty>{tab === "pending" ? "All caught up. Nothing waiting for you." : "Nothing here yet."}</Empty>}
        </div>
      </>)}
    </div>
  );
}
