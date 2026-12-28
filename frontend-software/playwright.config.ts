import { defineConfig } from "@playwright/test";

const ADDRESS = process.env.E2E_ADDRESS ?? "http://localhost:3100";

export default defineConfig({
  testDir: "tests/e2e",
  fullyParallel: true,
  workers: 3,
  timeout: 45_000,
  reporter: "line",
  use: {
    baseURL: ADDRESS,
    launchOptions: { args: ["--use-angle=swiftshader", "--enable-unsafe-swiftshader"] },
  },
  projects: [
    { name: "setup", testMatch: /demo\.setup\.ts/ },
    { name: "chrome", testMatch: /.*\.spec\.ts/, dependencies: ["setup"] },
  ],
  webServer: {
    command: "npx vite --config vite.e2e.config.ts",
    url: ADDRESS,
    reuseExistingServer: true,
    env: { VITE_API_BASE: process.env.VITE_API_BASE ?? "http://127.0.0.1:8123" },
  },
});
