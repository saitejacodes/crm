import { lazy, StrictMode, Suspense } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, HashRouter } from "react-router-dom";
import { IS_DEMO } from "./api";
import App from "./App";
import { AuthProvider } from "./auth";
import { ErrorBoundary, ToastProvider } from "./ui";
import "./index.css";

const Router = IS_DEMO ? HashRouter : BrowserRouter;
// demo-only code never ships in the real build
const DemoPanel = IS_DEMO ? lazy(() => import("./demo/DemoPanel")) : () => null;

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <Router>
      <AuthProvider>
        <ToastProvider>
          <ErrorBoundary><App /></ErrorBoundary>
          {IS_DEMO && <Suspense fallback={null}><DemoPanel /></Suspense>}
        </ToastProvider>
      </AuthProvider>
    </Router>
  </StrictMode>,
);
