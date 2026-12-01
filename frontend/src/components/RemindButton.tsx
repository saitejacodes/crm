import { fmtDate, whatsappLink, type Member } from "../api";

/** The WhatsApp reminder. One place, so Prompt 6 (WhatsApp) can swap in templates and a "Reminded" log. */
export function reminderText(m: Pick<Member, "name" | "status" | "end_date">, gym: string) {
  const first = m.name.split(" ")[0];
  return m.status === "expired"
    ? `Hi ${first}, your ${gym} membership ended on ${fmtDate(m.end_date)}. Renew any time at the reception.`
    : `Hi ${first}, your ${gym} membership ends on ${fmtDate(m.end_date)}. Please renew at the reception.`;
}

export default function RemindButton({ m, gym, label = "Remind", className = "" }:
  { m: Pick<Member, "name" | "phone" | "status" | "end_date">; gym: string; label?: string; className?: string }) {
  return (
    <a href={whatsappLink(m.phone, reminderText(m, gym))} target="_blank" rel="noopener"
      aria-label={`${label}: WhatsApp ${m.name}`}
      className={`inline-flex min-h-[44px] items-center justify-center rounded-md border border-[#cfd3ce] bg-white px-3.5 text-sm font-semibold text-ink hover:border-ink hover:text-ink ${className}`}>
      {label}
    </a>
  );
}
