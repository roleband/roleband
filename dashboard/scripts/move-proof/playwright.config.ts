import { defineConfig, devices } from "@playwright/test";
import { fileURLToPath } from "node:url";

/* The move-proof capture (scripts/css-move-proof.mjs), not a suite: it asserts
   nothing and writes computed styles to MOVE_PROOF_OUT. It serves an already
   built dashboard, the one ROLEBAND_DIST_OUT names, with the same preview the
   UX suite's build mode uses, and only in Chromium. The binaries are called
   through node: npx hangs in the read-only container the capture runs in. */
const dashboard = fileURLToPath(new URL("../..", import.meta.url));
const port = Number(process.env.MOVE_PROOF_PORT ?? 4183);
const baseURL = `http://127.0.0.1:${port}`;

export default defineConfig({
  testDir: fileURLToPath(new URL(".", import.meta.url)),
  testMatch: "capture.pw.ts",
  forbidOnly: true,
  fullyParallel: true,
  outputDir: process.env.MOVE_PROOF_RESULTS ?? "test-results/move-proof",
  reporter: [["line"]],
  timeout: 60_000,
  expect: { timeout: 10_000 },
  use: { baseURL, serviceWorkers: "block" },
  webServer: {
    command: `node node_modules/vite/bin/vite.js preview --host 127.0.0.1 --port ${port} --strictPort`,
    cwd: dashboard,
    env: { VITE_API_TARGET: "http://127.0.0.1:9" },
    url: baseURL,
    reuseExistingServer: false,
    timeout: 120_000,
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
});
