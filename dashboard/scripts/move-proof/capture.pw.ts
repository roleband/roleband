import { mkdirSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { test } from "../../tests/ux/fixtures";
import { collectStyles, settle } from "./collect";
import { STATE_SETS, type MoveProofState } from "./states";

/* One test per state, width and theme: each opens a fresh page, drives the
   screen into the state, settles it and writes what `collectStyles` reads.
   Run by scripts/css-move-proof.mjs, which sets the environment. */

const OUT = process.env.MOVE_PROOF_OUT;
if (!OUT) throw new Error("MOVE_PROOF_OUT is not set: run scripts/css-move-proof.mjs capture");

/** `review` takes a whole set, `review:review-decided` one state of it. */
function chosenStates(spec: string): MoveProofState[] {
  return spec.split(",").filter(Boolean).flatMap((entry) => {
    const [set, state] = entry.split(":");
    const states = STATE_SETS[set];
    if (!states) throw new Error(`no state set "${set}"; known: ${Object.keys(STATE_SETS).join(", ")}`);
    if (!state) return states;
    const found = states.filter((s) => s.name === state);
    if (found.length === 0) throw new Error(`no state "${state}" in "${set}"`);
    return found;
  });
}

const WIDTHS = [
  { width: 1440, height: 900 },
  { width: 2000, height: 1100 },
] as const;
const THEMES = ["light", "dark"] as const;
/* Relative times ("checked 2 hours ago") read the clock; a fixed one keeps
   their text, and so their width, the same in every capture. */
const NOW = new Date("2026-07-20T12:00:00Z");

for (const state of chosenStates(process.env.MOVE_PROOF_STATES ?? "review")) {
  for (const viewport of WIDTHS) {
    for (const theme of THEMES) {
      test(`${state.name} @${viewport.width} ${theme}`, async ({ page }) => {
        await page.setViewportSize(viewport);
        await page.emulateMedia({ colorScheme: theme, reducedMotion: "no-preference" });
        await page.addInitScript((value) => localStorage.setItem("theme", value), theme);
        await page.clock.setFixedTime(NOW);
        await state.routes(page);
        await page.goto(state.path);
        await state.ready(page);
        await page.evaluate(() => document.fonts.ready);
        await page.mouse.move(viewport.width - 1, viewport.height - 1);
        await page.evaluate(settle);
        // Two frames, so styles that follow the settled animations are computed.
        await page.evaluate(() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))));
        const capture = await page.evaluate(collectStyles);
        mkdirSync(OUT, { recursive: true });
        writeFileSync(
          join(OUT, `${state.name}@${viewport.width}-${theme}.json`),
          JSON.stringify({ state: state.name, path: page.url().replace(/^https?:\/\/[^/]+/, ""), width: viewport.width, theme, ...capture }),
        );
      });
    }
  }
}
