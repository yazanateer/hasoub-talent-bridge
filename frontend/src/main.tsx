import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router";

import "@/i18n";
import "./index.css";
import App from "./App";
import { ToastProvider } from "@/components/patterns/Toast";
import { initErrorTracking } from "@/lib/errorTracking";

// Error tracking only with VITE_SENTRY_DSN; reports carry no candidate data
// (infra-baseline 1.4).
initErrorTracking({
  dsn: import.meta.env.VITE_SENTRY_DSN,
  release: import.meta.env.VITE_GIT_SHA,
  environment: import.meta.env.MODE,
});

const queryClient = new QueryClient();

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <ToastProvider>
          <App />
        </ToastProvider>
      </BrowserRouter>
    </QueryClientProvider>
  </StrictMode>,
);
