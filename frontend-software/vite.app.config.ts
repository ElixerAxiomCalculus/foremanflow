import { mergeConfig } from "vite";
import base from "./vite.config.ts";

// The window of the app has its own address during development.
export default mergeConfig(base, { cacheDir: "node_modules/.vite-app", server: { port: 3200 } });
