import { readdirSync, readFileSync, statSync } from "node:fs";
import { dirname, join, relative, sep } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";

const HERE = dirname(fileURLToPath(import.meta.url));
const tokensCss = readFileSync(join(HERE, "tokens.css"), "utf8");
/* Every material, FROM DISK: with a hand-written list, a new material would
 * skip WCAG entirely and nothing would say so.
 *
 * The filename IS the contract: `<name>-material.css` pairs with
 * `body[data-material="<name>"]`, and the pairing is asserted below rather than
 * assumed, so a file that does not follow it fails by name instead of being
 * silently skipped. */
const MATERIALS = readdirSync(join(HERE, "materials"))
  .filter((file) => file.endsWith("-material.css"))
  .sort()
  .map((file) => ({
    name: file.replace(/-material\.css$/, ""),
    file,
    css: readFileSync(join(HERE, "materials", file), "utf8"),
  }));

/* WCAG contrast gate over the real token files — the ONE system and its
 * materials. Parses the light and dark
 * blocks of :root and of the register material, materializes each palette the
 * way the cascade does (register = root overlaid by the material), composites
 * translucent surfaces over the canvas, and asserts the ratios AA requires
 * for normal-size text (4.5:1) on every ground of EVERY material.
 *
 * Iterating materials is not optional: a gate that only checked the default
 * palette would silently drop the guarantee on the two densest screens.
 *
 * A token named `text-faint` reads as an invitation to set quiet TEXT, so it
 * is the third TEXT step and is gated like the two above it. The non-text tier
 * is a token nobody will mistake for text: --app-decor, gated at 1.4.11's 3:1
 * for graphical objects, and the structural gate at the bottom of this file is
 * what stops it drifting into text — it fails by name when a rule paints text
 * with it.
 */

type RGBA = { r: number; g: number; b: number; a: number };

function parseColor(value: string): RGBA | null {
  const hex = value.match(/^#([0-9a-f]{6})$/i);
  if (hex) {
    const n = parseInt(hex[1], 16);
    return { r: (n >> 16) & 255, g: (n >> 8) & 255, b: n & 255, a: 1 };
  }
  const rgba = value.match(/^rgba?\(\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)\s*(?:,\s*([\d.]+)\s*)?\)$/i);
  if (rgba) {
    return { r: Number(rgba[1]), g: Number(rgba[2]), b: Number(rgba[3]), a: rgba[4] === undefined ? 1 : Number(rgba[4]) };
  }
  return null;
}

/** `prefix` because the shell chrome declares `--tb-*` / `--rail-*` rather than
 *  `--app-*`, which is the default. */
function tokensIn(block: string, prefix = "app"): Map<string, RGBA> {
  const out = new Map<string, RGBA>();
  for (const m of block.matchAll(new RegExp(`(--${prefix}-[\\w-]+)\\s*:\\s*([^;]+);`, "g"))) {
    const color = parseColor(m[2].trim());
    if (color) out.set(m[1], color);
  }
  return out;
}

function block(source: string, selectorStart: string): string {
  const at = source.indexOf(selectorStart);
  if (at === -1) throw new Error(`selector not found: ${selectorStart}`);
  const open = source.indexOf("{", at);
  const close = source.indexOf("}", open);
  return source.slice(open + 1, close);
}

const composite = (top: RGBA, base: RGBA): RGBA => ({
  r: top.r * top.a + base.r * (1 - top.a),
  g: top.g * top.a + base.g * (1 - top.a),
  b: top.b * top.a + base.b * (1 - top.a),
  a: 1,
});

function luminance({ r, g, b }: RGBA): number {
  const [lr, lg, lb] = [r, g, b]
    .map((v) => v / 255)
    .map((v) => (v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4)));
  return 0.2126 * lr + 0.7152 * lg + 0.0722 * lb;
}

function ratio(fg: RGBA, bg: RGBA): number {
  const [hi, lo] = [luminance(fg), luminance(bg)].sort((a, b) => b - a);
  return (hi + 0.05) / (lo + 0.05);
}

const rootLight = tokensIn(block(tokensCss, ":root {"));
const rootDark = tokensIn(block(tokensCss, ':root[data-theme="dark"] {'));
/* Missing blocks parse to EMPTY here rather than throwing. A throw at module
   level is not a strict gate, it is a worse one: vitest reports a suite that
   fails to collect as "no tests" and a green-looking zero, so a material added
   without its dark block would take the whole contrast file off the board
   instead of failing in it. Empty maps let the named assertions below do the
   reporting.

   The material's token block is `body[data-material="<name>"]`, optionally
   scoped to the elements that wear it (`... :is(.settings-content, ...)`, so
   the tokens skip the app chrome). The
   scope is one `:is()` and nothing else, so a block for some other element
   (`... .settings-design-system {`) is never read as the palette. */
const materialBlock = (css: string, prefix: string, name: string): string => {
  const selector = `${prefix}body[data-material="${name}"]`;
  const escaped = selector.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const at = css.search(new RegExp(`${escaped}(?: :is\\([^)]*\\))? \\{`));
  return at === -1 ? "" : block(css.slice(at), selector);
};

const materials = MATERIALS.map((material) => ({
  ...material,
  light: tokensIn(materialBlock(material.css, "", material.name)),
  dark: tokensIn(materialBlock(material.css, ':root[data-theme="dark"] ', material.name)),
}));

/* Materialized exactly as the cascade resolves them: the material's base block
 * applies in dark too unless its dark block restates the token (a hole the
 * completeness test below keeps closed). */
type Palette = readonly [string, typeof rootLight];

const PALETTES: Palette[] = [
  ["default light", rootLight],
  ["default dark", rootDark],
  ...materials.flatMap((m) => [
    [`${m.name} light`, new Map([...rootLight, ...m.light])] as const,
    [`${m.name} dark`, new Map([...rootDark, ...m.light, ...m.dark])] as const,
  ]),
];

const TEXT_TOKENS = [
  "--app-text",
  "--app-text-muted",
  "--app-text-faint",
  "--app-action-text",
  "--app-action-name",
  "--app-positive",
  "--app-warning",
  "--app-danger",
  "--app-information",
] as const;

describe.each(PALETTES)("%s", (_name, tokens) => {
  const canvas = tokens.get("--app-canvas")!;
  const grounds = {
    canvas,
    surface: composite(tokens.get("--app-surface")!, canvas),
    raised: composite(tokens.get("--app-surface-raised")!, canvas),
  };

  it.each(TEXT_TOKENS.map((token) => [token]))("%s holds 4.5:1 on every ground", (token) => {
    const color = tokens.get(token);
    expect(color, `${token} missing from palette`).toBeTruthy();
    for (const [ground, bg] of Object.entries(grounds)) {
      expect(
        ratio(color!, bg),
        `${token} on ${ground}`,
      ).toBeGreaterThanOrEqual(4.5);
    }
  });

  it("action ink holds 4.5:1 on the filled action button", () => {
    expect(ratio(tokens.get("--app-action-ink")!, tokens.get("--app-action")!))
      .toBeGreaterThanOrEqual(4.5);
  });

  // The bell's count pill: dark theme turns the danger FILL light, so the ink
  // must flip dark with it; a hard-coded white ink fails contrast there.
  it("danger ink holds 4.5:1 on the filled danger surface", () => {
    expect(ratio(tokens.get("--app-danger-ink")!, tokens.get("--app-danger")!))
      .toBeGreaterThanOrEqual(4.5);
  });

  // WCAG 1.4.11: a graphical object still has to be SEEN, just not read. This
  // is the whole exemption decor gets — 3:1, on every ground, not a pass.
  it("decor clears 3:1 on every ground as a graphical object", () => {
    const decor = tokens.get("--app-decor");
    expect(decor, "--app-decor missing from palette").toBeTruthy();
    for (const [ground, bg] of Object.entries(grounds)) {
      expect(ratio(decor!, bg), `--app-decor on ${ground}`).toBeGreaterThanOrEqual(3);
    }
  });

  // WCAG 1.4.11 again: a select or a filter is found by its edge, so the edge
  // is a graphical object that has to be seen on every ground.
  it("a control's boundary clears 3:1 on every ground", () => {
    const edge = tokens.get("--app-border-control");
    expect(edge, "--app-border-control missing from palette").toBeTruthy();
    for (const [ground, bg] of Object.entries(grounds)) {
      expect(ratio(edge!, bg), `--app-border-control on ${ground}`).toBeGreaterThanOrEqual(3);
    }
  });

  // Hover tints the row under the pointer, and the row's quietest text stays
  // on it: the tint is only as dark as every text step allows.
  it.each(TEXT_TOKENS.map((token) => [token]))("%s holds 4.5:1 on a hovered row", (token) => {
    const hover = tokens.get("--app-surface-hover")!;
    for (const [ground, bg] of Object.entries({ canvas, surface: grounds.surface })) {
      expect(ratio(tokens.get(token)!, composite(hover, bg)), `${token} on hovered ${ground}`).toBeGreaterThanOrEqual(4.5);
    }
  });

  // A segmented control lays its chosen option, gold name on the gold wash,
  // inside a sunken track: the darkest ground the chosen name ever sits on.
  it("the chosen name holds 4.5:1 on its wash inside a sunken track", () => {
    const track = composite(tokens.get("--app-surface-sunken")!, canvas);
    const wash = composite(tokens.get("--app-action-soft")!, track);
    expect(ratio(tokens.get("--app-action-name")!, wash)).toBeGreaterThanOrEqual(4.5);
  });

  // A tab, chip or segment sets its idle name in the muted text. The chosen
  // name beside it has to differ in lightness: a name that differs by hue
  // alone reads as one of its neighbours.
  it("the chosen name is a lightness step from a muted idle name", () => {
    expect(ratio(tokens.get("--app-action-name")!, tokens.get("--app-text-muted")!)).toBeGreaterThanOrEqual(NAME_STEP);
  });

  // An off switch is a knob on a bare track: the knob must stand out from it.
  it("an off switch's knob holds 3:1 on its track", () => {
    const knob = composite(tokens.get("--app-surface")!, canvas);
    expect(ratio(knob, tokens.get("--app-border-control")!)).toBeGreaterThanOrEqual(3);
  });

  // A chosen chip trades the neutral control edge for gold; the gold must
  // bound it at least as well, or choosing would blur the control.
  it("a chosen control's edge holds 3:1 on every ground", () => {
    for (const [name, bg] of Object.entries(grounds)) {
      const edge = composite(tokens.get("--app-action-edge")!, bg);
      expect(ratio(edge, bg), name).toBeGreaterThanOrEqual(3);
    }
  });

  // Decor is the quieter tier, so it must not outrank the text step above it —
  // otherwise the ramp inverts and "faint" stops meaning anything.
  it("stays quieter than the faint text step above it", () => {
    for (const bg of Object.values(grounds)) {
      expect(ratio(tokens.get("--app-decor")!, bg))
        .toBeLessThan(ratio(tokens.get("--app-text-faint")!, bg));
    }
  });
});

describe("register material", () => {
  it("restates no app token: a material is never a second palette", () => {
    // A material that restates the action set, a surface, a hairline or a
    // tempo makes its screens differ from the rest (ink controls where every
    // other screen's are gold, a faster switch, paper dialogs where every
    // other dialog is glass). Read from the raw sheet, not the colour parser, so a timing or
    // a var() restatement is caught as well as a colour.
    const restated = MATERIALS.flatMap((m) =>
      [...m.css.replace(/\/\*[\s\S]*?\*\//g, "").matchAll(/(--app-[\w-]+)\s*:/g)].map((x) => `${m.name}: ${x[1]}`),
    );
    expect(restated, "a material restates an app token").toEqual([]);
  });
});

/* ---- Light structure -----------------------------------------------------
 * A pale page has no glow to separate things, so light must draw its
 * boundaries: a hairline that can be seen, a panel visibly lighter than the
 * page under it, a lift under each panel, and page light without a tint. The
 * floors sit just under the current values; a hairline at 1.25:1 or a warm or
 * green haze fails them.
 */
describe("light theme draws its structure", () => {
  const canvas = rootLight.get("--app-canvas")!;
  const panel = composite(rootLight.get("--app-surface")!, canvas);
  const raised = rootLight.get("--app-surface-raised")!;

  it("a hairline is visible on the page and on a panel", () => {
    const border = rootLight.get("--app-border")!;
    for (const [ground, bg] of Object.entries({ canvas, panel, raised })) {
      expect(ratio(composite(border, bg), bg), `--app-border on ${ground}`).toBeGreaterThanOrEqual(1.4);
    }
  });

  it("a strong edge holds 2:1 on a panel", () => {
    const strong = rootLight.get("--app-border-strong")!;
    expect(ratio(composite(strong, panel), panel)).toBeGreaterThanOrEqual(2);
  });

  it("a panel is visibly lighter than the page it lies on", () => {
    // The page is pale, so the step is small: the panel's lift and its
    // hairline (gated above and in "light panels") carry the rest.
    expect(ratio(panel, canvas)).toBeGreaterThanOrEqual(1.08);
  });

  /* A page much darker than its white panels reads as a tinted field, and
     on a display that warms its greys (True Tone, Night Shift) as a pink or
     beige one, while the panels stay white to the eye. */
  const paleNeutral = (c: RGBA) =>
    luminance(c) >= 0.88 && Math.max(c.r, c.g, c.b) - Math.min(c.r, c.g, c.b) <= 4 && c.b >= c.r;

  it("the page is a pale neutral, never a warm or a mid grey", () => {
    expect(paleNeutral(canvas)).toBe(true);
    // Negative controls: the mid grey and the warm grey that read as a tint.
    expect(paleNeutral({ r: 233, g: 236, b: 240, a: 1 }), "mid grey").toBe(false);
    expect(paleNeutral({ r: 245, g: 243, b: 240, a: 1 }), "warm grey").toBe(false);
  });

  it("the page light carries no tint", () => {
    for (const name of ["--app-ambient-warm", "--app-ambient-cool"]) {
      const { r, g, b } = rootLight.get(name)!;
      expect([g, b], `${name} is tinted`).toEqual([r, r]);
    }
  });

  it("a hovered row shows, and a selected one sits one step quieter", () => {
    const hover = rootLight.get("--app-surface-hover")!;
    const selected = rootLight.get("--app-selected")!;
    for (const [ground, bg] of Object.entries({ canvas, panel })) {
      const hovered = ratio(composite(hover, bg), bg);
      const picked = ratio(composite(selected, bg), bg);
      expect(hovered, `hover on ${ground}`).toBeGreaterThanOrEqual(1.12);
      expect(picked, `selected on ${ground}`).toBeGreaterThanOrEqual(1.08);
      expect(picked, `selected on ${ground}`).toBeLessThan(hovered);
    }
  });

  const PANELS: [string, string][] = [
    ["design/overlays.css", ".panel {"],
    ["ui/Card.css", ".settings-card {"],
    ["design/settings.css", ".settings-section {"],
    ["features/intelligence/IntelligenceSection.css", ".intel-card {"],
    ["features/companies/CompaniesSection.css", ".ledger-add-card {"],
  ];
  it.each(PANELS)("%s %s lifts off the page", (sheet, selector) => {
    const css = readFileSync(join(HERE, "..", sheet), "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
    expect(block(css, selector)).toMatch(/box-shadow:\s*var\(--app-shadow\)/);
  });
});

/* ---- The type ramp -------------------------------------------------------
 * The ramp is declared once, so its contract lives with the declaration.
 */
describe("type ramp", () => {
  /** Smallest size the scale is allowed to reach. Below this, text on a dense
   *  register stops being readable. */
  const FLOOR_PX = 11;

  it("declares the scale, and nothing in it is below the floor", () => {
    const sizes = [...tokensCss.matchAll(/--app-type-([\w-]+):\s*([\d.]+)px/g)].map((m) => ({
      role: m[1],
      px: Number(m[2]),
    }));
    expect(sizes.length).toBeGreaterThanOrEqual(10);
    // `whisper` is the one deliberate resident below the reading floor:
    // recognition labels — uppercase,
    // tracked shapes you identify rather than read. Its own floor is 10px:
    // at 9px a bold uppercase label on a light page loses its counters. The
    // "whisper is recognition text" gate below enforces the pairing that
    // justifies the exemption. Everything else keeps the reading floor.
    for (const { role, px } of sizes) {
      const floor = role === "whisper" ? 10 : FLOOR_PX;
      expect(px, `--app-type-${role} is below the ${floor}px floor`).toBeGreaterThanOrEqual(
        floor,
      );
    }

    // Whole pixels only: a 0.5px difference is not hierarchy anyone can see,
    // it is noise that reads as drift.
    for (const { role, px } of sizes) {
      expect(Number.isInteger(px), `--app-type-${role} (${px}px) is not a whole pixel`).toBe(
        true,
      );
    }

    const byRole = Object.fromEntries(sizes.map((s2) => [s2.role, s2.px]));

    // The name role is primary row content: nothing subordinate may outrank
    // it, and only headings may exceed it. The floor exists to stop the
    // primary row content shrinking toward chrome sizes, not to pin a size.
    expect(byRole.name).toBeGreaterThanOrEqual(15);
    // A block title shares the name's size and outranks it by place, weight
    // and space: a sixth step inside 12-16px is one no reader can tell apart.
    expect(byRole.title).toBe(byRole.name);
    const band = new Set(sizes.filter((s2) => s2.px >= 12 && s2.px <= 16).map((s2) => s2.px));
    expect(band.size, "distinct sizes between 12 and 16px").toBeLessThanOrEqual(4);
    for (const role of ["body", "meta", "label", "viz", "micro", "whisper"]) {
      expect(byRole[role], `${role} must not outrank the name role`).toBeLessThan(byRole.name);
    }

    // The instrument tiers sit in a fixed order: micro is a secondary fact at
    // the chrome floor, under the fact floor; whisper is a label under the
    // drawing's own numerals.
    expect(byRole.micro).toBe(byRole.label);
    expect(byRole.micro).toBeLessThan(byRole.meta);
    expect(byRole.viz).toBeLessThan(byRole.micro);
    expect(byRole.whisper).toBeLessThan(byRole.viz);

    // The screen's own title outranks the cards on it, or every card
    // outranks its own page.
    expect(byRole.page).toBeGreaterThan(byRole.screen);
    expect(byRole.screen).toBeGreaterThan(byRole.title);

    // ...and it must outrank them DECISIVELY. Rank alone is not hierarchy: a
    // ramp whose every step is ~1.2 passes every ordering assertion and still
    // reads flat, because it has no dominant note — each tier reads as its
    // neighbour's sibling.
    expect(
      byRole.page / byRole.screen,
      "the h1 must clear the card heading by a visible step, not a rank",
    ).toBeGreaterThanOrEqual(1.2);

    // The page title is a label on a control surface, not a landing-page hero:
    // a poster-size title draws the eye off the working screen.
    expect(byRole.page, "the h1 is chrome, not a hero").toBeLessThanOrEqual(24);

    // Two floors that mean different things: anything carrying a FACT stops at
    // `meta`, and chrome stops at `label`. `viz` is lower than both and is
    // legal only inside an instrument SVG that has a text alternative.
    expect(byRole.meta, "the fact floor").toBeGreaterThanOrEqual(13);
    expect(byRole.label, "the chrome floor").toBeGreaterThanOrEqual(12);
    expect(byRole.viz).toBeLessThan(byRole.label);
  });
});

/* ---- The structural half of the contract -------------------------------- *
 *
 * A sub-AA token is only safe while nothing paints text with it, and CSS cannot
 * say that about itself. `color` and `fill` are the two properties that put a
 * token on glyph shapes a reader might read, so every use of decor through one
 * of them is named here or the gate fails.
 *
 * The allowlist is a frozen artifact, like the route table and the ratchet
 * baseline: adding a row is a deliberate edit that says "this selector's
 * subject is a glyph, not a sentence". Dead rows fail too — the same check the
 * doorway gate runs, and for the same reason: an allowlist nobody prunes stops
 * describing the code and starts excusing it.
 */
/* Every stylesheet that consumes the --app-* scope, FROM DISK, so a new sheet
 * is policed by default: the h1/display rank, the decor-never-paints-text
 * contract and the whisper recipe would all stop at a hand list's edge.
 *
 * `TAB_STYLESHEETS` in geometry.test.ts shares only the path FORMAT: it is
 * deliberately narrow (the Settings tabs plus CompanyIcon), not a second copy
 * of this list, and must not be conflated with one.
 *
 * EXEMPT is the escape hatch and is meant to stay near-empty, spelled the way
 * `dead-rules`'s is: a sheet here is a sheet nothing checks, so it states why. */
const EXEMPT: Record<string, string> = {
  "design/tokens.css":
    "defines the scope rather than spending it — every --app-decor and " +
    "--app-type-display line in it is the declaration these gates police the " +
    "USES of",
};

function stylesheets(dir: string, acc: string[] = []): string[] {
  for (const name of readdirSync(dir)) {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) stylesheets(path, acc);
    else if (name.endsWith(".css")) acc.push(relative(join(HERE, ".."), path).split(sep).join("/"));
  }
  return acc;
}

const SCOPE_STYLESHEETS = stylesheets(join(HERE, ".."))
  .filter((sheet) => !(sheet in EXEMPT))
  .sort();

describe("the scope stylesheet sweep", () => {
  /* A derived list fails in two directions a hand-written one cannot, and both
     leave every gate below iterating nothing and passing — the failure mode
     that makes a derived list feel safe when it is not (the same reason the
     material registry asserts its own naming contract rather than trusting
     it). One: the walk finds no sheets, because the tree moved. Two: EXEMPT
     names a file that is gone, so it has stopped exempting anything and is now
     only a claim nobody checks. */
  it("reaches the tree, and every exemption is live and states why", () => {
    expect(
      SCOPE_STYLESHEETS.length,
      "the walk found almost no stylesheets, so the gates below read nothing",
    ).toBeGreaterThan(40);
    const onDisk = stylesheets(join(HERE, ".."));
    for (const [sheet, why] of Object.entries(EXEMPT)) {
      expect(onDisk, `EXEMPT names ${sheet}, which is not on disk`).toContain(sheet);
      expect(why.trim().length, `EXEMPT["${sheet}"] states no reason`).toBeGreaterThan(20);
    }
  });
});

/** Properties that can paint a glyph a reader might read. */
const TEXT_PAINTING = ["color", "fill"];

/** Selectors whose subject is a glyph, so decor is legal on it. */
const DECOR_GLYPH_SELECTORS = [
  ".info-tip-trigger", // the ⓘ mark itself
  ".stage-decoder-toggle-chevron", // disclosure chevron
  ".schedule-local-time svg", // clock glyph beside the timezone
  ".dial-numeral", // the dial's own scale; the agenda is its text alternative
  ".notif-icon", // category icon (role="img" + aria-label); the category is also a Badge beside it
  ".intel-cap.is-future .intel-cap-mark", // aria-hidden mark; state is in text beside it
  ".intel-order-route svg",
  ".intel-order-evidence svg",
  ".review-history-connector", // aria-hidden pair-connector arrow icon
  ".review-history-chevron", // aria-hidden disclosure chevron icon
  ".palette-item svg", // command icons; each item names itself in text
  ".ui-btn-icon", // icon-only button primitive; its label is the aria-label
];

function rulesPainting(css: string, token: string): { selector: string; property: string }[] {
  const lines = css.replace(/\/\*[\s\S]*?\*\//g, "").split("\n");
  const found: { selector: string; property: string }[] = [];
  lines.forEach((line, i) => {
    for (const m of line.matchAll(new RegExp(`([a-z-]+)\\s*:\\s*[^;{]*var\\(\\s*${token}\\b`, "g"))) {
      if (!TEXT_PAINTING.includes(m[1])) continue;
      let selector = line.includes("{") ? line.split("{")[0].trim() : null;
      for (let j = i; selector === null && j >= 0; j--) {
        const text = lines[j].trim();
        if (text.endsWith("{") && !text.startsWith("@")) selector = text.slice(0, -1).trim();
      }
      found.push({ selector: selector ?? "<unknown>", property: m[1] });
    }
  });
  return found;
}

/* `display` is a NUMERAL rank, and an h1 is not a numeral.
 *
 * The ramp comments `page` as "the screen's own h1" and the assertion above
 * caps it at 24 because "the h1 is chrome, not a hero". An h1 at `display`
 * (30) is not a rounding error against that ceiling; it is a different rank,
 * and a screen whose tabs mix the two resizes its title on every tab switch.
 *
 * Every other consumer of `display` is a figure: the schedule dial's dispatch
 * time, the sync stream total, Job detail's comp price. So the rank keeps its
 * numerals and gives up its titles, and a rule may
 * only pair `h1` with `display` when its selector says the h1 IS a figure.
 * Named in the selector rather than inferred, because a hero numeral and a
 * hero title are indistinguishable to a stylesheet.
 */
describe("the display rank is for numerals", () => {
  const src = join(HERE, "..");
  const H1_DISPLAY = /([^{}]*\bh1\b[^{}]*)\{([^{}]*)\}/g;

  it("no h1 wears the display rank unless the selector calls it a figure", () => {
    const offenders: string[] = [];
    for (const file of SCOPE_STYLESHEETS) {
      const css = readFileSync(join(src, file), "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
      for (const [, selector, body] of css.matchAll(H1_DISPLAY)) {
        if (!/var\(\s*--app-type-display\b/.test(body)) continue;
        if (/\bfigure\b/.test(selector)) continue;
        offenders.push(`${file}  ${selector.trim().slice(0, 70)}`);
      }
    }
    expect(
      offenders,
      `an h1 is the screen's title and takes --app-type-page. --app-type-display ` +
        `is the instrument-hero rank and every other use of it is a tabular ` +
        `numeral. A headline that really is a figure says so in its class ` +
        `(\`.cockpit-figure\`). Found:\n  ${offenders.join("\n  ")}`,
    ).toEqual([]);
  });

  it("the figure rank is still claimed by name, so the rule above guards a live case", () => {
    // The cockpit figures are panel h2s under "Insights"; the rank is reached
    // only through the class.
    const stats = readFileSync(join(src, "features/statistics/statistics.css"), "utf8");
    expect(stats).toMatch(/h2\.cockpit-figure[^{]*\{[^}]*--app-type-display/);
  });
});

describe("--app-decor never paints text", () => {
  const src = join(HERE, "..");
  const uses = SCOPE_STYLESHEETS.flatMap((file) =>
    rulesPainting(readFileSync(join(src, file), "utf8"), "--app-decor").map((use) => ({
      ...use,
      file,
    })),
  );

  it("paints color/fill only on selectors declared to be glyphs", () => {
    const offenders = uses
      .filter((use) => !DECOR_GLYPH_SELECTORS.includes(use.selector))
      .map((use) => `${use.file}: ${use.selector} { ${use.property} }`);
    expect(
      offenders,
      "decor is sub-AA — these must use --app-text-faint, or join DECOR_GLYPH_SELECTORS",
    ).toEqual([]);
  });

  it("lists no glyph selector that stopped using it", () => {
    const live = new Set(uses.map((use) => use.selector));
    expect(DECOR_GLYPH_SELECTORS.filter((selector) => !live.has(selector))).toEqual([]);
  });
});

/* ---- whisper is recognition text, not reading text ----------------------- *
 *
 * `--app-type-whisper` lives below the reading floor, and the exemption is
 * justified only by what it may paint: uppercase, tracked shapes a reader
 * IDENTIFIES rather than reads. CSS cannot say that about itself either, so
 * the pairing is enforced structurally: every rule block that sets whisper
 * must set `text-transform: uppercase` and a `letter-spacing` in the same
 * block. Sentence-case copy at 9px is exactly the regression this stops.
 */
interface WhisperSweep {
  /** Every sheet the sweep opened, with how many rule blocks it parsed there. */
  blocks: Map<string, number>;
  /** Every rule block that sets whisper, by sheet and selector. */
  whispers: { file: string; selector: string }[];
  offenders: { file: string; selector: string; why: string }[];
}

function sweepWhispers(files: readonly string[], read: (file: string) => string): WhisperSweep {
  const sweep: WhisperSweep = { blocks: new Map(), whispers: [], offenders: [] };
  for (const file of files) {
    const css = read(file).replace(/\/\*[\s\S]*?\*\//g, "");
    let blocks = 0;
    for (const m of css.matchAll(/([^{}]+)\{([^}]*)\}/g)) {
      blocks += 1;
      const [, raw, body] = m;
      const selector = raw.trim();
      if (!/font-size\s*:\s*var\(--app-type-whisper\b/.test(body)) continue;
      sweep.whispers.push({ file, selector });
      // The contract is ONE recipe: a whisper rule sets uppercase and takes
      // its weight and tracking from the two recipe tokens. Tracking that
      // merely EXISTS is not enough, and a literal, however close, is a
      // second recipe.
      const upper = /text-transform\s*:\s*uppercase/.test(body);
      const weight = /font-weight\s*:\s*var\(--app-type-whisper-weight\)/.test(body);
      const track = /letter-spacing\s*:\s*var\(--app-type-whisper-track\)/.test(body);
      // Control text is READ, so it never whispers: no whisper rule may name
      // an interactive element.
      const control = /\bbutton\b|\bsummary\b|\[role=|\.filter-title\b|\.filter-head\b/.test(selector);
      if (control) sweep.offenders.push({ file, selector, why: "whisper on a control" });
      else if (!upper) sweep.offenders.push({ file, selector, why: "no uppercase" });
      else if (!weight) sweep.offenders.push({ file, selector, why: "weight is not the recipe token" });
      else if (!track) sweep.offenders.push({ file, selector, why: "tracking is not the recipe token" });
    }
    sweep.blocks.set(file, blocks);
  }
  return sweep;
}

/* The whisper rules the sweep must find wherever it runs, by sheet and
   selector. The shared kicker is the recipe every label moves onto, so it
   outlives every move; a sweep that misses it read the wrong tree or parsed
   nothing. Label moves take other whisper rules away, so they are not named
   here and a move does not edit this list. */
const WHISPER_ANCHORS: { file: string; selector: string }[] = [
  { file: "design/surfaces.css", selector: ".eyebrow" },
];

/** What keeps a sweep from vouching for the app: a sheet it was meant to read
 *  and did not, a sheet that parsed to no rules, or an anchor it did not find. */
function whisperSweepGaps(sweep: WhisperSweep, expected: readonly string[]): string[] {
  const gaps: string[] = [];
  if (expected.length === 0) gaps.push("no sheets to read");
  for (const file of expected) {
    const blocks = sweep.blocks.get(file);
    if (blocks === undefined) gaps.push(`${file}: not read`);
    else if (blocks === 0) gaps.push(`${file}: no rule blocks parsed`);
  }
  for (const anchor of WHISPER_ANCHORS) {
    if (!sweep.whispers.some((w) => w.file === anchor.file && w.selector === anchor.selector)) {
      gaps.push(`${anchor.file}: whisper rule ${anchor.selector} not found`);
    }
  }
  return gaps;
}

describe("whisper is recognition text", () => {
  const src = join(HERE, "..");
  const readSheet = (file: string) => readFileSync(join(src, file), "utf8");
  // surfaces.css is not a screen sheet, but it is where the shared kicker
  // (`.eyebrow`), table heads and source captions whisper from. It arrives
  // with the disk walk, so it is not appended a second time.
  const sweep = sweepWhispers(SCOPE_STYLESHEETS, readSheet);

  it("every whisper rule is uppercase at the one recipe (weight + tracking tokens)", () => {
    expect(sweep.offenders).toEqual([]);
  });

  it("the sweep read every scope sheet and found the shared kicker", () => {
    expect(whisperSweepGaps(sweep, SCOPE_STYLESHEETS)).toEqual([]);
  });

  it("the coverage check fails a sweep that read nothing", () => {
    // Negative controls: an empty set of sheets, sheets that parse to nothing,
    // and a tree without the kicker each leave the offender check above
    // passing vacuously, so each must show up as a gap.
    expect(whisperSweepGaps(sweepWhispers([], readSheet), [])).toEqual([
      "no sheets to read",
      "design/surfaces.css: whisper rule .eyebrow not found",
    ]);
    expect(whisperSweepGaps(sweepWhispers([], readSheet), SCOPE_STYLESHEETS)).toContain(
      "design/surfaces.css: not read",
    );
    const blank = sweepWhispers(SCOPE_STYLESHEETS, () => "/* nothing */");
    expect(whisperSweepGaps(blank, SCOPE_STYLESHEETS)).toContain("design/surfaces.css: no rule blocks parsed");
    const noKicker = sweepWhispers(["design/surfaces.css"], (file) => readSheet(file).replace(/^\.eyebrow \{/m, ".kicker {"));
    expect(whisperSweepGaps(noKicker, ["design/surfaces.css"])).toEqual([
      "design/surfaces.css: whisper rule .eyebrow not found",
    ]);
  });

  it("the recipe tokens themselves meet the contract: weight >= 650, tracking >= 0.09em", () => {
    const weight = tokensCss.match(/--app-type-whisper-weight:\s*(\d+)/);
    const track = tokensCss.match(/--app-type-whisper-track:\s*0?\.(\d+)em/);
    expect(weight && Number(weight[1])).toBeGreaterThanOrEqual(650);
    expect(track && Number(`0.${track[1]}`)).toBeGreaterThanOrEqual(0.09);
  });
});

describe("the material registry", () => {
  /* The list is read from disk, so the only way a material can go unchecked is
     by not matching the naming contract. This asserts the contract instead of
     trusting it: a file whose selector does not match its filename would parse
     to an EMPTY token map, which every contrast assertion below passes
     vacuously — the failure mode that makes a derived list feel safe when it is
     not. */
  it("pairs every material file with the body selector its name implies", () => {
    expect(materials.length, "no materials found in design/materials/").toBeGreaterThan(0);
    for (const material of materials) {
      expect(
        material.css.includes(`body[data-material="${material.name}"]`),
        `${material.file} declares no body[data-material="${material.name}"] block, so it ` +
          `parses to an empty palette and every contrast assertion passes vacuously`,
      ).toBe(true);
    }
  });
});

/* The shell chrome.
 *
 * `--tb-*` (topbar) and `--rail-*` (nav rail) are a SECOND colour vocabulary,
 * declared in `shell.css` rather than `tokens.css`, deliberately: the rail has
 * its own palette per theme and the topbar sits on translucent glass, so
 * neither takes the app palette. The two surfaces present on EVERY screen are checked
 * here because the material check above reads only tokens.css and the
 * materials, and these are tokens somewhere else.
 *
 * The topbar's ground is `--app-surface-glass` composited over `--app-canvas`,
 * which is what the browser actually paints; the rail's is its own opaque
 * `--rail-canvas`.
 */
const shellCss = readFileSync(join(HERE, "..", "shell.css"), "utf8");

const tbLight = tokensIn(block(shellCss, ".topbar {"), "tb");
const tbDark = tokensIn(block(shellCss, '[data-theme="dark"] .topbar {'), "tb");
const railTokens = tokensIn(block(shellCss, ".nav-rail {"), "rail");
const railLight = tokensIn(block(shellCss, '[data-theme="light"] .nav-rail {'), "rail");

const CHROME_TEXT = ["text", "text-muted", "text-faint", "accent-text", "good", "warn", "danger", "warn-word", "danger-word"];

const CHROME: {
  label: string;
  tokens: Map<string, RGBA>;
  ground: RGBA;
  names: string[];
}[] = [
  {
    label: "topbar light",
    tokens: tbLight,
    ground: composite(rootLight.get("--app-surface-glass")!, rootLight.get("--app-canvas")!),
    names: CHROME_TEXT.map((n) => `--tb-${n}`),
  },
  {
    label: "topbar dark",
    tokens: new Map([...tbLight, ...tbDark]),
    ground: composite(rootDark.get("--app-surface-glass")!, rootDark.get("--app-canvas")!),
    names: CHROME_TEXT.map((n) => `--tb-${n}`),
  },
  {
    label: "nav rail dark",
    tokens: railTokens,
    ground: railTokens.get("--rail-canvas")!,
    names: ["--rail-text", "--rail-strong", "--rail-muted", "--rail-faint", "--rail-accent-text"],
  },
  {
    label: "nav rail light",
    tokens: new Map([...railTokens, ...railLight]),
    ground: railLight.get("--rail-canvas")!,
    names: ["--rail-text", "--rail-strong", "--rail-muted", "--rail-faint", "--rail-accent-text"],
  },
];

describe("shell chrome holds the same contrast floor as the app", () => {
  it("parsed a palette for each chrome surface", () => {
    // Without this the loops below iterate nothing and pass, which is how a
    // renamed selector would turn this file into decoration.
    for (const surface of CHROME) {
      expect(surface.tokens.size, `${surface.label} parsed no tokens`).toBeGreaterThan(4);
    }
  });

  for (const surface of CHROME) {
    for (const name of surface.names) {
      it(`${surface.label}: ${name} holds 4.5:1 on its own ground`, () => {
        const fg = surface.tokens.get(name);
        expect(fg, `${name} is not declared for ${surface.label}`).toBeDefined();
        const r = ratio(fg!, surface.ground);
        expect(
          Number(r.toFixed(2)),
          `${name} is ${r.toFixed(2)}:1 on ${surface.label} — below the 4.5:1 AA floor ` +
            `for normal text. The chrome is on every screen; it does not get a lower bar ` +
            `than the screens it frames.`,
        ).toBeGreaterThanOrEqual(4.5);
      });
    }
  }
});

describe("native UI follows the page's theme, not the OS's", () => {
  // The browser draws a select's popup and the scrollbars itself; the only
  // way it learns the theme is color-scheme on the same block as the tokens.
  const THEME_BLOCKS: [string, string, "light" | "dark"][] = [
    ["light root", ":root {", "light"],
    ["dark root", ':root[data-theme="dark"] {', "dark"],
    ["dark root with no theme set", ':root:not([data-theme="light"]):not([data-theme="dark"]) {', "dark"],
  ];

  for (const [label, selector, scheme] of THEME_BLOCKS) {
    it(`the ${label} declares color-scheme: ${scheme}`, () => {
      expect(block(tokensCss, selector)).toMatch(new RegExp(`(^|[;{\\s])color-scheme:\\s*${scheme}\\s*;`));
    });
  }
});

/* ---- The light accent ------------------------------------------------------
 * Light's accent is a fill on a pale page, so it needs chroma: a greyed one
 * reads as the voice of a disabled control. It also paints every chosen tab,
 * chip and nav item, so it has a ceiling too: past it the accent glares from
 * every screen. It stays a blue, apart from the warning orange and away from
 * the warm hues whose wash tints a pale page, and the chrome's copies of it
 * move with it. The logo keeps the brand's gold.
 */

/** OKLCH chroma: how far a colour sits from grey, on a scale the eye agrees
 *  with across hues. HSL saturation is not that: it calls a dark navy and an
 *  electric blue equally saturated. */
function chroma({ r, g, b }: RGBA): number {
  const [lr, lg, lb] = [r, g, b]
    .map((v) => v / 255)
    .map((v) => (v <= 0.04045 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4)));
  const l = Math.cbrt(0.4122214708 * lr + 0.5363325363 * lg + 0.0514459929 * lb);
  const m = Math.cbrt(0.2119034982 * lr + 0.6806995451 * lg + 0.1073969566 * lb);
  const s = Math.cbrt(0.0883024619 * lr + 0.2817188376 * lg + 0.6299787005 * lb);
  const a = 1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s;
  const bb = 0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s;
  return Math.hypot(a, bb);
}

const ACCENT_CHROMA = { floor: 0.11, ceiling: 0.16 };
function hueSat({ r, g, b }: RGBA): { hue: number; sat: number } {
  const [rn, gn, bn] = [r, g, b].map((v) => v / 255);
  const max = Math.max(rn, gn, bn);
  const min = Math.min(rn, gn, bn);
  const light = (max + min) / 2;
  const delta = max - min;
  if (delta === 0) return { hue: 0, sat: 0 };
  const sat = delta / (1 - Math.abs(2 * light - 1));
  const raw = max === rn ? ((gn - bn) / delta) % 6 : max === gn ? (bn - rn) / delta + 2 : (rn - gn) / delta + 4;
  return { hue: (raw * 60 + 360) % 360, sat };
}

describe("light accent", () => {
  const action = rootLight.get("--app-action")!;

  it("reads as an action: its chroma clears the floor a greyed blue misses", () => {
    // Negative control: a slate blue of the same lightness, the disabled voice.
    expect(chroma({ r: 74, g: 106, b: 148, a: 1 })).toBeLessThan(ACCENT_CHROMA.floor);
    expect(chroma(action)).toBeGreaterThanOrEqual(ACCENT_CHROMA.floor);
  });

  it("does not glare: its chroma stays under the ceiling an electric blue breaks", () => {
    // Negative control: #0969da, a link blue that is too hot once it also
    // paints every chosen state on the page.
    expect(chroma({ r: 9, g: 105, b: 218, a: 1 })).toBeGreaterThan(ACCENT_CHROMA.ceiling);
    expect(chroma(action)).toBeLessThanOrEqual(ACCENT_CHROMA.ceiling);
    expect(chroma(rootLight.get("--app-action-text")!)).toBeLessThanOrEqual(ACCENT_CHROMA.ceiling);
  });

  it("is a blue: no warm hue, whose chosen wash would tint the pale page", () => {
    // Negative control: the gold this replaced sits at 40°, inside the warm band.
    expect(hueSat({ r: 138, g: 97, b: 15, a: 1 }).hue).toBeLessThan(60);
    expect(hueSat(action).hue).toBeGreaterThanOrEqual(200);
    expect(hueSat(action).hue).toBeLessThanOrEqual(230);
  });

  it("leaves the logo its gold in both themes", () => {
    expect(rootLight.get("--app-brand")).toEqual({ r: 138, g: 97, b: 15, a: 1 });
    expect(block(tokensCss, ':root[data-theme="dark"] {')).toMatch(/--app-brand:\s*#dbcb90/);
  });

  it("stays apart from the warning orange", () => {
    const gap = hueSat(action).hue - hueSat(rootLight.get("--app-warning")!).hue;
    expect(gap).toBeGreaterThanOrEqual(8);
  });

  it.each([
    ["--tb-accent", "--app-action"],
    ["--tb-accent-soft", "--app-action-soft"],
    ["--tb-accent-line", "--app-action-line"],
    ["--tb-accent-text", "--app-action-text"],
  ])("the topbar's %s equals %s", (copy, source) => {
    expect(tbLight.get(copy)).toEqual(rootLight.get(source));
  });

  it.each([
    ["--rail-accent", "--app-action"],
    ["--rail-accent-icon", "--app-action"],
  ])("the light rail's %s equals %s", (copy, source) => {
    expect(railLight.get(copy)).toEqual(rootLight.get(source));
  });
});

/* ---- The chosen view in the rail --------------------------------------------
 * A rail entry is a short name in a column of short names, so the chosen one
 * has to differ from the rest in lightness: a name that differs by hue alone
 * reads as one of them. The dark rail's pale gold is such a step from its grey
 * names. On the white rail a blue name is not, and a blue wash, edge and glow
 * around it melt into one tint, so there the name is ink on a neutral wash
 * and the action blue is kept for marks.
 */
const RAILS = [
  { theme: "dark", rail: railTokens },
  { theme: "light", rail: new Map([...railTokens, ...railLight]) },
];
const NAME_STEP = 1.7;
const NEUTRAL_CHROMA = 0.005;

describe("the page says a chosen name by lightness", () => {
  it("the light action blue is no such step from a muted name", () => {
    // Negative control: the blue of a link, at the lightness of the idle grey.
    expect(ratio(rootLight.get("--app-action-text")!, rootLight.get("--app-text-muted")!)).toBeLessThan(NAME_STEP);
  });

  it("a glyph that is the whole control wears the mark, so a saved star keeps the action colour", () => {
    expect(block(sheet("ui/Button.css"), '.ui-btn-icon[aria-expanded="true"],')).toMatch(/color:\s*var\(--app-chosen-mark\)/);
    expect(block(sheet("features/job-detail/job-detail.css"), ".jd-stage-star {")).toMatch(/color:\s*var\(--app-chosen-mark\)/);
  });
});

describe("the rail says the chosen view by lightness", () => {
  const light = RAILS[1].rail;
  const lightCanvas = light.get("--rail-canvas")!;
  const lightBlock = block(shellCss, '[data-theme="light"] .nav-rail {');

  it.each(RAILS)("$theme: the chosen name is a lightness step from an idle name", ({ rail }) => {
    expect(ratio(rail.get("--rail-accent-text")!, rail.get("--rail-muted")!)).toBeGreaterThanOrEqual(NAME_STEP);
  });

  it("the action blue is no such step on the white rail", () => {
    // Negative control: the blue a chosen name wears on the page.
    expect(ratio(rootLight.get("--app-action-text")!, light.get("--rail-muted")!)).toBeLessThan(NAME_STEP);
  });

  it.each(RAILS)("$theme: the chosen name holds 4.5:1 on its wash, and its icon 3:1", ({ rail }) => {
    const wash = composite(rail.get("--rail-accent-soft")!, rail.get("--rail-canvas")!);
    expect(ratio(rail.get("--rail-accent-text")!, wash)).toBeGreaterThanOrEqual(4.5);
    expect(ratio(rail.get("--rail-accent-icon")!, wash)).toBeGreaterThanOrEqual(3);
  });

  it("the white rail's chosen wash carries no tint", () => {
    // Negative control: the action wash, which tints the row blue.
    expect(chroma(composite(rootLight.get("--app-action-soft")!, lightCanvas))).toBeGreaterThan(NEUTRAL_CHROMA);
    expect(chroma(composite(light.get("--rail-accent-soft")!, lightCanvas))).toBeLessThan(NEUTRAL_CHROMA);
  });

  it("the white rail's chosen row has no edge and no glow", () => {
    expect(lightBlock).toMatch(/--rail-accent-line:\s*transparent;/);
    expect(lightBlock).toMatch(/--rail-accent-glow:\s*transparent;/);
  });

  it("the chosen icon wears its own token, and the star keeps the accent when chosen", () => {
    const css = sheet("shell.css");
    expect(block(css, '.rail-item[aria-current="page"] svg,')).toMatch(/color:\s*var\(--rail-accent-icon\)/);
    expect(block(css, ".rail-item.rail-family-star svg {")).toMatch(/color:\s*var\(--rail-accent\)/);
  });

  it("the dark rail keeps one gold for the chosen name and its icon", () => {
    expect(railTokens.get("--rail-accent-icon")).toEqual(railTokens.get("--rail-accent-text"));
  });
});

/* ---- The strip at rest -----------------------------------------------------
 * The top bar is on every screen, so a coloured word in it is on every screen.
 * On the pale strip a status keeps its hue in the dot and says its words in
 * the strip's ink; the dark strip's pale hues colour both.
 */
describe("the pale strip says a status in ink", () => {
  it.each([
    ["--tb-danger-word", ".freshness-badge.stale strong {"],
    ["--tb-warn-word", ".freshness-badge.unknown strong {"],
  ])("%s is the strip's ink in light, and the words wear it", (word, selector) => {
    expect(tbLight.get(word)).toEqual(tbLight.get("--tb-text"));
    expect(block(shellCss, selector)).toMatch(new RegExp(`color:\\s*var\\(${word}\\)`));
  });

  it("the dot keeps the hue, so the status is still told apart at a glance", () => {
    expect(block(shellCss, ".freshness-badge.stale .dot {")).toMatch(/background:\s*var\(--tb-danger\)/);
    expect(chroma(tbLight.get("--tb-danger")!)).toBeGreaterThan(ACCENT_CHROMA.floor);
  });

  it("the dark strip keeps its coloured words", () => {
    expect(tbDark.get("--tb-danger-word")).toEqual(tbDark.get("--tb-danger"));
    expect(tbDark.get("--tb-warn-word")).toEqual(tbDark.get("--tb-warn"));
  });
});

/* ---- Control edges ---------------------------------------------------------
 * WCAG 1.4.11 asks 3:1 for what identifies a control. A text field, a plain
 * button and an off switch have no fill to be seen by, so their edge (or the
 * track) is that boundary, and --app-border-control is the token gated at 3:1
 * on every ground above. Hover may strengthen an edge, never weaken it under
 * that floor.
 */
const CONTROL_EDGES: [string, string, RegExp][] = [
  ["ui/Button.css", ".ui-btn-ghost {", /border:\s*1px solid var\(--app-border-control\)/],
  ["ui/SearchField.css", ".ui-search {", /border:\s*1px solid var\(--app-border-control\)/],
  ["ui/Select.css", ".ui-select > select {", /border:\s*1px solid var\(--app-border-control\)/],
  ["ui/FilterChip.css", ".ui-chip {", /border:\s*1px solid var\(--app-border-control\)/],
  ["ui/FilterRail.css", ".filter-search-row {", /border:\s*1px solid var\(--app-border-control\)/],
  ["ui/Switch.css", ".ui-switch-track {", /background-color:\s*var\(--app-border-control\)/],
  ["design/materials/register-material.css", ".ledger-form textarea {", /border:\s*1px solid var\(--app-border-control\)/],
  ["features/opportunities/board-shell.css", ".range-row input {", /border:\s*1px solid var\(--app-border-control\)/],
  ["features/settings/ScheduleSection.css", ".schedule-inspector-time {", /border:\s*1px solid var\(--app-border-control\)/],
  ["features/company-profiles/company-profiles.css", ".prof-review-custom input {", /border:\s*1px solid var\(--app-border-control\)/],
  ["features/scope/walk/walk.css", ".walk-floor-amount {", /border:\s*1px solid var\(--app-border-control\)/],
  ["features/settings/RecipesSection.css", ".recipe-editor {", /border:\s*1px solid var\(--app-border-control\)/],
];

/* Rules that restate a control's edge colour, on hover or in a smaller size.
   Each must name a token at least as strong as the control edge. */
const EDGE_RESTATEMENTS: [string, string][] = [
  ["ui/Button.css", '.ui-btn-ghost:not(:disabled):not([aria-disabled="true"]):not([aria-current="true"]):hover {'],
  ["ui/Button.css", ".ui-btn-ghost.ui-btn-strong {"],
  ["ui/Select.css", ".ui-select > select:hover:not(:disabled) {"],
  ["ui/FilterChip.css", ".ui-chip:not(:disabled):hover {"],
  ["ui/FilterSelect.css", ".ui-filterselect-trigger:hover {"],
  ["ui/SearchField.css", ".ui-search-sm {"],
];
const STRONG_EDGES = /var\(--app-(border-control|text-faint|text-muted|text)\)/;

const sheet = (path: string) =>
  readFileSync(join(HERE, "..", path), "utf8").replace(/\/\*[\s\S]*?\*\//g, "");

describe("control edges hold 3:1", () => {
  it.each(CONTROL_EDGES)("%s %s draws the control edge", (path, selector, edge) => {
    expect(block(sheet(path), selector)).toMatch(edge);
  });

  it.each(EDGE_RESTATEMENTS)("%s %s never weakens the edge", (path, selector) => {
    const body = block(sheet(path), selector);
    const restated = body.match(/border(?:-color)?:[^;]*/);
    if (restated) expect(restated[0]).toMatch(STRONG_EDGES);
  });

  it("a chosen control is bounded by the chosen edge, not the softer accent line", () => {
    expect(block(tokensCss, ":root {")).toMatch(/--app-chosen-line:\s*var\(--app-action-edge\)/);
  });

  it("the edge tokens a restatement may use are all at least the control edge's 3:1", () => {
    for (const [name, palette] of [["light", rootLight], ["dark", rootDark]] as const) {
      const canvas = palette.get("--app-canvas")!;
      for (const token of ["--app-border-control", "--app-text-faint", "--app-text-muted", "--app-text"]) {
        expect(ratio(palette.get(token)!, canvas), `${token} in ${name}`).toBeGreaterThanOrEqual(3);
      }
    }
  });
});

/* ---- Control weight --------------------------------------------------------
 * A control's label is text you act on, the `ui` rank. At the `name` rank a
 * screen of buttons, tabs and chips sets half its words in bold, and a row's
 * real name no longer outranks the controls around it.
 */
const CONTROL_LABELS: [string, string][] = [
  ["ui/Button.css", ".ui-btn-primary {"],
  ["ui/Button.css", ".ui-btn-ghost {"],
  ["ui/Button.css", ".ui-btn-danger {"],
  ["ui/TabBar.css", ".ui-tab {"],
  ["ui/FilterChip.css", ".ui-chip {"],
  ["ui/FilterSelect.css", ".ui-filterselect-trigger {"],
  ["ui/Segmented.css", ".ui-seg-btn {"],
  ["shell.css", ".rail-label {"],
  ["shell.css", ".rail-toggle-label {"],
];
const UI_WEIGHT = /font-weight:\s*var\(--app-weight-ui\)/;

describe("a control's label speaks at the ui weight", () => {
  it("the matcher tells the ui rank from the name rank", () => {
    expect(".x { font-weight: var(--app-weight-ui); }").toMatch(UI_WEIGHT);
    expect(".x { font-weight: var(--app-weight-name); }").not.toMatch(UI_WEIGHT);
  });

  it.each(CONTROL_LABELS)("%s %s", (path, selector) => {
    expect(block(sheet(path), selector)).toMatch(UI_WEIGHT);
  });

  it("the ui rank is lighter than the name rank", () => {
    const weight = (role: string) => Number(tokensCss.match(new RegExp(`--app-weight-${role}:\\s*(\\d+)`))![1]);
    expect(weight("ui")).toBeLessThan(weight("name"));
  });
});
