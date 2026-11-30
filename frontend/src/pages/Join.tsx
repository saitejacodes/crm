import { useEffect, useState, type ReactNode } from "react";
import { useParams } from "react-router-dom";
import { api, ApiError, type PublicJoin } from "../api";
import JoinForm, { joinBody, type JoinValues } from "../components/JoinForm";
import { LANGS, TEXT, type Lang } from "../joinText";
import { Button, Segmented, Spinner } from "../ui";

/** Keep this page out of search engines and don't leak the link to other sites. */
function usePrivatePage() {
  useEffect(() => {
    const tags = [["robots", "noindex"], ["referrer", "no-referrer"]].map(([name, content]) =>
      document.head.appendChild(Object.assign(document.createElement("meta"), { name, content })));
    return () => tags.forEach((t) => t.remove());
  }, []);
}

/** The admission form, opened from the QR on the visitor's own phone. No login. */
export default function Join() {
  usePrivatePage();
  const { token = "" } = useParams();
  const [lang, setLang] = useState<Lang>(() => (localStorage.getItem("join_lang") as Lang) || "en");
  const t = TEXT[lang];
  const [info, setInfo] = useState<PublicJoin | null>(null);
  const [gone, setGone] = useState(false);
  const [offline, setOffline] = useState(false);
  const [values, setValues] = useState<JoinValues | undefined>();
  const [sent, setSent] = useState<{ request_no: number; first_name: string } | null>(null);
  const [editing, setEditing] = useState(false);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);

  const load = () => {
    setOffline(false);
    api<PublicJoin>(`/api/public/join/${encodeURIComponent(token)}`)
      .then(setInfo)
      .catch((e) => (e instanceof ApiError && e.status === 0 ? setOffline(true) : e instanceof ApiError && e.status === 410 ? setGone(true) : setErr(e.message)));
  };
  useEffect(load, [token]);
  useEffect(() => { try { localStorage.setItem("join_lang", lang); } catch { /* private mode */ } }, [lang]);

  async function submit(v: JoinValues) {
    setValues(v); // kept in memory, so "Edit my details" and "Try again" start from what they typed
    setBusy(true); setErr(""); setOffline(false);
    try {
      setSent(await api(`/api/public/join/${encodeURIComponent(token)}`, { body: joinBody(v, info!.terms.version) }));
      setEditing(false);
      window.scrollTo(0, 0);
    } catch (e) {
      if (e instanceof ApiError && e.status === 0) setOffline(true);
      else if (e instanceof ApiError && e.status === 410) setGone(true);
      else if (e instanceof ApiError && e.status === 409) { setErr(e.message); load(); }
      else setErr((e as Error).message);
    } finally { setBusy(false); }
  }

  const shell = (body: ReactNode) => (
    <div className="min-h-dvh bg-chalk">
      <header className="flex items-center gap-3 bg-rubber px-4 py-3 text-chalk">
        <img src="/logo.png" alt="" width={36} height={36} className="h-9 w-9 rounded-full bg-white object-contain" />
        <div className="min-w-0 flex-1">
          <div className="h-display truncate text-[20px] font-bold leading-none">{info?.gym_name ?? "SV Fitness Gym"}</div>
          <div className="text-[13px] text-[#a3abaf]">{t.form}</div>
        </div>
      </header>
      <main className="mx-auto max-w-[560px] space-y-4 px-4 pb-16 pt-4">
        <Segmented label="Language" value={lang} onChange={setLang} options={LANGS} />
        {offline && (
          <div role="alert" className="flex flex-wrap items-center gap-3 rounded-lg bg-plate-yellow-soft px-4 py-3 text-[#6b5100]">
            <span className="flex-1">{t.offline}</span>
            <Button size="sm" variant="line" onClick={() => (values && info ? submit(values) : load())}>{t.tryAgain}</Button>
          </div>
        )}
        {body}
      </main>
    </div>
  );

  if (gone) return shell(<p className="rounded-xl border border-line bg-white p-6 text-center text-lg">{t.expired}</p>);
  if (!info) return shell(offline ? null : err ? <p className="text-[#a51f30]">{err}</p> : <Spinner />);

  if (sent && !editing) return shell(
    <div className="space-y-4 rounded-xl border border-line bg-white p-6 text-center">
      <div className="mx-auto flex h-20 w-20 items-center justify-center rounded-full bg-plate-green text-white">
        <svg width="40" height="40" viewBox="0 0 24 24" aria-hidden><path d="M4 12.5l5 5 11-11" fill="none" stroke="currentColor" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round" /></svg>
      </div>
      <h1 className="h-display text-[32px] font-bold leading-tight">{t.thanks(sent.first_name)}</h1>
      <p className="text-lg">{t.showScreen}</p>
      <p className="h-display tabular text-[26px] font-semibold">{t.request(sent.request_no)}</p>
      <Button variant="line" onClick={() => { setEditing(true); setErr(""); }}>{t.edit}</Button>
    </div>,
  );

  return shell(<>
    {!editing && <p className="text-muted">{t.intro}</p>}
    <JoinForm key={String(editing)} t={t} plans={info.plans} terms={info.terms.text} initial={values}
      submitLabel={editing ? t.saveChanges : t.submit} busy={busy} err={err} onSubmit={submit} />
  </>);
}
