import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, GYM_TZ, isPhone, todayISO, type Member, type MsgKind, type Prepared } from "../api";
import { useToast } from "../ui";

/** True when a reminder makes sense: they haven't left and their plan is ending soon or has ended. */
export const needsReminder = (m: Pick<Member, "status" | "end_date"> & { is_active?: boolean }) =>
  m.is_active !== false && !!m.end_date && (m.status === "expiring" || m.status === "expired");

/** Which link to open on this device. The one place an automatic sender would plug in later. */
export const waHref = (p: Prepared) => (p.links ? (isPhone() ? p.links.app : p.links.web) : null);

/** Record that WhatsApp was opened with this text. Not awaited: the link opens in the same tap. */
export function logOpened(p: Prepared, extra: { receipt_no?: string; offer_id?: number } = {}) {
  return api<{ id: number }>("/api/messages/log", {
    body: { member_id: p.member_id, kind: p.kind, lang: p.lang, text: p.text, ...extra }, keepalive: true,
  });
}

/** "Reminded today", "Reminded yesterday", "Reminded 3 days ago", in gym days. */
export function remindedText(at: string | null | undefined) {
  if (!at) return "";
  const day = new Intl.DateTimeFormat("en-CA", { timeZone: GYM_TZ }).format(new Date(at));
  const n = Math.round((Date.parse(todayISO() + "T00:00:00Z") - Date.parse(day + "T00:00:00Z")) / 86400000);
  return n <= 0 ? "Reminded today" : n === 1 ? "Reminded yesterday" : `Reminded ${n} days ago`;
}

const BTN = "inline-flex min-h-[44px] items-center justify-center rounded-md border border-[#cfd3ce] bg-white px-3.5 text-sm font-semibold text-ink hover:border-ink hover:text-ink";

/** Opens WhatsApp with the message ready; the person presses send. Pass `prepared` (already worked out),
 *  or `query` to fetch it (e.g. "kind=receipt&receipt_no=R2612-00010"). */
export default function WhatsAppButton({ prepared, query, label, onOpened, onLogged, className = "", extra }:
  { prepared?: Prepared; query?: string; label: string; onOpened?: (p: Prepared) => void; onLogged?: () => void; className?: string;
    extra?: { receipt_no?: string; offer_id?: number } }) {
  const toast = useToast();
  const [p, setP] = useState<Prepared | null>(prepared ?? null);
  const [err, setErr] = useState("");
  const [tries, setTries] = useState(0);
  useEffect(() => {
    if (prepared) { setP(prepared); setErr(""); return; }
    setP(null); setErr(""); // never open the previous member's message while the new one loads
    if (!query) return;
    let live = true;
    api<Prepared>(`/api/messages/prepare?${query}`).then((x) => live && setP(x)).catch((e) => live && setErr(e.message));
    return () => { live = false; };
  }, [prepared, query, tries]);

  if (err) return (
    <button type="button" onClick={() => setTries((n) => n + 1)} className={`${BTN} text-muted ${className}`}>
      {err} Tap to try again.
    </button>
  );
  if (!p) return <span className={`${BTN} text-muted ${className}`} aria-busy="true">Getting the message…</span>;
  if (p.problem === "phone") return <Link to={`/members/${p.member_id}?edit=1`} className={`${BTN} ${className}`}>Fix phone number</Link>;
  if (p.problem === "upi_id") return <Link to="/settings" className={`${BTN} ${className}`}>Add UPI ID first</Link>;
  return (
    <a href={waHref(p)!} target="_blank" rel="noopener" className={`${BTN} ${className}`}
      onClick={() => {
        logOpened(p, extra).then(() => onLogged?.(), () => toast("WhatsApp opened, but it wasn't saved in the history. Check your internet."));
        onOpened?.(p);
      }}>
      {label}
    </a>
  );
}

export type { MsgKind };
