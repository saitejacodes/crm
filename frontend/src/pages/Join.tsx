import { useState, type FormEvent, type ReactNode } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { ageFrom, api, todayISO } from "../api";
import { useAuth } from "../auth";
import SignaturePad from "../components/SignaturePad";
import { useApi } from "../hooks";
import { Button, ErrorText, Field, PlateMark, Spinner } from "../ui";
import { TERMS } from "../terms";

const PURPOSES = ["Weight loss", "Muscle gain", "General fitness", "Sports training"];
const TIMINGS = ["Morning", "Afternoon", "Evening"];

/** Shrink a phone photo to a small JPEG so it stores quickly. */
function shrinkPhoto(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.onload = () => {
      const max = 360, k = Math.min(1, max / Math.max(img.width, img.height));
      const c = Object.assign(document.createElement("canvas"), { width: Math.round(img.width * k), height: Math.round(img.height * k) });
      c.getContext("2d")!.drawImage(img, 0, 0, c.width, c.height);
      URL.revokeObjectURL(img.src);
      resolve(c.toDataURL("image/jpeg", 0.8));
    };
    img.onerror = () => reject(new Error("Couldn't read that photo. Try another one."));
    img.src = URL.createObjectURL(file);
  });
}

function Chips({ options, value, onChange, label }: { options: string[]; value: string; onChange: (v: string) => void; label: string }) {
  return (
    <div role="radiogroup" aria-label={label} className="flex flex-wrap gap-2">
      {options.map((o) => (
        <button type="button" role="radio" aria-checked={value === o} key={o} onClick={() => onChange(o)}
          className={`min-h-[42px] rounded-lg border-2 px-3.5 text-[15px] font-semibold ${value === o ? "border-plate-blue bg-plate-blue-soft text-ink" : "border-line bg-white text-ink"}`}>
          {o}
        </button>
      ))}
    </div>
  );
}

function Section({ n, title, children }: { n: number; title: string; children: ReactNode }) {
  return (
    <section className="rounded-xl border border-line bg-white p-4 sm:p-5">
      <h2 className="h-display mb-3.5 flex items-center gap-2.5 text-[22px] font-semibold">
        <span className="flex h-7 w-7 items-center justify-center rounded-full bg-rubber text-[15px] text-white">{n}</span>{title}
      </h2>
      <div className="space-y-3.5">{children}</div>
    </section>
  );
}

export default function Join() {
  const [params] = useSearchParams();
  const token = params.get("t") ?? "";
  const { user } = useAuth();
  const nav = useNavigate();
  const { data: check } = useApi<{ valid: boolean; gym_name: string }>(`/api/join/check?token=${encodeURIComponent(token)}`);
  const [f, setF] = useState({
    name: "", guardian_name: "", dob: "", qualification: "", purpose: "", preferred_timings: "",
    address: "", phone: "", gender: "", height_cm: "", weight_kg: "",
  });
  const [otherPurpose, setOtherPurpose] = useState(false);
  const [photo, setPhoto] = useState<string | null>(null);
  const [signature, setSignature] = useState<string | null>(null);
  const [agree, setAgree] = useState(false);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState<{ code: string; name: string; phone: string } | null>(null);
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });
  const age = ageFrom(f.dob);

  async function submit(e: FormEvent) {
    e.preventDefault();
    const missing = !f.gender ? "Pick male or female" : !f.purpose.trim() ? "Pick your purpose of joining"
      : !f.preferred_timings ? "Pick your preferred timing" : !signature ? "Please sign in the box"
      : !agree ? "Please tick that you agree to the rules" : "";
    if (missing) { setErr(missing); return; }
    setErr("");
    setBusy(true);
    try {
      const r = await api<{ code: string; name: string; phone: string }>("/api/join", {
        body: { ...f, token, height_cm: Number(f.height_cm), weight_kg: Number(f.weight_kg), photo, signature, agree },
      });
      setDone(r);
      window.scrollTo(0, 0);
    } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  }

  const shell = (body: ReactNode) => (
    <div className="min-h-screen bg-chalk">
      <header className="flex items-center gap-3 bg-rubber px-4 py-3 text-chalk">
        <PlateMark size={36} />
        <div>
          <div className="h-display text-[20px] font-bold leading-none">{check?.gym_name ?? "Gym"}</div>
          <div className="text-[13px] text-[#a3abaf]">Admission form</div>
        </div>
      </header>
      <main className="mx-auto max-w-[560px] px-4 pb-16 pt-5">{body}</main>
    </div>
  );

  if (!check) return shell(<Spinner />);

  if (done) {
    const first = done.name.split(" ")[0];
    return shell(
      <div className="space-y-4 rounded-xl border border-line bg-white p-6 text-center">
        <div className="mx-auto flex h-14 w-14 items-center justify-center rounded-full bg-plate-green text-white">
          <svg width="28" height="28" viewBox="0 0 24 24" aria-hidden><path d="M4 12.5l5 5 11-11" fill="none" stroke="currentColor" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round" /></svg>
        </div>
        <h1 className="h-display text-[30px] font-bold leading-tight">Welcome, {first}!</h1>
        <p>Your member number is <strong className="h-display text-[22px]">{done.code}</strong></p>
        <p className="text-muted">Tell the front desk you're done, and they'll start your plan.</p>
        <div className="rounded-lg bg-chalk px-4 py-3 text-left text-sm">
          <div className="font-semibold">Your gym app login</div>
          <div>Mobile number: <span className="tabular font-semibold">{done.phone}</span></div>
          <div>First password: your mobile number (you can change it later)</div>
        </div>
        {user ? <Button size="lg" onClick={() => nav("/")}>Back to the app</Button>
          : <Button size="lg" onClick={() => nav(`/login?next=${encodeURIComponent("/")}`)}>Open the gym app</Button>}
      </div>,
    );
  }

  if (!check.valid) {
    return shell(
      <div className="space-y-2 rounded-xl border border-line bg-white p-6 text-center">
        <h1 className="h-display text-[26px] font-bold">This form link has expired</h1>
        <p className="text-muted">Ask the gym to show a new QR code, then scan it again.</p>
      </div>,
    );
  }

  return shell(
    <form onSubmit={submit} className="space-y-4">
      <p className="text-muted">Fill this in once. It takes about 2 minutes. Everything is required except the photo.</p>

      <Section n={1} title="About you">
        <Field label="Full name"><input className="input" value={f.name} onChange={set("name")} required minLength={2} autoComplete="name" /></Field>
        <Field label="Father's or husband's name"><input className="input" value={f.guardian_name} onChange={set("guardian_name")} required minLength={2} /></Field>
        <div className="grid grid-cols-[1fr_auto] items-end gap-3">
          <Field label="Date of birth"><input className="input" type="date" value={f.dob} onChange={set("dob")} max={todayISO()} required /></Field>
          <div className="pb-2.5 text-sm text-muted">{age !== null && age >= 0 ? `Age ${age}` : ""}</div>
        </div>
        <div>
          <span className="label">Gender</span>
          <Chips label="Gender" options={["Male", "Female"]} value={f.gender === "male" ? "Male" : f.gender === "female" ? "Female" : ""}
            onChange={(v) => setF({ ...f, gender: v.toLowerCase() })} />
        </div>
        <Field label="Mobile number" hint="This becomes your login for the gym app.">
          <input className="input tabular" inputMode="tel" value={f.phone} placeholder="10 digits" required pattern="[6-9][0-9]{9}"
            onChange={(e) => setF({ ...f, phone: e.target.value.replace(/\D/g, "").slice(-10) })} autoComplete="tel-national" />
        </Field>
        <Field label="Home address"><textarea className="input" rows={2} value={f.address} onChange={set("address")} required minLength={5} autoComplete="street-address" /></Field>
        <Field label="Educational qualification"><input className="input" value={f.qualification} onChange={set("qualification")} required placeholder="e.g. B.Tech, Inter, 10th" /></Field>
      </Section>

      <Section n={2} title="Fitness">
        <div className="grid grid-cols-2 gap-3">
          <Field label="Height (cm)"><input className="input tabular" inputMode="numeric" value={f.height_cm} required pattern="[0-9]{2,3}" placeholder="e.g. 170"
            onChange={(e) => setF({ ...f, height_cm: e.target.value.replace(/\D/g, "").slice(0, 3) })} /></Field>
          <Field label="Weight (kg)"><input className="input tabular" inputMode="numeric" value={f.weight_kg} required pattern="[0-9]{2,3}" placeholder="e.g. 70"
            onChange={(e) => setF({ ...f, weight_kg: e.target.value.replace(/\D/g, "").slice(0, 3) })} /></Field>
        </div>
        <div>
          <span className="label">Purpose of joining</span>
          <Chips label="Purpose of joining" options={[...PURPOSES, "Other"]} value={otherPurpose ? "Other" : f.purpose}
            onChange={(v) => { setOtherPurpose(v === "Other"); setF({ ...f, purpose: v === "Other" ? "" : v }); }} />
          {otherPurpose && <input className="input mt-2" value={f.purpose} onChange={set("purpose")} placeholder="Type your purpose" required autoFocus />}
        </div>
        <div>
          <span className="label">Preferred timing</span>
          <Chips label="Preferred timing" options={TIMINGS} value={f.preferred_timings} onChange={(v) => setF({ ...f, preferred_timings: v })} />
        </div>
      </Section>

      <Section n={3} title="Photo (optional)">
        <div className="flex items-center gap-4">
          <div className="flex h-[92px] w-[76px] flex-none items-center justify-center overflow-hidden rounded-md border border-line bg-chalk text-center text-[12px] text-muted">
            {photo ? <img src={photo} alt="Your photo" className="h-full w-full object-cover" /> : "Passport photo"}
          </div>
          <div className="space-y-1.5">
            <label className="inline-flex min-h-[40px] cursor-pointer items-center rounded-md border border-[#cfd3ce] bg-white px-4 font-semibold">
              {photo ? "Change photo" : "Take or choose photo"}
              <input type="file" accept="image/*" capture="user" className="sr-only"
                onChange={(e) => { const file = e.target.files?.[0]; if (file) shrinkPhoto(file).then(setPhoto, (x) => setErr(x.message)); }} />
            </label>
            {photo && <button type="button" onClick={() => setPhoto(null)} className="block text-sm font-semibold text-muted">Remove</button>}
          </div>
        </div>
      </Section>

      <Section n={4} title="Rules and signature">
        <ol className="max-h-[260px] list-decimal space-y-1.5 overflow-y-auto rounded-lg bg-chalk py-3 pl-8 pr-3 text-[14px] leading-snug">
          {TERMS.map((t) => <li key={t}>{t}</li>)}
        </ol>
        <label className="flex items-start gap-3 rounded-lg border border-line px-3 py-3">
          <input type="checkbox" checked={agree} onChange={(e) => setAgree(e.target.checked)} className="mt-0.5 h-5 w-5 flex-none" />
          <span>I have read the rules above and I agree to follow them.</span>
        </label>
        <div>
          <span className="label">Your signature</span>
          <SignaturePad onChange={setSignature} />
        </div>
      </Section>

      <ErrorText>{err}</ErrorText>
      <Button type="submit" size="lg" busy={busy}>Submit admission form</Button>
    </form>,
  );
}
