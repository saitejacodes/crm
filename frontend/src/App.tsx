import { lazy, Suspense } from "react";
import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import { useAuth } from "./auth";
import { useApi } from "./hooks";
import Layout from "./Layout";
import Login from "./pages/Login";
import { Button, Spinner } from "./ui";

/* each screen downloads only when it is opened */
const Attendance = lazy(() => import("./pages/Attendance"));
const ChangeHistory = lazy(() => import("./pages/ChangeHistory"));
const ChangePassword = lazy(() => import("./pages/ChangePassword"));
const Dashboard = lazy(() => import("./pages/Dashboard"));
const Join = lazy(() => import("./pages/Join"));
const Kiosk = lazy(() => import("./pages/Kiosk"));
const Machine = lazy(() => import("./pages/Machine"));
const MemberDetail = lazy(() => import("./pages/MemberDetail"));
const Members = lazy(() => import("./pages/Members"));
const Security = lazy(() => import("./pages/Security"));
const Messages = lazy(() => import("./pages/Messages"));
const Import = lazy(() => import("./pages/Import"));
const GoLive = lazy(() => import("./pages/GoLive"));
const Offers = lazy(() => import("./pages/Offers"));
const Payments = lazy(() => import("./pages/Payments"));
const Plans = lazy(() => import("./pages/Plans"));
const Receipt = lazy(() => import("./pages/Receipt"));
const Settings = lazy(() => import("./pages/Settings"));
const Team = lazy(() => import("./pages/Team"));
const Workouts = lazy(() => import("./pages/Workouts"));
const MemberApp = lazy(() => import("./member/MemberApp"));

export default function App() {
  const { user, loading, offline, retry, loggedOut } = useAuth();
  const loc = useLocation();
  // the admission form opens from a QR on the new member's own phone: no login needed
  if (loc.pathname.startsWith("/join/")) return <Suspense fallback={<Spinner />}><Routes><Route path="/join/:token" element={<Join />} /></Routes></Suspense>;
  if (offline) return (
    <main className="mx-auto flex min-h-dvh max-w-[380px] flex-col justify-center gap-4 p-6 text-center">
      <h1 className="h-display text-[28px] font-bold">Can't reach the server</h1>
      <p className="text-muted">Check the internet on this phone. You're still signed in. We'll keep trying.</p>
      <Button size="lg" onClick={retry}>Retry</Button>
    </main>
  );
  if (loading) return <Spinner />;
  if (!user) {
    return (
      <Routes>
        <Route path="/login" element={<Login />} />
        <Route path="*" element={<Navigate to={loggedOut ? "/login" : `/login?next=${encodeURIComponent(loc.pathname + loc.search)}`} replace />} />
      </Routes>
    );
  }
  if (user.role === "member") return <MemberGate />;
  const home = user.role === "trainer" ? "/members" : "/";
  const owner = user.role === "owner";
  return (
    <Suspense fallback={<Spinner />}>
    <Routes>
      <Route path="/login" element={<Navigate to={home} replace />} />
      <Route path="/kiosk" element={user.role === "trainer" ? <Navigate to={home} /> : <Kiosk />} />
      {/* outside the app frame so it prints clean */}
      <Route path="/receipts/:no" element={user.role === "trainer" ? <Navigate to={home} /> : <Receipt />} />
      <Route element={<Layout />}>
        <Route index element={user.role === "trainer" ? <Navigate to="/members" replace /> : <Dashboard />} />
        <Route path="members" element={<Members />} />
        <Route path="members/:id" element={<MemberDetail />} />
        <Route path="payments" element={<Payments />} />
        <Route path="attendance" element={<Attendance />} />
        <Route path="workouts" element={<Workouts />} />
        <Route path="password" element={<ChangePassword />} />
        {owner && <>
          <Route path="offers" element={<Offers />} />
          <Route path="plans" element={<Plans />} />
          <Route path="machine" element={<Machine />} />
          <Route path="machine/go-live" element={<GoLive />} />
          <Route path="members/import" element={<Import />} />
          <Route path="team" element={<Team />} />
          <Route path="settings" element={<Settings />} />
          <Route path="settings/messages" element={<Messages />} />
          <Route path="security" element={<Security />} />
          <Route path="history" element={<ChangeHistory />} />
        </>}
        <Route path="*" element={<Navigate to={home} replace />} />
      </Route>
    </Routes>
    </Suspense>
  );
}

/** The member app is switched off for this phase (MEMBER_APP_ENABLED on the server). A member who still
 *  has an old login sees a short note instead; the member screens are never loaded. */
function MemberGate() {
  const { logout } = useAuth();
  const { data: gym } = useApi<{ gym_name: string; phone: string; member_app?: boolean }>("/api/public/gym");
  if (!gym) return <Spinner />;
  if (gym.member_app) {
    return (
      <Suspense fallback={<Spinner />}>
        <Routes>
          <Route path="/login" element={<Navigate to="/" replace />} />
          <Route path="/*" element={<MemberApp />} />
        </Routes>
      </Suspense>
    );
  }
  return (
    <main className="mx-auto flex min-h-dvh max-w-[380px] flex-col justify-center gap-4 p-6">
      <h1 className="h-display text-[28px] font-bold">{gym.gym_name}</h1>
      <p>The member app is coming soon. Please contact the front desk{gym.phone ? ` (${gym.phone})` : ""}.</p>
      <Button size="lg" variant="line" onClick={logout}>Log out</Button>
    </main>
  );
}
