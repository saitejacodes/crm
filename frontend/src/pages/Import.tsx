import { useMemo, useState, type ChangeEvent } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { api, downloadFile, fmtDate, IS_DEMO, type ImportCheck, type ImportRow, type Plan } from "../api";
import { useApi } from "../hooks";
import { Button, Empty, ErrorText, Field, PageTitle, Panel, Segmented } from "../ui";

type Typed = { name: string; phone: string; machine_user_id: string; plan: string; paid_till: string };
const blank = (plan = "Monthly"): Typed => ({ name: "", phone: "", machine_user_id: "", plan, paid_till: "" });

function toBase64(file: File): Promise<string> {
  return new Promise((ok, fail) => {
    const r = new FileReader();
    r.onload = () => ok(String(r.result).split(",", 2)[1] ?? "");
    r.onerror = () => fail(new Error("Couldn't read the file."));
    r.readAsDataURL(file);
  });
}

type Done = { added: number; updated: number; linked_to_machine: number; skipped: number; need_fingerprint: number };

/** "Add as member" on the Machine page lands here with the machine ID and name filled in. */
function fromMachine(sp: URLSearchParams): Typed | null {
  const pin = sp.get("pin");
  if (!pin) return null;
  const raw = (sp.get("name") ?? "").trim();
  const name = raw === raw.toUpperCase() ? raw.toLowerCase().replace(/\b\w/g, (c) => c.toUpperCase()) : raw;
  return { ...blank(), name, machine_user_id: pin };
}

export default function Import() {
  const nav = useNavigate();
  const [sp] = useSearchParams();
  const { data: plans } = useApi<Plan[]>("/api/plans");
  const pre = fromMachine(sp);
  const [how, setHow] = useState<"file" | "type">(pre ? "type" : "file");
  const [payload, setPayload] = useState<Record<string, unknown> | null>(null);
  const [check, setCheck] = useState<ImportCheck | null>(null);
  const [only, setOnly] = useState<"problems" | "all">("problems");
  const [typed, setTyped] = useState<Typed[]>([pre ?? blank()]);
  const [done, setDone] = useState<Done | null>(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);

  async function runCheck(body: Record<string, unknown>) {
    setBusy(true); setErr(""); setCheck(null);
    try {
      const r = await api<ImportCheck>("/api/import/check", { body });
      setPayload(body); setCheck(r); setOnly(r.totals.errors ? "problems" : "all");
    } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  }
  async function onFile(e: ChangeEvent<HTMLInputElement>) {
    const f = e.target.files?.[0];
    e.target.value = "";
    if (!f) return;
    if (f.size > 2_000_000) { setErr("The file is too big. Keep it under 2 MB (save just the members sheet)."); return; }
    try { await runCheck({ filename: f.name, content_b64: await toBase64(f) }); } catch (x) { setErr((x as Error).message); }
  }
  async function save(skipErrors = false) {
    if (!payload) return;
    setBusy(true); setErr("");
    try { setDone(await api("/api/import/commit", { body: { ...payload, skip_errors: skipErrors } })); setCheck(null); }
    catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  }
  const setRow = (i: number, k: keyof Typed) => (e: { target: { value: string } }) =>
    setTyped(typed.map((r, j) => (j === i ? { ...r, [k]: e.target.value } : r)));

  if (done) return (
    <div className="space-y-5">
      <PageTitle>Members brought in</PageTitle>
      <Panel>
        <p className="text-lg">
          <strong>{done.added}</strong> added, <strong>{done.updated}</strong> updated
          {done.linked_to_machine > 0 && <>, <strong>{done.linked_to_machine}</strong> matched to people already on the machine</>}.
        </p>
        {done.skipped > 0 && <p className="mt-1 text-[#a51f30]">{done.skipped} {done.skipped === 1 ? "row with a mistake was" : "rows with mistakes were"} left out. Fix them and bring them in again.</p>}
        <p className="mt-1 text-muted">Their plans run till the date you gave. No money is recorded for them, so this month's collection is unchanged.</p>
        {done.need_fingerprint > 0 && <p className="mt-1 text-muted">{done.need_fingerprint} of them have no fingerprint saved here yet. They can keep using the machine; the app saves it once the machine sends it.</p>}
        <div className="mt-4 flex flex-wrap gap-2">
          <Button onClick={() => nav("/members")}>See members</Button>
          <Button variant="line" onClick={() => nav("/machine/go-live")}>Go-live checklist</Button>
          <Button variant="ghost" onClick={() => { setDone(null); setTyped([blank()]); setPayload(null); }}>Bring in more</Button>
        </div>
      </Panel>
    </div>
  );

  return (
    <div className="space-y-5">
      <Link to="/members" className="inline-block text-sm font-semibold text-muted hover:text-ink">Back to members</Link>
      <PageTitle>Bring in existing members</PageTitle>
      <p className="max-w-[65ch] text-muted">
        Add the members you already have, with the date they have paid till. Nothing is saved until you check the list and tap Save.
        These plans carry no money, so they don't change what you collected.
      </p>

      {!check && (<>
        <Segmented label="How" value={how} onChange={setHow}
          options={[{ value: "file", label: "From Excel or CSV" }, { value: "type", label: "Type them in" }]} />

        {how === "file" ? (
          <Panel>
            <ol className="list-decimal space-y-2 pl-5">
              <li>
                <button className="font-semibold text-plate-blue underline" onClick={() => downloadFile("/api/import/template.csv", "members-template.csv")}>Download the template</button>
                {" "}and fill one row per member. Your own register sheet also works if it has columns for name, phone, plan and paid till.
              </li>
              <li>Write dates day first, like 31-12-2026. Add the machine user ID if you know it.</li>
              <li>
                <label className="inline-flex min-h-[44px] cursor-pointer items-center rounded-md bg-plate-blue px-4 font-semibold text-white hover:bg-plate-blue-dark">
                  {busy ? "Checking…" : "Choose the file"}
                  <input type="file" accept=".csv,.xlsx,.xlsm,text/csv" className="sr-only" onChange={onFile} disabled={busy} />
                </label>
                {IS_DEMO && <Button variant="line" className="ml-2" busy={busy} onClick={async () => {
                  const { SAMPLE_CSV } = await import("../demo/server");
                  runCheck({ filename: "sample-register.csv", content_b64: btoa(SAMPLE_CSV()) });
                }}>Try a sample register</Button>}
              </li>
            </ol>
          </Panel>
        ) : (
          <Panel>
            <div className="space-y-4">
              {typed.map((r, i) => (
                <div key={i} className="grid grid-cols-2 gap-2.5 border-b border-[#eceeea] pb-4 last:border-b-0 sm:grid-cols-[1.4fr_1fr_.7fr_1fr_1fr]">
                  <div className="col-span-2 sm:col-span-1"><Field label="Name"><input className="input" value={r.name} onChange={setRow(i, "name")} /></Field></div>
                  <Field label="Mobile"><input className="input" inputMode="tel" value={r.phone} onChange={setRow(i, "phone")} /></Field>
                  <Field label="Machine ID"><input className="input" inputMode="numeric" value={r.machine_user_id} onChange={setRow(i, "machine_user_id")} placeholder="if known" /></Field>
                  <Field label="Plan">
                    <select className="input" value={r.plan} onChange={setRow(i, "plan")}>
                      {plans?.map((p) => <option key={p.id}>{p.name}</option>)}
                    </select>
                  </Field>
                  <Field label="Paid till"><input className="input" type="date" value={r.paid_till} onChange={setRow(i, "paid_till")} /></Field>
                </div>
              ))}
            </div>
            <div className="mt-4 flex flex-wrap gap-2">
              <Button variant="line" onClick={() => setTyped([...typed, blank(typed[typed.length - 1]?.plan)])}>Add another</Button>
              {typed.length > 1 && <Button variant="ghost" onClick={() => setTyped(typed.slice(0, -1))}>Remove last</Button>}
              <Button busy={busy} onClick={() => runCheck({ rows: typed.filter((r) => r.name.trim() || r.phone.trim()) })}>Check {typed.length === 1 ? "this member" : `these ${typed.length}`}</Button>
            </div>
          </Panel>
        )}
      </>)}

      <ErrorText>{err}</ErrorText>
      {check && <CheckResult check={check} only={only} setOnly={setOnly} busy={busy} onSave={save} onBack={() => setCheck(null)} typed={how === "type"} />}
    </div>
  );
}

function CheckResult({ check, only, setOnly, busy, onSave, onBack, typed }: {
  check: ImportCheck; only: "problems" | "all"; setOnly: (v: "problems" | "all") => void;
  busy: boolean; onSave: (skipErrors: boolean) => void; onBack: () => void; typed: boolean;
}) {
  const t = check.totals;
  const rows = useMemo(() => check.rows.filter((r) => only === "all" || r.errors.length || r.warnings.length), [check, only]);
  const ok = t.errors === 0;
  return (
    <Panel title="Check the list" aside={`${t.rows} ${t.rows === 1 ? "row" : "rows"}`} pad={false}>
      <div className="space-y-3 px-5 py-4">
        <p className="text-[17px]">
          <strong>{t.add}</strong> to add, <strong>{t.update}</strong> already here (will be updated)
          {t.errors > 0 && <>, <strong className="text-[#a51f30]">{t.errors} with mistakes</strong></>}.
        </p>
        {!check.machine_read && <p className="text-sm text-muted">The machine hasn't been read yet, so machine IDs aren't checked against it.</p>}
        {ok ? <p className="text-sm text-muted">Yellow notes are just for you to look at. They don't stop saving.</p>
          : <p className="text-sm text-[#a51f30]">Fix the rows in red {typed ? "above" : "in the file and choose it again"}, or save only the good rows.</p>}
        <Segmented label="Show" value={only} onChange={setOnly}
          options={[{ value: "problems", label: `Needs a look ${check.rows.filter((r) => r.errors.length || r.warnings.length).length}` }, { value: "all", label: `All ${t.rows}` }]} />
      </div>
      {rows.length ? rows.map((r) => <RowLine key={r.row} r={r} typed={typed} />) : <Empty>Every row looks right.</Empty>}
      <div className="flex flex-wrap gap-2 border-t border-[#eceeea] px-5 py-4">
        <Button onClick={() => onSave(false)} busy={busy} disabled={!ok || t.add + t.update === 0}>Save {t.add + t.update} {t.add + t.update === 1 ? "member" : "members"}</Button>
        {!ok && t.add + t.update > 0 && <Button variant="line" onClick={() => onSave(true)} busy={busy}>Save the {t.add + t.update} good {t.add + t.update === 1 ? "row" : "rows"}, leave out the red</Button>}
        <Button variant="ghost" onClick={onBack}>{typed ? "Edit the rows" : "Choose another file"}</Button>
      </div>
    </Panel>
  );
}

function RowLine({ r, typed }: { r: ImportRow; typed: boolean }) {
  return (
    <div className="border-b border-[#eceeea] px-5 py-3 last:border-b-0">
      <div className="flex flex-wrap items-baseline gap-x-2">
        <span className="text-[13px] text-muted">{typed ? `#${r.row - 1}` : `Row ${r.row}`}</span>
        <span className="font-semibold">{r.name || "No name"}</span>
        {r.action === "update" && <span className="rounded bg-chalk px-1.5 text-[12px] font-semibold text-muted">already here</span>}
      </div>
      <div className="text-[13px] text-muted">
        {[r.phone, r.plan, r.paid_till && `till ${fmtDate(r.paid_till)}`, r.machine_user_id && `machine ID ${r.machine_user_id}${r.machine_name ? ` (${r.machine_name} on the machine)` : ""}`].filter(Boolean).join(" · ")}
      </div>
      {r.errors.map((e) => <div key={e} className="text-sm text-[#a51f30]">{e}</div>)}
      {r.warnings.map((w) => <div key={w} className="text-sm text-[#6b5100]">{w}</div>)}
    </div>
  );
}
