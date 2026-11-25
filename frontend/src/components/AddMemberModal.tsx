import { useState, type FormEvent } from "react";
import { api, inr, type Member, type Quote, type User } from "../api";
import { useApi } from "../hooks";
import { Button, ErrorText, Field, Modal, Segmented } from "../ui";

export default function AddMemberModal({ onClose, onAdded }: { onClose: () => void; onAdded: (m: Member) => void }) {
  const { data: quotes } = useApi<Quote[]>("/api/quotes");
  const { data: trainers } = useApi<User[]>("/api/users?role=trainer");
  const [f, setF] = useState({ name: "", phone: "", gender: "", trainer_id: "", plan_id: "", payment_method: "cash", utr: "" });
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });
  const chosen = quotes?.find((q) => String(q.plan_id) === f.plan_id);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setErr("");
    setBusy(true);
    try {
      const m = await api<Member>("/api/members", {
        body: {
          name: f.name.trim(), phone: f.phone, gender: f.gender || null,
          trainer_id: f.trainer_id ? Number(f.trainer_id) : null,
          plan_id: f.plan_id ? Number(f.plan_id) : null,
          payment_method: f.plan_id ? f.payment_method : null,
          utr: f.payment_method === "upi" && f.utr ? f.utr : null,
        },
      });
      onAdded(m);
    } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  }

  return (
    <Modal title="New member" onClose={onClose}>
      <form onSubmit={submit} className="space-y-4">
        <Field label="Name"><input className="input !min-h-[46px] !text-[16px]" value={f.name} onChange={set("name")} required autoComplete="off" /></Field>
        <Field label="Mobile number" hint="This is also their login. First password = this number.">
          <input className="input !min-h-[46px] !text-[16px]" inputMode="tel" value={f.phone} onChange={(e) => setF({ ...f, phone: e.target.value.replace(/\D/g, "").slice(0, 10) })} placeholder="10 digits" required />
        </Field>

        <div>
          <span className="label">Plan</span>
          <div className="grid grid-cols-2 gap-2">
            {quotes?.map((q) => {
              const on = String(q.plan_id) === f.plan_id;
              return (
                <button type="button" key={q.plan_id} aria-pressed={on} onClick={() => setF({ ...f, plan_id: on ? "" : String(q.plan_id) })}
                  className={`rounded-lg border-2 px-3.5 py-2.5 text-left ${on ? "border-plate-blue bg-plate-blue-soft" : "border-line bg-white hover:border-[#b7bdb9]"}`}>
                  <span className="block font-semibold">{q.plan_name}</span>
                  <span className="block text-sm text-muted">
                    {q.discount ? <><s>{inr(q.list_price)}</s> <span className="font-semibold text-plate-green">{inr(q.price)}</span></> : inr(q.price)}
                  </span>
                </button>
              );
            })}
          </div>
          {!chosen && <p className="mt-1.5 text-[13px] text-muted">No plan picked: they can pay later from their phone.</p>}
        </div>

        {chosen && <>
          <Segmented label="Paid by" value={f.payment_method as "cash" | "upi"} onChange={(v) => setF({ ...f, payment_method: v })}
            options={[{ value: "cash", label: "Paid cash" }, { value: "upi", label: "Paid UPI at desk" }]} />
          {f.payment_method === "upi" && <Field label="UTR number (optional)"><input className="input" value={f.utr} onChange={set("utr")} /></Field>}
        </>}

        <details className="rounded-lg border border-line">
          <summary className="cursor-pointer px-3.5 py-2.5 text-sm font-semibold text-muted">Trainer and gender (optional)</summary>
          <div className="grid grid-cols-2 gap-3 px-3.5 pb-3.5">
            <Field label="Trainer">
              <select className="input" value={f.trainer_id} onChange={set("trainer_id")}>
                <option value="">No trainer</option>
                {trainers?.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
              </select>
            </Field>
            <Field label="Gender">
              <select className="input" value={f.gender} onChange={set("gender")}>
                <option value="">Skip</option><option value="male">Male</option><option value="female">Female</option><option value="other">Other</option>
              </select>
            </Field>
          </div>
        </details>

        <ErrorText>{err}</ErrorText>
        <div className="flex flex-col-reverse gap-2 pt-1 sm:flex-row sm:justify-end">
          <Button type="button" variant="ghost" onClick={onClose}>Cancel</Button>
          <Button type="submit" busy={busy} size="md" className="min-h-[48px]">{chosen ? `Save and take ${inr(chosen.price)}` : "Save member"}</Button>
        </div>
      </form>
    </Modal>
  );
}
