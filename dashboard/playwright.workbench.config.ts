import { chromium, defineConfig, devices } from "@playwright/test";
import { existsSync } from "node:fs";
import { fileURLToPath } from "node:url";

/* The workbench's own Playwright run, separate from the app's.
 *
 * `playwright.config.ts` serves the app and shards whole spec files by recorded
 * time across four CI runners; the workbench needs neither. It serves a
 * different build (`storybook-static`), takes no API harness, and runs on
 * desktop only, since the workbench is a contributor's tool and this project
 * targets desktop screens. Sharing one config would mean building the workbench
 * in all four app shards and balancing its specs against theirs.
 *
 * The build has to exist before the run: the sweep reads the story index while
 * collecting, which happens before the server starts. `npm run build-storybook`
 * writes it.
 */
const PORT = Number(process.env.ROLEBAND_WORKBENCH_PORT ?? 6007);
if (!Number.isSafeInteger(PORT) || PORT < 1 || PORT > 65535) {
  throw new Error("ROLEBAND_WORKBENCH_PORT must be a port number");
}
const baseURL = `http://127.0.0.1:${PORT}`;

/* Playwright's own Chromium of the locked version where it is installed, as it
   is in the image CI runs, so CI's result never moves with a browser update.
   Anywhere else the installed Google Chrome, so the sweep needs no download. */
const channel = existsSync(chromium.executablePath()) ? undefined : "chrome";

export default defineConfig({
  testDir: fileURLToPath(new URL("./tests/workbench", import.meta.url)),
  /* As in the app's config: a committed `.only` would quietly reduce the sweep
     to one story and report green, and a flake gets diagnosed, not retried. */
  forbidOnly: !!process.env.CI,
  fullyParallel: true,
  outputDir: process.env.ROLEBAND_WORKBENCH_OUTPUT_DIR ?? "test-results/workbench",
  reporter: [
    ["list"],
    ["json", { outputFile: `${process.env.ROLEBAND_WORKBENCH_OUTPUT_DIR ?? "test-results/workbench"}/results.json` }],
  ],
  workers: process.env.CI ? 2 : undefined,
  timeout: 30_000,
  expect: { timeout: 5_000 },
  use: {
    baseURL,
    serviceWorkers: "block",
    trace: "retain-on-failure",
  },
  webServer: {
    command: `node scripts/dev/serve-static.mjs --root storybook-static --port ${PORT}`,
    url: baseURL,
    // An existing server may be serving another checkout's build.
    reuseExistingServer: false,
    timeout: 60_000,
  },
  projects: [{ name: "workbench", use: { ...devices["Desktop Chrome"], channel } }],
});
