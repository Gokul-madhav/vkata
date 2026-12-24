import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { RouterProvider } from "react-router/dom";

// Fonts are bundled (no request to a font CDN). Brand: docs/ui/brand.md ("Studio" look).
import "@fontsource-variable/inter";
import "@fontsource/noto-sans/400.css";
import "@fontsource/noto-sans/500.css";
import "@fontsource/noto-sans/600.css";
import "@fontsource/noto-sans-telugu/400.css";
import "@fontsource/noto-sans-telugu/600.css";
import "@fontsource/noto-sans-devanagari/400.css";
import "@fontsource/noto-sans-devanagari/600.css";

import { ApiError } from "./api/client";
import { preload } from "./app/preload";
import { router } from "./app/router";
import { LookSwitch } from "./app/LookSwitch";
import { ThemeProvider } from "./app/theme";
import { signedInBefore } from "./auth/AuthProvider";
import { ToastProvider } from "./components/kit/Toast";
import { i18nReady } from "./i18n";
import "./styles/index.css";
import "./styles/persimmon.css";
import "./styles/crimson.css";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 30_000,
      // Client errors (403, 404, 422) won't fix themselves; retry only network/server errors.
      retry: (count, error) => count < 2 && !(error instanceof ApiError && error.status >= 400 && error.status < 500),
    },
  },
});

preload(window.location.pathname, signedInBefore());

const root = document.getElementById("root");
if (!root) throw new Error("#root missing from index.html");

const app = createRoot(root);
// English is built in; Hindi and Telugu arrive first, so the words don't change on screen.
void i18nReady.finally(() =>
  app.render(
    <StrictMode>
      <ThemeProvider>
        <QueryClientProvider client={queryClient}>
          <ToastProvider>
            <RouterProvider router={router} />
            <LookSwitch />
          </ToastProvider>
        </QueryClientProvider>
      </ThemeProvider>
    </StrictMode>,
  ),
);
