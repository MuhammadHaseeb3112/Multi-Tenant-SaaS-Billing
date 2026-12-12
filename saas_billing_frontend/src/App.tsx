import { lazy, Suspense } from "react";
import { Navigate, Route, Routes } from "react-router-dom";

import PageLoader from "./components/PageLoader";
import AppLayout from "./components/layout/AppLayout";
import ProtectedRoute from "./routes/ProtectedRoute";

// Route-based code splitting: each page is its own chunk, downloaded the
// first time it is opened. The login page no longer ships the dashboard,
// and heavy libraries (charts) load only with the page that uses them.
const Login = lazy(() => import("./pages/auth/Login"));
const Register = lazy(() => import("./pages/auth/Register"));
const ForgotPassword = lazy(() => import("./pages/auth/ForgotPassword"));
const ResetPassword = lazy(() => import("./pages/auth/ResetPassword"));
const PayInvoice = lazy(() => import("./pages/pay/PayInvoice"));
const Dashboard = lazy(() => import("./pages/dashboard/Dashboard"));
const Subscriptions = lazy(
  () => import("./pages/subscriptions/Subscriptions"),
);
const Analytics = lazy(() => import("./pages/analytics/Analytics"));
const Usage = lazy(() => import("./pages/usage/Usage"));
const Invoices = lazy(() => import("./pages/invoices/Invoices"));
const Audit = lazy(() => import("./pages/audit/Audit"));
const Team = lazy(() => import("./pages/team/Team"));
const Notifications = lazy(
  () => import("./pages/notifications/Notifications"),
);
const Settings = lazy(() => import("./pages/settings/Settings"));

function App() {
  return (
    <Suspense fallback={<PageLoader />}>
      <Routes>
        <Route path="/login" element={<Login />} />

        <Route path="/register" element={<Register />} />

        {/* Forgot password: request a link, then set a new password. */}
        <Route path="/forgot-password" element={<ForgotPassword />} />
        <Route path="/reset-password" element={<ResetPassword />} />

        {/* Customer payment link from the invoice email (no login). */}
        <Route path="/pay/:token" element={<PayInvoice />} />

        <Route path="/accept-invitation" element={<Register />} />

        <Route element={<ProtectedRoute />}>
          {/* AppLayout has its own Suspense around the page, so the
              sidebar stays visible while a page chunk loads. */}
          <Route element={<AppLayout />}>
            <Route path="/dashboard" element={<Dashboard />} />
            <Route path="/subscriptions" element={<Subscriptions />} />
            <Route path="/analytics" element={<Analytics />} />
            <Route path="/usage" element={<Usage />} />
            <Route path="/invoices" element={<Invoices />} />
            <Route path="/audit" element={<Audit />} />
            <Route path="/team" element={<Team />} />
            <Route path="/notifications" element={<Notifications />} />
            <Route path="/settings" element={<Settings />} />
          </Route>
        </Route>

        <Route path="*" element={<Navigate to="/dashboard" replace />} />
      </Routes>
    </Suspense>
  );
}

export default App;
