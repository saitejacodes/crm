import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { api, type MsgKind, type MsgLang } from "../api";
import { useApi } from "../hooks";
import { Button, ErrorText, Field, PageTitle, Panel, Segmented, Spinner, useToast } from "../ui";

interface Tpl { kind: MsgKind; lang: MsgLang; body: string; is_default: boolean; default_body: string }
interface MsgSettings {
  msg_lang: MsgLang; remind_before: number[]; remind_after: number[]; upi_link: boolean; has_upi_id: boolean;
  member_app: boolean; placeholders: Record<MsgKind, string[]>; templates: Tpl[];
}

const KIND_LABEL: Record<MsgKind, string> = {
  reminder_before: "Reminder, before the plan ends", reminder_expired: "Reminder, after the plan ended",
  welcome: "Welcome, for a new member", receipt: "Receipt, after a payment", offer: "Offer",
};
const LANGS: { value: MsgLang; label: string }[] = [{ value: "en", label: "English" }, { value: "te", label: "తెలుగు" }, { value: "hi", label: "हिन्दी" }];
const WORD: Record<string, string> = {
  first_name: "First name", name: "Full name", member_code: "Member ID", gym_name: "Gym name", gym_phone: "Gym phone",
  timings: "Timings", upi_id: "UPI ID", plan: "Plan", end_date: "End date", days_left: "Days left", price: "Price",
  receipt_no: "Receipt no.", amount: "Amount", offer_name: "Offer name", offer_price: "Offer price",
};
const MAX = 700;
const days = (s: string) => s.split(/[\s,]+/).filter(Boolean).map(Number);

/** The owner's WhatsApp wording and reminder days. The app fills in each message; a person presses send. */
export default function Messages() {
  const toast = useToast();
  const { data, error, reload, setData } = useApi<MsgSettings>("/api/messages/settings");
  if (!data) return <Spinner error={error} retry={reload} />;
  return (
    <div className="max-w-[760px] space-y-5">
      <PageTitle>WhatsApp messages</PageTitle>
      <p className="max-w-[68ch] text-muted">The app writes the message and opens WhatsApp. You check it and press send. Nothing goes out by itself.</p>
      <WhenPanel s={data} onSaved={(s) => { setData(s); toast("Reminder settings saved."); }} />
      <WordingPanel s={data} onChange={(t) => setData((d) => d && { ...d, templates: d.templates.map((x) => x.kind === t.kind && x.lang === t.lang ? t : x) })} />
    </div>
  );
}

function WhenPanel({ s, onSaved }: { s: MsgSettings; onSaved: (s: MsgSettings) => void }) {
  const [before, setBefore] = useState(s.remind_before.join(", "));
  const [after, setAfter] = useState(s.remind_after.join(", "));
  const [lang, setLang] = useState<MsgLang>(s.msg_lang);
  const [upi, setUpi] = useState(s.upi_link);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  async function save(e: FormEvent) {
    e.preventDefault();
    const b = days(before), a = days(after);
    if ([...b, ...a].some((n) => !Number.isInteger(n))) return setErr("Use numbers only, like 7, 3, 1.");
    if (!b.length && !a.length && !window.confirm("With no days, nobody will be due a reminder. Save anyway?")) return;
    setBusy(true); setErr("");
    try { onSaved(await api<MsgSettings>("/api/messages/settings", { method: "PUT", body: { msg_lang: lang, remind_before: b, remind_after: a, upi_link: upi } })); }
    catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  }
  return (
    <Panel title="When to remind">
      <form onSubmit={save} className="space-y-4">
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Days before the plan ends" hint="0 means on the last day.">
            <input className="input" value={before} onChange={(e) => setBefore(e.target.value)} inputMode="numeric" placeholder="7, 3, 1" />
          </Field>
          <Field label="Days after it ended">
            <input className="input" value={after} onChange={(e) => setAfter(e.target.value)} inputMode="numeric" placeholder="1, 3, 7" />
          </Field>
        </div>
        <Field label="Language" hint="You can change it for one member on their page.">
          <Segmented label="Language" options={LANGS} value={lang} onChange={setLang} />
        </Field>
        <label className={`flex min-h-[44px] items-center gap-3 ${s.has_upi_id ? "cursor-pointer" : "text-muted"}`}>
          <input type="checkbox" className="h-5 w-5" checked={upi} disabled={!s.has_upi_id && !upi} onChange={(e) => setUpi(e.target.checked)} />
          Add a UPI pay link at the end of reminders
        </label>
        {!s.has_upi_id && <p className="-mt-2 text-sm text-muted"><Link to="/settings">Add the gym's UPI ID first</Link>.</p>}
        <ErrorText>{err}</ErrorText>
        <Button type="submit" busy={busy}>Save reminder settings</Button>
      </form>
    </Panel>
  );
}

function WordingPanel({ s, onChange }: { s: MsgSettings; onChange: (t: Tpl) => void }) {
  const toast = useToast();
  const [kind, setKind] = useState<MsgKind>("reminder_before");
  const [lang, setLang] = useState<MsgLang>(s.msg_lang);
  const tpl = s.templates.find((t) => t.kind === kind && t.lang === lang)!;
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const key = `${kind}/${lang}`;
  const body = drafts[key] ?? tpl.body;
  const [preview, setPreview] = useState("");
  const [previewErr, setPreviewErr] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const box = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    let live = true; // a slow answer for older text must not overwrite a newer one
    const t = window.setTimeout(() => {
      api<{ text: string }>("/api/messages/preview", { method: "POST", body: { kind, lang, body } })
        .then((r) => { if (live) { setPreview(r.text); setPreviewErr(""); } }, (e) => live && setPreviewErr((e as Error).message));
    }, 400);
    return () => { live = false; window.clearTimeout(t); };
  }, [kind, lang, body]);

  const setBody = (v: string) => setDrafts((d) => ({ ...d, [key]: v }));
  function insert(w: string) {
    const el = box.current, word = `{${w}}`;
    const at = el?.selectionStart ?? body.length, end = el?.selectionEnd ?? at;
    setBody(body.slice(0, at) + word + body.slice(end));
    requestAnimationFrame(() => { el?.focus(); el?.setSelectionRange(at + word.length, at + word.length); });
  }
  async function run(method: "PUT" | "DELETE") {
    setBusy(true); setErr("");
    try {
      const t = await api<Tpl>(`/api/messages/templates/${kind}/${lang}`, method === "PUT" ? { method, body: { body } } : { method });
      onChange(t);
      setDrafts((d) => { const n = { ...d }; delete n[key]; return n; });
      toast(method === "PUT" ? "Message saved." : "Back to the original message.");
    } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  }

  return (
    <Panel title="The messages">
      <div className="space-y-4">
        <Field label="Which message">
          <select className="input" value={kind} onChange={(e) => setKind(e.target.value as MsgKind)}>
            {(Object.keys(KIND_LABEL) as MsgKind[]).map((k) => <option key={k} value={k}>{KIND_LABEL[k]}</option>)}
          </select>
        </Field>
        <Segmented label="Message language" options={LANGS} value={lang} onChange={setLang} />
        <div>
          <div className="mb-1.5 flex items-baseline justify-between gap-2">
            <label htmlFor="tpl" className="text-sm font-semibold">Message {tpl.is_default && !(key in drafts) ? "(original)" : ""}</label>
            <span className={`tabular text-[13px] ${body.length > MAX ? "text-[#a51f30]" : "text-muted"}`}>{body.length}/{MAX}</span>
          </div>
          <textarea id="tpl" ref={box} className="input min-h-[160px] leading-relaxed" value={body} onChange={(e) => setBody(e.target.value)} />
        </div>
        <div>
          <p className="mb-1.5 text-sm text-muted">Tap to put in the member's details:</p>
          <div className="flex flex-wrap gap-2">
            {s.placeholders[kind].map((w) => (
              <button key={w} type="button" onClick={() => insert(w)}
                className="min-h-[44px] rounded-full border border-[#cfd3ce] bg-white px-3.5 text-sm font-semibold hover:border-ink">
                {WORD[w] ?? w}
              </button>
            ))}
          </div>
        </div>
        <div>
          <p className="mb-1.5 text-sm text-muted">How it looks for Ravi Kumar, ending in 3 days:</p>
          <div className="whitespace-pre-wrap break-words rounded-xl bg-[#e7f6e9] px-4 py-3 text-[15px] leading-relaxed">{preview || " "}</div>
        </div>
        <ErrorText>{previewErr || err}</ErrorText>
        <div className="flex flex-wrap gap-2">
          <Button busy={busy} disabled={body === tpl.body} onClick={() => run("PUT")}>Save message</Button>
          {(!tpl.is_default || body !== tpl.default_body) && (
            <Button variant="ghost" disabled={busy} onClick={() => (tpl.is_default ? setBody(tpl.default_body) : run("DELETE"))}>Use the original</Button>
          )}
        </div>
      </div>
    </Panel>
  );
}
