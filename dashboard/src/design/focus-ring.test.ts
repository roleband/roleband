import { readFileSync, readdirSync, statSync } from "node:fs";
import { dirname, join, relative, sep } from "node:path";
import { fileURLToPath } from "node:url";
import ts from "typescript";
import { describe, expect, it } from "vitest";
import { rules } from "./cssRules";

/* ONE FOCUS RING (docs/ui.md "One focus ring").
 *
 * A focus indicator needs 3:1 against the page (WCAG 1.4.11), which a tinted
 * outline (`--app-action-line`), a text field's halo (`-line` border + 3px
 * `-ring`) or a soft halo does not reach. A look that passes contrast can
 * still say something else: a gold left edge is the mark of a row picked for
 * Compare, a glow is a hover, and danger, information and ink are hues with
 * their own meaning.
 *
 * The ring is `shell.css`'s global rule: `--app-ring-width` solid
 * `--app-action`. A sheet may change only WHERE it is drawn. This is the
 * source half:
 *   1. a focus rule paints its ring only in `--app-action` (in the rail, the
 *      rail's own `--rail-accent`), at the ring's width and one of the ring's
 *      two offsets; no tint, halo, glow, literal or other hue;
 *   2. `outline: none` appears only where a named carrier draws the ring
 *      instead, or on an element focused only by script, each with its reason;
 *      every carrier still declares the ring;
 *   3. the ring's colours clear 3:1 on every ground they land on.
 * The behaviour half is `tests/ux/focus-ring.spec.ts`, a name-blind Tab sweep.
 */

const SRC = join(dirname(fileURLToPath(import.meta.url)), "..");

function sheets(dir: string, acc: string[] = []): string[] {
  for (const name of readdirSync(dir)) {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) {
      if (name !== "gen" && name !== "node_modules") sheets(path, acc);
    } else if (name.endsWith(".css")) acc.push(path);
  }
  return acc;
}

const SHEETS = sheets(SRC).map((path) => ({
  file: relative(SRC, path).split(sep).join("/"),
  css: readFileSync(path, "utf8"),
}));

const withoutNegations = (s: string) => {
  let out = "";
  for (let i = 0; i < s.length; i++) {
    if (s.startsWith(":not(", i)) {
      let depth = 0;
      for (; i < s.length; i++) {
        if (s[i] === "(") depth++;
        else if (s[i] === ")" && --depth === 0) break;
      }
      continue;
    }
    out += s[i];
  }
  return out;
};

const isFocusRule = (selector: string) => /:focus(?:-visible|-within)?\b/.test(withoutNegations(selector));

const RING_PROPS = /^(?:outline(?:-color|-width|-style)?|box-shadow|stroke|border(?:-(?:top|right|bottom|left))?(?:-color)?)$/;
const RING_TOKEN = /^--app-action$/;
const RAIL_TOKEN = /^--rail-accent$/;
const OFFSETS = new Set(["var(--app-ring-offset)", "calc(-1 * var(--app-ring-offset))"]);

/** Where the ring is drawn by something other than the focused element, and
 *  every other `outline: none` in the app. Each names what draws instead. */
const SUPPRESSIONS: { file: string; selector: string; drawnBy: string; why: string }[] = [
  { file: "ui/SearchField.css", selector: ".ui-search-input", drawnBy: ".ui-search:focus-within", why: "the field the user sees is the wrapper; the bare input inside it would draw a square ring within the rounded one" },
  { file: "ui/SearchField.css", selector: ".ui-search-input:focus-visible", drawnBy: ".ui-search:focus-within", why: "the same, stated on the focus state so it outranks shell.css's input ring" },
  { file: "ui/FilterRail.css", selector: ".filter-search-row input", drawnBy: ".filter-search-row:focus-within", why: "the row is the field; the input has no border of its own" },
  { file: "ui/FilterRail.css", selector: ".filter-search-row input:focus-visible", drawnBy: ".filter-search-row:focus-within", why: "the same, on the focus state" },
  { file: "shell.css", selector: ".palette-input input", drawnBy: ".palette-item.is-cursor", why: "focus never leaves the palette's field, so the highlighted option, where Enter acts, wears the one ring; a ring on the field too would be a second" },
  { file: "ui/Select.css", selector: ".ui-select > select[data-pointer]:focus-visible", drawnBy: ".ui-select > select:focus-visible:not([data-pointer])", why: "the select rings for the keyboard only: pointer focus on a native select never releases" },
  { file: "features/intelligence/IntelligenceSection.css", selector: ".intel-field-svg .fit-band", drawnBy: ".intel-field-svg .fit-band:focus-visible .fit-band-zone", why: "an SVG band takes the ring as a stroke on its shape; an outline on a `g` boxes its bounds" },
  { file: "features/scope/walk/walk.css", selector: ".walk-pyramid-layer", drawnBy: ".walk-pyramid-layer:focus-visible .walk-pyramid-hit", why: "an SVG layer takes the ring as a stroke" },
  { file: "ui/TimeField.css", selector: ".ui-timefield-framed input[type=\"time\"]", drawnBy: ".ui-timefield-framed:has(> input:focus)", why: "the framed field the user sees is the wrapper, which also holds the list button; the bare input inside it would draw a second ring within the field's edge" },
  { file: "ui/TimeField.css", selector: ".ui-timefield-list:focus-visible", drawnBy: ".ui-timefield-list:focus-visible .ui-timefield-option[data-cursor]", why: "focus stays on the list while the arrows move through it, so the time they are on, where Enter acts, wears the one ring; a ring on the list too would be a second" },
  { file: "ui/FilterSelect.css", selector: ".ui-filterselect-list[tabindex]:focus-visible", drawnBy: ".ui-filterselect-option.ui-cursor", why: "without a search box focus stays on the list while the arrows move through it, so the option they are on, where Enter acts, wears the one ring; a ring on the list too would be a second" },
  { file: "features/job-detail/job-detail.css", selector: "li.jd-next .jd-next-title:focus-visible", drawnBy: ".jd-next:has(.jd-next-title:focus-visible)", why: "a posting's next step is a clickable card: its title is the one control, stretched over the row, so the row the person presses wears the ring; a ring on the title too would hug its words inside the row's" },
  { file: "features/applications/cvTab.css", selector: ".app-cv-asks:focus-visible", drawnBy: ".app-cv-asks:focus-visible::after", why: "a point's press is the posting's words stretched over the whole row, so the row the person presses wears the ring; a ring on the words too would hug one line inside the row's" },
  { file: "ui/Overlay.css", selector: ".ui-overlay-content", drawnBy: "", why: "focused only by script when a dialog opens with nothing focusable; never a Tab stop" },
  { file: "ui/Overlay.css", selector: ".ui-overlay-content[tabindex]:focus-visible", drawnBy: "", why: "the same, on the focus state, heavy enough to beat the global ring whatever order the sheets load in" },
  { file: "patterns/privacy/privacy.css", selector: ".privacy-consent[tabindex]:focus-visible", drawnBy: "", why: "the usage-sharing question takes focus as a whole when it opens, so neither answer wears a ring that reads as chosen; focused only by script, never a Tab stop" },
  { file: "shell.css", selector: ".body:focus", drawnBy: "", why: "the page region the skip link sends focus to by script; never a Tab stop" },
  { file: "features/applications/applications.css", selector: ".app-ws-notes:focus-visible", drawnBy: "", why: "a role's notes are the page itself, with no box to ring: the caret is the mark of focus, as in any document (docs/ui.md, One focus ring)" },
];

type Finding = string;

function audit(): { paints: Finding[]; suppressions: Finding[]; used: Set<number> } {
  const paints: Finding[] = [];
  const suppressions: Finding[] = [];
  const used = new Set<number>();
  for (const { file, css } of SHEETS) {
    for (const rule of rules(css)) {
      for (const selector of rule.selectors) {
        const at = `${file}:${rule.line} ${selector}`;
        const outline = rule.decls.get("outline");
        if (outline && /^(?:none|0)$/.test(outline.trim())) {
          const i = SUPPRESSIONS.findIndex((s) => s.file === file && s.selector === selector);
          if (i < 0) suppressions.push(`${at}  ->  outline: ${outline} with nothing named to draw the ring`);
          else used.add(i);
          continue;
        }
        if (!isFocusRule(selector)) continue;
        const rail = file === "shell.css" && selector.startsWith(".nav-rail");
        for (const [prop, value] of rule.decls) {
          if (prop === "outline-offset") {
            if (!OFFSETS.has(value)) paints.push(`${at}  ->  outline-offset: ${value} (the ring's offset, or its inverse)`);
            continue;
          }
          if (!RING_PROPS.test(prop)) continue;
          if (/#[0-9a-f]{3,8}\b|rgba?\(|hsla?\(|color-mix\(/i.test(value)) {
            paints.push(`${at}  ->  ${prop}: ${value} (a literal colour)`);
            continue;
          }
          if (prop === "outline" && !/var\(--app-ring-width\)/.test(value)) {
            paints.push(`${at}  ->  outline: ${value} (the ring is --app-ring-width wide)`);
          }
          for (const [, token] of value.matchAll(/var\((--[\w-]+)/g)) {
            if (token === "--app-ring-width") continue;
            if (RING_TOKEN.test(token) || (rail && RAIL_TOKEN.test(token))) continue;
            paints.push(`${at}  ->  ${prop}: ${value} (a focus ring is --app-action${rail ? " or --rail-accent" : ""})`);
          }
        }
      }
    }
  }
  return { paints, suppressions, used };
}

const result = audit();

describe("one focus ring", () => {
  it("every focus rule paints the ring in the action colour, at its width and offset", () => {
    expect(result.paints).toEqual([]);
  });

  it("outline is suppressed only where a named carrier draws it, or focus is script-only", () => {
    expect(result.suppressions).toEqual([]);
  });

  it("every named suppression is live, and every carrier still declares the ring", () => {
    const dead = SUPPRESSIONS.filter((_, i) => !result.used.has(i)).map((s) => `${s.file} ${s.selector}`);
    expect(dead, "a suppression that matches nothing").toEqual([]);
    const ringless = SUPPRESSIONS.filter((s) => s.drawnBy).filter((s) => {
      const css = SHEETS.find((sh) => sh.file === s.file)!.css;
      // A selector can appear in more than one rule (one sets fill-opacity, the
      // next the stroke): the carrier holds if ANY of them draws the ring.
      return !rules(css)
        .filter((r) => r.selectors.includes(s.drawnBy))
        .some((r) =>
          /var\(--app-action\)/.test([...r.decls.values()].join(" ")) &&
          /(?:outline|stroke)/.test([...r.decls.keys()].join(" ")));
    });
    expect(ringless.map((s) => `${s.file} ${s.drawnBy}`), "a carrier that no longer draws the ring").toEqual([]);
  });

  it("the global rule is the ring, and reaches every focusable element kind", () => {
    const shell = SHEETS.find((s) => s.file === "shell.css")!.css;
    const global = rules(shell).find((r) => r.selectors.includes("[tabindex]:focus-visible"))!;
    expect(global.selectors).toEqual(expect.arrayContaining([
      "button:focus-visible", "a:focus-visible", "input:focus-visible", "select:focus-visible",
      "textarea:focus-visible", "summary:focus-visible", '[contenteditable="true"]:focus-visible', "[tabindex]:focus-visible",
      'input:is([type="time"], [type="date"], [type="datetime-local"], [type="month"], [type="week"]):focus-within',
    ]));
    expect(global.decls.get("outline")).toBe("var(--app-ring-width) solid var(--app-action)");
    expect(global.decls.get("outline-offset")).toBe("var(--app-ring-offset)");
  });

  it("the carriers the UX sweep accepts are the carriers named here", () => {
    const spec = readFileSync(join(SRC, "..", "tests", "ux", "focus-ring.spec.ts"), "utf8");
    const block = spec.slice(spec.indexOf("const CARRIERS"), spec.indexOf("];", spec.indexOf("const CARRIERS")));
    const carriers = [...block.matchAll(/\["([^"]+)", "([^"]+)"\]/g)].map((m) => m[2]);
    // Each carrier the sweep accepts draws the ring in a sheet: on focus, or
    // in a state a suppression above names as what draws instead (the
    // palette's highlighted option).
    const drawn = SHEETS.flatMap(({ css }) => rules(css))
      .filter((r) => /var\(--app-action\)/.test([...r.decls.values()].join(" ")))
      .flatMap((r) => r.selectors);
    const named = (selector: string) => SUPPRESSIONS.some((one) => one.drawnBy === selector);
    for (const carrier of carriers) {
      expect(drawn.some((s) => s.startsWith(carrier) && (isFocusRule(s) || named(s))), `${carrier} draws no ring`).toBe(true);
    }
  });
});

/* A field wears the ring on its own edge (docs/ui.md "One focus ring"). A
 * field has a border, so a ring outside it is a second frame, and a field
 * rings on every click: the doubled frame is the look of every form. */
const INSIDE = "calc(-1 * var(--app-ring-offset))";
/** Wrappers that are the visible field around a bare input. */
const FIELD_CARRIERS = [".ui-search", ".filter-search-row"];
const NOT_FIELD = "checkbox|radio|range|color|file|button|submit|reset|image";
const NOT_FIELD_TYPE = new RegExp(`^(?:${NOT_FIELD})$`);
const NOT_FIELD_TYPES = new RegExp(`\\[type="(?:${NOT_FIELD})"\\]`);
const CLASS_NAME = /^-?[_a-zA-Z][\w-]*$/;

type Source = { file: string; tsx: string };

/** The words a JSX attribute's value can hold: the class names of a
 *  `className`, the types of an input's `type`. A literal is split at its
 *  spaces; in an expression, the strings that can end up in the value count
 *  and the ones it is only compared with do not. A word joined to a `${…}` is
 *  part of a name built at run time, and is left out. */
function wordsIn(node: ts.Node | undefined, out: string[] = []): string[] {
  if (!node) return out;
  const words = (text: string, joinedStart: boolean, joinedEnd: boolean) => {
    const parts = text.split(/\s+/);
    if (joinedStart) parts.shift();
    if (joinedEnd) parts.pop();
    out.push(...parts.filter((p) => CLASS_NAME.test(p)));
  };
  if (ts.isStringLiteral(node) || ts.isNoSubstitutionTemplateLiteral(node)) words(node.text, false, false);
  else if (ts.isTemplateExpression(node)) {
    words(node.head.text, false, true);
    for (const span of node.templateSpans) {
      wordsIn(span.expression, out);
      words(span.literal.text, true, ts.isTemplateMiddle(span.literal));
    }
  } else if (ts.isConditionalExpression(node)) {
    wordsIn(node.whenTrue, out);
    wordsIn(node.whenFalse, out);
  } else if (ts.isBinaryExpression(node)) {
    const op = node.operatorToken.kind;
    if (op === ts.SyntaxKind.AmpersandAmpersandToken) wordsIn(node.right, out);
    else if (op === ts.SyntaxKind.BarBarToken || op === ts.SyntaxKind.QuestionQuestionToken || op === ts.SyntaxKind.PlusToken) {
      wordsIn(node.left, out);
      wordsIn(node.right, out);
    }
  } else if (ts.isCallExpression(node)) node.arguments.forEach((arg) => wordsIn(arg, out));
  else ts.forEachChild(node, (child) => { wordsIn(child, out); });
  return out;
}

/** Classes the components put on a field element: a text input, a textarea, a
 *  select, or an element made editable. A rule on such a class styles a field
 *  though its selector names no tag (`.recipe-editor` is a textarea). Read from
 *  the JSX itself; a class handed to a library that builds the field (an
 *  editor's options) is not seen, and the tag rules still reach that field. */
function fieldClasses(sources: Source[]): Set<string> {
  const out = new Set<string>();
  for (const { file, tsx } of sources) {
    const sf = ts.createSourceFile(file, tsx, ts.ScriptTarget.Latest, false, ts.ScriptKind.TSX);
    const visit = (node: ts.Node) => {
      if (ts.isJsxOpeningElement(node) || ts.isJsxSelfClosingElement(node)) {
        const attrs = new Map<string, ts.JsxAttribute>();
        for (const attr of node.attributes.properties) {
          if (ts.isJsxAttribute(attr) && ts.isIdentifier(attr.name)) attrs.set(attr.name.text, attr);
        }
        const value = (name: string) => {
          const init = attrs.get(name)?.initializer;
          return init && ts.isJsxExpression(init) ? init.expression : init;
        };
        const tag = ts.isIdentifier(node.tagName) ? node.tagName.text : "";
        // An input is a field unless every type it can take is one that is not.
        const types = wordsIn(value("type"));
        const editable = attrs.has("contentEditable") &&
          value("contentEditable")?.kind !== ts.SyntaxKind.FalseKeyword &&
          wordsIn(value("contentEditable")).join() !== "false";
        const field = tag === "textarea" || tag === "select" || editable ||
          (tag === "input" && !(types.length > 0 && types.every((t) => NOT_FIELD_TYPE.test(t))));
        if (field) wordsIn(value("className")).forEach((name) => out.add(name));
      }
      ts.forEachChild(node, visit);
    };
    visit(sf);
  }
  return out;
}

function components(dir: string, acc: Source[] = []): Source[] {
  for (const name of readdirSync(dir)) {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) {
      if (name !== "gen" && name !== "node_modules") components(path, acc);
    } else if (name.endsWith(".tsx") && !name.endsWith(".test.tsx")) {
      const tsx = readFileSync(path, "utf8");
      if (/<(?:input|textarea|select)\b|contentEditable/.test(tsx)) acc.push({ file: relative(SRC, path), tsx });
    }
  }
  return acc;
}

const FIELD_CLASSES = fieldClasses(components(SRC));

/** The selector's own part, without the arguments of its pseudo-classes or
 *  its attribute values: `.card:has(.x:focus-visible)` is about the card. */
const ownPart = (s: string) => {
  let out = "";
  let depth = 0;
  for (const c of s) {
    if (c === "(" || c === "[") depth++;
    else if (c === ")" || c === "]") depth--;
    else if (depth === 0) out += c;
  }
  return out;
};

/** Splits `s` at each `sep` that stands outside brackets, so the spaces and
 *  commas inside `:is(…)` or `[type="…"]` never cut a selector apart. */
const splitOutside = (s: string, sep: RegExp) => {
  const parts: string[] = [];
  let depth = 0;
  let start = 0;
  for (let i = 0; i < s.length; i++) {
    if (s[i] === "(" || s[i] === "[") depth++;
    else if (s[i] === ")" || s[i] === "]") depth--;
    else if (depth === 0 && sep.test(s[i])) {
      parts.push(s.slice(start, i));
      start = i + 1;
    }
  }
  return [...parts, s.slice(start)].map((p) => p.trim()).filter(Boolean);
};

/** The focused thing a selector names is a field: a text input, a textarea,
 *  a select, an editable page, a class the components put on one, or a
 *  carrier that stands for one. A leading `:is(…)` or `:where(…)` names a
 *  field when one of its choices does. */
const namesField = (selector: string, classes: Set<string> = FIELD_CLASSES): boolean => {
  const subject = splitOutside(withoutNegations(selector), /[\s>+~]/).pop() ?? "";
  const group = /^:(?:is|where)\(/.exec(subject);
  if (group) {
    let depth = 0;
    let end = group[0].length;
    for (let i = end - 1; i < subject.length; i++) {
      if (subject[i] === "(") depth++;
      else if (subject[i] === ")" && --depth === 0) { end = i; break; }
    }
    const rest = subject.slice(end + 1);
    return splitOutside(subject.slice(group[0].length, end), /,/).some((choice) => namesField(choice + rest, classes));
  }
  if (FIELD_CARRIERS.some((c) => subject.startsWith(`${c}:`))) return true;
  if ([...ownPart(subject).matchAll(/\.(-?[_a-zA-Z][\w-]*)/g)].some(([, name]) => classes.has(name))) return true;
  if (/^(?:textarea|select)\b/.test(subject)) return true;
  if (/^\[contenteditable(?:="true")?\]/.test(subject)) return true;
  return /^input\b/.test(subject) && !NOT_FIELD_TYPES.test(subject);
};

function fieldAudit(classes: Set<string> = FIELD_CLASSES): Finding[] {
  const out: Finding[] = [];
  for (const { file, css } of SHEETS) {
    for (const rule of rules(css)) {
      const offset = rule.decls.get("outline-offset");
      if (!offset) continue;
      // The app-wide ring for every focusable kind; the field rule after it moves a field's inside.
      if (file === "shell.css" && rule.selectors.includes("[tabindex]:focus-visible")) continue;
      for (const selector of rule.selectors) {
        if (!isFocusRule(selector) || !namesField(selector, classes) || offset === INSIDE) continue;
        out.push(`${file}:${rule.line} ${selector}  ->  outline-offset: ${offset} (a field's ring is inside its edge)`);
      }
    }
  }
  return out;
}

describe("a field wears the ring on its own edge", () => {
  it("shell.css moves every field's ring inside, by element, after the app-wide ring", () => {
    const shell = SHEETS.find((s) => s.file === "shell.css")!.css;
    const all = rules(shell);
    const global = all.findIndex((r) => r.selectors.includes("[tabindex]:focus-visible"));
    const field = all.findIndex((r) => r.selectors.some((s) => s.startsWith("input:not(") && s.endsWith(":focus-visible")));
    expect(field, "the field rule").toBeGreaterThan(global);
    expect(all[field].decls.get("outline-offset")).toBe(INSIDE);
    // An editable page is a `div` with a tab stop: by its tag it would take
    // the outside ring of `[tabindex]`.
    expect(all[field].selectors).toEqual(expect.arrayContaining(["select:focus-visible", "textarea:focus-visible", '[contenteditable="true"]:focus-visible']));
    expect(all[field].selectors.some((s) => s.startsWith('input:is([type="time"]') && s.endsWith(":focus-within"))).toBe(true);
    // The types left out are the ones that are not fields.
    const sel = all[field].selectors.find((s) => s.startsWith("input:not("))!;
    for (const kept of ["text", "search", "email", "number", "url", "password", "date"]) {
      expect(sel.includes(`[type="${kept}"]`), `${kept} is a field`).toBe(false);
    }
    for (const left of ["checkbox", "radio", "range", "button", "submit"]) {
      expect(sel.includes(`[type="${left}"]`), `${left} is not a field`).toBe(true);
    }
  });

  it("no sheet draws a field's ring outside its edge", () => {
    expect(fieldAudit()).toEqual([]);
  });

  describe("the detector fails the shapes it exists to catch", () => {
    /** `tsx` stands in for the components, so a class's element is the one written here. */
    const check = (css: string, tsx = "") => {
      const saved = SHEETS.splice(0, SHEETS.length, { file: "features/x.css", css });
      try { return fieldAudit(fieldClasses([{ file: "features/X.tsx", tsx }])); } finally { SHEETS.splice(0, SHEETS.length, ...saved); }
    };
    it.each([
      ['<textarea className="memo" />', ".memo:focus-visible { outline-offset: var(--app-ring-offset); }"],
      ['<input className="name" />', ".form .name:focus-visible { outline-offset: var(--app-ring-offset); }"],
      ['<select className="pick" />', ".pick.is-wide:focus-visible { outline-offset: var(--app-ring-offset); }"],
      ['<div contentEditable className="page" />', ".page:focus-visible { outline-offset: var(--app-ring-offset); }"],
      ['<textarea className="memo" />', ".x :is(.memo, .other):focus-visible { outline-offset: var(--app-ring-offset); }"],
    ])("a class on a field, %s, ringed outside fails", (tsx, css) => {
      expect(check(css, tsx).length).toBeGreaterThan(0);
    });
    it.each([
      ['<textarea className="memo" />', ".memo:focus-visible { outline-offset: calc(-1 * var(--app-ring-offset)); }"],
      ['<button className="go" />', ".go:focus-visible { outline-offset: var(--app-ring-offset); }"],
      ['<input type="checkbox" className="tick" />', ".tick:focus-visible { outline-offset: var(--app-ring-offset); }"],
      ['<textarea className="memo" />', ".card:has(.memo:focus-visible) { outline-offset: var(--app-ring-offset); }"],
    ])("%s with %s passes", (tsx, css) => {
      expect(check(css, tsx)).toEqual([]);
    });
    it.each([
      ".app-next-form input:focus-visible { outline-offset: var(--app-ring-offset); }",
      ".notes textarea:focus-visible { outline-offset: var(--app-ring-offset); }",
      ".ui-select > select:focus-visible:not([data-pointer]) { outline-offset: var(--app-ring-offset); }",
      ".ui-search:focus-within { outline-offset: var(--app-ring-offset); }",
      '.x input[type="date"]:focus-within { outline-offset: var(--app-ring-offset); }',
      '.x input:is([type="time"], [type="date"]):focus-within { outline-offset: var(--app-ring-offset); }',
      ".x :is(input, textarea):focus-visible { outline-offset: var(--app-ring-offset); }",
      ".x :where(button, select):focus-visible { outline-offset: var(--app-ring-offset); }",
      '.notes [contenteditable="true"]:focus-visible { outline-offset: var(--app-ring-offset); }',
      ".notes [contenteditable]:focus-visible { outline-offset: var(--app-ring-offset); }",
    ])("%s fails", (css) => {
      expect(check(css).length).toBeGreaterThan(0);
    });
    it.each([
      ".app-next-form input:focus-visible { outline-offset: calc(-1 * var(--app-ring-offset)); }",
      '.x input[type="checkbox"]:focus-visible { outline-offset: var(--app-ring-offset); }',
      ".x button:focus-visible { outline-offset: var(--app-ring-offset); }",
      ".x :is(button, a):focus-visible { outline-offset: var(--app-ring-offset); }",
      '.x input:is([type="checkbox"], [type="radio"]):focus-visible { outline-offset: var(--app-ring-offset); }',
      '.notes [contenteditable="true"]:focus-visible { outline-offset: calc(-1 * var(--app-ring-offset)); }',
      '.x [contenteditable="false"]:focus-visible { outline-offset: var(--app-ring-offset); }',
    ])("%s passes", (css) => {
      expect(check(css)).toEqual([]);
    });
  });

  describe("the class reader finds the classes on field elements, and only those", () => {
    const read = (tsx: string) => [...fieldClasses([{ file: "features/X.tsx", tsx }])].sort();
    it.each([
      ['<textarea id="doc" className="memo" value={text} onChange={(e) => set(e.target.value)} />', ["memo"]],
      ['<select className="pick"><option /></select>', ["pick"]],
      ['<input className="name" />', ["name"]],
      ['<input type="email" className="mail" />', ["mail"]],
      ['<input type={shown ? "text" : "password"} className="secret" />', ["secret"]],
      ['<input className={join("ui-input", wide && "is-wide")} />', ["is-wide", "ui-input"]],
      ["<input className={`ui-input ${extra}`} />", ["ui-input"]],
      ['<input className={size === "wide" ? "big" : "small"} />', ["big", "small"]],
      ['<div contentEditable className="page" />', ["page"]],
      ['<div contentEditable="true" className="page" />', ["page"]],
    ])("%s", (tsx, expected) => {
      expect(read(tsx)).toEqual(expected);
    });
    it.each([
      '<input type="checkbox" className="tick" />',
      '<input type={"radio"} className="dot" />',
      '<input type={many ? "checkbox" : "radio"} className="mark" />',
      '<button className="go" />',
      '<div tabIndex={0} className="row" />',
      '<div contentEditable={false} className="still" />',
      "<input className={`chip-${tone}`} />",
    ])("%s holds no field class", (tsx) => {
      expect(read(tsx)).toEqual([]);
    });
    it("reads the app's own components: a reader that finds nothing would pass every sheet", () => {
      // The search field's own input, a class on a native input in a shared component.
      expect(FIELD_CLASSES).toContain("ui-search-input");
    });
  });
});

/* The ring takes the place of a field's own border, so that border is the
 * field's only boundary at rest: WCAG 1.4.11 asks 3:1 of it, which
 * `--app-border-control` holds (tokens.test.ts, "control edges hold 3:1") and
 * the plain `--app-border`, a divider's line, does not. A field with no edge
 * of its own (`border: 0` inside a carrier) draws nothing to weaken.
 */
const EDGE_PROPS = /^border(?:-(?:top|right|bottom|left))?(?:-color)?$/;
const PLAIN_EDGE = /var\(--app-border\)/;

function fieldEdgeAudit(classes: Set<string> = FIELD_CLASSES): Finding[] {
  const out: Finding[] = [];
  for (const { file, css } of SHEETS) {
    for (const rule of rules(css)) {
      for (const [prop, value] of rule.decls) {
        if (!EDGE_PROPS.test(prop) || !PLAIN_EDGE.test(value)) continue;
        for (const selector of rule.selectors) {
          if (!namesField(selector, classes)) continue;
          out.push(`${file}:${rule.line} ${selector}  ->  ${prop}: ${value} (a field's edge is --app-border-control)`);
        }
      }
    }
  }
  return out;
}

describe("a field's own edge is the control edge, never the plain border", () => {
  it("no sheet draws a field's edge in the plain border", () => {
    expect(fieldEdgeAudit()).toEqual([]);
  });

  describe("the detector fails the shapes it exists to catch", () => {
    const check = (css: string, tsx = "") => {
      const saved = SHEETS.splice(0, SHEETS.length, { file: "features/x.css", css });
      try { return fieldEdgeAudit(fieldClasses([{ file: "features/X.tsx", tsx }])); } finally { SHEETS.splice(0, SHEETS.length, ...saved); }
    };
    it.each([
      ['<textarea className="memo" />', ".memo { border: 1px solid var(--app-border); }"],
      ['<input className="amount" />', ".form .amount { border: 1px solid var(--app-border); }"],
      ["", ".form input { border: 1px solid var(--app-border); }"],
      ["", ".form textarea:hover { border-color: var(--app-border); }"],
      ["", '.form input[type="text"] { border-bottom: 1px solid var(--app-border); }'],
      ['<div contentEditable className="page" />', ".page { border: 1px solid var(--app-border); }"],
    ])("%s with %s fails", (tsx, css) => {
      expect(check(css, tsx).length).toBeGreaterThan(0);
    });
    it.each([
      ['<textarea className="memo" />', ".memo { border: 1px solid var(--app-border-control); }"],
      ["", ".form input { border: 0; }"],
      ["", ".form input:hover { border-color: var(--app-text-faint); }"],
      ['<input type="checkbox" className="tick" />', ".tick { border: 1px solid var(--app-border); }"],
      ["", '.form input[type="checkbox"] { border: 1px solid var(--app-border); }'],
      ['<input className="amount" />', ".card:has(.amount) { border: 1px solid var(--app-border); }"],
      ["", ".note { border: 1px solid var(--app-border); }"],
    ])("%s with %s passes", (tsx, css) => {
      expect(check(css, tsx)).toEqual([]);
    });
  });
});

describe("a list's cursor is the keyboard's place, and wears the ring", () => {
  // In the palette and FilterSelect focus stays in the field; the option Enter
  // acts on is marked by a class beside `aria-activedescendant`/`aria-selected`.
  // It wears the ring, inside, like a flush row; a tint does not reach 3:1.
  it.each([
    ["shell.css", ".palette-item.is-cursor"],
    ["ui/FilterSelect.css", ".ui-filterselect-option.ui-cursor"],
  ])("%s %s", (file, selector) => {
    const css = SHEETS.find((s) => s.file === file)!.css;
    const ringed = rules(css)
      .filter((r) => r.selectors.includes(selector))
      .some((r) =>
        r.decls.get("outline") === "var(--app-ring-width) solid var(--app-action)" &&
        r.decls.get("outline-offset") === "calc(-1 * var(--app-ring-offset))");
    expect(ringed, `${selector} draws no ring`).toBe(true);
  });
});

describe("the detectors fail the shapes they exist to catch", () => {
  // Negative controls: focus looks the gate must reject.
  const check = (css: string, file = "features/x.css") => {
    const saved = SHEETS.splice(0, SHEETS.length, { file, css });
    try { return audit(); } finally { SHEETS.splice(0, SHEETS.length, ...saved); }
  };
  it.each([
    ".chip-co:focus-visible { outline: 2px solid var(--app-action-line); outline-offset: 1px; }",
    ".ui-switch-track:focus-visible { outline: none; box-shadow: 0 0 0 3px var(--app-action-ring); }",
    ".job-row:focus-visible { outline: none; box-shadow: inset 3px 0 0 var(--app-action), 0 16px 34px -18px var(--app-action-glow); }",
    ".req-row:focus-visible { outline: 2px solid var(--app-information); outline-offset: 1px; }",
    ".ui-btn-danger:focus-visible { outline-color: var(--app-danger); }",
    ".x:focus-visible { outline: 2px solid #7c6c22; }",
  ])("%s fails", (css) => {
    const r = check(css);
    expect(r.paints.length + r.suppressions.length).toBeGreaterThan(0);
  });

  it("the ring itself, outside and inside, passes", () => {
    const r = check(".a:focus-visible { outline: var(--app-ring-width) solid var(--app-action); outline-offset: var(--app-ring-offset); }\n.b:focus-visible { outline: var(--app-ring-width) solid var(--app-action); outline-offset: calc(-1 * var(--app-ring-offset)); }");
    expect(r.paints).toEqual([]);
    expect(r.suppressions).toEqual([]);
  });
});

describe("the ring clears 3:1 wherever it lands", () => {
  const tokens = readFileSync(join(SRC, "design", "tokens.css"), "utf8");
  const shell = SHEETS.find((s) => s.file === "shell.css")!.css;
  const block = (css: string, start: string) => {
    const at = css.indexOf(start);
    return css.slice(css.indexOf("{", at) + 1, css.indexOf("}", at));
  };
  const hex = (b: string, name: string) => b.match(new RegExp(`${name}:\\s*(#[0-9a-f]{6})`, "i"))?.[1];
  const lum = (h: string) => {
    const n = parseInt(h.slice(1), 16);
    const c = [n >> 16, (n >> 8) & 255, n & 255].map((v) => {
      const s = v / 255;
      return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
    });
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2];
  };
  const ratio = (a: string, b: string) => {
    const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p);
    return (x + 0.05) / (y + 0.05);
  };

  it.each([
    ["light", ":root {"],
    ["dark", ':root[data-theme="dark"] {'],
  ])("--app-action on every opaque ground (%s)", (_, start) => {
    const b = block(tokens, start);
    const ring = hex(b, "--app-action")!;
    for (const ground of ["--app-canvas", "--app-surface-raised", "--app-surface-subtle", "--app-surface-sunken"]) {
      expect(ratio(ring, hex(b, ground)!), `${ground}`).toBeGreaterThanOrEqual(3);
    }
  });

  it.each([
    ["dark", ".nav-rail {"],
    ["light", '[data-theme="light"] .nav-rail {'],
  ])("--rail-accent on the rail's own ground (%s)", (_, start) => {
    const b = block(shell, start);
    expect(ratio(hex(b, "--rail-accent")!, hex(b, "--rail-canvas")!)).toBeGreaterThanOrEqual(3);
  });
});

/* The popover's shell takes focus on open; the ring it must not wear is the
 * app's global `[tabindex]:focus-visible` (shell.css), which loads after the
 * overlay's stylesheet. A tie in weight goes to whichever sheet comes last,
 * so the suppression must outweigh it outright. */
const weight = (selector: string) =>
  (selector.match(/\.[\w-]+|\[[^\]]+\]|:(?!:)[\w-]+/g) ?? []).length;

describe("the overlay shell's ring", () => {
  it("is switched off by a selector heavier than the global ring, whatever order the sheets load in", () => {
    const css = readFileSync(join(SRC, "ui", "Overlay.css"), "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
    const rule = [...css.matchAll(/([^{}]+)\{([^}]*)\}/g)]
      .find(([, selector, body]) => selector.includes(".ui-overlay-content") && selector.includes(":focus-visible")
        && /outline:\s*none/.test(body));
    expect(rule).toBeDefined();
    expect(weight(rule![1].trim())).toBeGreaterThan(weight("[tabindex]:focus-visible"));
  });
});
