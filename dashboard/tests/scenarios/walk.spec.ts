/* Opens every scenario of the workspace and looks for what a person would.
 *
 * The API checks prove the app knows the right answer; this proves the page says
 * it, on the longest text, the oddest markup and the fullest board the workspace
 * holds. Each page is also held to what every page owes: no failed request, no
 * error on the console, nothing wider than the window. A picture of each is kept
 * beside the walkthrough for a person to look through.
 */
import { expect, test } from "@playwright/test";
import { readFileSync } from "node:fs";

interface Scenario {
  id: string;
  area: string;
  title: string;
  path: string;
  sees: string[];
}

const file = process.env.ROLEBAND_SCENARIOS_FILE;
if (!file) {
  throw new Error("Run `python -m scripts.scenario_workspace walk` from backend/: it serves the workspace this opens.");
}
const scenarios = JSON.parse(readFileSync(file, "utf8")) as Scenario[];

test("the workspace names its scenarios", () => {
  expect(scenarios.length).toBeGreaterThan(80);
});

for (const scenario of scenarios) {
  test(`${scenario.area}: ${scenario.id}`, async ({ page }) => {
    const faults: string[] = [];
    page.on("pageerror", (error) => faults.push(`threw: ${error.message}`));
    page.on("console", (message) => {
      if (message.type() === "error") faults.push(`console: ${message.text()}`);
    });
    page.on("response", (response) => {
      if (response.status() >= 400 && response.url().includes("/api/")) {
        faults.push(`${response.status()} ${response.request().method()} ${new URL(response.url()).pathname}`);
      }
    });

    await page.goto(scenario.path);
    await expect(page.locator("main, [role=main], [role=dialog]").first()).toBeVisible();
    await page.waitForLoadState("networkidle");
    for (const words of scenario.sees) {
      await expect(page.getByText(words, { exact: false }).filter({ visible: true }).first(), words).toBeVisible();
    }
    await page.evaluate(() => document.fonts.ready);
    await page.screenshot({ path: `${process.env.ROLEBAND_SCENARIOS_OUTPUT}/pictures/${scenario.id}.png` });

    const wider = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    expect(wider, "the page scrolls sideways").toBeLessThanOrEqual(0);
    expect(faults).toEqual([]);
  });
}
