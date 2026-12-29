#!/usr/bin/env node
/* The README's screenshots of the app, taken on made-up data in throwaway databases:
   the Radar from the scenario workspace, whose employers are all invented, and the role
   page from the synthetic dataset.

   npm run screenshots                 # both: docs/images/board-*.webp and job-detail*.webp
   npm run screenshots -- --radar      # the Radar alone
   npm run screenshots -- --role       # the role page alone
   npm run screenshots -- --no-build   # reuse the current dashboard/dist for the role page
   npm run screenshots -- --keep       # leave the scratch databases for a look afterwards

   Nothing here reads or writes the live database: the API runs with
   ROLEBAND_PGDATA pointed at a fresh temporary cluster and ROLEBAND_DATABASE_URL
   empty, the synthetic seed refuses any database holding rows it did not write,
   and usage sharing is switched off. The scenario workspace gets a temporary folder
   and keeps itself apart. Plugins stay off, as a first install has them.
   No scanner runs beside either dataset, so the header would say "Not scanned yet" or
   "Needs attention". The browser alone gets a status answer patched to what a running
   app says. The data is made up either way, and the README says so.
   Chromium encodes WebP from its own screenshot, so no image library is needed.
   Each file must stay under the cap that backend/tests/test_docs_closed_set.py
   enforces; quality steps down until it does. */

import { spawn, spawnSync } from "node:child_process";
import { mkdtempSync, rmSync, writeFileSync, existsSync } from "node:fs";
import { connect } from "node:net";
import { tmpdir } from "node:os";
import { join, resolve, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "@playwright/test";

const DASHBOARD = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const ROOT = resolve(DASHBOARD, "..");
const BACKEND = join(ROOT, "backend");
const PYTHON = join(BACKEND, ".venv", "bin", "python");
const OUT = join(ROOT, "docs", "images");
const MAX_BYTES = 300 * 1024;
const PORT = Number(process.env.SCREENSHOT_PORT ?? 8031);
const BASE = `http://127.0.0.1:${PORT}`;
/* The scenario workspace's dashboard; its checklist takes the port after it, its API the one after that. */
const RADAR_PORT = PORT + 1;
const RADAR_BASE = `http://localhost:${RADAR_PORT}`;
const RADAR_PORTS = [RADAR_PORT, RADAR_PORT + 1, RADAR_PORT + 2];
const VIEWPORT = { width: 1440, height: 900 };

const args = new Set(process.argv.slice(2));
const scratch = mkdtempSync(join(tmpdir(), "roleband-shots-"));
const pgdata = join(scratch, "db");
const env = {
  ...process.env,
  ROLEBAND_PGDATA: pgdata,
  ROLEBAND_DATABASE_URL: "",
  ROLEBAND_PLUGINS: "false",
  ROLEBAND_NO_USAGE_STATS: "1",
};

function run(cmd, argv, cwd) {
  console.log(`$ ${cmd} ${argv.join(" ")}`);
  const result = spawnSync(cmd, argv, { cwd, env, stdio: "inherit" });
  if (result.status !== 0) throw new Error(`${cmd} ${argv.join(" ")} exited ${result.status}`);
}

/** Refuse a port something already listens on: its answer would pass for that of the server
    started here, and the pictures would show whatever data it has. */
async function requireFree(...ports) {
  for (const port of ports) {
    for (const host of ["127.0.0.1", "::1"]) {
      const taken = await new Promise((answer) => {
        const probe = connect({ port, host });
        probe.once("connect", () => { probe.destroy(); answer(true); });
        probe.once("error", () => answer(false));
      });
      if (taken) throw new Error(`port ${port} is in use; SCREENSHOT_PORT names another (it takes four in a row)`);
    }
  }
}

/** Start a server and wait for the line it writes once it holds its port. An answer on the
    port is no proof: another program can take it first. */
async function start(argv, line) {
  const child = spawn(PYTHON, argv, { cwd: BACKEND, env, stdio: ["ignore", "pipe", "pipe"] });
  let said = "";
  const ready = new Promise((done, fail) => {
    const late = setTimeout(() => fail(new Error("the server did not start within 3 minutes")), 180_000);
    child.once("exit", (code) => fail(new Error(`the server exited ${code} before it was ready`)));
    child.stderr.pipe(process.stderr, { end: false });
    for (const output of [child.stdout, child.stderr]) {
      output.on("data", (text) => {
        said = `${said}${text}`.slice(-4000);
        if (line.test(said)) { clearTimeout(late); done(); }
      });
    }
    child.once("exit", () => clearTimeout(late));
  });
  try {
    await ready;
  } catch (error) {
    await stopped(child);
    throw error;
  }
  return child;
}

async function waitForApi(api, base) {
  for (let i = 0; i < 180; i += 1) {
    if (api.exitCode !== null) throw new Error(`the API exited ${api.exitCode} before answering`);
    try {
      const res = await fetch(`${base}/api/status`);
      if (res.ok) return await res.json();
    } catch {
      /* not listening yet */
    }
    await new Promise((r) => setTimeout(r, 1000));
  }
  throw new Error("the API did not answer within 3 minutes");
}

async function firstJob() {
  const res = await fetch(`${BASE}/api/jobs?limit=20`);
  const body = await res.json();
  const withPay = body.items.find((job) => job.comp_median != null) ?? body.items[0];
  if (!withPay) throw new Error("the seeded database has no jobs");
  return withPay;
}

/** Chromium re-encodes its own PNG as WebP, stepping quality down until the file fits. */
async function toWebp(encoder, png) {
  for (const quality of [0.86, 0.8, 0.72, 0.64, 0.56]) {
    const dataUrl = await encoder.evaluate(
      async ({ b64, q }) => {
        const bytes = Uint8Array.from(atob(b64), (c) => c.charCodeAt(0));
        const bitmap = await createImageBitmap(new Blob([bytes], { type: "image/png" }));
        const canvas = document.createElement("canvas");
        canvas.width = bitmap.width;
        canvas.height = bitmap.height;
        canvas.getContext("2d").drawImage(bitmap, 0, 0);
        return canvas.toDataURL("image/webp", q);
      },
      { b64: png.toString("base64"), q: quality },
    );
    const webp = Buffer.from(dataUrl.split(",")[1], "base64");
    if (webp.length <= MAX_BYTES) return { webp, quality };
  }
  throw new Error(`cannot fit a screenshot under ${MAX_BYTES} bytes`);
}

async function shoot(browser, encoder, { name, base, path, theme, answers, prepare }) {
  const context = await browser.newContext({
    viewport: VIEWPORT,
    deviceScaleFactor: 2,
    colorScheme: theme,
    reducedMotion: "reduce",
    locale: "en-US",
  });
  await context.addInitScript((t) => window.localStorage.setItem("theme", t), theme);
  const page = await context.newPage();
  for (const [endpoint, change] of Object.entries(answers)) {
    await page.route((url) => url.pathname === endpoint, async (route) => {
      const response = await route.fetch();
      const said = await response.json();
      change(said);
      await route.fulfill({ response, json: said });
    });
  }
  await page.goto(`${base}${path}`, { waitUntil: "networkidle" });
  await prepare?.(page);
  await page.evaluate(() => document.fonts.ready);
  await page.waitForTimeout(800);
  const png = await page.screenshot({ type: "png" });
  await context.close();
  const { webp, quality } = await toWebp(encoder, png);
  writeFileSync(join(OUT, `${name}.webp`), webp);
  console.log(`  ${name}.webp  ${Math.round(webp.length / 1024)} KiB  (quality ${quality})`);
}

/** Stop a child and wait for it, so what it was using is free. */
async function stopped(child) {
  if (!child || child.exitCode !== null || child.signalCode !== null) return;
  const gone = new Promise((done) => child.once("exit", done));
  child.kill("SIGTERM");
  await gone;
}

async function shootRole(browser, encoder) {
  let api;
  try {
    if (!args.has("--no-build")) run("npm", ["run", "build"], DASHBOARD);
    run(join(BACKEND, ".venv", "bin", "alembic"), ["upgrade", "head"], BACKEND);
    run(PYTHON, ["-m", "scripts.seed_synthetic", "--count", "120"], BACKEND);
    await requireFree(PORT);
    api = await start(
      ["-m", "uvicorn", "tracker.api.app:app", "--host", "127.0.0.1", "--port", String(PORT), "--no-proxy-headers"],
      /Uvicorn running on/,
    );
    await waitForApi(api, BASE);
    const job = await firstJob();
    /* The seed records no company as read, on purpose: fabricated rows are never evidence. */
    const answers = {
      "/api/status": (said) => {
        said.last_success_age_hours = 2;
        said.last_success_at = new Date(Date.now() - 2 * 3600_000).toISOString();
        said.stale = false;
      },
    };
    const role = { base: BASE, path: `/company/${job.company}/job/${job.id}`, answers };
    await shoot(browser, encoder, { ...role, name: "job-detail", theme: "light" });
    await shoot(browser, encoder, { ...role, name: "job-detail-dark", theme: "dark" });
  } finally {
    await stopped(api);
    spawnSync(PYTHON, ["-c", "import sys; from pathlib import Path; from tracker.platform.embedded_db import stop_server; stop_server(Path(sys.argv[1]))", pgdata], {
      cwd: BACKEND,
      env,
      stdio: "ignore",
    });
  }
}

async function shootRadar(browser, encoder) {
  const workspace = ["-m", "scripts.scenario_workspace", "--home", join(scratch, "radar")];
  let served;
  try {
    run(PYTHON, [...workspace, "build"], BACKEND);
    await requireFree(...RADAR_PORTS);
    served = await start(
      [...workspace, "serve", "--port", String(RADAR_PORT), "--api-port", String(RADAR_PORTS[2])],
      new RegExp(`Local:.*:${RADAR_PORT}/`),
    );
    const { launcher } = await waitForApi(served, RADAR_BASE);
    const api = `http://127.0.0.1:${RADAR_PORTS[2]}`;
    if (launcher?.api_origin !== api) throw new Error(`port ${RADAR_PORT} answers for ${launcher?.api_origin}, not for ${api}`);
    const radar = {
      base: RADAR_BASE,
      path: "/",
      answers: {
        "/api/status": (said) => {
          said.launcher.status.hold = null;
        },
        /* The person in the workspace is comparing two roles, and the tray would lie over the list. */
        "/api/compare-selection": (said) => {
          said.job_ids = [];
        },
      },
      prepare: async (page) => {
        await page.getByRole("combobox", { name: "Sort by" }).selectOption({ label: "Newest" });
        await page.waitForLoadState("networkidle");
      },
    };
    await shoot(browser, encoder, { ...radar, name: "board-light", theme: "light" });
    await shoot(browser, encoder, { ...radar, name: "board-dark", theme: "dark" });
  } finally {
    await stopped(served);
    spawnSync(PYTHON, [...workspace, "stop"], { cwd: BACKEND, env, stdio: "ignore" });
  }
}

let browser;
try {
  if (!existsSync(PYTHON)) throw new Error(`no backend virtualenv at ${PYTHON}; run ./setup.sh first`);
  browser = await chromium.launch({ channel: existsSync(chromium.executablePath()) ? undefined : "chrome" });
  const encoder = await browser.newPage();
  console.log(`writing screenshots to ${OUT}`);
  const radar = args.has("--radar") || !args.has("--role");
  const role = args.has("--role") || !args.has("--radar");
  /* Asked again before each server starts; here it saves building the data for nothing. */
  await requireFree(...(role ? [PORT] : []), ...(radar ? RADAR_PORTS : []));
  if (radar) await shootRadar(browser, encoder);
  if (role) await shootRole(browser, encoder);
} finally {
  await browser?.close();
  if (args.has("--keep")) console.log(`scratch databases kept in ${scratch}`);
  else rmSync(scratch, { recursive: true, force: true });
}
