import { useRef, useState } from "react";
import { Link } from "react-router-dom";
import { api, type MemberStatus, type MsgKind, type Prepared } from "../api";
import { useApi } from "../hooks";
import { Button, Sheet, Spinner, statusText, useToast } from "../ui";
import { logOpened, remindedText, waHref } from "./RemindButton";

interface RoundItem {
  member: { id: number; code: string; name: string; plan: string | null; status: MemberStatus; days_left: number | null; end_date: string | null };
  kind: MsgKind; prepared: Prepared;
}

/** One person at a time: open WhatsApp with the message ready, press send there, come back, say if it went.
 *  `query` is "kind=reminders" or "kind=offer&offer_id=3". */
export default function ReminderRound({ query, title, offerId, onClose }:
  { query: string; title: string; offerId?: number; onClose: (changed: boolean) => void }) {
  const toast = useToast();
  const { data, error, reload } = useApi<{ total: number; items: RoundItem[] }>(`/api/messages/round?${query}`);
  const [i, setI] = useState(0);
  const [asking, setAsking] = useState(false); // WhatsApp was opened; did they press send?
  const [busy, setBusy] = useState(false);
  const [sent, setSent] = useState(0);
  const [skipped, setSkipped] = useState(0);
  const logged = useRef<Promise<{ id: number }> | null>(null);
  const close = () => onClose(sent + skipped > 0);

  function next(wasSent: boolean) {
    (wasSent ? setSent : setSkipped)((n) => n + 1);
    setAsking(false);
    logged.current = null;
    setI((n) => n + 1);
  }

  async function answer(wasSent: boolean) {
    setBusy(true);
    try {
      const row = await logged.current;
      if (row) await api(`/api/messages/${row.id}/outcome`, { method: "POST", body: { status: wasSent ? "sent" : "skipped" } });
    } catch {
      toast("Couldn't save that. Check your internet.");
    } finally { setBusy(false); }
    next(wasSent);
  }

  if (!data) return <Sheet title={title} onClose={close}><Spinner error={error} retry={reload} rows={3} /></Sheet>;
  if (!data.items.length) {
    return (
      <Sheet title={title} onClose={close}>
        <p className="text-lg">{query.includes("offer") ? "Nobody to tell about this offer right now." : "Nobody needs a reminder today."}</p>
        <Button variant="line" onClick={close} className="w-full">Close</Button>
      </Sheet>
    );
  }
  if (i >= data.items.length) {
    return (
      <Sheet title={title} onClose={close}>
        <p className="h-display text-[28px] font-bold">All done.</p>
        <p className="text-lg">Sent {sent} · Skipped {skipped}.</p>
        <Button onClick={close} className="w-full">Close</Button>
      </Sheet>
    );
  }

  const it = data.items[i], p = it.prepared, m = it.member;
  const href = waHref(p);
  return (
    <Sheet title={title} onClose={close}>
      <div className="flex items-baseline justify-between gap-3">
        <span className="tabular text-sm font-semibold text-muted">{i + 1} of {data.items.length}</span>
        <span className="text-sm text-muted">Sent {sent} · Skipped {skipped}</span>
      </div>
      <div className="rounded-xl border border-line bg-white px-4 py-3">
        <Link to={`/members/${m.id}`} onClick={close} className="block truncate text-lg font-semibold text-ink hover:text-ink">{m.name}</Link>
        <div className={`text-sm ${m.status === "expired" ? "text-[#a51f30]" : "text-muted"}`}>
          {m.plan ? `${m.plan} · ` : ""}{statusText(m)}{p.last_reminded_at ? ` · ${remindedText(p.last_reminded_at)}` : ""}
        </div>
      </div>
      {p.text && (
        <div className="whitespace-pre-wrap break-words rounded-xl bg-[#e7f6e9] px-4 py-3 text-[15px] leading-relaxed">{p.text}</div>
      )}

      {asking ? (
        <div className="space-y-2">
          <p className="font-semibold">Did you press send in WhatsApp?</p>
          <div className="grid grid-cols-2 gap-2">
            <Button busy={busy} onClick={() => answer(true)}>Sent ✓</Button>
            <Button variant="line" disabled={busy} onClick={() => answer(false)}>Not sent</Button>
          </div>
        </div>
      ) : href ? (
        <div className="grid grid-cols-[1fr_auto] gap-2">
          <a href={href} target="_blank" rel="noopener"
            className="inline-flex min-h-[52px] items-center justify-center rounded-md bg-plate-blue px-4 font-semibold text-white hover:bg-plate-blue-dark hover:text-white"
            onClick={() => {
              logged.current = logOpened(p, offerId ? { offer_id: offerId } : {});
              logged.current.catch(() => toast("WhatsApp opened, but it wasn't saved in the history. Check your internet."));
              setAsking(true);
            }}>
            Open WhatsApp
          </a>
          <Button variant="line" className="min-h-[52px]" onClick={() => next(false)}>Skip</Button>
        </div>
      ) : (
        <div className="space-y-2">
          <p className="rounded-[10px] bg-plate-yellow-soft px-4 py-3 text-[#6b5100]">{p.problem_text}</p>
          <div className="grid grid-cols-2 gap-2">
            <Link to={p.problem === "upi_id" ? "/settings" : `/members/${m.id}?edit=1`} onClick={close}
              className="inline-flex min-h-[52px] items-center justify-center rounded-md border border-[#cfd3ce] bg-white px-3 font-semibold text-ink hover:border-ink hover:text-ink">
              {p.problem === "upi_id" ? "Add UPI ID" : "Fix phone number"}
            </Link>
            <Button variant="line" className="min-h-[52px]" onClick={() => next(false)}>Skip</Button>
          </div>
        </div>
      )}
    </Sheet>
  );
}
