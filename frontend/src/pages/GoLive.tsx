import { useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { api, fmtDate, type SyncMode, type SyncModeInfo } from "../api";
import { useApi } from "../hooks";
import { Button, ErrorText, Field, PageTitle, Panel, Spinner, useToast } from "../ui";

interface GoLiveInfo {
  mode: SyncMode; machine_added: boolean; machine_online: boolean; users_read: boolean; users_on_machine: number;
  unlinked_on_machine: number; members: number; imported: number; paid_now: number; would_add: number;
  paid_not_on_machine: { id: number; code: string; name: string; pin: string | null }[];
  id_clashes: { member_id: number; code: string; name: string; pin: string; machine_name: string | null }[];
}

const MODES: { value: SyncMode; title: string; text: string }[] = [
  { value: "off", title: "Only read the machine", text: "The app looks at who is on the machine and changes nothing on it." },
  { value: "add_only", title: "Add paid members", text: "When someone pays, the app puts them on the machine. Nobody is ever removed." },
  { value: "full", title: "Add and remove", text: "Also removes people whose plan ended, if their fingerprint is saved here so they can come back after renewing." },
];

function Step({ done, title, children }: { done: boolean; title: string; children?: ReactNode }) {
  return (
    <li className="flex gap-3 border-b border-[#eceeea] px-5 py-3.5 last:border-b-0">
      <span aria-hidden className={`mt-0.5 flex h-6 w-6 flex-none items-center justify-center rounded-full text-sm font-bold ${done ? "bg-plate-green-soft text-[#14663b]" : "bg-chalk text-muted"}`}>{done ? "✓" : ""}</span>
      <div className="min-w-0 flex-1">
        <div className="font-semibold">{title}<span className="sr-only">{done ? " (done)" : " (not done)"}</span></div>
        {children && <div className="text-sm text-muted">{children}</div>}
      </div>
    </li>
  );
}

export default function GoLive() {
  const toast = useToast();
  const { data: g, error, reload } = useApi<GoLiveInfo>("/api/devices/go-live");
  const { data: sm, reload: reloadSm } = useApi<SyncModeInfo>("/api/devices/sync-mode");
  const [pick, setPick] = useState<SyncMode | null>(null);
  const [confirm, setConfirm] = useState("");
  const [reason, setReason] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);

  if (!g || !sm) return <Spinner error={error} retry={reload} />;
  const chosen = pick ?? g.mode;

  async function newId(id: number, name: string) {
    try {
      const m = await api<{ device_pin: string }>(`/api/members/${id}/new-machine-id`, { body: { reason: "Their ID is held by someone else on the machine" } });
      toast(`${name} now has machine ID ${m.device_pin}.`);
      reload();
    } catch (e) { toast((e as Error).message); }
  }
  async function save() {
    setBusy(true); setErr("");
    try {
      await api("/api/devices/sync-mode", { method: "PUT", body: { mode: chosen, confirm, reason: reason || undefined } });
      toast(chosen === "off" ? "The app only reads the machine now." : chosen === "add_only" ? "Paid members will be added to the machine." : "The machine now follows the app: paid in, ended out.");
      setPick(null); setConfirm(""); setReason(""); reload(); reloadSm();
    } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  }

  return (
    <div className="space-y-5">
      <Link to="/machine" className="inline-block text-sm font-semibold text-muted hover:text-ink">Back to machine</Link>
      <PageTitle>Go-live checklist</PageTitle>

      <Panel title="Before you switch on" pad={false}>
        <ol>
          <Step done={g.machine_added && g.machine_online} title="Machine connected">
            {!g.machine_added ? <Link to="/machine">Add the machine first.</Link> : g.machine_online ? "Online." : "Added, but not online right now."}
          </Step>
          <Step done={g.users_read} title="People on the machine read">
            {g.users_read ? `${g.users_on_machine} people found on the machine.` : "Tap Read users on the Machine page, then wait a minute."}
          </Step>
          <Step done={g.members > 0} title="Existing members brought in">
            {g.imported ? `${g.imported} brought in from the register.` : <>{g.members} members in the app. <Link to="/members/import">Bring in the rest from the register.</Link></>}
          </Step>
          <Step done={g.users_read && g.unlinked_on_machine === 0} title="Everyone on the machine matched">
            {g.unlinked_on_machine ? <><Link to="/machine">{g.unlinked_on_machine} people on the machine</Link> aren't matched to a member yet. Match them, or mark staff and old users as "not a member".</> : "All matched."}
          </Step>
          <Step done={g.id_clashes.length === 0} title="No machine ID used twice">
            {g.id_clashes.length === 0 ? "Every member's machine ID is free or theirs." : "These members have a machine ID that someone else holds on the machine. The app won't touch that ID. If the person on the machine isn't them, give the member a new ID."}
          </Step>
          {g.id_clashes.map((c) => (
            <li key={c.member_id} className="flex flex-wrap items-center gap-x-3 gap-y-2 border-b border-[#eceeea] bg-plate-yellow-soft px-5 py-3 text-[#6b5100]">
              <span className="min-w-[160px] flex-1 text-sm"><Link to={`/members/${c.member_id}`} className="font-semibold">{c.name}</Link> has ID {c.pin}; on the machine ID {c.pin} is {c.machine_name || "someone with no name"}.</span>
              <Button size="sm" variant="line" onClick={() => newId(c.member_id, c.name)}>Give a new ID</Button>
            </li>
          ))}
          <Step done={g.would_add === 0} title="Paid members on the machine">
            {g.would_add ? `${g.would_add} paid members aren't on the machine yet. Adding paid members puts them on.` : `All ${g.paid_now} paid members are on it.`}
          </Step>
        </ol>
        {g.paid_not_on_machine.length > 0 && (
          <details className="border-t border-[#eceeea] px-5 py-3 text-sm">
            <summary className="cursor-pointer font-semibold">Paid but not on the machine ({g.paid_not_on_machine.length})</summary>
            <ul className="mt-2 space-y-1">
              {g.paid_not_on_machine.map((m) => <li key={m.id}><Link to={`/members/${m.id}`}>{m.name}</Link> <span className="text-muted">{m.code}{m.pin ? `, machine ID ${m.pin}` : ""}</span></li>)}
            </ul>
          </details>
        )}
      </Panel>

      <Panel title="What the app may do to the machine">
        <div role="radiogroup" aria-label="Machine sync" className="space-y-2">
          {MODES.map((o) => (
            <label key={o.value} className={`flex min-h-[44px] cursor-pointer gap-3 rounded-lg border px-4 py-3 ${chosen === o.value ? "border-rubber bg-[#fafbf9]" : "border-line"}`}>
              <input type="radio" name="mode" className="mt-1" checked={chosen === o.value} onChange={() => { setPick(o.value); setErr(""); }} />
              <span>
                <span className="block font-semibold">{o.title}{g.mode === o.value && <span className="ml-2 text-sm font-normal text-muted">now</span>}{o.value === "add_only" && g.mode === "off" && <span className="ml-2 text-sm font-normal text-muted">start here</span>}</span>
                <span className="block text-sm text-muted">{o.text}</span>
              </span>
            </label>
          ))}
        </div>

        {chosen === "full" && g.mode !== "full" && (
          <div className="mt-4 space-y-3 rounded-lg bg-plate-yellow-soft px-4 py-3 text-[#6b5100]">
            {sm.would_remove_today.length ? (<>
              <p className="font-semibold">These {sm.would_remove_today.length} people would be removed today:</p>
              <ul className="space-y-0.5 text-sm">
                {sm.would_remove_today.slice(0, 30).map((r) => <li key={r.member_id}>{r.name} <span className="opacity-80">({r.why}{r.end_date ? `, ${fmtDate(r.end_date)}` : ""})</span></li>)}
                {sm.would_remove_today.length > 30 && <li>and {sm.would_remove_today.length - 30} more</li>}
              </ul>
            </>) : <p className="font-semibold">Nobody would be removed today.</p>}
            {sm.cannot_remove_no_backup > 0 && <p className="text-sm">{sm.cannot_remove_no_backup} more have ended but stay on the machine: their fingerprint isn't saved here yet.</p>}
            <Field label="Type FULL to confirm"><input className="input" value={confirm} onChange={(e) => setConfirm(e.target.value)} autoCapitalize="characters" /></Field>
          </div>
        )}
        {chosen !== g.mode && (
          <div className="mt-4 space-y-3">
            <Field label="Why (optional)"><input className="input" value={reason} onChange={(e) => setReason(e.target.value)} maxLength={200} placeholder="e.g. checked the list with the register" /></Field>
            <ErrorText>{err}</ErrorText>
            <div className="flex gap-2">
              <Button onClick={save} busy={busy} disabled={chosen === "full" && confirm.trim().toUpperCase() !== "FULL"}>Switch to: {MODES.find((m) => m.value === chosen)!.title.toLowerCase()}</Button>
              <Button variant="ghost" onClick={() => { setPick(null); setErr(""); }}>Cancel</Button>
            </div>
          </div>
        )}
      </Panel>
    </div>
  );
}
