// Writes tests/ux/shard-weights.json, the seconds each spec file takes, from the
// JSON reports of one green CI run (its playwright-results-* artifacts), so the
// browser shards stay balanced as specs grow.
//
//   node scripts/ux-shard-weights.mjs <results.json>...
import { readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { testFiles } from "../tests/ux/shards.ts";

/** Calls `visit(specFile, spec, test)` for every test of every report.
 *
 *  A test is charged to the spec file whose top-level suite holds it, the file the
 *  shards split. Its own `file` names where the test is written, which for a test
 *  a spec builds from a shared helper is the helper: no shard ever runs that. */
function eachTest(reports, visit) {
  function walk(suite, specFile) {
    for (const spec of suite.specs ?? []) {
      for (const test of spec.tests) visit(specFile, spec, test);
    }
    for (const child of suite.suites ?? []) walk(child, specFile);
  }
  for (const report of reports) {
    for (const suite of report.suites) walk(suite, suite.file.replaceAll("\\", "/"));
  }
}

/** Seconds per spec file, rounded to a tenth, keyed and sorted by its path below tests/ux/. */
export function specSeconds(reports) {
  const seconds = {};
  eachTest(reports, (specFile, _spec, test) => {
    for (const result of test.results) seconds[specFile] = (seconds[specFile] ?? 0) + result.duration / 1000;
  });
  return Object.fromEntries(Object.keys(seconds).sort().map((file) => [file, Math.round(seconds[file] * 10) / 10]));
}

/** What keeps `reports` from being one whole run of the spec files `files`.
 *
 *  Every project runs every spec file, and the weights add up every report they
 *  are given, so two faults skew the split: `untimed` are spec files a project
 *  configured in the reports has no time for (a shard's or a project's report left
 *  out, which weighs those files low), as `file (project)`; `repeated` are spec
 *  files with a test of one project in more than one report (reports of two runs,
 *  or one report given twice, which weighs those files double). */
export function reportGaps(reports, files) {
  const projects = new Set(reports.flatMap((report) => (report.config?.projects ?? []).map((project) => project.name)));
  const timed = new Set();
  const seen = new Set();
  const repeated = new Set();
  eachTest(reports, (specFile, spec, test) => {
    const key = `${spec.id}\u0000${test.projectName}`;
    if (seen.has(key)) repeated.add(specFile);
    seen.add(key);
    projects.add(test.projectName);
    timed.add(`${specFile} (${test.projectName})`);
  });
  const untimed = [...projects].sort().flatMap((project) => files.map((file) => `${file} (${project})`)).filter((entry) => !timed.has(entry));
  return { untimed: untimed.sort(), repeated: [...repeated].sort() };
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const testDir = join(dirname(fileURLToPath(import.meta.url)), "..", "tests", "ux");
  const out = join(testDir, "shard-weights.json");
  const paths = process.argv.slice(2);
  if (!paths.length) {
    console.error("usage: node scripts/ux-shard-weights.mjs <results.json>...");
    process.exit(2);
  }
  const reports = paths.map((report) => JSON.parse(readFileSync(report, "utf8")));
  const { untimed, repeated } = reportGaps(reports, testFiles(testDir));
  if (untimed.length || repeated.length) {
    if (untimed.length) console.error(`no report times these spec files; give the report of every shard and every project:\n  ${untimed.join("\n  ")}`);
    if (repeated.length) console.error(`more than one report times these spec files; give the reports of one run, each once:\n  ${repeated.join("\n  ")}`);
    process.exit(1);
  }
  const sorted = specSeconds(reports);
  writeFileSync(out, `${JSON.stringify(sorted, null, 2)}\n`);
  console.log(`${Object.keys(sorted).length} spec files, ${Math.round(Object.values(sorted).reduce((a, b) => a + b, 0))} s in all -> ${out}`);
}
