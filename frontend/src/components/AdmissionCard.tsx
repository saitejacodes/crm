import { ageFrom, fmtDate, type Admission } from "../api";

/** The filled admission form, laid out like the paper one. */
export default function AdmissionCard({ a }: { a: Admission }) {
  if (!a.terms_accepted_at) {
    return <p className="text-muted">No admission form on file. Members added before the QR form was introduced don't have one.</p>;
  }
  const age = ageFrom(a.dob);
  const rows: [string, string][] = [
    ["Father's or husband's name", a.guardian_name ?? "—"],
    ["Date of birth", a.dob ? `${fmtDate(a.dob)}${age !== null ? `, age ${age}` : ""}` : "—"],
    ["Gender", a.gender ? a.gender[0].toUpperCase() + a.gender.slice(1) : "—"],
    ["Height and weight", `${a.height_cm ?? "—"} cm, ${a.weight_kg ?? "—"} kg`],
    ["Purpose of joining", a.purpose ?? "—"],
    ["Preferred timing", a.preferred_timings ?? "—"],
    ["Qualification", a.qualification ?? "—"],
    ["Date of joining", fmtDate(a.joined_on)],
    ["Address", a.address ?? "—"],
  ];
  return (
    <div className="space-y-4">
      <div className="flex gap-4">
        <dl className="grid min-w-0 flex-1 grid-cols-[repeat(auto-fit,minmax(170px,1fr))] gap-x-6 gap-y-3">
          {rows.map(([k, v]) => <div key={k}><dt className="text-[13px] text-muted">{k}</dt><dd className="break-words">{v}</dd></div>)}
        </dl>
        {a.photo && <img src={a.photo} alt={`${a.name}'s photo`} className="h-[110px] w-[90px] flex-none rounded-md border border-line object-cover" />}
      </div>
      <div className="flex flex-wrap items-end justify-between gap-3 border-t border-[#eceeea] pt-3">
        <div className="text-sm text-muted">Agreed to the gym rules on {fmtDate(a.terms_accepted_at)}</div>
        {a.signature && (
          <figure className="text-center">
            <img src={a.signature} alt="Signature" className="h-[56px] w-[150px] object-contain" />
            <figcaption className="border-t border-[#b7bdb9] pt-0.5 text-[12px] text-muted">Applicant signature</figcaption>
          </figure>
        )}
      </div>
    </div>
  );
}
