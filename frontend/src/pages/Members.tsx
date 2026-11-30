import { useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { fmtDate, type Member } from "../api";
import { useAuth } from "../auth";
import AddMemberSheet from "../components/AddMemberSheet";
import { useApi } from "../hooks";
import { Button, Empty, PageTitle, Segmented, Spinner, StatusPill, useToast } from "../ui";

type F = "all" | "active" | "expiring" | "expired" | "new" | "inactive";

export default function Members() {
  const { user } = useAuth();
  const toast = useToast();
  const { data, error, reload } = useApi<Member[]>("/api/members");
  const [q, setQ] = useState("");
  const [f, setF] = useState<F>("all");
  const [adding, setAdding] = useState(false);
  const canEdit = user?.role !== "trainer";
  const nav = useNavigate();

  const counts = useMemo(() => {
    const c: Record<F, number> = { all: 0, active: 0, expiring: 0, expired: 0, new: 0, inactive: 0 };
    for (const m of data ?? []) {
      if (!m.is_active) { c.inactive++; continue; }
      c.all++; c[m.status]++;
    }
    return c;
  }, [data]);

  const rows = useMemo(() => {
    const ql = q.trim().toLowerCase();
    return (data ?? []).filter((m) => {
      if (ql && !`${m.name} ${m.phone} ${m.code} ${m.device_pin ?? ""}`.toLowerCase().includes(ql)) return false;
      if (f === "inactive") return !m.is_active;
      if (!m.is_active) return false;
      return f === "all" || m.status === f;
    });
  }, [data, q, f]);

  const opts: { value: F; label: string }[] = [
    { value: "all", label: `All ${counts.all}` },
    { value: "expiring", label: `Ending soon ${counts.expiring}` }, { value: "expired", label: `Expired ${counts.expired}` },
    { value: "new", label: `No plan ${counts.new}` },
    ...(counts.inactive ? [{ value: "inactive" as F, label: `Left ${counts.inactive}` }] : []),
  ];

  return (
    <div>
      <PageTitle actions={canEdit && <>
        {user?.role === "owner" && <Button variant="line" onClick={() => nav("/members/import")}>Bring in existing members</Button>}
        <Button onClick={() => setAdding(true)}>Add member</Button>
      </>}>
        {user?.role === "trainer" ? "My members" : "Members"}
      </PageTitle>
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <div className="w-full md:max-w-[380px]">
          <label htmlFor="msearch" className="sr-only">Search members</label>
          <input id="msearch" className="input" placeholder="Search name or mobile number" value={q} onChange={(e) => setQ(e.target.value)} />
        </div>
        <Segmented label="Filter by status" value={f} onChange={setF} options={opts} />
      </div>

      {!data ? <Spinner error={error} retry={reload} /> : (
        <div className="overflow-hidden rounded-xl border border-line bg-white">
          <div className="hidden grid-cols-[1.6fr_1fr_1fr_1.2fr] gap-3 border-b border-[#eceeea] px-5 py-3 text-sm text-muted md:grid">
            <span>Member</span><span>Mobile</span><span>Plan</span><span>Status</span>
          </div>
          {rows.map((m) => (
            <Link key={m.id} to={`/members/${m.id}`}
              className="grid grid-cols-[1fr_auto] items-center gap-x-3 gap-y-1 border-b border-[#eceeea] px-4 py-3.5 text-ink last:border-b-0 hover:bg-[#fafbf9] hover:text-ink md:grid-cols-[1.6fr_1fr_1fr_1.2fr] md:px-5">
              <span className="min-w-0">
                <span className="block truncate font-semibold">{m.name}</span>
                <span className="block text-[13px] text-muted md:hidden">{m.phone}{m.plan ? ` · ${m.plan}` : ""}</span>
              </span>
              <span className="tabular hidden md:block">{m.phone}</span>
              <span className="hidden md:block">{m.plan ?? <span className="text-muted">No plan</span>}</span>
              <span className="justify-self-end md:justify-self-start">
                {m.is_active ? <StatusPill m={m} /> : <span className="text-sm text-muted">Left</span>}
                {m.is_active && m.end_date && m.status !== "new" && <span className="ml-2 hidden text-[13px] text-muted lg:inline">till {fmtDate(m.end_date)}</span>}
              </span>
            </Link>
          ))}
          {!rows.length && <Empty>{data.length ? "No members match. Clear the search or tap All." : "No members yet. Add a member, or bring in the ones you already have."}</Empty>}
        </div>
      )}
      {adding && <AddMemberSheet onClose={(changed) => { setAdding(false); if (changed) reload(); }} />}
    </div>
  );
}
