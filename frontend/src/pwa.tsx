import { useEffect, useState } from "react";
import { Button } from "./ui";

/** App shell only: page loads go to the network first; /api and /iclock are never touched. Not in dev or demo. */
export function registerServiceWorker() {
  if ("serviceWorker" in navigator) {
    window.addEventListener("load", () => { navigator.serviceWorker.register("/sw.js").catch(() => {}); });
  }
}

export function OfflineBanner() {
  const [online, setOnline] = useState(navigator.onLine);
  useEffect(() => {
    const on = () => setOnline(true), off = () => setOnline(false);
    window.addEventListener("online", on); window.addEventListener("offline", off);
    return () => { window.removeEventListener("online", on); window.removeEventListener("offline", off); };
  }, []);
  if (online) return null;
  return (
    <div role="alert" className="sticky top-0 z-50 bg-ink px-4 py-2.5 text-center text-sm font-semibold text-white">
      You're offline. Changes won't save until the internet is back.
    </div>
  );
}

type InstallEvent = Event & { prompt: () => Promise<void> };
const KEY = "sv_install_hint_hidden";
let saved: InstallEvent | null = null;
window.addEventListener("beforeinstallprompt", (e) => { e.preventDefault(); saved = e as InstallEvent; });

/** Android only (the browser decides): shown until installed or "Not now". */
export function InstallHint() {
  const [ev, setEv] = useState<InstallEvent | null>(saved);
  const [hidden, setHidden] = useState(() => { try { return localStorage.getItem(KEY) === "1"; } catch { return false; } });
  useEffect(() => {
    const h = (e: Event) => { e.preventDefault(); saved = e as InstallEvent; setEv(saved); };
    window.addEventListener("beforeinstallprompt", h);
    return () => window.removeEventListener("beforeinstallprompt", h);
  }, []);
  if (!ev || hidden) return null;
  const hide = () => { setHidden(true); try { localStorage.setItem(KEY, "1"); } catch { /* private mode */ } };
  return (
    <div className="rounded-[10px] border border-line bg-white px-4 py-3">
      <p>Add this app to your phone's home screen. It opens faster.</p>
      <div className="mt-2 flex gap-2">
        <Button size="sm" className="min-h-[44px]" onClick={() => { ev.prompt().finally(() => { saved = null; setEv(null); }); }}>Install</Button>
        <Button size="sm" variant="ghost" className="min-h-[44px]" onClick={hide}>Not now</Button>
      </div>
    </div>
  );
}
