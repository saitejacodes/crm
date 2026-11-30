import { lazy, Suspense } from "react";
import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import { useAuth } from "./auth";
import Layout from "./Layout";
import Login from "./pages/Login";
import { Spinner } from "./ui";

/* each screen downloads only when it is opened */
const Attendance = lazy(() => import("./pages/Attendance"));
const ChangePassword = lazy(() => import("./pages/ChangePassword"));
const Dashboard = lazy(() => import("./pages/Dashboard"));
const Join = lazy(() => import("./pages/Join"));
const Kiosk = lazy(() => import("./pages/Kiosk"));
const Machine = lazy(() => import("./pages/Machine"));
const MemberDetail = lazy(() => import("./pages/MemberDetail"));
const Members = lazy(() => import("./pages/Members"));
const Offers = lazy(() => import("./pages/Offers"));
const Payments = lazy(() => import("./pages/Payments"));
const Plans = lazy(() => import("./pages/Plans"));
const Settings = lazy(() => import("./pages/Settings"));
const Team = lazy(() => import("./pages/Team"));
const Workouts = lazy(() => import("./pages/Workouts"));
const MemberApp = lazy(() => import("./member/MemberApp"));

export default function App() {
  const { user, loading } = useAuth();
  const loc = useLocation();
  // the admission form opens from a QR on the new member's own phone: no login needed
  if (loc.pathname === "/join") return <Suspense fallback={<Spinner />}><Join /></Suspense>;
  if (loading) return <Spinner />;
  if (!user) {
    return (
      <Routes>
        <Route path="/login" element={<Login />} />
        <Route path="*" element={<Navigate to={`/login?next=${encodeURIComponent(loc.pathname + loc.search)}`} replace />} />
      </Routes>
    );
  }
  if (user.role === "member") {
    return (
      <Suspense fallback={<Spinner />}>
        <Routes>
          <Route path="/login" element={<Navigate to="/" replace />} />
          <Route path="/*" element={<MemberApp />} />
        </Routes>
      </Suspense>
    );
  }
  const home = user.role === "trainer" ? "/members" : "/";
  const owner = user.role === "owner";
  return (
    <Suspense fallback={<Spinner />}>
    <Routes>
      <Route path="/login" element={<Navigate to={home} replace />} />
      <Route path="/kiosk" element={user.role === "trainer" ? <Navigate to={home} /> : <Kiosk />} />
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
          <Route path="team" element={<Team />} />
          <Route path="settings" element={<Settings />} />
        </>}
        <Route path="*" element={<Navigate to={home} replace />} />
      </Route>
    </Routes>
    </Suspense>
  );
}
