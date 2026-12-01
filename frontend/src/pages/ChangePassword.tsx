import { useState, type FormEvent } from "react";
import { api } from "../api";
import { useAuth } from "../auth";
import { Button, ErrorText, Field, PageTitle, Panel, useToast } from "../ui";

export default function ChangePassword() {
  const toast = useToast();
  const { user, signedIn } = useAuth();
  const [oldPw, setOld] = useState("");
  const [pw, setPw] = useState("");
  const [pw2, setPw2] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  async function submit(e: FormEvent) {
    e.preventDefault();
    if (pw.length < 8) return setErr("Use at least 8 characters.");
    if (pw === user?.phone) return setErr("Don't use your mobile number as the password.");
    if (pw !== pw2) return setErr("The two passwords don't match.");
    setBusy(true);
    setErr("");
    try {
      const r = await api<{ token?: string }>("/api/auth/password", { body: { old_password: oldPw, new_password: pw } });
      if (r.token) signedIn(r.token);
      setOld(""); setPw(""); setPw2("");
      toast("Password changed. You're signed out on every other phone and computer.");
    } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  }
  return (
    <div className="max-w-md">
      <PageTitle>Change password</PageTitle>
      <Panel>
        <form onSubmit={submit} className="space-y-4">
          <Field label="Current password"><input className="input" type="password" autoComplete="current-password" value={oldPw} onChange={(e) => setOld(e.target.value)} required /></Field>
          <Field label="New password" hint="At least 8 characters. Not your mobile number.">
            <input className="input" type="password" autoComplete="new-password" value={pw} onChange={(e) => setPw(e.target.value)} required />
          </Field>
          <Field label="Type it again"><input className="input" type="password" autoComplete="new-password" value={pw2} onChange={(e) => setPw2(e.target.value)} required /></Field>
          <ErrorText>{err}</ErrorText>
          <Button type="submit" busy={busy}>Change password</Button>
        </form>
      </Panel>
    </div>
  );
}
