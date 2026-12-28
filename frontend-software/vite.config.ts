import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { fileURLToPath } from "node:url";
import { defineConfig } from "vitest/config";
import { fontsFirst } from "./vite/shared.ts";

export default defineConfig({
  plugins: [fontsFirst, react(), tailwindcss()],
  resolve: { alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) } },
  // The app loads no data: addresses, so small files stay files.
  build: { assetsInlineLimit: 0 },
  // The backend accepts this address in development.
  server: { host: "localhost", port: 3000, strictPort: true },
  preview: { host: "localhost", port: 3000, strictPort: true },
  test: { include: ["tests/unit/**/*.test.{ts,tsx}"], environment: "node" },
});
