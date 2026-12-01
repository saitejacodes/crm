import { useMemo, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { fmtDate, whatsappLink, type Member } from "../api";
import { useAuth } from "../auth";
import AddMemberSheet from "../components/AddMemberSheet";
import { useApi } from "../hooks";
import { Button, Empty, PageTitle, Segmented, Spinner, StatusPill } from "../ui";

type F = "all" | "active" | "expiring" | "expired" | "new" | "inactive";
const FILTERS: F[] = ["all", "active", "expiring", "expired", "new", "inactive"];

/** "Active" means paid up, including people ending soon: the same number as Today's "Active members". */
function inFilter(m: Member, f: F, within: number | null) {
  if (f === "inactive") return !m.is_active;
  if (!m.is_active) return false;
  if (f === "all") return true;
  if (f === "active") return m.status === "active" || m.status === "expiring";
  if (f === "expired" && within) return m.status === "expired" && (m.days_left ?? -9999) >= -within;
  return m.status === f;
}

function Icon({ d }: { d: string }) {
  return <svg width="20" height="20" viewBox="0 0 24 24" aria-hidden fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d={d} /></svg>;
}
const PHONE = "M5 4h4l2 5-2.5 1.5a11 11 0 0 0 5 5L15 13l5 2v4a2 2 0 0 1-2 2A16 16 0 0 1 3 6a2 2 0 0 1 2-2";
const CHAT = "M4 20l1.3-3.9A8 8 0 1 1 8 19.3z";

export default function Members() {
  const { user } = useAuth();
  const { data, error, reload } = useApi<Member[]>("/api/members");
  const [params, setParams] = useSearchParams();
  const f = (FILTERS.includes(params.get("f") as F) ? params.get("f") : "all") as F;
  const within = f === "expired" && params.get("within") ? Number(params.get("within")) || null : null;
  const [q, setQ] = useState("");
  const [sort, setSort] = useState<"name" | "till">("name");
  const [adding, setAdding] = useState(false);
  const canEdit = user?.role !== "trainer";
  const nav = useNavigate();
  const setF = (v: F) => setParams(v === "all" ? {} : { f: v }, { replace: true });

  const counts = useMemo(() => {
    const c = Object.fromEntries(FILTERS.map((k) => [k, 0])) as Record<F, number>;
    for (const m of data ?? []) for (const k of FILTERS) if (inFilter(m, k, k === "expired" ? within : null)) c[k]++;
    return c;
  }, [data, within]);

  const rows = useMemo(() => {
    const ql = q.trim().toLowerCase();
    const out = (data ?? []).filter((m) => inFilter(m, f, within) &&
      (!ql || `${m.name} ${m.phone} ${m.code} ${m.device_pin ?? ""}`.toLowerCase().includes(ql)));
    if (sort === "till") out.sort((a, b) => (a.end_date ?? "9999").localeCompare(b.end_date ?? "9999"));
    return out;
  }, [data, q, f, within, sort]);

  const opts: { value: F; label: string }[] = [
    { value: "all", label: `All ${counts.all}` }, { value: "active", label: `Active ${counts.active}` },
    { value: "expiring", label: `Ending soon ${counts.expiring}` }, { value: "expired", label: within ? `Ended in ${within} days ${counts.expired}` : `Expired ${counts.expired}` },
    { value: "new", label: `No plan ${counts.new}` },
    ...(counts.inactive ? [{ value: "inactive" as F, label: `Left ${counts.inactive}` }] : []),
  ];

  const icons = (m: Member) => (
    <span className="flex gap-1">
      <a href={`tel:${m.phone}`} aria-label={`Call ${m.name}`} className="inline-flex h-11 w-11 items-center justify-center rounded-md text-ink hover:bg-chalk"><Icon d={PHONE} /></a>
      {whatsappLink(m.phone, `Hi ${m.name.split(" ")[0]}, `)
        ? <a href={whatsappLink(m.phone, `Hi ${m.name.split(" ")[0]}, `)!} target="_blank" rel="noopener" aria-label={`WhatsApp ${m.name}`}
            className="inline-flex h-11 w-11 items-center justify-center rounded-md text-[#14663b] hover:bg-chalk"><Icon d={CHAT} /></a>
        : <Link to={`/members/${m.id}?edit=1`} aria-label={`WhatsApp: ${m.name}'s mobile number looks wrong. Fix it.`} title="Mobile number looks wrong"
            className="inline-flex h-11 w-11 items-center justify-center rounded-md text-[#b7bdb9] hover:bg-chalk"><Icon d={CHAT} /></Link>}
    </span>
  );

  return (
    <div>
      <PageTitle actions={canEdit && <>
        {user?.role === "owner" && <Button variant="line" onClick={() => nav("/members/import")}>Bring in existing members</Button>}
        <Button onClick={() => setAdding(true)}>Add member</Button>
      </>}>
        {user?.role === "trainer" ? "My members" : "Members"}
      </PageTitle>
      <div className="mb-4 space-y-2">
        <div className="w-full md:max-w-[380px]">
          <label htmlFor="msearch" className="sr-only">Search members</label>
          <input id="msearch" className="input" placeholder="Name, mobile, member ID or machine ID" value={q} onChange={(e) => setQ(e.target.value)} />
        </div>
        <Segmented label="Filter by status" value={f} onChange={setF} options={opts} />
        <Segmented label="Sort" value={sort} onChange={setSort} options={[{ value: "name", label: "Sort: Name" }, { value: "till", label: "Paid till" }]} />
        {within && (
          <p className="flex flex-wrap items-center gap-x-3 text-sm text-muted">
            Only plans that ended in the last {within} days.
            <button className="min-h-[44px] font-semibold text-plate-blue underline" onClick={() => setF("expired")}>Show all expired</button>
          </p>
        )}
      </div>

      {!data ? <Spinner error={error} retry={reload} /> : (
        <div className="overflow-hidden rounded-xl border border-line bg-white">
          <div className="hidden grid-cols-[1.5fr_1fr_1fr_1fr_1.1fr_auto] gap-3 border-b border-[#eceeea] px-5 py-3 text-sm text-muted md:grid">
            <span>Member</span><span>Mobile</span><span>Plan</span><span>Paid till</span><span>Status</span><span className="w-[92px]" />
          </div>
          {rows.map((m) => (
            <div key={m.id} className="flex items-center gap-2 border-b border-[#eceeea] px-4 py-2.5 last:border-b-0 hover:bg-[#fafbf9] md:grid md:grid-cols-[1.5fr_1fr_1fr_1fr_1.1fr_auto] md:gap-3 md:px-5">
              <Link to={`/members/${m.id}`} className="min-w-0 flex-1 py-1 text-ink hover:text-ink md:contents">
                <span className="block min-w-0">
                  <span className="block truncate font-semibold">{m.name}</span>
                  <span className="mt-0.5 block md:hidden">{m.is_active ? <StatusPill m={m} /> : <span className="text-sm text-muted">Left</span>}</span>
                  <span className="mt-0.5 block text-[13px] text-muted md:hidden">
                    {m.code}{m.plan ? ` · ${m.plan}` : ""}{m.end_date ? ` · till ${fmtDate(m.end_date, true)}` : ""}{m.has_fingerprint ? " · Fingerprint ✓" : ""}
                  </span>
                </span>
                <span className="tabular hidden md:block">{m.phone}</span>
                <span className="hidden md:block">{m.plan ?? <span className="text-muted">No plan</span>}</span>
                <span className="tabular hidden md:block">{m.end_date ? fmtDate(m.end_date, true) : "—"}</span>
                <span className="hidden md:block">{m.is_active ? <StatusPill m={m} /> : <span className="text-sm text-muted">Left</span>}
                  {m.has_fingerprint && <span className="ml-2 text-[13px] text-muted">Fingerprint ✓</span>}</span>
              </Link>
              {icons(m)}
            </div>
          ))}
          {!rows.length && <Empty>{data.length ? "No members match. Clear the search or tap All." : "No members yet. Add a member, or bring in the ones you already have."}</Empty>}
        </div>
      )}
      {adding && <AddMemberSheet onClose={(changed) => { setAdding(false); if (changed) reload(); }} />}
    </div>
  );
}
