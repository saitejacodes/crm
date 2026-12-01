import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { api, fmtDate, fmtTime, todayISO, type Device, type MachineUser, type Punch, type SyncModeInfo } from "../api";
import MemberPicker from "../components/MemberPicker";
import { useApi } from "../hooks";
import { Button, Empty, ErrorText, Field, Modal, PageTitle, Panel, Segmented, Spinner, useToast } from "../ui";

interface Mismatch {
  punches: number;
  unknown_on_machine: { pin: string; machine_name: string | null; punches: number; last: string }[];
  got_in_without_plan: { member_id: number; code: string; name: string; why: string; punches: number; last: string }[];
}
const MODE_TEXT = { off: "Only reading the machine", add_only: "Adding paid members, removing nobody", full: "Adding paid members and removing ended plans" };

/** A change for the machine (add, fingerprint, remove, read) and how it went. */
interface MachineCmd {
  id: number; machine: string; what: string; status: "pending" | "sent" | "done" | "failed"; attempts: number;
  meaning: string; at: string; member: { id: number; code: string; name: string } | null;
}

/** "just now", "4 min ago", "2 hours ago" */
function ago(at: string) {
  const min = Math.max(0, Math.round((Date.now() - Date.parse(at)) / 60000));
  return min < 1 ? "just now" : min < 60 ? `${min} min ago` : `${Math.round(min / 60)} hours ago`;
}

interface Attention { cannot_block: { id: number; code: string; name: string; pin: string }[]; not_enrolled: { id: number; code: string; name: string; pin: string }[] }

const RESULT: Record<Punch["result"], { label: string; color: string }> = {
  ok: { label: "Checked in", color: "#14663b" },
  expired: { label: "Plan expired", color: "#a51f30" },
  disabled: { label: "Account disabled", color: "#a51f30" },
  unknown: { label: "Not a member", color: "#646d72" },
};

export default function Machine() {
  const toast = useToast();
  const { data: devices, error, reload } = useApi<Device[]>("/api/devices");
  const { data: punches, reload: reloadPunches } = useApi<Punch[]>("/api/devices/punches?limit=30");
  const { data: att, reload: reloadAtt } = useApi<Attention>("/api/devices/attention");
  const { data: sm } = useApi<SyncModeInfo>("/api/devices/sync-mode");
  const { data: failed, reload: reloadFailed } = useApi<MachineCmd[]>("/api/devices/commands?status=failed");
  const [testing, setTesting] = useState(false);
  // keep the page live while it's open: status, punches and stuck changes every 30 seconds
  useEffect(() => {
    const t = window.setInterval(() => {
      if (document.visibilityState === "visible") { reload(); reloadPunches(); reloadAtt(); reloadFailed(); }
    }, 30000);
    return () => window.clearInterval(t);
  }, [reload, reloadPunches, reloadAtt, reloadFailed]);
  const { data: mm } = useApi<Mismatch>(`/api/devices/mismatch?day=${todayISO()}`);
  const [serial, setSerial] = useState("");
  const [name, setName] = useState("Entrance");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const { data: setup, error: setupErr } = useApi<{ host: string | null; port: number; https: boolean; ready: boolean; production: boolean }>("/api/devices/setup");
  // on a laptop with nothing set up, the machine can use this computer's address
  const host = setup?.host ?? (setup?.production ? null : window.location.hostname);

  async function add(s: string) {
    setBusy(true); setErr("");
    try {
      await api("/api/devices", { body: { serial: s.trim(), name } });
      setSerial("");
      toast("Machine added. The app will read who is on it when it next connects.");
      reload();
    } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  }
  async function sync() {
    try {
      const r = await api<Record<string, number>>("/api/devices/sync", { method: "POST" });
      toast(`Checked every member. ${r.enabled ?? 0} added, ${r.disabled ?? 0} removed.`);
      reload(); reloadPunches(); reloadAtt();
    } catch (e) { toast((e as Error).message); }
  }
  async function readUsers(d: Device) {
    try {
      await api(`/api/devices/${d.id}/read-users`, { method: "POST" });
      toast("Asked the machine for its users. They show below within a minute or two.");
      reload();
    } catch (e) { toast((e as Error).message); }
  }
  async function remove(d: Device) {
    if (!window.confirm(`Stop syncing ${d.name}? Members already on it stay on it.`)) return;
    try {
      await api(`/api/devices/${d.id}`, { method: "DELETE" });
      toast(`${d.name} is no longer synced.`);
      reload();
    } catch (e) { toast((e as Error).message); }
  }

  const active = devices?.filter((d) => d.is_active) ?? [];
  const waiting = devices?.filter((d) => !d.is_active && d.last_seen) ?? [];

  return (
    <div className="space-y-6">
      <PageTitle actions={active.length > 0 && <Button variant="line" onClick={sync}>Check all members now</Button>}>Fingerprint machine</PageTitle>
      {sm && active.length > 0 && (
        <Link to="/machine/go-live" className={`flex flex-wrap items-center justify-between gap-2 rounded-[10px] px-5 py-3.5 ${sm.mode === "full" ? "border border-line bg-white text-ink" : "bg-plate-yellow-soft text-[#6b5100]"} hover:text-inherit`}>
          <span><span className="font-semibold">{MODE_TEXT[sm.mode]}.</span>{sm.mode !== "full" && " People whose plan ended can still get in."}</span>
          <span className="font-semibold underline">Go-live checklist</span>
        </Link>
      )}

      {!devices ? <Spinner error={error} retry={reload} /> : (<>
        {active.map((d) => (
          <div key={d.id} className="flex flex-wrap items-center gap-4 rounded-[10px] border border-line bg-white px-5 py-4">
            <span aria-hidden className="h-3.5 w-3.5 rounded-full" style={{ background: d.online ? "#1b8a4f" : "#c8283b" }} />
            <div className="min-w-[200px] flex-1">
              <div className="font-semibold">{d.name} <span className="font-normal text-muted">serial {d.serial}</span></div>
              <div className="text-sm text-muted">{d.online ? `Online · last heard ${ago(d.last_seen!)}` : d.last_seen ? `Offline since ${fmtDate(d.last_seen)}, ${fmtTime(d.last_seen)}` : "Waiting for the machine to connect"}
                {d.pending_commands > 0 && `, ${d.pending_commands} changes waiting to reach it`}</div>
              {d.users_on_machine > 0 && <div className="text-sm text-muted">{d.users_on_machine} people on it, {d.with_fingerprint} with a fingerprint{d.unlinked > 0 && <>, <strong className="text-[#6b5100]">{d.unlinked} not matched</strong></>}</div>}
            </div>
            <Button size="sm" variant="line" className="min-h-[44px]" onClick={() => readUsers(d)}>Read users</Button>
            <Button size="sm" variant="ghost" className="min-h-[44px]" onClick={() => remove(d)}>Stop syncing</Button>
          </div>
        ))}

        {active.length > 0 && <Refused rows={failed} onDone={() => { reloadFailed(); reload(); }} />}

        {active.length > 0 && sm && (
          <div className="flex flex-wrap items-center gap-3 rounded-[10px] border border-line bg-white px-5 py-4">
            <div className="min-w-[200px] flex-1">
              <div className="font-semibold">Test one member</div>
              <div className="text-sm text-muted">{sm.mode === "off"
                ? "Machine sync is off. Switch to 'Add paid members' in the Go-live checklist first."
                : "Sends one paid member and their saved fingerprints to the machine, to see it work. Nobody is removed."}</div>
            </div>
            <Button size="sm" variant="line" className="min-h-[44px]" disabled={sm.mode === "off"} onClick={() => setTesting(true)}>Test one member</Button>
          </div>
        )}
        {testing && <TestMember onClose={() => { setTesting(false); reload(); reloadFailed(); }} />}

        {waiting.map((d) => (
          <div key={d.id} className="flex flex-wrap items-center gap-4 rounded-[10px] bg-plate-yellow-soft px-5 py-4 text-[#6b5100]">
            <div className="flex-1">A machine with serial <strong>{d.serial}</strong> is trying to connect. Add it if it's yours.</div>
            <Button size="sm" onClick={() => add(d.serial)}>Add this machine</Button>
          </div>
        ))}

        <div className="grid items-start gap-6 lg:grid-cols-2">
          <Panel title={active.length ? "Add another machine" : "Connect your machine"}>
            <ol className="mb-4 list-decimal space-y-1.5 pl-5 text-[15px]">
              <li>Connect the machine to the gym Wi-Fi or a LAN cable.</li>
              <li>On the machine: Menu, then Comm, then Cloud Server Setting (some models call it ADMS).</li>
              <li>{!setup ? (setupErr ? <strong className="text-[#a51f30]">Couldn't load the server address. Refresh the page.</strong> : "Server address: …") : host
                ? <>Server address: <code className="rounded bg-chalk px-1.5 py-0.5">{host}</code>, port {setup.host ? setup.port : 8000}, HTTPS {setup.https ? "on" : "off"}.</>
                : <strong className="text-[#a51f30]">Server address not set up yet. Ask Teja.</strong>}</li>
              <li>Find the serial number under Menu, System Info, Device Info, and enter it below.</li>
            </ol>
            <form onSubmit={(e: FormEvent) => { e.preventDefault(); add(serial); }} className="grid grid-cols-[1fr_1fr_auto] items-end gap-2">
              <Field label="Serial number"><input className="input" value={serial} onChange={(e) => setSerial(e.target.value)} required /></Field>
              <Field label="Name"><input className="input" value={name} onChange={(e) => setName(e.target.value)} /></Field>
              <Button type="submit" busy={busy}>Add</Button>
            </form>
            <div className="mt-2"><ErrorText>{err}</ErrorText></div>
          </Panel>

          <Panel title="Needs your attention" pad={false}>
            {!att ? <Spinner /> : !att.cannot_block.length && !att.not_enrolled.length ? <Empty>Everything is in order.</Empty> : (<>
              {att.cannot_block.map((m) => (
                <div key={m.id} className="border-b border-[#eceeea] px-5 py-3 last:border-b-0">
                  <Link to={`/members/${m.id}`} className="font-semibold text-ink">{m.name}</Link>
                  <div className="text-sm text-[#a51f30]">Plan ended, but their fingerprint isn't saved here yet, so the app can't remove them safely. Delete user ID {m.pin} on the machine by hand, or ask them to re-enrol once.</div>
                </div>
              ))}
              {att.not_enrolled.map((m) => (
                <div key={m.id} className="border-b border-[#eceeea] px-5 py-3 last:border-b-0">
                  <Link to={`/members/${m.id}`} className="font-semibold text-ink">{m.name}</Link>
                  <div className="text-sm text-muted">Paid, no fingerprint yet. On the machine, enrol a finger for user ID <strong>{m.pin}</strong>.</div>
                </div>
              ))}
            </>)}
          </Panel>
        </div>

        {active.length > 0 && <MachineUsers onChange={reload} />}

        {mm && (mm.unknown_on_machine.length > 0 || mm.got_in_without_plan.length > 0) && (
          <Panel title="Today on the machine" aside={`${mm.punches} punches`} pad={false}>
            {mm.got_in_without_plan.map((x) => (
              <div key={x.member_id} className="border-b border-[#eceeea] px-5 py-3 last:border-b-0">
                <Link to={`/members/${x.member_id}`} className="font-semibold text-ink">{x.name}</Link>
                <div className="text-sm text-[#a51f30]">Got in with {x.why}, last at {fmtTime(x.last)}.</div>
              </div>
            ))}
            {mm.unknown_on_machine.map((x) => (
              <div key={x.pin} className="border-b border-[#eceeea] px-5 py-3 last:border-b-0">
                <span className="font-semibold">Machine ID {x.pin}{x.machine_name ? `, ${x.machine_name}` : ""}</span>
                <div className="text-sm text-muted">Not a member in the app. Punched {x.punches} {x.punches === 1 ? "time" : "times"}, last at {fmtTime(x.last)}.</div>
              </div>
            ))}
          </Panel>
        )}

        <Panel title="Latest punches" pad={false}>
          {!punches?.length ? <Empty>No punches yet. They appear here as members use the machine.</Empty> : punches.map((p) => (
            <div key={p.id} className="flex items-center gap-4 border-b border-[#eceeea] px-5 py-2.5 last:border-b-0">
              <span className="h-display tabular w-[120px] text-lg font-semibold">{fmtDate(p.punched_at).replace(/ \d{4}$/, "")}, {fmtTime(p.punched_at)}</span>
              <span className="flex-1">{p.member_id ? <Link to={`/members/${p.member_id}`} className="font-semibold text-ink">{p.member_name}</Link> : `User ID ${p.pin}`}</span>
              <span className="text-sm font-semibold" style={{ color: RESULT[p.result].color }}>{RESULT[p.result].label}</span>
            </div>
          ))}
        </Panel>
      </>)}
    </div>
  );
}

function MachineUsers({ onChange }: { onChange: () => void }) {
  const toast = useToast();
  const [show, setShow] = useState<"unlinked" | "linked" | "all">("unlinked");
  const [q, setQ] = useState("");
  const { data, error, reload } = useApi<MachineUser[]>(`/api/devices/users?show=${show}&q=${encodeURIComponent(q.trim())}`);
  const [linking, setLinking] = useState<MachineUser | null>(null);
  const rows = (data ?? []).filter((u) => show !== "unlinked" || !u.ignored);
  const ignored = show === "unlinked" ? (data ?? []).filter((u) => u.ignored) : [];

  async function call(u: MachineUser, path: string, body?: unknown, msg?: string) {
    try {
      await api(`/api/devices/users/${u.id}/${path}`, { method: "POST", body });
      if (msg) toast(msg);
      reload(); onChange();
    } catch (e) { toast((e as Error).message); }
  }
  const line = (u: MachineUser) => (
    <div key={u.id} className="flex flex-wrap items-center gap-x-3 gap-y-2 border-b border-[#eceeea] px-5 py-3 last:border-b-0">
      <span className="h-display tabular w-12 text-lg font-semibold">{u.pin}</span>
      <span className="min-w-[140px] flex-1">
        <span className="block font-semibold">{u.name || "No name on the machine"}</span>
        <span className="block text-[13px] text-muted">
          {u.has_fingerprint ? "Fingerprint saved" : "No fingerprint"}{u.privilege > 0 && ", machine admin"}
          {u.member && <>, is <Link to={`/members/${u.member.id}`}>{u.member.name}</Link> ({u.member.code})</>}
        </span>
      </span>
      {u.member ? <Button size="sm" variant="ghost" onClick={() => call(u, "unlink", undefined, "Unmatched. The member gets a new machine ID. Nothing changed on the machine.")}>Not them</Button>
        : u.ignored ? <Button size="sm" variant="ghost" onClick={() => call(u, "ignore", { ignored: false })}>Undo</Button>
        : <>
          <Button size="sm" onClick={() => setLinking(u)}>Match to member</Button>
          {u.privilege === 0 && <Link to={`/members/import?pin=${encodeURIComponent(u.pin)}&name=${encodeURIComponent(u.name ?? "")}`}
            className="inline-flex min-h-[44px] items-center rounded-md px-3 text-sm font-semibold text-ink hover:bg-chalk hover:text-ink">Add as member</Link>}
          <Button size="sm" variant="ghost" onClick={() => call(u, "ignore", { ignored: true }, "Marked as not a member. They stay on the machine.")}>Not a member</Button>
        </>}
    </div>
  );
  return (
    <Panel title="People on the machine" pad={false}>
      <div className="flex flex-wrap items-center gap-3 px-5 py-4">
        <Segmented label="Show" value={show} onChange={setShow}
          options={[{ value: "unlinked", label: "Not matched" }, { value: "linked", label: "Matched" }, { value: "all", label: "All" }]} />
        <input className="input max-w-[220px]" placeholder="ID or name" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search people on the machine" />
      </div>
      <p className="px-5 pb-3 text-sm text-muted">The app never deletes anyone it can't match to a member.</p>
      {!data ? <Spinner error={error} retry={reload} rows={2} />
        : !rows.length && !ignored.length ? <Empty>{show === "unlinked" ? "Everyone on the machine is matched." : "Nobody here yet. Tap Read users above."}</Empty>
        : <>{rows.map(line)}
          {ignored.length > 0 && <details className="border-t border-[#eceeea]"><summary className="cursor-pointer px-5 py-3 text-sm font-semibold text-muted">Marked as not a member ({ignored.length})</summary>{ignored.map(line)}</details>}
        </>}
      {linking && <MemberPicker title={`Who is ID ${linking.pin}?`} sub={linking.name ? `On the machine as ${linking.name}` : undefined}
        onClose={() => setLinking(null)}
        onPick={(m) => { setLinking(null); call(linking, "link", { member_id: m.id }, `Matched: ID ${linking.pin} is ${m.name}.`); }} />}
    </Panel>
  );
}

/** Changes the machine refused after its tries, each with a safe Retry (the server checks it's still right). */
function Refused({ rows, onDone }: { rows: MachineCmd[] | null; onDone: () => void }) {
  const toast = useToast();
  const [busy, setBusy] = useState<number | null>(null);
  async function retry(c: MachineCmd) {
    setBusy(c.id);
    try {
      await api(`/api/devices/commands/${c.id}/retry`, { method: "POST" });
      toast("Sending it again. The machine picks it up within a minute.");
      onDone();
    } catch (e) { toast((e as Error).message); onDone(); } finally { setBusy(null); }
  }
  return (
    <Panel title="Changes the machine refused" pad={false}>
      {!rows ? <div className="p-5"><Spinner rows={1} /></div> : !rows.length ? <Empty>Nothing stuck.</Empty> : rows.map((c) => (
        <div key={c.id} className="flex flex-wrap items-center gap-x-3 gap-y-2 border-b border-[#eceeea] px-5 py-3 last:border-b-0">
          <span className="min-w-0 flex-1">
            <span className="block font-semibold">
              {c.what}{c.member && <> · <Link to={`/members/${c.member.id}`} className="text-ink">{c.member.name}</Link> ({c.member.code})</>}
            </span>
            <span className="block text-sm text-[#a51f30]">{c.meaning}.{c.attempts > 0 && ` Tried ${c.attempts} ${c.attempts === 1 ? "time" : "times"}.`}</span>
            <span className="block text-[13px] text-muted">{c.machine}, {fmtDate(c.at)} {fmtTime(c.at)}</span>
          </span>
          <Button size="sm" variant="line" className="min-h-[44px]" busy={busy === c.id} onClick={() => retry(c)}>Retry</Button>
        </div>
      ))}
    </Panel>
  );
}

/** Pick a paid member, send them to the machine, and watch the machine take it. */
function TestMember({ onClose }: { onClose: () => void }) {
  const [who, setWho] = useState<{ id: number; name: string } | null>(null);
  const [state, setState] = useState<"sending" | "done" | "failed" | "slow">("sending");
  const [why, setWhy] = useState("");
  const timer = useRef<number | undefined>(undefined);
  useEffect(() => () => window.clearInterval(timer.current), []);

  async function start(m: { id: number; name: string }) {
    setWho(m); setState("sending"); setWhy("");
    let ids: number[];
    try {
      ids = (await api<{ command_ids: number[] }>("/api/devices/test-member", { body: { member_id: m.id } })).command_ids;
    } catch (e) { setState("failed"); setWhy((e as Error).message); return; }
    const until = Date.now() + 120000;
    timer.current = window.setInterval(async () => {
      try {
        const rows = await api<MachineCmd[]>(`/api/devices/commands?ids=${ids.join(",")}`);
        const bad = rows.find((r) => r.status === "failed");
        if (bad) { window.clearInterval(timer.current); setState("failed"); setWhy(bad.meaning); }
        else if (rows.every((r) => r.status === "done")) { window.clearInterval(timer.current); setState("done"); }
        else if (Date.now() > until) { window.clearInterval(timer.current); setState("slow"); }
      } catch { /* no internet for a moment: keep waiting */ }
    }, 5000);
  }

  if (!who) return <MemberPicker title="Test with which member?" sub="Pick someone who has paid" hideLeft onClose={onClose} onPick={(m) => start(m)} />;
  return (
    <Modal title={`Testing ${who.name}`} onClose={onClose}>
      <p className="mb-4 text-[16px]">
        {state === "sending" && <>Sending {who.name} to the machine… It checks every 10 seconds.</>}
        {state === "done" && <strong className="text-[#14663b]">Done. Ask {who.name} to put a finger on the machine.</strong>}
        {state === "failed" && <strong className="text-[#a51f30]">Didn't work: {why}</strong>}
        {state === "slow" && <>The machine hasn't picked it up in 2 minutes. Check it's online above, then try again.</>}
      </p>
      {state === "sending" && <Spinner rows={1} />}
      <Button size="lg" className="w-full" onClick={onClose}>{state === "sending" ? "Close (it keeps going)" : "Close"}</Button>
    </Modal>
  );
}
