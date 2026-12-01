import { useEffect, useState, Suspense } from "react";
import { NavLink, Outlet, useLocation } from "react-router-dom";
import { api, type Role } from "./api";
import { useAuth } from "./auth";
import { useApi } from "./hooks";
import { OfflineBanner } from "./pwa";
import { PlateMark, Spinner } from "./ui";

type Item = { to: string; label: string; short?: string; roles: Role[]; app?: boolean };

/* Everyday work: what the desk touches many times a day. The owner's tabs: Today, Members, Payments, Machine, More. */
const DAILY: Item[] = [
  { to: "/", label: "Today", roles: ["owner", "staff"] },
  { to: "/members", label: "Members", roles: ["owner", "staff", "trainer"] },
  { to: "/attendance", label: "Check in", roles: ["staff", "trainer"] },
  { to: "/payments", label: "Payments", roles: ["owner", "staff"] },
  { to: "/machine", label: "Machine", roles: ["owner"] },
  { to: "/workouts", label: "Workout plans", short: "Workouts", roles: ["trainer"] },
];
/* Set up once, touched rarely. `app`: only while the members' app is on (workout plans are read there). */
const SETUP: Item[] = [
  { to: "/plans", label: "Plans and prices", roles: ["owner"] },
  { to: "/offers", label: "Offers and discounts", roles: ["owner"] },
  { to: "/settings", label: "Gym details and UPI", roles: ["owner"] },
  { to: "/settings/messages", label: "WhatsApp messages", roles: ["owner"] },
  { to: "/members/import", label: "Bring in existing members", roles: ["owner"] },
  { to: "/history", label: "Change history", roles: ["owner"] },
  { to: "/workouts", label: "Workout plans", roles: ["staff"] },
  { to: "/workouts", label: "Workout plans", roles: ["owner"], app: true },
];

function TabIcon({ to }: { to: string }) {
  const p = { fill: "none", stroke: "currentColor", strokeWidth: 2, strokeLinecap: "round" as const, strokeLinejoin: "round" as const };
  return (
    <svg width="22" height="22" viewBox="0 0 24 24" aria-hidden>
      {to === "/" && <><circle cx="12" cy="12" r="8.5" {...p} /><circle cx="12" cy="12" r="3" {...p} /></>}
      {to === "/members" && <><circle cx="9" cy="8" r="3.5" {...p} /><path d="M2.5 20c.6-3.6 3.2-5.5 6.5-5.5s5.9 1.9 6.5 5.5M16 4.8a3.4 3.4 0 0 1 0 6.4M18 14.8c2 .6 3.2 2.3 3.5 5.2" {...p} /></>}
      {to === "/attendance" && <><path d="M4 12.5l5 5 11-11" {...p} /></>}
      {to === "/payments" && <><rect x="3" y="6" width="18" height="13" rx="2" {...p} /><path d="M3 10.5h18M7 15h4" {...p} /></>}
      {to === "/machine" && <><path d="M12 4a7 7 0 0 0-7 7v2M19 13v-2a7 7 0 0 0-10.5-6M12 8a3 3 0 0 0-3 3v3c0 2.5-1 4.5-2 6M15 11v3c0 2.6-.7 4.7-1.6 6.4M12 11v3.5c0 1.8-.5 3.4-1.3 4.8" {...p} /></>}
      {to === "/workouts" && <><path d="M6 8v8M18 8v8M3.5 10v4M20.5 10v4M6 12h12" {...p} /></>}
      {to === "more" && <><circle cx="5" cy="12" r="1.6" fill="currentColor" /><circle cx="12" cy="12" r="1.6" fill="currentColor" /><circle cx="19" cy="12" r="1.6" fill="currentColor" /></>}
    </svg>
  );
}

export default function Layout() {
  const { user, logout } = useAuth();
  const { data: gym } = useApi<{ gym_name: string; member_app?: boolean }>("/api/public/gym");
  const [pending, setPending] = useState(0);
  const [waiting, setWaiting] = useState(0); // join forms waiting for approval
  const [more, setMore] = useState(false);
  const loc = useLocation();
  useEffect(() => setMore(false), [loc.pathname]);
  useEffect(() => {
    if (user?.role === "trainer") return;
    const load = () => {
      api<{ id: number }[]>("/api/payments?status=pending&limit=100").then((r) => setPending(r.length)).catch(() => {});
      api<{ id: number }[]>("/api/join-requests?status=submitted").then((r) => setWaiting(r.length)).catch(() => {});
    };
    load();
    const t = window.setInterval(load, 60000);
    return () => window.clearInterval(t);
  }, [user?.role, loc.pathname]);
  if (!user) return null;
  const daily = DAILY.filter((n) => n.roles.includes(user.role));
  const setup = SETUP.filter((n) => n.roles.includes(user.role) && (!n.app || gym?.member_app));
  const roleName = user.role === "staff" ? "Desk staff" : user.role === "owner" ? "Owner" : "Trainer";
  const badge = (to: string) => (to === "/payments" ? pending : to === "/" ? waiting : 0);

  const side = (n: Item, small = false) => (
    <NavLink key={n.to + n.label} to={n.to} end={n.to === "/"}
      className={({ isActive }) => `flex items-center gap-3 rounded-md px-3 ${small ? "py-2 text-[14px]" : "py-2.5 text-[16px]"} ${isActive ? "bg-rubber-3 font-semibold text-white" : small ? "text-[#a3abaf] hover:bg-rubber-2 hover:text-white" : "text-[#d5dadc] hover:bg-rubber-2"}`}>
      {!small && <span className="opacity-80"><TabIcon to={n.to} /></span>}
      {n.label}
      {badge(n.to) > 0 && <span className="ml-auto rounded-full bg-plate-yellow px-2 text-[13px] font-bold text-ink" aria-label={`${badge(n.to)} waiting`}>{badge(n.to)}</span>}
    </NavLink>
  );

  return (
    <div className="flex min-h-screen flex-col md:flex-row">
      <div className="sticky top-0 z-50 md:fixed md:inset-x-0"><OfflineBanner /></div>
      {/* desktop sidebar */}
      <nav aria-label="Main" className="hidden bg-rubber text-[#e6e8e5] md:sticky md:top-0 md:flex md:h-screen md:w-[236px] md:flex-none md:flex-col md:px-3.5 md:py-6">
        <div className="mb-7 flex items-center gap-3 px-1.5">
          <PlateMark />
          <div className="h-display min-w-0 truncate text-[22px] font-bold leading-none">{gym?.gym_name ?? "Gym"}</div>
        </div>
        <div className="flex flex-col gap-0.5">{daily.map((n) => side(n))}</div>
        {setup.length > 0 && <>
          <div className="mb-1.5 mt-8 px-3 text-[12px] font-semibold uppercase tracking-[0.08em] text-[#7d878c]">Gym setup</div>
          <div className="flex flex-col">{setup.map((n) => side(n, true))}</div>
        </>}
        <div className="mt-auto border-t border-rubber-3 px-3 pt-4">
          <div className="text-sm text-[#d5dadc]">{user.name} <span className="text-[#7d878c]">· {roleName}</span></div>
          <div className="mt-1 flex gap-3 text-[13px]">
            <NavLink to="/password" className="text-[#a3abaf] hover:text-white">Password</NavLink>
            {user.role === "owner" && <NavLink to="/security" className="text-[#a3abaf] hover:text-white">Sign-in and security</NavLink>}
            <button onClick={logout} className="text-[#a3abaf] hover:text-white">Log out</button>
          </div>
        </div>
      </nav>

      {/* phone top bar */}
      <header className="flex items-center gap-3 bg-rubber px-4 py-3 text-chalk md:hidden">
        <PlateMark size={34} />
        <span className="h-display truncate text-[21px] font-bold">{gym?.gym_name ?? "Gym"}</span>
      </header>

      <main className="min-w-0 flex-1 px-4 pb-28 pt-5 sm:px-8 md:pb-16 md:pt-7">
        <div className="mx-auto max-w-[1120px]"><Suspense fallback={<Spinner rows={4} />}><Outlet /></Suspense></div>
      </main>

      {/* phone bottom tabs: thumb-reach, labelled, no hidden menu */}
      <nav aria-label="Main" className="fixed inset-x-0 bottom-0 z-30 flex border-t border-line bg-white pb-[env(safe-area-inset-bottom)] md:hidden">
        {daily.map((n) => (
          <NavLink key={n.to} to={n.to} end={n.to === "/"}
            className={({ isActive }) => `relative flex min-h-[60px] flex-1 flex-col items-center gap-0.5 border-t-[3px] pb-2 pt-2 text-[12px] font-semibold ${isActive ? "border-plate-blue text-plate-blue" : "border-transparent text-muted"}`}>
            <TabIcon to={n.to} />{n.short ?? n.label}
            {badge(n.to) > 0 && <span className="absolute right-[calc(50%-20px)] top-1.5 min-w-[18px] rounded-full bg-plate-red px-1 text-center text-[11px] leading-[18px] text-white" aria-label={`${badge(n.to)} waiting`}>{badge(n.to)}</span>}
          </NavLink>
        ))}
        <button onClick={() => setMore(true)} aria-expanded={more}
          className={`flex min-h-[60px] flex-1 flex-col items-center gap-0.5 border-t-[3px] pb-2 pt-2 text-[12px] font-semibold ${setup.some((s) => loc.pathname.startsWith(s.to)) ? "border-plate-blue text-plate-blue" : "border-transparent text-muted"}`}>
          <TabIcon to="more" />More
        </button>
      </nav>

      {more && (
        <div className="fixed inset-0 z-40 flex items-end bg-[rgba(12,31,43,.55)] md:hidden" onMouseDown={(e) => e.target === e.currentTarget && setMore(false)}>
          <div role="dialog" aria-label="More" className="w-full rounded-t-2xl bg-white px-4 pb-[calc(env(safe-area-inset-bottom)+16px)] pt-3">
            <div className="mx-auto mb-3 h-1 w-10 rounded-full bg-line" />
            {setup.length > 0 && <div className="mb-1 px-2 text-[12px] font-semibold uppercase tracking-[0.08em] text-muted">Gym setup</div>}
            {setup.map((n) => (
              <NavLink key={n.to + n.label} to={n.to} className="block rounded-md px-2 py-3 text-[16px] font-medium text-ink active:bg-chalk">{n.label}</NavLink>
            ))}
            <div className="mt-2 border-t border-line pt-2">
              <div className="px-2 py-2 text-sm text-muted">{user.name}, {roleName}</div>
              <NavLink to="/password" className="block rounded-md px-2 py-3 text-[16px] font-medium text-ink">Change password</NavLink>
              {user.role === "owner" && <NavLink to="/security" className="block rounded-md px-2 py-3 text-[16px] font-medium text-ink">Sign-in and security</NavLink>}
              <button onClick={logout} className="block w-full rounded-md px-2 py-3 text-left text-[16px] font-medium text-[#a51f30]">Log out</button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
