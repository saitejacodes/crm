import { useEffect, useRef, useState, type ReactNode } from "react";
import { QRCodeSVG } from "qrcode.react";
import {
  api, ApiError, fmtDate, inr, IS_DEMO, joinUrl, todayISO, type Approved, type JoinRequest, type Member,
  type PublicJoin, type Quote,
} from "../api";
import { useAuth } from "../auth";
import { TEXT } from "../joinText";
import { Button, ErrorText, Field, Segmented, Spinner } from "../ui";
import JoinForm, { joinBody, type JoinValues } from "./JoinForm";

function addDays(iso: string, n: number) {
  const [y, m, d] = iso.split("-").map(Number);
  const x = new Date(y, m - 1, d + n);
  return `${x.getFullYear()}-${String(x.getMonth() + 1).padStart(2, "0")}-${String(x.getDate()).padStart(2, "0")}`;
}

/** A short beep and a buzz when the visitor sends the form, so the owner looks up. */
function ping() {
  try { navigator.vibrate?.(200); } catch { /* not supported */ }
  try {
    const ctx = new AudioContext();
    const o = ctx.createOscillator(), g = ctx.createGain();
    o.frequency.value = 880; g.gain.value = 0.08;
    o.connect(g).connect(ctx.destination);
    o.start(); o.stop(ctx.currentTime + 0.18);
    o.onended = () => ctx.close();
  } catch { /* no sound */ }
}

function Sheet({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  const close = useRef(onClose);
  close.current = onClose;
  useEffect(() => {
    const overflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && close.current();
    document.addEventListener("keydown", onKey);
    return () => { document.removeEventListener("keydown", onKey); document.body.style.overflow = overflow; };
  }, []);
  return (
    <div className="fixed inset-0 z-40 overflow-y-auto overscroll-contain bg-chalk sm:bg-[rgba(12,31,43,.55)] sm:p-6">
      <div role="dialog" aria-modal="true" aria-label={title} className="min-h-full bg-chalk sm:mx-auto sm:min-h-0 sm:max-w-[600px] sm:rounded-xl">
        <div className="sticky top-0 z-10 flex items-center gap-3 border-b border-line bg-white px-4 py-2 sm:rounded-t-xl">
          <h2 className="h-display flex-1 truncate text-[24px] font-bold">{title}</h2>
          <button onClick={onClose} className="min-h-[44px] min-w-[44px] rounded-md px-3 font-semibold text-muted hover:text-ink">Close</button>
        </div>
        <div className="space-y-4 px-4 pb-[calc(env(safe-area-inset-bottom)+24px)] pt-4">{children}</div>
      </div>
    </div>
  );
}

type Stage = { s: "qr" } | { s: "approve"; jr: JoinRequest; stale?: boolean } | { s: "done"; r: Approved };

/** "Add member": show a QR, wait for the visitor's form, check it, take the money, approve.
 *  Opened with `requestId` it goes straight to a form that is already waiting. */
export default function AddMemberSheet({ requestId, onClose }: { requestId?: number; onClose: (changed: boolean) => void }) {
  const [stage, setStage] = useState<Stage>({ s: "qr" });
  const [changed, setChanged] = useState(false);
  const [loadErr, setLoadErr] = useState("");

  const load = (id: number, stale = false) => {
    setLoadErr("");
    api<JoinRequest>(`/api/join-requests/${id}`).then((jr) => setStage({ s: "approve", jr, stale })).catch((e) => setLoadErr(e.message));
  };
  useEffect(() => { if (requestId) load(requestId); }, [requestId]);

  // Closing never cancels a QR: someone may still be typing on their phone. An unopened QR runs out by itself.
  const close = () => onClose(changed);
  const title = stage.s === "done" ? "Member added" : stage.s === "approve" ? "Check and approve" : "Add member";
  return (
    <Sheet title={title} onClose={close}>
      {stage.s === "qr" && requestId && (loadErr ? (
        <div className="space-y-3 rounded-xl border border-line bg-white p-4">
          <ErrorText>{`Couldn't open this form: ${loadErr}`}</ErrorText>
          <div className="flex gap-2"><Button onClick={() => load(requestId)}>Try again</Button><Button variant="ghost" onClick={close}>Close</Button></div>
        </div>
      ) : <Spinner />)}
      {stage.s === "qr" && !requestId && <QrStage onSubmitted={(jr) => setStage({ s: "approve", jr })} />}
      {stage.s === "approve" && <ApproveStage key={stage.jr.edits} jr={stage.jr} stale={stage.stale} onRejected={() => { setChanged(true); onClose(true); }}
        onStale={() => load(stage.jr.id, true)} onApproved={(r) => { setChanged(true); setStage({ s: "done", r }); }} />}
      {stage.s === "done" && <DoneStage r={stage.r} onDone={() => onClose(true)} />}
    </Sheet>
  );
}

function QrStage({ onSubmitted }: { onSubmitted: (jr: JoinRequest) => void }) {
  const [tab, setTab] = useState<"scan" | "fill">("scan");
  const [req, setReq] = useState<{ id: number; token: string; until: number } | null>(null);
  const [now, setNow] = useState(Date.now());
  const [showLink, setShowLink] = useState(false);
  const [err, setErr] = useState("");
  const done = useRef(onSubmitted);
  done.current = onSubmitted;

  const fresh = () => {
    setErr(""); setShowLink(false);
    api<{ id: number; token: string; seconds_left: number }>("/api/join-requests", { method: "POST" })
      .then((r) => setReq({ id: r.id, token: r.token, until: Date.now() + r.seconds_left * 1000 }))
      .catch((e) => setErr(e.message));
  };
  const started = useRef(false); // React's dev double-run must not make two QRs
  useEffect(() => { if (!started.current) { started.current = true; fresh(); } }, []);
  useEffect(() => { const t = window.setInterval(() => setNow(Date.now()), 1000); return () => window.clearInterval(t); }, []);
  const left = req ? Math.max(0, Math.round((req.until - now) / 1000)) : 0;
  const live = !!req && left > 0;
  // while the QR is live, check every 3 seconds whether they have sent the form
  useEffect(() => {
    if (!req || !live) return;
    let stop = false;
    const tick = async () => {
      try {
        const jr = await api<JoinRequest>(`/api/join-requests/${req.id}`);
        if (!stop && jr.state === "submitted") { stop = true; ping(); done.current(jr); }
      } catch { /* try again next tick */ }
    };
    const t = window.setInterval(tick, 3000);
    return () => { stop = true; window.clearInterval(t); };
  }, [req, live]);

  const url = req ? joinUrl(req.token) : "";

  return (<>
    <Segmented label="How" value={tab} onChange={setTab} options={[{ value: "scan", label: "Scan to fill" }, { value: "fill", label: "Fill it myself" }]} />
    {tab === "scan" && (
      <div className="flex flex-col items-center gap-3 rounded-xl border border-line bg-white p-5 text-center">
        <p>Ask them to scan this with their phone camera. The form opens on their phone.</p>
        <div className="rounded-xl border border-line bg-white p-2">
          {live ? <QRCodeSVG value={url} size={260} marginSize={1} level="M"
            imageSettings={{ src: "/logo.png", height: 48, width: 48, excavate: true }} />
            : <div className="flex h-[260px] w-[260px] items-center justify-center">{err ? null : req ? <span className="text-muted">This QR has run out.</span> : <Spinner />}</div>}
        </div>
        {live && <p className="tabular text-lg font-semibold">Valid for {Math.floor(left / 60)}:{String(left % 60).padStart(2, "0")}</p>}
        {live && <p className="flex items-center gap-2 text-muted"><span aria-hidden className="h-2 w-2 animate-pulse rounded-full bg-plate-green" />Waiting for them to fill…</p>}
        <ErrorText>{err}</ErrorText>
        {showLink && live && <p className="w-full break-all rounded-md bg-chalk px-3 py-2 text-left text-sm">{url}</p>}
        <div className="grid w-full grid-cols-2 gap-2">
          <Button variant={live ? "line" : "blue"} onClick={fresh}>New QR</Button>
          {live && <Button variant="line" onClick={() => setShowLink(!showLink)}>{showLink ? "Hide link" : "Show link"}</Button>}
          {live && <Button variant="line" onClick={() => navigator.clipboard?.writeText(url).then(() => setErr(""), () => setShowLink(true))}>Copy link</Button>}
          {live && <a className="inline-flex min-h-[44px] items-center justify-center rounded-md border border-[#cfd3ce] bg-white px-4 font-semibold text-ink hover:border-ink hover:text-ink"
            href={`https://wa.me/?text=${encodeURIComponent(`Fill the SV Fitness Gym admission form (valid 20 minutes): ${url}`)}`} target="_blank" rel="noopener">Share on WhatsApp</a>}
        </div>
        {IS_DEMO && live && <SimulateVisitor token={req!.token} />}
      </div>
    )}
    {/* kept mounted while hidden, so switching tabs or a QR running out never loses what the owner typed */}
    <div hidden={tab !== "fill"}>
      <FillMyself reqId={req?.id ?? null} onSent={onSubmitted} />
    </div>
  </>);
}

type FormInfo = Pick<PublicJoin, "plans" | "terms">;

/** No smartphone: the owner types the paper form into the same form. It works even after the QR runs out. */
function FillMyself({ reqId, onSent }: { reqId: number | null; onSent: (jr: JoinRequest) => void }) {
  const [info, setInfo] = useState<FormInfo | null>(null);
  const [values, setValues] = useState<JoinValues | undefined>();
  const [resets, setResets] = useState(0);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const load = () => api<FormInfo>("/api/join-requests/form").then(setInfo).catch((e) => setErr(e.message));
  useEffect(() => { load(); }, []);
  if (!info) return <Spinner error={err || null} />;
  async function send(v: JoinValues) {
    if (!reqId) return;
    setValues(v); setBusy(true); setErr("");
    try { onSent(await api<JoinRequest>(`/api/join-requests/${reqId}/fill`, { body: joinBody(v, info!.terms.version) })); }
    catch (e) {
      setErr((e as Error).message);
      if (e instanceof ApiError && e.status === 409) { setValues({ ...v, agree: false }); setResets((n) => n + 1); load(); }
    } finally { setBusy(false); }
  }
  return <JoinForm key={resets} t={TEXT.en} plans={info.plans} terms={info.terms.text} initial={values}
    submitLabel="Next: check and approve" busy={busy || !reqId} err={err} onSubmit={send} />;
}

function SimulateVisitor({ token }: { token: string }) {
  const [busy, setBusy] = useState(false);
  async function go() {
    setBusy(true);
    const info = await api<PublicJoin>(`/api/public/join/${encodeURIComponent(token)}`);
    await api(`/api/public/join/${encodeURIComponent(token)}`, {
      body: {
        name: "Kiran Reddy", phone: "9849012345", gender: "male", dob: "1998-03-12", guardian_name: "Venkat Reddy",
        address: "Vinayaka Hills, Almasguda", height_cm: 175, weight_kg: 82, qualification: "B.Com", purpose: "Weight loss",
        preferred_timings: "Morning", emergency_contact_name: "Venkat Reddy", emergency_contact_phone: "9849000011",
        preferred_plan_id: info.plans[0]?.id ?? null, utr: null, health_note: null, agree: true, signed_name: "Kiran Reddy",
        terms_version: info.terms.version,
      },
    }).finally(() => setBusy(false));
  }
  return <Button variant="ghost" busy={busy} onClick={go}>Demo: pretend a visitor filled it</Button>;
}

function ApproveStage({ jr, stale, onApproved, onRejected, onStale }:
  { jr: JoinRequest; stale?: boolean; onApproved: (r: Approved) => void; onRejected: () => void; onStale: () => void }) {
  const { user } = useAuth();
  const isOwner = user?.role === "owner";
  const today = todayISO();
  const match = jr.warnings.phone_match ?? [];
  const [renew, setRenew] = useState<number | null>(null);
  const renewing = match.find((m) => m.member_id === renew) ?? null;
  const [d, setD] = useState({ name: jr.name ?? "", phone: jr.phone ?? "", gender: jr.gender ?? "", dob: jr.dob ?? "", address: jr.address ?? "" });
  const [quotes, setQuotes] = useState<Quote[] | null>(null);
  const [planId, setPlanId] = useState<number | null>(jr.preferred_plan_id);
  const [method, setMethod] = useState<"upi" | "cash">(jr.utr ? "upi" : "cash");
  const [utr, setUtr] = useState(jr.utr ?? "");
  const [start, setStart] = useState(today);
  const [custom, setCustom] = useState(false);
  const [amount, setAmount] = useState("");
  const [reason, setReason] = useState("");
  const [rejecting, setRejecting] = useState(false);
  const [why, setWhy] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api<Quote[]>(`/api/quotes${renew ? `?member_id=${renew}` : ""}`)
      .then((q) => { setQuotes(q); setPlanId((p) => (q.some((x) => x.plan_id === p) ? p : q[0]?.plan_id ?? null)); })
      .catch((e) => setErr(e.message));
  }, [renew]);

  const q = quotes?.find((x) => x.plan_id === planId);
  const running = renewing && renewing.end_date && renewing.end_date >= today && renewing.status !== "expired";
  const from = renewing ? (running ? addDays(renewing.end_date!, 1) : today) : start;
  const till = q ? addDays(from, q.duration_days - 1) : null;
  const price = custom && amount !== "" ? Number(amount) : q?.price ?? 0;
  const first = (s: string | null) => (s ?? "").split(" ")[0];

  async function approve() {
    if (!q) return;
    setBusy(true); setErr("");
    const fields: Record<string, string | null> = {};
    for (const k of ["name", "phone", "gender", "dob", "address"] as const) if ((d[k] || null) !== (jr[k] || null)) fields[k] = d[k] || null;
    try {
      onApproved(await api<Approved>(`/api/join-requests/${jr.id}/approve`, {
        body: {
          plan_id: q.plan_id, method, utr: method === "upi" && utr ? utr : null, start_date: renewing ? null : start,
          renew_member_id: renew, fields: Object.keys(fields).length ? fields : null, edits: jr.edits,
          ...(custom ? { custom_amount: Number(amount), reason: reason.trim() } : {}),
        },
      }));
    } catch (e) {
      // they edited the form on their phone while the owner was looking: show the new details
      if (e instanceof ApiError && e.status === 409 && e.message.includes("changed their details")) onStale();
      else setErr((e as Error).message);
    } finally { setBusy(false); }
  }
  async function reject() {
    setBusy(true); setErr("");
    try { await api(`/api/join-requests/${jr.id}/reject`, { body: { reason: why } }); onRejected(); }
    catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  }

  const more: [string, ReactNode][] = [
    ["Father / husband", jr.guardian_name], ["Height", jr.height_cm && `${jr.height_cm} cm`], ["Weight", jr.weight_kg && `${jr.weight_kg} kg`],
    ["Qualification", jr.qualification], ["Purpose", jr.purpose], ["Timing", jr.preferred_timings],
    ["Emergency", [jr.emergency_contact_name, jr.emergency_contact_phone].filter(Boolean).join(", ")], ["Signed as", jr.signed_name],
  ];
  return (<>
    {stale && <p role="alert" className="rounded-lg bg-plate-yellow-soft px-4 py-3 font-semibold text-[#6b5100]">They just changed their details on their phone. Check them again.</p>}
    {match.map((m) => (
      <div key={m.member_id} className="space-y-2 rounded-lg bg-plate-yellow-soft px-4 py-3 text-[#6b5100]">
        <p><strong>This number belongs to {m.name} ({m.code})</strong>{m.end_date ? `, plan till ${fmtDate(m.end_date)}` : ", no plan"}. Renew {first(m.name)} instead?</p>
        <button type="button" aria-pressed={renew === m.member_id} onClick={() => setRenew(renew === m.member_id ? null : m.member_id)}
          className={`min-h-[44px] rounded-md border-2 px-4 font-semibold ${renew === m.member_id ? "border-[#6b5100] bg-[#6b5100] text-white" : "border-[#6b5100] bg-white"}`}>
          {renew === m.member_id ? `Renewing ${first(m.name)}` : `Renew ${first(m.name)} instead`}
        </button>
        {renew !== m.member_id && <p className="text-sm">Family sharing a phone? Leave it and add them as a new member.</p>}
      </div>
    ))}
    {jr.warnings.utr_used && <p className="rounded-lg bg-plate-yellow-soft px-4 py-3 text-[#6b5100]">{jr.warnings.utr_used}</p>}
    {jr.warnings.name_vs_signature && <p className="rounded-lg bg-plate-yellow-soft px-4 py-3 text-[#6b5100]">{jr.warnings.name_vs_signature}</p>}

    {!renewing && (
      <section className="space-y-3 rounded-xl border border-line bg-white p-4">
        <h3 className="font-semibold">Request #{jr.request_no}: their details</h3>
        <div className="grid grid-cols-2 gap-3">
          <div className="col-span-2"><Field label="Name"><input className="input" value={d.name} onChange={(e) => setD({ ...d, name: e.target.value })} /></Field></div>
          <Field label="Mobile"><input className="input tabular" inputMode="tel" value={d.phone} onChange={(e) => setD({ ...d, phone: e.target.value.replace(/\D/g, "").slice(-10) })} /></Field>
          <Field label="Date of birth"><input className="input" type="date" value={d.dob} max={today} onChange={(e) => setD({ ...d, dob: e.target.value })} /></Field>
        </div>
        <Segmented label="Sex" value={d.gender as "male" | "female"} onChange={(g) => setD({ ...d, gender: g })}
          options={[{ value: "male", label: "Male" }, { value: "female", label: "Female" }]} />
        <Field label="Address"><input className="input" value={d.address} onChange={(e) => setD({ ...d, address: e.target.value })} /></Field>
        <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-sm">
          {more.filter(([, v]) => v).flatMap(([k, v]) => [<dt key={`k${k}`} className="text-muted">{k}</dt>, <dd key={`v${k}`}>{v}</dd>])}
        </dl>
        {jr.health_note && <p className="rounded-md bg-chalk px-3 py-2 text-sm"><span className="font-semibold">Health (private):</span> {jr.health_note}</p>}
      </section>
    )}

    <section className="space-y-3 rounded-xl border border-line bg-white p-4">
      <h3 className="font-semibold">Plan and payment{jr.preferred_plan ? <span className="font-normal text-muted"> · they picked {jr.preferred_plan}</span> : null}</h3>
      {!quotes ? <Spinner rows={1} /> : (
        <div role="radiogroup" aria-label="Plan" className="grid grid-cols-2 gap-2">
          {quotes.map((x) => (
            <button type="button" role="radio" aria-checked={x.plan_id === planId} key={x.plan_id} onClick={() => setPlanId(x.plan_id)}
              className={`min-h-[60px] rounded-lg border-2 px-3 py-2 text-left ${x.plan_id === planId ? "border-plate-blue bg-plate-blue-soft" : "border-line bg-white"}`}>
              <span className="block font-semibold">{x.plan_name}</span>
              <span className="tabular block text-sm">{x.discount ? <><s className="text-muted">{inr(x.list_price)}</s> </> : null}{inr(x.price)}</span>
            </button>
          ))}
        </div>
      )}
      <Segmented label="Paid by" value={method} onChange={setMethod} options={[{ value: "upi", label: "UPI" }, { value: "cash", label: "Cash" }]} />
      {method === "upi" && <Field label="Transaction ID (optional)"><input className="input tabular" value={utr} onChange={(e) => setUtr(e.target.value.replace(/[^A-Za-z0-9]/g, "").slice(0, 30))} /></Field>}
      {!renewing && <Field label="Start date" hint="Today, or the day they really started (up to a month back).">
        <input className="input" type="date" value={start} min={addDays(today, -31)} max={today} onChange={(e) => setStart(e.target.value || today)} />
      </Field>}
      {isOwner && (
        <label className="flex min-h-[44px] items-center gap-3"><input type="checkbox" className="h-5 w-5" checked={custom} onChange={(e) => setCustom(e.target.checked)} />Custom price</label>
      )}
      {isOwner && custom && (
        <div className="grid grid-cols-[1fr_2fr] gap-3">
          <Field label="Amount (₹)"><input className="input tabular" inputMode="numeric" value={amount} onChange={(e) => setAmount(e.target.value.replace(/\D/g, "").slice(0, 6))} /></Field>
          <Field label="Why (needed)"><input className="input" value={reason} onChange={(e) => setReason(e.target.value)} maxLength={120} placeholder="e.g. student, family of member" /></Field>
        </div>
      )}
      {q && <p className="tabular text-lg"><strong>Valid till {fmtDate(till)}</strong> · {inr(price)}</p>}
    </section>

    <ErrorText>{err}</ErrorText>
    {!rejecting ? (<>
      <Button size="lg" busy={busy} disabled={!q || (custom && (amount === "" || reason.trim().length < 3))} onClick={approve}>{renewing ? `Renew ${first(renewing.name)}` : "Approve & add member"}</Button>
      <Button variant="ghost" className="w-full" onClick={() => setRejecting(true)}>Reject</Button>
    </>) : (
      <div className="space-y-3 rounded-xl border border-line bg-white p-4">
        <Field label="Why?"><input className="input" value={why} onChange={(e) => setWhy(e.target.value)} maxLength={200} placeholder="e.g. filled twice, not joining" autoFocus /></Field>
        <div className="flex gap-2">
          <Button variant="red" busy={busy} disabled={why.trim().length < 2} onClick={reject}>Reject</Button>
          <Button variant="ghost" onClick={() => setRejecting(false)}>Back</Button>
        </div>
      </div>
    )}
  </>);
}

function DoneStage({ r, onDone }: { r: Approved; onDone: () => void }) {
  const [finger, setFinger] = useState(r.member.has_fingerprint);
  useEffect(() => {
    if (finger) return;
    let n = 0; // stop after 5 minutes; the member page shows it later anyway
    const t = window.setInterval(() => {
      if (++n > 60) return window.clearInterval(t);
      api<Member>(`/api/members/${r.member.id}`).then((m) => m.has_fingerprint && setFinger(true)).catch(() => {});
    }, 5000);
    return () => window.clearInterval(t);
  }, [finger, r.member.id]);
  const first = r.member.name.split(" ")[0];
  return (
    <div className="space-y-4 rounded-xl border border-line bg-white p-6 text-center">
      <div className="mx-auto flex h-16 w-16 items-center justify-center rounded-full bg-plate-green text-white">
        <svg width="32" height="32" viewBox="0 0 24 24" aria-hidden><path d="M4 12.5l5 5 11-11" fill="none" stroke="currentColor" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round" /></svg>
      </div>
      <p className="text-lg"><strong>{first} is a member now ({r.member.code}).</strong></p>
      <p className="tabular text-muted">Receipt {r.receipt_no} · {inr(r.amount)} · till {fmtDate(r.valid_till)}</p>
      <div className="rounded-lg bg-chalk px-4 py-4">
        <p>Ask them to put a finger on the machine:</p>
        <p className="h-display tabular text-[44px] font-bold leading-tight">User ID {r.machine_user_id}</p>
        {r.sync_mode === "off" && <p className="text-sm text-[#6b5100]">The machine is read-only for now, so add User ID {r.machine_user_id} on the machine by hand.</p>}
        <p className={`mt-2 font-semibold ${finger ? "text-[#14663b]" : "text-muted"}`}>{finger ? "Fingerprint saved" : "Waiting for the fingerprint…"}</p>
      </div>
      <Button size="lg" onClick={onDone}>Done</Button>
    </div>
  );
}
