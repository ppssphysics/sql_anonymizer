import { defineConfig } from "@playwright/test";

// Runs against an already running stack (next start + API, or docker compose).
export default defineConfig({
  testDir: "./tests/e2e",
  globalSetup: "./tests/e2e/global-setup.ts",
  timeout: 60_000,
  fullyParallel: false,
  workers: 1,
  reporter: [["list"]],
  use: {
    baseURL: process.env.E2E_BASE_URL ?? "http://127.0.0.1:13000",
    headless: true,
    acceptDownloads: true,
  },
  projects: [{ name: "chromium", use: { browserName: "chromium" } }],
});
