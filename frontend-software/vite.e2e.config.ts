import { mergeConfig } from "vite";
import base from "./vite.config.ts";

// The tests have their own port and cache, so a running dev server is left alone.
export default mergeConfig(base, {
  cacheDir: "node_modules/.vite-e2e",
  server: { port: 3100 },
});
