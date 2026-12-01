import { useState, type FormEvent } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { api, IS_DEMO, type User } from "../api";
import { useAuth } from "../auth";
import { useApi } from "../hooks";
import { Button, ErrorText, Field, PlateMark, Sheet, useDocTitle, useToast } from "../ui";

/** Only a path inside this app: never another site ("//evil.com", "/\\evil.com") or the sign-in page. */
export const safeNext = (next: string | null) =>
  next && next.startsWith("/") && !next.startsWith("//") && !next.startsWith("/\\") && !next.startsWith("/login") ? next : "/";
const digits = (v: string) => v.replace(/\D/g, "").slice(-10);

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
  const [forgot, setForgot] = useState(false);
  useDocTitle("Sign in");

  async function submit(e: FormEvent | null, as?: { phone: string; pw: string }) {
    e?.preventDefault();
    if (!as && !/^[6-9]\d{9}$/.test(phone)) return setErr("Enter your 10-digit mobile number.");
    setErr("");
    setBusy(true);
    try {
      await login(as?.phone ?? phone, as?.pw ?? password);
      nav(safeNext(params.get("next")), { replace: true });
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
              <input className="input tabular !pl-12 tracking-wide" type="tel" name="username" inputMode="numeric" autoComplete="username" value={phone}
                onChange={(e) => setPhone(digits(e.target.value))} placeholder="10-digit number" required />
            </span>
          </Field>
          <Field label="Password" hint={gym?.member_app ? "New members: your first password is your mobile number." : undefined}>
            <span className="relative block">
              <input className="input !pr-16" type={show ? "text" : "password"} name="password" autoComplete="current-password" value={password}
                onChange={(e) => setPassword(e.target.value)} required />
              <button type="button" onClick={() => setShow((v) => !v)} aria-pressed={show} aria-label={show ? "Hide password" : "Show password"}
                className="absolute inset-y-0 right-0 min-h-[44px] min-w-[52px] rounded px-2.5 text-sm font-semibold text-muted hover:text-ink">{show ? "Hide" : "Show"}</button>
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
                    className="min-h-[44px] rounded-md border border-[#ecd58a] bg-white font-semibold text-ink transition-transform active:scale-[.97]">{d.role}</button>
                ))}
              </div>
            </div>
          )}
          <button type="button" onClick={() => setForgot(true)} className="min-h-[44px] text-sm font-semibold text-plate-blue">Forgot password?</button>
        </form>
      </div>
      {forgot && <ForgotSheet onClose={() => setForgot(false)} onDone={() => nav("/", { replace: true })} />}
    </div>
  );
}

/** The owner sets a new password with the recovery code he wrote down. Staff ask the owner. */
function ForgotSheet({ onClose, onDone }: { onClose: () => void; onDone: () => void }) {
  const { signedIn } = useAuth();
  const toast = useToast();
  const [f, setF] = useState({ phone: "", code: "", pw: "", pw2: "" });
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: k === "phone" ? digits(e.target.value) : e.target.value });
  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!/^[6-9]\d{9}$/.test(f.phone)) return setErr("Enter your 10-digit mobile number.");
    if (f.pw !== f.pw2) return setErr("The two passwords don't match.");
    setBusy(true); setErr("");
    try {
      const r = await api<{ token: string; user: User }>("/api/auth/recover", { body: { phone: f.phone, code: f.code, new_password: f.pw } });
      signedIn(r.token, r.user);
      toast("Password changed. Every other phone and computer is signed out. Make a new recovery code in Sign-in and security.");
      onDone();
    } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  }
  return (
    <Sheet title="Forgot password" onClose={onClose}>
      <p><strong>Staff:</strong> ask the owner to reset your password.</p>
      <p><strong>Owner:</strong> use your recovery code.</p>
      <form onSubmit={submit} className="space-y-3.5">
        <Field label="Mobile number">
          <span className="relative block">
            <span aria-hidden className="pointer-events-none absolute inset-y-0 left-3 flex items-center text-muted">+91</span>
            <input className="input tabular !pl-12" type="tel" inputMode="numeric" autoComplete="username" value={f.phone} onChange={set("phone")} required />
          </span>
        </Field>
        <Field label="Recovery code">
          <input className="input tabular tracking-wider" value={f.code} onChange={set("code")} placeholder="XXXX-XXXX-XXXX"
            autoCapitalize="characters" autoComplete="off" spellCheck={false} required />
        </Field>
        <Field label="New password" hint="At least 8 characters. Not your mobile number.">
          <input className="input" type="password" autoComplete="new-password" value={f.pw} onChange={set("pw")} required />
        </Field>
        <Field label="Type it again"><input className="input" type="password" autoComplete="new-password" value={f.pw2} onChange={set("pw2")} required /></Field>
        <ErrorText>{err}</ErrorText>
        <Button type="submit" size="lg" busy={busy} className="w-full">Set new password</Button>
      </form>
      <p className="text-sm text-muted">No recovery code? Ask the person who set up this app to reset your password.</p>
    </Sheet>
  );
}
