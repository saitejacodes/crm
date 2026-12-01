import { useState, type FormEvent, type ReactNode } from "react";
import { ageFrom, inr, todayISO, type PublicPlan } from "../api";
import type { Strings } from "../joinText";
import { Button, ErrorText, Field } from "../ui";

export interface JoinValues {
  name: string; guardian_name: string; dob: string; gender: "" | "male" | "female"; phone: string; address: string;
  height_cm: string; weight_kg: string; qualification: string; purpose: string; preferred_timings: "" | "Morning" | "Evening";
  emergency_contact_name: string; emergency_contact_phone: string; preferred_plan_id: number | null; utr: string;
  health_note: string; agree: boolean; signed_name: string;
}
export const emptyJoin = (): JoinValues => ({
  name: "", guardian_name: "", dob: "", gender: "", phone: "", address: "", height_cm: "", weight_kg: "", qualification: "",
  purpose: "", preferred_timings: "", emergency_contact_name: "", emergency_contact_phone: "", preferred_plan_id: null,
  utr: "", health_note: "", agree: false, signed_name: "",
});

/** What the server expects: empty text becomes null, numbers become numbers. */
export function joinBody(v: JoinValues, termsVersion: number) {
  const t = (s: string) => s.trim() || null;
  return {
    name: v.name.trim(), phone: v.phone, gender: v.gender, dob: v.dob || null, guardian_name: t(v.guardian_name),
    address: t(v.address), height_cm: v.height_cm ? Number(v.height_cm) : null, weight_kg: v.weight_kg ? Number(v.weight_kg) : null,
    qualification: t(v.qualification), purpose: t(v.purpose), preferred_timings: v.preferred_timings || null,
    emergency_contact_name: t(v.emergency_contact_name), emergency_contact_phone: t(v.emergency_contact_phone),
    preferred_plan_id: v.preferred_plan_id, utr: t(v.utr), health_note: t(v.health_note),
    agree: v.agree, signed_name: v.signed_name.trim(), terms_version: termsVersion,
  };
}

const PURPOSES = ["Weight loss", "Weight gain", "Fitness", "Strength", "Cardio"];
const digits = (s: string, n: number) => s.replace(/\D/g, "").slice(-n);

export function Chips<T extends string>({ options, value, onChange, label }:
  { options: { value: T; label: string }[]; value: T | ""; onChange: (v: T) => void; label: string }) {
  return (
    <div role="radiogroup" aria-label={label} className="flex flex-wrap gap-2">
      {options.map((o) => (
        <button type="button" role="radio" aria-checked={value === o.value} key={o.value} onClick={() => onChange(o.value)}
          className={`min-h-[44px] rounded-lg border-2 px-4 text-[15px] font-semibold ${value === o.value ? "border-plate-blue bg-plate-blue-soft text-ink" : "border-line bg-white text-ink"}`}>
          {o.label}
        </button>
      ))}
    </div>
  );
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="space-y-3.5 rounded-xl border border-line bg-white p-4 sm:p-5">
      <h2 className="h-display text-[22px] font-semibold">{title}</h2>
      {children}
    </section>
  );
}

/** The admission form. The visitor fills it on their phone; the owner can fill the same form at the desk. */
export default function JoinForm({ t, plans, terms, initial, submitLabel, busy, err, onSubmit }: {
  t: Strings; plans: PublicPlan[]; terms: string; initial?: JoinValues; submitLabel: string; busy: boolean; err: string;
  onSubmit: (v: JoinValues) => void;
}) {
  const [v, setV] = useState<JoinValues>(initial ?? emptyJoin());
  const [other, setOther] = useState(!!initial?.purpose && !PURPOSES.includes(initial.purpose));
  const [local, setLocal] = useState("");
  const set = (k: keyof JoinValues) => (e: { target: { value: string } }) => setV({ ...v, [k]: e.target.value });
  const age = ageFrom(v.dob);

  function submit(e: FormEvent) {
    e.preventDefault();
    const missing = !v.gender ? t.needSex : !v.agree ? t.needAgree : "";
    setLocal(missing);
    if (!missing) onSubmit(v);
  }

  return (
    <form onSubmit={submit} className="space-y-4">
      <Section title={t.about}>
        <Field label={`${t.name} *`}><input className="input" value={v.name} onChange={set("name")} required minLength={2} maxLength={80} autoComplete="name" /></Field>
        <Field label={t.guardian}><input className="input" value={v.guardian_name} onChange={set("guardian_name")} maxLength={80} /></Field>
        <div className="grid grid-cols-[1fr_auto] items-end gap-3">
          <Field label={t.dob}><input className="input" type="date" value={v.dob} onChange={set("dob")} max={todayISO()} /></Field>
          <div className="pb-3 text-sm text-muted">{age !== null && age >= 0 ? t.age(age) : ""}</div>
        </div>
        <div>
          <span className="label">{t.sex} *</span>
          <Chips label={t.sex} value={v.gender} onChange={(g) => setV({ ...v, gender: g })}
            options={[{ value: "male", label: t.male }, { value: "female", label: t.female }]} />
        </div>
        <Field label={`${t.mobile} *`}>
          <div className="flex items-stretch">
            <span className="flex items-center rounded-l-md border border-r-0 border-[#cfd3ce] bg-chalk px-3 font-semibold text-muted">+91</span>
            <input className="input tabular !rounded-l-none" inputMode="tel" value={v.phone} required pattern="[6-9][0-9]{9}" placeholder="10 digits"
              onChange={(e) => setV({ ...v, phone: digits(e.target.value, 10) })} autoComplete="tel-national" />
          </div>
        </Field>
        <Field label={t.address}><textarea className="input" rows={2} value={v.address} onChange={set("address")} maxLength={300} autoComplete="street-address" /></Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label={t.height}><input className="input tabular" inputMode="numeric" value={v.height_cm} placeholder="170"
            onChange={(e) => setV({ ...v, height_cm: digits(e.target.value, 3) })} /></Field>
          <Field label={t.weight}><input className="input tabular" inputMode="numeric" value={v.weight_kg} placeholder="70"
            onChange={(e) => setV({ ...v, weight_kg: digits(e.target.value, 3) })} /></Field>
        </div>
        <Field label={t.qualification}><input className="input" value={v.qualification} onChange={set("qualification")} maxLength={80} placeholder={t.qualificationHint} /></Field>
        <div>
          <span className="label">{t.purpose}</span>
          <Chips label={t.purpose} value={other ? "Other" : v.purpose}
            options={[...PURPOSES, "Other"].map((p) => ({ value: p, label: t.purposes[p] }))}
            onChange={(p) => { setOther(p === "Other"); setV({ ...v, purpose: p === "Other" ? "" : p }); }} />
          {other && <input className="input mt-2" value={v.purpose} onChange={set("purpose")} maxLength={120} placeholder={t.purposeOther} autoFocus />}
        </div>
        <div>
          <span className="label">{t.timing}</span>
          <Chips label={t.timing} value={v.preferred_timings} onChange={(x) => setV({ ...v, preferred_timings: x })}
            options={[{ value: "Morning", label: t.morning }, { value: "Evening", label: t.evening }]} />
        </div>
        <fieldset>
          <legend className="label">{t.emergency}</legend>
          <div className="grid grid-cols-2 gap-3">
            <input className="input" aria-label={`${t.emergency}: ${t.emergencyName}`} placeholder={t.emergencyName} value={v.emergency_contact_name} onChange={set("emergency_contact_name")} maxLength={80} />
            <input className="input tabular" aria-label={`${t.emergency}: ${t.emergencyPhone}`} inputMode="tel" placeholder={t.emergencyPhone} value={v.emergency_contact_phone}
              onChange={(e) => setV({ ...v, emergency_contact_phone: digits(e.target.value, 10) })} />
          </div>
        </fieldset>
      </Section>

      {plans.length > 0 && (
        <Section title={t.plan}>
          <div role="radiogroup" aria-label={t.plan} className="grid grid-cols-2 gap-2">
            {plans.map((p) => {
              const on = v.preferred_plan_id === p.id;
              return (
                <button type="button" role="radio" aria-checked={on} key={p.id} onClick={() => setV({ ...v, preferred_plan_id: on ? null : p.id })}
                  className={`min-h-[72px] rounded-lg border-2 px-3 py-2 text-left ${on ? "border-plate-blue bg-plate-blue-soft" : "border-line bg-white"}`}>
                  <span className="block font-semibold">{p.name}</span>
                  <span className="block text-[13px] text-muted">{p.duration_months ? t.months(p.duration_months) : t.days(p.duration_days)}</span>
                  <span className="tabular block">
                    {p.offer_price !== null ? <><s className="text-muted">{inr(p.price)}</s> <strong>{inr(p.offer_price)}</strong></> : <strong>{inr(p.price)}</strong>}
                  </span>
                  {p.offer_name && <span className="block text-[12px] font-semibold text-[#14663b]">{t.offer}: {p.offer_name}</span>}
                </button>
              );
            })}
          </div>
          <Field label={t.utr} hint={t.utrHelp}>
            <input className="input tabular" value={v.utr} onChange={(e) => setV({ ...v, utr: e.target.value.replace(/[^A-Za-z0-9]/g, "").slice(0, 30) })} autoCapitalize="characters" />
          </Field>
        </Section>
      )}

      <Section title={t.rules}>
        {t.rulesNote !== "The rules are in English." && <p className="text-sm text-muted">{t.rulesNote}</p>}
        <ol lang="en" className="max-h-[240px] list-decimal space-y-1.5 overflow-y-auto rounded-lg bg-chalk py-3 pl-8 pr-3 text-[14px] leading-snug">
          {terms.split("\n").filter(Boolean).map((line, i) => <li key={i}>{line}</li>)}
        </ol>
        <label className="flex min-h-[44px] items-start gap-3 rounded-lg border border-line px-3 py-3">
          <input type="checkbox" checked={v.agree} onChange={(e) => setV({ ...v, agree: e.target.checked })} className="mt-0.5 h-5 w-5 flex-none" />
          <span>{t.agree}</span>
        </label>
        <Field label={`${t.sign} *`}><input className="input" value={v.signed_name} onChange={set("signed_name")} required minLength={2} maxLength={80} autoComplete="name" /></Field>
        <Field label={t.health} hint={t.healthHint}><textarea className="input" rows={2} value={v.health_note} onChange={set("health_note")} maxLength={300} /></Field>
        <p className="text-sm text-muted">{t.consent}</p>
      </Section>

      <ErrorText>{local || err}</ErrorText>
      <Button type="submit" size="lg" busy={busy}>{submitLabel}</Button>
    </form>
  );
}
