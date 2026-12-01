import { useState } from "react";
import { Link } from "react-router-dom";
import { api, fmtDate, fmtTime, type AuditEntry } from "../api";
import { useApi } from "../hooks";
import { Empty, PageTitle, Spinner, useToast } from "../ui";

const SAID: Record<string, string> = {
  payment_verify: "Confirmed a UPI payment",
  payment_reject: "Marked a UPI payment not received",
  payment_void: "Undid a payment recorded by mistake",
  custom_price: "Charged a different price",
  renew_from_old_end: "Renewed from the old end date",
  end_date_change: "Changed the paid-till date",
  member_left: "Marked as left",
  member_back: "Brought back",
  member_merge: "Merged two records",
  machine_id_change: "Gave a new machine ID",
  member_update: "Switched a member on or off",
  join_approve: "Approved a joining form",
  join_reject: "Rejected a joining form",
  join_cancel: "Cancelled a QR",
  import: "Brought in members from the register",
  import_update: "Updated a member from the register",
  machine_user_link: "Matched a machine user",
  machine_user_unlink: "Unmatched a machine user",
  machine_user_ignore: "Marked a machine user as not a member",
  sync_mode_change: "Changed what the app may do to the machine",
  machine_command_retry: "Sent a refused machine change again",
  machine_test_member: "Tested one member on the machine",
  plan_create: "Added a plan",
  plan_update: "Changed a plan",
  offer_create: "Added an offer",
  offer_update: "Changed an offer",
  settings_change: "Changed gym details",
  message_template_change: "Changed a WhatsApp message",
  message_settings_change: "Changed reminder settings",
  password_change: "Changed the password",
  logout_all: "Signed out all other devices",
  team_add: "Added to the team",
  team_password_reset: "Reset a team member's password",
  team_change: "Changed a team member",
  recovery_code_made: "Made a recovery code",
  password_recovered: "Set a new password with the recovery code",
  terms_change: "Changed the terms",
  plan_length_months: "Plan switched to calendar months",
};

const show = (v: unknown) => (v === null || v === undefined || v === "" ? "—" : typeof v === "object" ? JSON.stringify(v) : String(v));

/** Owner only: every change to money, dates, members and the machine. */
export default function ChangeHistory() {
  const toast = useToast();
  const { data, error, reload, setData } = useApi<{ items: AuditEntry[]; more: boolean }>("/api/audit?limit=50");
  const [busy, setBusy] = useState(false);

  async function older() {
    if (!data?.items.length) return;
    setBusy(true);
    try {
      const r = await api<{ items: AuditEntry[]; more: boolean }>(`/api/audit?limit=50&before_id=${data.items[data.items.length - 1].id}`);
      setData({ items: [...data.items, ...r.items], more: r.more });
    } catch (e) { toast((e as Error).message); } finally { setBusy(false); }
  }

  return (
    <div>
      <PageTitle>Change history</PageTitle>
      <p className="-mt-3 mb-4 text-muted">Every change to money, dates, members and the machine. Newest first.</p>
      {!data ? <Spinner error={error} retry={reload} /> : (
        <div className="overflow-hidden rounded-xl border border-line bg-white">
          {!data.items.length && <Empty>No changes yet.</Empty>}
          {data.items.map((r) => {
            const keys = [...new Set([...Object.keys(r.before ?? {}), ...Object.keys(r.after ?? {})])];
            return (
              <div key={r.id} className="border-b border-[#eceeea] px-4 py-3 last:border-b-0 sm:px-5">
                <div className="text-[13px] text-muted">{fmtDate(r.at, true)}, {fmtTime(r.at)} · {r.who}</div>
                <div className="font-semibold">
                  {SAID[r.action] ?? "Other change"}
                  {r.member && <> · <Link to={`/members/${r.member.id}`}>{r.member.name}</Link> <span className="font-normal text-muted">{r.member.code}</span></>}
                </div>
                {r.reason && <div className="text-sm">Why: {r.reason}</div>}
                {keys.length > 0 && (
                  <details className="mt-1 text-sm">
                    <summary className="inline-flex min-h-[44px] cursor-pointer items-center font-semibold text-plate-blue">Show what changed</summary>
                    <dl className="space-y-1 pb-2">
                      {keys.map((k) => (
                        <div key={k} className="break-words"><dt className="inline text-muted">{k.replace(/_/g, " ")}: </dt>
                          <dd className="tabular inline">{r.before && k in r.before ? `${show(r.before[k])} → ` : ""}{show(r.after?.[k])}</dd></div>
                      ))}
                    </dl>
                  </details>
                )}
              </div>
            );
          })}
          {data.more && (
            <button onClick={older} disabled={busy} className="min-h-[48px] w-full border-t border-[#eceeea] font-semibold text-plate-blue disabled:opacity-50">
              {busy ? "Loading…" : "Show older"}
            </button>
          )}
        </div>
      )}
    </div>
  );
}
