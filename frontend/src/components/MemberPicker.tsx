import { useMemo, useState } from "react";
import type { Member } from "../api";
import { useApi } from "../hooks";
import { Modal, PlateDot, Spinner, statusText } from "../ui";

/** Pick one member by name, mobile, code or machine ID. */
export default function MemberPicker({ title, sub, exclude, onPick, onClose, minChars = 1, hideLeft = false }:
  { title: string; sub?: string; exclude?: number; onPick: (m: Member) => void; onClose: () => void;
    /** letters to type before names show (digits match from the first one) */ minChars?: number; hideLeft?: boolean }) {
  const { data, error, reload } = useApi<Member[]>("/api/members");
  const [q, setQ] = useState("");
  const matches = useMemo(() => {
    const ql = q.trim().toLowerCase();
    if (!ql || (ql.length < minChars && !/^\d+$/.test(ql))) return [];
    return (data ?? []).filter((m) => m.id !== exclude && (!hideLeft || m.is_active) &&
      `${m.name} ${m.phone} ${m.code} ${m.device_pin ?? ""}`.toLowerCase().includes(ql)).slice(0, 8);
  }, [data, q, exclude, minChars, hideLeft]);
  return (
    <Modal title={title} sub={sub} onClose={onClose}>
      <label htmlFor="pick" className="sr-only">Search members</label>
      <input id="pick" className="input" autoComplete="off" placeholder="Name, mobile, member ID or machine ID" value={q} onChange={(e) => setQ(e.target.value)} />
      {!data ? <Spinner error={error} retry={reload} rows={2} /> : (
        <div className="mt-2">
          {q.trim() && !matches.length && (q.trim().length >= minChars || /^\d+$/.test(q.trim())) && <p className="py-3 text-muted">Nobody matches “{q.trim()}”.</p>}
          {matches.map((m) => (
            <button key={m.id} type="button" onClick={() => onPick(m)}
              className="flex min-h-[52px] w-full items-center gap-3 border-b border-[#eceeea] px-1 py-2 text-left last:border-b-0 hover:bg-[#fafbf9]">
              <PlateDot status={m.status} size={12} />
              <span className="min-w-0 flex-1">
                <span className="block truncate font-semibold">{m.name} <span className="font-normal text-muted">{m.code}</span></span>
                <span className="block text-[13px] text-muted">{m.phone} · {m.is_active ? statusText(m) : "Left"}{m.device_pin ? ` · machine ID ${m.device_pin}` : ""}</span>
              </span>
            </button>
          ))}
        </div>
      )}
    </Modal>
  );
}
