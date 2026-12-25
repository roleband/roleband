import { chromium, defineConfig, devices } from "@playwright/test";
import { existsSync } from "node:fs";
import { fileURLToPath } from "node:url";

/* The browser walk over the scenario workspace: the real dashboard on a real API
 * and a database of made-up data, one page per scenario.
 *
 * Separate from `playwright.config.ts`, whose specs never reach a backend. It is
 * started by `python -m scripts.scenario_workspace walk` (from `backend/`), which
 * serves the workspace and names it here; run on its own it has nothing to open.
 * The walk opens pages and presses nothing. A role it opens counts as read, which
 * the next build puts back.
 */
const baseURL = process.env.ROLEBAND_SCENARIOS_URL;
const output = process.env.ROLEBAND_SCENARIOS_OUTPUT ?? "test-results/scenarios";

/* As in the workbench's config: Playwright's own Chromium where it is installed,
   else the installed Google Chrome. */
const channel = existsSync(chromium.executablePath()) ? undefined : "chrome";

export default defineConfig({
  testDir: fileURLToPath(new URL("./tests/scenarios", import.meta.url)),
  forbidOnly: true,
  fullyParallel: true,
  outputDir: `${output}/results`,
  reporter: [["list"], ["json", { outputFile: `${output}/results.json` }]],
  // One API on one database answers every page.
  workers: 4,
  timeout: 45_000,
  expect: { timeout: 15_000 },
  use: { baseURL, serviceWorkers: "block", trace: "retain-on-failure" },
  projects: [{
    name: "scenarios",
    use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 1000 }, colorScheme: "dark", channel },
  }],
});
