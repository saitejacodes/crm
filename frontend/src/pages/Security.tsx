import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { api, fmtDate, fmtTime, GYM_TZ, todayISO, type AuthSession } from "../api";
import { useAuth } from "../auth";
import { useApi } from "../hooks";
import { Button, ErrorText, Field, Modal, PageTitle, Panel, Spinner, useToast } from "../ui";

/** "today, 10:42 am", "yesterday", "3 days ago". */
function lastUsed(at: string) {
  const day = new Intl.DateTimeFormat("en-CA", { timeZone: GYM_TZ }).format(new Date(at));
  const n = Math.round((Date.parse(todayISO() + "T00:00:00Z") - Date.parse(day + "T00:00:00Z")) / 86400000);
  return n <= 0 ? `today, ${fmtTime(at)}` : n === 1 ? "yesterday" : `${n} days ago`;
}

/** The owner's phones and computers, and the recovery code for a forgotten password. */
export default function Security() {
  const toast = useToast();
  const { signedIn } = useAuth();
  const { data: rows, error, reload } = useApi<AuthSession[]>("/api/auth/sessions");
  const { data: rc, reload: reloadRc } = useApi<{ has_code: boolean; made_at: string | null }>("/api/auth/recovery-code");
  const [busyId, setBusyId] = useState<number | null>(null);
  const [confirmAll, setConfirmAll] = useState(false);
  const [allBusy, setAllBusy] = useState(false);
  const [making, setMaking] = useState(false);

  async function signOut(s: AuthSession) {
    setBusyId(s.id);
    try { await api(`/api/auth/sessions/${s.id}`, { method: "DELETE" }); toast(`Signed out ${s.device}.`); reload(); }
    catch (e) { toast((e as Error).message); } finally { setBusyId(null); }
  }
  async function signOutAll() {
    setAllBusy(true);
    try {
      const r = await api<{ token: string }>("/api/auth/logout-all", { body: {} });
      signedIn(r.token);
      setConfirmAll(false);
      toast("Done. Only this phone is signed in.");
      reload();
    } catch (e) { toast((e as Error).message); } finally { setAllBusy(false); }
  }

  return (
    <div className="max-w-[640px] space-y-5">
      <PageTitle>Sign-in and security</PageTitle>
      <Panel title="Phones and computers signed in" pad={false}>
        {!rows ? <div className="p-5"><Spinner error={error} retry={reload} rows={2} /></div> : <>
          {rows.map((s) => (
            <div key={s.id} className="flex flex-wrap items-center gap-x-3 gap-y-2 border-b border-[#eceeea] px-5 py-3 last:border-b-0">
              <span className="min-w-0 flex-1">
                <span className="block font-semibold">
                  {s.device}
                  {s.this_device && <span className="ml-2 rounded-full bg-[#e3f3ea] px-2 py-0.5 text-[12px] font-semibold text-[#14663b]">This device</span>}
                </span>
                <span className="block text-[13px] text-muted">Last used {lastUsed(s.last_used_at)} · Signed in {fmtDate(s.created_at)}</span>
              </span>
              {!s.this_device && <Button size="sm" variant="line" className="min-h-[44px]" busy={busyId === s.id} onClick={() => signOut(s)}>Sign out</Button>}
            </div>
          ))}
          {rows.length > 1 && (
            <div className="border-t border-[#eceeea] p-4">
              <Button variant="red" className="min-h-[44px] w-full" onClick={() => setConfirmAll(true)}>Sign out all other phones and computers</Button>
            </div>
          )}
        </>}
      </Panel>

      <Panel title="Recovery code">
        {!rc ? <Spinner rows={1} /> : (
          <div className="space-y-3">
            {rc.has_code
              ? <p>You made a recovery code on {fmtDate(rc.made_at)}. It works once.</p>
              : <p>If you forget your password, a recovery code lets you set a new one from the sign-in page. Make one and write it in your register book.</p>}
            <Button variant={rc.has_code ? "line" : "blue"} className="min-h-[44px]" onClick={() => setMaking(true)}>
              {rc.has_code ? "Make a new code" : "Make a recovery code"}
            </Button>
            {rc.has_code && <p className="text-sm text-muted">The old code will stop working.</p>}
          </div>
        )}
      </Panel>

      <p className="flex flex-wrap gap-x-6">
        <Link to="/password" className="inline-flex min-h-[44px] items-center font-semibold">Change password</Link>
        <Link to="/team" className="inline-flex min-h-[44px] items-center font-semibold">Staff passwords</Link>
      </p>

      {confirmAll && (
        <Modal title="Sign out all other phones and computers?" onClose={() => setConfirmAll(false)}>
          <p className="mb-4">Anyone signed in with your number on another phone or computer will need the password again.</p>
          <div className="flex justify-end gap-2">
            <Button variant="ghost" onClick={() => setConfirmAll(false)}>Cancel</Button>
            <Button variant="red" busy={allBusy} onClick={signOutAll}>Sign them out</Button>
          </div>
        </Modal>
      )}
      {making && <MakeCode onClose={() => { setMaking(false); reloadRc(); }} />}
    </div>
  );
}

function MakeCode({ onClose }: { onClose: () => void }) {
  const [pw, setPw] = useState("");
  const [code, setCode] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true); setErr("");
    try { setCode((await api<{ code: string }>("/api/auth/recovery-code", { body: { password: pw } })).code); }
    catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  }
  if (code) return (
    <Modal title="Your recovery code" onClose={onClose}>
      <p className="mb-3 font-semibold">Write this down now. It is shown only once.</p>
      <p className="tabular mb-4 select-all rounded-lg bg-chalk px-4 py-4 text-center font-mono text-[28px] font-bold tracking-wider">{code}</p>
      <Button size="lg" className="w-full" onClick={onClose}>I've written it down</Button>
    </Modal>
  );
  return (
    <Modal title="Make a recovery code" onClose={onClose}>
      <form onSubmit={submit} className="space-y-3.5">
        <Field label="Your current password">
          <input className="input" type="password" autoComplete="current-password" value={pw} onChange={(e) => setPw(e.target.value)} required />
        </Field>
        <ErrorText>{err}</ErrorText>
        <div className="flex justify-end gap-2">
          <Button type="button" variant="ghost" onClick={onClose}>Cancel</Button>
          <Button type="submit" busy={busy}>Show the code</Button>
        </div>
      </form>
    </Modal>
  );
}
