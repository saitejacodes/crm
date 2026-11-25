import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { api, todayISO, type Attendance, type Member } from "../api";
import { useApi } from "../hooks";
import { Button, PlateDot, statusText, useToast } from "../ui";
import RenewModal from "./RenewModal";

/** The one box the desk needs: type a name or number, then check in or renew right there. */
export default function FindMember({ autoFocus, onChange, placeholder = "Find a member: name or mobile number" }:
  { autoFocus?: boolean; onChange?: () => void; placeholder?: string }) {
  const toast = useToast();
  const { data: members, reload: reloadMembers } = useApi<Member[]>("/api/members");
  const { data: log, reload: reloadLog } = useApi<Attendance[]>(`/api/attendance?day=${todayISO()}`);
  const [q, setQ] = useState("");
  const [renewing, setRenewing] = useState<Member | null>(null);
  const inToday = useMemo(() => new Set((log ?? []).map((a) => a.member_id)), [log]);

  const matches = useMemo(() => {
    const ql = q.trim().toLowerCase();
    if (!ql) return [];
    return (members ?? []).filter((m) => m.is_active && `${m.name} ${m.phone} ${m.code}`.toLowerCase().includes(ql)).slice(0, 6);
  }, [members, q]);

  async function checkIn(m: Member) {
    try {
      await api(`/api/attendance/manual/${m.id}`, { method: "POST" });
      toast(`${m.name} checked in.`);
      reloadLog(); onChange?.();
    } catch (e) { toast((e as Error).message); }
  }

  return (
    <div className="relative">
      <label htmlFor="find" className="sr-only">Find a member</label>
      <div className="flex items-center gap-2 rounded-xl border-2 border-rubber bg-white px-4 focus-within:border-plate-blue">
        <svg width="20" height="20" viewBox="0 0 24 24" aria-hidden className="flex-none text-muted"><circle cx="11" cy="11" r="7" fill="none" stroke="currentColor" strokeWidth="2.2" /><path d="M20 20l-4-4" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" /></svg>
        <input id="find" autoFocus={autoFocus} autoComplete="off" value={q} onChange={(e) => setQ(e.target.value)} placeholder={placeholder}
          className="min-h-[54px] w-full bg-transparent text-[17px] outline-none focus-visible:outline-none placeholder:text-[#8a9296]" />
        {q && <button onClick={() => setQ("")} className="flex-none text-sm font-semibold text-muted">Clear</button>}
      </div>
      {q.trim() && (
        <div className="mt-2 overflow-hidden rounded-xl border border-line bg-white">
          {!matches.length && <p className="px-4 py-4 text-muted">Nobody called “{q.trim()}”. Check the spelling, or add them as a new member.</p>}
          {matches.map((m) => {
            const done = inToday.has(m.id), lapsed = m.status === "expired" || m.status === "new";
            return (
              <div key={m.id} className="flex flex-wrap items-center gap-x-3 gap-y-2 border-b border-[#eceeea] px-4 py-3 last:border-b-0">
                <PlateDot status={m.status} size={14} />
                <Link to={`/members/${m.id}`} className="min-w-[150px] flex-1 text-ink">
                  <span className="block font-semibold">{m.name}</span>
                  <span className="block text-[13px] text-muted">{m.phone} · {statusText(m)}</span>
                </Link>
                <div className="flex gap-2">
                  {lapsed ? <Button size="sm" onClick={() => setRenewing(m)}>Renew</Button> : <>
                    <Button size="sm" variant="line" onClick={() => setRenewing(m)}>Renew</Button>
                    {done ? <span className="inline-flex min-h-[34px] items-center rounded-md bg-plate-green-soft px-3 text-sm font-semibold text-[#14663b]">In today</span>
                      : <Button size="sm" onClick={() => checkIn(m)}>Check in</Button>}
                  </>}
                </div>
              </div>
            );
          })}
        </div>
      )}
      {renewing && <RenewModal member={renewing} onClose={() => setRenewing(null)}
        onDone={(msg) => { setRenewing(null); toast(msg); reloadMembers(); onChange?.(); }} />}
    </div>
  );
}
