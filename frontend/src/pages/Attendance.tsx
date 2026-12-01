import { useState } from "react";
import { Link } from "react-router-dom";
import { fmtTime, todayISO, type Attendance as Att } from "../api";
import { useAuth } from "../auth";
import FindMember from "../components/FindMember";
import { useApi } from "../hooks";
import { Empty, PageTitle, Panel } from "../ui";

const METHOD: Record<string, string> = { qr: "QR scan", manual: "At desk", finger: "Fingerprint" };

export default function Attendance() {
  const { user } = useAuth();
  const canEdit = user?.role !== "trainer";
  const [day, setDay] = useState(todayISO());
  const { data: log, reload } = useApi<Att[]>(`/api/attendance?day=${day}`);
  const { data: gym } = useApi<{ member_app?: boolean }>("/api/public/gym");
  const isToday = day === todayISO();

  return (
    <div>
      <PageTitle actions={canEdit && gym?.member_app && <Link to="/kiosk" className="inline-flex min-h-[40px] items-center rounded-md border border-[#cfd3ce] bg-white px-4 font-semibold text-ink hover:border-ink hover:text-ink">Entrance QR screen</Link>}>
        Check in
      </PageTitle>
      <div className="flex flex-wrap items-start gap-6">
        {canEdit && isToday && (
          <div className="w-full md:w-[400px]">
            <FindMember autoFocus placeholder="Name or mobile to check in" onChange={reload} />
            <p className="mt-2 text-[13px] text-muted">Only for members without their phone or fingerprint. Everyone else checks in at the machine or the entrance QR.</p>
          </div>
        )}
        <Panel className="min-w-0 flex-1 basis-[380px]" pad={false}
          title={isToday ? "Today" : new Date(day + "T00:00:00").toLocaleDateString("en-IN", { weekday: "long", day: "numeric", month: "short" })}
          aside={<span className="flex items-center gap-3">{log?.length ?? 0} checked in
            <input type="date" aria-label="Pick a day" className="rounded border border-line px-2 py-1 text-sm" value={day} max={todayISO()} onChange={(e) => e.target.value && setDay(e.target.value)} />
          </span>}>
          {!log?.length ? <Empty>No check-ins {isToday ? "yet today" : "on this day"}.</Empty> : log.map((a) => (
            <div key={a.id} className="flex items-center gap-3.5 border-b border-[#eceeea] px-5 py-2.5 last:border-b-0">
              <span className="h-display tabular w-[78px] text-xl font-semibold">{fmtTime(a.check_in_at)}</span>
              <Link to={`/members/${a.member_id}`} className="flex-1 font-semibold text-ink hover:text-plate-blue">{a.member_name} <span className="font-normal text-muted">{a.member_code}</span></Link>
              <span className="text-[13px] text-muted">{METHOD[a.method] ?? a.method}</span>
            </div>
          ))}
        </Panel>
      </div>
    </div>
  );
}
