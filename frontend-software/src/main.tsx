import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { createBrowserRouter, Navigate } from "react-router";
import { RouterProvider } from "react-router/dom";
import { config } from "zod";
import { live } from "@/api/live";
import { setTransport } from "@/api/transport";
import { BearingLayer } from "@/components/bearing/Bearing";
import { catchLinks, inApp } from "@/app/desk";
import NotFound from "@/app/NotFound";
import { Broken, consoleRoutes } from "@/app/routes";
import { Start } from "@/app/Start";
import "@/styles/tokens.css";

setTransport(live);
// The faster way of this library makes code at run time, which the app does not allow.
config({ jitless: true });
if (inApp) catchLinks();
const queries = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: 10_000 } } });
const router = createBrowserRouter([
  {
    ErrorBoundary: Broken,
    HydrateFallback: () => null,
    children: [
      { path: "/", element: <Navigate to="/console" replace /> },
      consoleRoutes(async () => ({ Component: (await import("@/app/Window")).default }), [
        { path: "settings", lazy: async () => ({ Component: (await import("@/app/Settings")).default }) },
        { path: "updates", lazy: async () => ({ Component: (await import("@/app/Updates")).default }) },
        { path: "help", lazy: async () => ({ Component: (await import("@/app/Help")).default }) },
      ]),
      ...(import.meta.env.DEV ? [{ path: "/components", lazy: async () => ({ Component: (await import("@/app/Components")).default }) }] : []),
      { path: "*", Component: NotFound },
    ],
  },
]);

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={queries}>
      {inApp ? (
        <Start>
          <RouterProvider router={router} />
        </Start>
      ) : (
        <RouterProvider router={router} />
      )}
      <BearingLayer />
    </QueryClientProvider>
  </StrictMode>,
);
