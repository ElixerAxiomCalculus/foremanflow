import { type RouteObject, useRouteError } from "react-router";
import { Button } from "@/components/ui/Button";

export function Broken() {
  const error = useRouteError();
  return (
    <main className="grid min-h-dvh content-center justify-items-center gap-6 px-5 text-center">
      <h1 className="text-3xl">This page stopped working</h1>
      <p className="max-w-prose text-muted">{error instanceof Error ? error.message : "Unknown fault"}</p>
      <Button onClick={() => location.reload()}>Load it again</Button>
    </main>
  );
}

/** Pages of the console, the same in the app and in the demo; only the frame differs. */
export const consoleRoutes = (lazy: RouteObject["lazy"], more: RouteObject[] = []): RouteObject => ({
  path: "/console",
  lazy,
  children: [
    { index: true, lazy: async () => ({ Component: (await import("@/console/NewChat")).default }) },
    { path: "run/:runId", lazy: async () => ({ Component: (await import("@/console/run/RunPage")).default }) },
    { path: "files", lazy: async () => ({ Component: (await import("@/console/Files")).default }) },
    { path: "reviews", lazy: async () => ({ Component: (await import("@/console/Reviews")).default }) },
    ...more,
    ...(import.meta.env.DEV ? [{ path: "sample", lazy: async () => ({ Component: (await import("@/console/Sample")).default }) }] : []),
  ],
});
