#!/usr/bin/env node
/* css-move-proof: prove that a CSS move changed nothing a browser computes.
 *
 * A move puts a screen's copied declarations onto a shared class and deletes
 * the copy. Gates read source; only a browser knows what the cascade made of
 * it, and only on the production build, because the dev server orders
 * stylesheets differently. So this captures the computed style of every
 * element on a set of screen states, before and after, and compares.
 *
 *   node scripts/css-move-proof.mjs capture --ref origin/main --out <dir>/before
 *   node scripts/css-move-proof.mjs capture --out <dir>/after
 *   node scripts/css-move-proof.mjs compare <dir>/before <dir>/after
 *
 * capture  builds a dashboard (the working tree, or with `--ref` that git ref
 *          from `git archive`, built with this tree's node_modules), serves
 *          the build with `vite preview`, and drives
 *          Chromium through the states in `scripts/move-proof/states.ts`
 *          (`--states review` for a set, `review:review-decided` for one
 *          state), with the UX suite's API guard and fixtures. Each state is
 *          recorded at 1440x900 and 2000x1100, in the light and the dark
 *          theme, as one JSON per state, width and theme: for every element
 *          under <html> and its drawn ::before/::after, every computed
 *          longhand (custom properties aside) and its border box. An element
 *          is keyed by its path of tag, index among same-tag siblings, test id
 *          and role, never a class name.
 *          The browser runs in the Playwright image that `deploy/check_local.py
 *          ux --docker-browsers` uses, and needs that command's node_modules
 *          volume for the current lockfile; run it once if this says the
 *          volume is missing. `--host` runs the host's Playwright Chromium
 *          instead. Compare captures from the same place only: fonts and
 *          text metrics differ between macOS and Linux.
 *          `--dist <dir>` serves an existing build instead of building.
 * compare  prints every element and property that differs between two capture
 *          directories, and every element or file only one side has. It exits
 *          1 when anything differs, 0 when nothing does.
 *
 * What a zero-difference compare proves: for the states captured, at those two
 * widths and in those two themes, every element the browser rendered computes
 * the same longhands and sits in the same box.
 *
 * What it cannot see:
 *   - states it was not driven into: hover, focus and focus-visible (focus is
 *     cleared and the pointer parked in the bottom-right corner before each
 *     read), active, open menus, popovers and tooltips, error and loading
 *     states, and any fold left closed;
 *   - routes and states not in states.ts, and widths other than 1440 and 2000
 *     (a rule behind a narrower or a wider @media query is never exercised);
 *   - mid-animation frames: every animation is brought to its end (an endless
 *     one to its start) before the read;
 *   - custom properties themselves (only what they compute to in real
 *     properties), ::placeholder, ::marker, ::selection and scrollbar parts;
 *   - other engines: Chromium only.
 * Before trusting a new state set, capture the same tree twice: the compare
 * must report nothing. If it does, the state is unstable (a clock, an
 * animation, a load still in flight) and its differences would hide or fake a
 * real one. */

import { spawnSync } from "node:child_process";
import { createHash } from "node:crypto";
import { existsSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, rmSync, symlinkSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const DASHBOARD = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const ROOT = resolve(DASHBOARD, "..");
const CONFIG = "scripts/move-proof/playwright.config.ts";
const CAPTURE_FILE = /^[\w:-]+@\d+-(light|dark)\.json$/;

/** A failure the tool reports itself. Thrown, not exited on, so a capture's
 *  `finally` still removes its scratch build; the entry point turns it into
 *  exit status 2. */
class ToolError extends Error {}

function fail(message) {
  throw new ToolError(message);
}

function run(cmd, args, options = {}) {
  console.error(`$ ${cmd} ${args.join(" ")}`);
  const result = spawnSync(cmd, args, { stdio: "inherit", ...options });
  if (result.status !== 0) fail(`${cmd} exited ${result.status ?? result.signal}`);
}

function parseArgs(argv) {
  const flags = {};
  const positional = [];
  for (let i = 0; i < argv.length; i += 1) {
    const arg = argv[i];
    if (!arg.startsWith("--")) positional.push(arg);
    else if (arg === "--host") flags.host = true;
    else {
      const value = argv[i + 1];
      if (value === undefined || value.startsWith("--")) fail(`${arg} needs a value`);
      flags[arg.slice(2)] = value;
      i += 1;
    }
  }
  return { flags, positional };
}

/* ---- capture -------------------------------------------------------------- */

function build(ref, scratch) {
  const dist = join(scratch, "dist");
  let app = DASHBOARD;
  if (ref) {
    const source = join(scratch, "source");
    mkdirSync(source);
    const archive = spawnSync("git", ["archive", "--format=tar", ref], { cwd: ROOT, maxBuffer: 1 << 30 });
    if (archive.status !== 0) fail(`git archive ${ref} failed: ${archive.stderr}`);
    const untar = spawnSync("tar", ["-x", "-C", source], { input: archive.stdout });
    if (untar.status !== 0) fail(`could not unpack ${ref}: ${untar.stderr}`);
    app = join(source, "dashboard");
    if (readFileSync(join(app, "package-lock.json"), "utf8") !== readFileSync(join(DASHBOARD, "package-lock.json"), "utf8")) {
      console.error(`css-move-proof: warning: ${ref} has another package-lock.json; it is built with this tree's node_modules`);
    }
    symlinkSync(join(DASHBOARD, "node_modules"), join(app, "node_modules"));
  }
  const env = { ...process.env, ROLEBAND_DIST_OUT: dist };
  run(process.execPath, ["scripts/gen-copy.mjs", "--no-twin"], { cwd: app, env });
  run(process.execPath, [join(DASHBOARD, "node_modules/vite/bin/vite.js"), "build", "--logLevel", "warn"], { cwd: app, env });
  return dist;
}

function dockerTarget() {
  const lock = readFileSync(join(DASHBOARD, "package-lock.json"));
  const version = JSON.parse(lock)["packages"]["node_modules/@playwright/test"]["version"];
  const image = `mcr.microsoft.com/playwright:v${version}-noble`;
  // The same volume deploy/check_local.py installs: per image and lockfile.
  const volume = "roleband-ux-node-modules-" + createHash("sha256").update(image).update(lock).digest("hex").slice(0, 16);
  const probe = spawnSync("docker", ["run", "--rm", "-v", `${volume}:/nm:ro`, image, "test", "-f", "/nm/.installed"]);
  if (probe.status !== 0) {
    fail(`the Linux node_modules volume ${volume} is not installed; run ` +
      "`backend/.venv/bin/python deploy/check_local.py ux --docker-browsers` once, or pass --host");
  }
  return { image, volume };
}

function capture(flags) {
  if (!flags.out) fail("capture needs --out <dir>");
  const out = resolve(flags.out);
  const states = flags.states ?? "review";
  const scratch = mkdtempSync(join(tmpdir(), "move-proof-"));
  try {
    const dist = flags.dist ? resolve(flags.dist) : build(flags.ref, scratch);
    if (!existsSync(join(dist, "index.html"))) fail(`${dist} holds no build`);
    mkdirSync(out, { recursive: true });
    for (const name of readdirSync(out)) if (CAPTURE_FILE.test(name)) rmSync(join(out, name));
    const workers = flags.workers ?? "4";
    if (flags.host) {
      run(process.execPath, ["node_modules/@playwright/test/cli.js", "test", "-c", CONFIG, `--workers=${workers}`], {
        cwd: DASHBOARD,
        env: { ...process.env, CI: "", ROLEBAND_DIST_OUT: dist, MOVE_PROOF_OUT: out, MOVE_PROOF_STATES: states },
      });
    } else {
      const { image, volume } = dockerTarget();
      run("docker", [
        "run", "--rm", "--init", "--network", "none", "--shm-size=2g",
        "-v", `${ROOT}:/work:ro`, "-v", `${volume}:/work/dashboard/node_modules`,
        "-v", `${dist}:/dist:ro`, "-v", `${out}:/out`, "-w", "/work/dashboard",
        "-e", "CI=", "-e", "ROLEBAND_DIST_OUT=/dist", "-e", "MOVE_PROOF_OUT=/out",
        "-e", `MOVE_PROOF_STATES=${states}`, "-e", "MOVE_PROOF_RESULTS=/tmp/move-proof",
        image, "node", "node_modules/@playwright/test/cli.js", "test", "-c", CONFIG, `--workers=${workers}`,
      ]);
    }
    const written = readdirSync(out).filter((name) => CAPTURE_FILE.test(name));
    console.log(`captured ${written.length} file(s) into ${out}`);
  } finally {
    rmSync(scratch, { recursive: true, force: true });
  }
}

/* ---- compare -------------------------------------------------------------- */

function load(dir) {
  const files = new Map();
  for (const name of readdirSync(dir).filter((n) => CAPTURE_FILE.test(n)).sort()) {
    files.set(name, JSON.parse(readFileSync(join(dir, name), "utf8")));
  }
  if (files.size === 0) fail(`${dir} holds no captures`);
  return files;
}

/** Every property of one element, the tag's defaults filled in. */
function full(capture, element) {
  return { ...capture.defaults[element.tag], ...element.props };
}

function compare(beforeDir, afterDir, limit) {
  const before = load(resolve(beforeDir));
  const after = load(resolve(afterDir));
  let differing = 0;
  let elementsSeen = 0;
  const names = [...new Set([...before.keys(), ...after.keys()])].sort();
  for (const name of names) {
    const a = before.get(name);
    const b = after.get(name);
    if (!a || !b) {
      console.log(`${name}: only in ${a ? "before" : "after"}`);
      differing += 1;
      continue;
    }
    const lines = [];
    const aByKey = new Map(a.elements.map((e) => [e.key, e]));
    const bByKey = new Map(b.elements.map((e) => [e.key, e]));
    elementsSeen += aByKey.size;
    for (const key of new Set([...aByKey.keys(), ...bByKey.keys()])) {
      const ea = aByKey.get(key);
      const eb = bByKey.get(key);
      if (!ea || !eb) {
        lines.push(`  ${ea ? "-" : "+"} ${key}  (only ${ea ? "before" : "after"})`);
        continue;
      }
      const pa = full(a, ea);
      const pb = full(b, eb);
      const changed = [...new Set([...Object.keys(pa), ...Object.keys(pb)])]
        .filter((p) => pa[p] !== pb[p])
        .sort();
      if (changed.length === 0) continue;
      lines.push(`  ${key}`);
      for (const p of changed) lines.push(`      ${p}: ${pa[p] ?? "(none)"}  ->  ${pb[p] ?? "(none)"}`);
    }
    if (lines.length === 0) continue;
    differing += 1;
    console.log(`${name}:`);
    for (const line of lines.slice(0, limit)) console.log(line);
    if (lines.length > limit) console.log(`  ... ${lines.length - limit} more line(s)`);
  }
  const summary = `${names.length} capture(s), ${elementsSeen} element(s) compared`;
  if (differing === 0) {
    console.log(`no differences: ${summary}`);
    return 0;
  }
  console.log(`${differing} capture(s) differ: ${summary}`);
  return 1;
}

/* ---- main ----------------------------------------------------------------- */

// Exit codes are set, never forced: a long compare piped to another command
// keeps every line it printed.
try {
  const [command, ...rest] = process.argv.slice(2);
  const { flags, positional } = parseArgs(rest);
  if (command === "capture") capture(flags);
  else if (command === "compare") {
    if (positional.length !== 2) fail("compare needs two capture directories");
    process.exitCode = compare(positional[0], positional[1], Number(flags.limit ?? 400));
  } else {
    fail("usage: css-move-proof.mjs capture --out <dir> [--ref <git ref> | --dist <dir>] [--states <list>] [--host] [--workers <n>]\n" +
      "       css-move-proof.mjs compare <before> <after> [--limit <lines per capture>]");
  }
} catch (error) {
  if (!(error instanceof ToolError)) throw error;
  console.error(`css-move-proof: ${error.message}`);
  process.exitCode = 2;
}
