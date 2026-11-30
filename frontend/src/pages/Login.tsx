import { useState, type FormEvent } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { IS_DEMO } from "../api";
import { useAuth } from "../auth";
import { useApi } from "../hooks";
import { Button, ErrorText, Field, PlateMark, useDocTitle } from "../ui";

const DEMO = [
  { role: "Owner", phone: "9000000000", pw: "owner123" }, { role: "Desk staff", phone: "9111111111", pw: "pass123" },
  { role: "Trainer", phone: "9222222222", pw: "pass123" }, { role: "Member", phone: "9845012345", pw: "9845012345" },
];

export default function Login() {
  const { login } = useAuth();
  const nav = useNavigate();
  const [params] = useSearchParams();
  const { data: gym } = useApi<{ gym_name: string; phone: string; address: string; timings: string; member_app?: boolean }>("/api/public/gym");
  const [phone, setPhone] = useState("");
  const [password, setPassword] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [show, setShow] = useState(false);
  useDocTitle("Sign in");

  async function submit(e: FormEvent | null, as?: { phone: string; pw: string }) {
    e?.preventDefault();
    setErr("");
    setBusy(true);
    try {
      await login(as?.phone ?? phone, as?.pw ?? password);
      const next = params.get("next");
      nav(next && next.startsWith("/") && !next.startsWith("/login") ? next : "/", { replace: true });
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex min-h-screen flex-col bg-rubber md:flex-row">
      <div className="flex flex-col justify-between gap-10 px-6 py-8 text-chalk md:w-[46%] md:px-14 md:py-12">
        <div className="flex items-center gap-3">
          <PlateMark size={44} />
          <span className="h-display text-[26px] font-bold">{gym?.gym_name ?? "Gym"}</span>
        </div>
        <h1 className="h-display text-[56px] font-bold leading-[0.95] md:text-[84px]">Train.<br />Check in.<br />Renew.</h1>
        <div className="hidden max-w-[40ch] space-y-1 text-[#a3abaf] md:block">
          {gym?.timings && <p className="text-chalk">{gym.timings}</p>}
          {gym?.address && <p>{gym.address}</p>}
          {gym?.phone && <p>Call {gym.phone}</p>}
        </div>
      </div>
      <div className="flex flex-1 items-start justify-center rounded-t-3xl bg-chalk px-6 py-10 md:items-center md:rounded-none">
        <form onSubmit={submit} className="w-full max-w-[380px] space-y-4">
          <h2 className="h-display text-[32px] font-bold">Sign in</h2>
          <Field label="Mobile number">
            <span className="relative block">
              <span aria-hidden className="pointer-events-none absolute inset-y-0 left-3 flex items-center text-muted">+91</span>
              <input className="input tabular !pl-12 tracking-wide" inputMode="numeric" autoComplete="username" value={phone}
                onChange={(e) => setPhone(e.target.value.replace(/\D/g, "").slice(-10))} placeholder="10-digit number" required />
            </span>
          </Field>
          <Field label="Password" hint={gym?.member_app ? "New members: your first password is your mobile number." : undefined}>
            <span className="relative block">
              <input className="input !pr-16" type={show ? "text" : "password"} autoComplete="current-password" value={password}
                onChange={(e) => setPassword(e.target.value)} required />
              <button type="button" onClick={() => setShow((v) => !v)} aria-pressed={show}
                className="absolute inset-y-0 right-1 my-1 rounded px-2.5 text-sm font-semibold text-muted hover:text-ink">{show ? "Hide" : "Show"}</button>
            </span>
          </Field>
          <ErrorText>{err}</ErrorText>
          <Button type="submit" size="lg" busy={busy}>Sign in</Button>
          {IS_DEMO && (
            <div className="rounded-lg bg-plate-yellow-soft px-3.5 py-3 text-sm text-[#6b5100]">
              <div className="mb-2 font-semibold">Demo: tap to sign in as</div>
              <div className="grid grid-cols-2 gap-2">
                {DEMO.map((d) => (
                  <button key={d.role} type="button" disabled={busy} onClick={() => submit(null, { phone: d.phone, pw: d.pw })}
                    className="min-h-[40px] rounded-md border border-[#ecd58a] bg-white font-semibold text-ink transition-transform active:scale-[.97]">{d.role}</button>
                ))}
              </div>
            </div>
          )}
          {gym?.phone && <p className="text-sm text-muted">Forgot your password? Call the front desk on {gym.phone}.</p>}
        </form>
      </div>
    </div>
  );
}
