import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { QRCodeSVG } from "qrcode.react";
import { api, joinUrl } from "../api";
import { Button, ErrorText, Modal, Spinner } from "../ui";

/** "Add new member": show a QR. The person scans it and fills the admission form on their own phone. */
export default function AddMemberModal({ onClose }: { onClose: () => void }) {
  const nav = useNavigate();
  const [link, setLink] = useState<{ token: string; until: number } | null>(null);
  const [err, setErr] = useState("");
  const [now, setNow] = useState(Date.now());

  const fresh = () => {
    setErr("");
    api<{ token: string; expires_in: number }>("/api/join/link")
      .then((r) => setLink({ token: r.token, until: Date.now() + r.expires_in * 1000 }))
      .catch((e) => setErr(e.message));
  };
  useEffect(fresh, []);
  useEffect(() => { const t = window.setInterval(() => setNow(Date.now()), 15000); return () => window.clearInterval(t); }, []);

  const live = !!link && link.until > now;
  const minsLeft = link ? Math.max(1, Math.floor((link.until - now) / 60000)) : 0;

  return (
    <Modal title="New member" onClose={onClose}>
      <div className="flex flex-col items-center gap-4 text-center">
        <p>Ask them to scan this with their phone camera. The admission form opens on their phone.</p>
        <div className="rounded-xl border border-line bg-white p-3">
          {live && link ? <QRCodeSVG value={joinUrl(link.token)} size={232} marginSize={1} />
            : <div className="flex h-[232px] w-[232px] items-center justify-center">{err ? null : link ? <Button onClick={fresh}>Show a new QR</Button> : <Spinner />}</div>}
        </div>
        <ErrorText>{err}</ErrorText>
        {live && <p className="text-sm text-muted">Works for the next {minsLeft} min. When they submit, they show up under <strong>New joins</strong> on Today.</p>}
        <div className="flex w-full flex-col gap-2 sm:flex-row-reverse">
          <Button className="sm:flex-1" onClick={onClose}>Done</Button>
          {live && link && (
            <Button variant="line" className="sm:flex-1" onClick={() => nav(`/join?t=${encodeURIComponent(link.token)}`)}>
              No smartphone? Fill it here
            </Button>
          )}
        </div>
      </div>
    </Modal>
  );
}
