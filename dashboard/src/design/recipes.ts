import { readFileSync, readdirSync, statSync } from "node:fs";
import { dirname, join, relative, sep } from "node:path";
import { fileURLToPath } from "node:url";
import ts from "typescript";
import { rules, type Rule } from "./cssRules";

/* What the recipe gates share: the walk over the source, the subject of a
 * selector, the recipes themselves, and the frozen name lists. Each gate runs
 * its scanner over `[path, text]` pairs, so a fixture goes through the same code
 * as the real tree. */

export const SRC = join(dirname(fileURLToPath(import.meta.url)), "..");

export type Source = readonly [rel: string, text: string];

function walk(dir: string, keep: (name: string) => boolean, acc: string[] = []): string[] {
  for (const name of readdirSync(dir)) {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) {
      if (name !== "gen" && name !== "node_modules") walk(path, keep, acc);
    } else if (keep(name)) acc.push(path);
  }
  return acc;
}

const read = (keep: (name: string) => boolean): Source[] =>
  walk(SRC, keep)
    .map((path) => [relative(SRC, path).split(sep).join("/"), readFileSync(path, "utf8")] as const)
    .sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0));

/** Every stylesheet under `src/`, as `[path relative to src, text]`. */
export const stylesheets = (): Source[] => read((name) => name.endsWith(".css"));

/** Every component module under `src/`, tests left out. */
export const components = (): Source[] =>
  read((name) => name.endsWith(".tsx") && !/\.test\.tsx$/.test(name));

/** Every module under `src/` that can hold a style object, tests left out. */
export const modules = (): Source[] =>
  read((name) => /\.tsx?$/.test(name) && !/\.(?:test|d)\.tsx?$/.test(name));

/** The compound a selector styles: the last one, with the arguments of
 *  `:not()` and `:has()` removed, since those name other elements. */
export function subjectOf(selector: string): string {
  const compounds = selector.split(/\s*[\s>+~]\s*(?![^(]*\))/);
  return compounds[compounds.length - 1].replace(/:(?:not|has)\((?:[^()]|\([^()]*\))*\)/g, "");
}

export const classesIn = (compound: string): string[] =>
  [...compound.matchAll(/\.(-?[a-zA-Z_][\w-]*)/g)].map((m) => m[1]);

/** A padding that says the box is not a card: `0` is a frame whose rows carry
 *  their own inset, and anything under the smallest card step is a bar, a
 *  notice or a chip. `card-inset.test.ts` reads cards by the same rule. */
export const NOT_A_CARD = (padding: string) => {
  // A zero percentage adds nothing, so `calc(0% + 13px)` is `13px`.
  const value = padding.trim().replace(/^calc\(\s*0%\s*\+\s*([^()]+)\)$/i, "$1").trim();
  return (
    /^0(px)?$/i.test(value) ||
    /var\(--app-space-(1|2)\)/i.test(value) ||
    /^(?:[0-9]|1[0-3])px/i.test(value)
  );
};

const firstOf = (decls: Map<string, string>, ...props: string[]) =>
  props.map((p) => decls.get(p)).find((v) => v !== undefined);

/** A 1px line on every side, as the shorthand or as `border-width`. */
const hairline = (decls: Map<string, string>) =>
  /^1px\b/i.test(decls.get("border") ?? "") || /^1px$/i.test(decls.get("border-width") ?? "");

const CORNERS = [
  ["border-top-left-radius", "border-top-right-radius", "border-bottom-right-radius", "border-bottom-left-radius"],
  ["border-start-start-radius", "border-start-end-radius", "border-end-end-radius", "border-end-start-radius"],
];
const isCardRadius = (value: string | undefined) => !!value && value.toLowerCase().startsWith("var(--app-radius-lg)");

/** The card radius on all four corners, as the shorthand or corner by corner. */
const cardRadius = (decls: Map<string, string>) =>
  isCardRadius(decls.get("border-radius")) ||
  CORNERS.some((set) => set.every((corner) => isCardRadius(decls.get(corner))));

/** A card inset on both axes: the shorthand, or a block and an inline padding
 *  (the axis shorthand, or the side that starts the axis). */
function cardInset(decls: Map<string, string>): boolean {
  const inset = (value: string | undefined) => !!value && !NOT_A_CARD(value);
  if (inset(decls.get("padding"))) return true;
  return (
    inset(firstOf(decls, "padding-block", "padding-block-start", "padding-top")) &&
    inset(firstOf(decls, "padding-inline", "padding-inline-start", "padding-left"))
  );
}

/** The card recipe: a 1px hairline, the card radius and a card inset, in the
 *  shorthands or in their longhands. */
export const writesCard = (decls: Map<string, string>): boolean =>
  hairline(decls) && cardRadius(decls) && cardInset(decls);

const SMALL_CAPS = /\b(?:all-)?(?:small|petite)-caps\b/i;

/** The small label recipe, by the one thing every copy of it does: it sets its
 *  text in capitals, with `text-transform` or with small caps (in
 *  `font-variant-caps`, `font-variant` or the `font` shorthand), with or
 *  without `!important`. */
export const writesLabel = (decls: Map<string, string>): boolean =>
  /^uppercase(?:\s*!\s*important)?$/i.test(decls.get("text-transform") ?? "") ||
  ["font-variant-caps", "font-variant", "font"].some((p) => SMALL_CAPS.test(decls.get(p) ?? ""));

/** Sets `base` in `found`, or `base #2`, `base #3` when the name is taken, so a
 *  second thing under a frozen name is a name of its own. */
function addName(found: Map<string, string[]>, base: string, where: string[]) {
  let name = base;
  for (let n = 2; found.has(name); n++) name = `${base} #${n}`;
  found.set(name, where);
}

/** `sheet :: selector` for every selector in `sheets` whose rules write what
 *  `matches`, outside the sheets `owns` accepts, with the lines that write it.
 *  A selector is read through all its rules in the sheet: each rule that
 *  matches on its own is a copy (the second is `sheet :: selector #2`), and
 *  rules that match only when read together are one. */
export function recipeCopies(
  sheets: readonly Source[],
  owns: (rel: string) => boolean,
  matches: (decls: Map<string, string>) => boolean,
): Map<string, string[]> {
  const found = new Map<string, string[]>();
  for (const [rel, text] of sheets) {
    if (owns(rel)) continue;
    const bySelector = new Map<string, Rule[]>();
    for (const rule of rules(text)) {
      for (const selector of rule.selectors) {
        bySelector.set(selector, [...(bySelector.get(selector) ?? []), rule]);
      }
    }
    for (const [selector, own] of bySelector) {
      const name = `${rel} :: ${selector}`;
      const whole = own.filter((rule) => matches(rule.decls));
      for (const rule of whole) addName(found, name, [`${rel}:${rule.line}`]);
      if (whole.length || own.length < 2) continue;
      const together = new Map(own.flatMap((rule) => [...rule.decls]));
      if (matches(together)) addName(found, name, own.map((rule) => `${rel}:${rule.line}`));
    }
  }
  return found;
}

/** `module :: textTransform` for every inline style in `modules` that
 *  sets its text in capitals, or could: a `textTransform` whose value is not a
 *  literal other case, or small caps in `fontVariant` / `fontVariantCaps`. */
export function inlineLabels(modules: readonly Source[], owns: (rel: string) => boolean): Map<string, string[]> {
  const found = new Map<string, string[]>();
  const OTHER_CASE = /^\s*["'`](?:none|capitalize|lowercase)["'`]/;
  for (const [rel, text] of modules) {
    if (owns(rel)) continue;
    for (const m of text.matchAll(/\b(textTransform|fontVariant(?:Caps)?)\s*:([^,}\n]*)/g)) {
      const caps = m[1] === "textTransform" ? !OTHER_CASE.test(m[2]) : SMALL_CAPS.test(m[2]);
      if (!caps) continue;
      addName(found, `${rel} :: ${m[1]}`, [`${rel}:${text.slice(0, m.index).split("\n").length}`]);
    }
  }
  return found;
}

/* ---- The button's paint and size ---------------------------------------- */

/** What repaints or resizes a button. Placement (margins, width, flex and
 *  grid placement, position) and reveal (`opacity`, `visibility`) are not here:
 *  a screen places a button and may hide it until a row is hovered. */
const BUTTON_PAINT =
  /^(?:color|background(?:-[a-z-]+)?|border(?:-[a-z-]+)?|box-shadow|font|font-size|font-weight|line-height|letter-spacing|height|min-height|padding(?:-[a-z-]+)?)$/;

const CLASS_WORD = /^[a-zA-Z][\w-]*$/;

export type ButtonClasses = {
  /** The class names that can reach the tag. */
  classes: string[];
  /** The parts of a `className` the reading cannot follow, as source text. */
  unread: string[];
};

/** What a module hands `<Button` and `<RouterLink` as `className`.
 *
 *  A literal is split at its spaces. In an expression the strings that can end
 *  up in the value count and the ones it is only compared with do not. A name
 *  declared in the module (a constant, a lookup table, a function) is read
 *  through to its strings. What comes from outside the module (a prop, an
 *  import, a spread of props) cannot be followed, and is reported as unread. */
export function classesOnButtons(tsx: string): ButtonClasses {
  const sf = ts.createSourceFile("module.tsx", tsx, ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX);
  const classes = new Set<string>();
  const unread = new Set<string>();

  const declared = new Map<string, (ts.Expression | ts.FunctionDeclaration)[]>();
  const declare = (name: string, node: ts.Expression | ts.FunctionDeclaration) => declared.set(name, [...(declared.get(name) ?? []), node]);
  const index = (node: ts.Node) => {
    if (ts.isVariableDeclaration(node) && ts.isIdentifier(node.name) && node.initializer) {
      declare(node.name.text, node.initializer);
    } else if (ts.isFunctionDeclaration(node) && node.name) declare(node.name.text, node);
    ts.forEachChild(node, index);
  };
  index(sf);

  const text = (node: ts.Node) => node.getText(sf).replace(/\s+/g, " ");
  const words = (value: string) => {
    for (const part of value.split(/\s+/)) if (CLASS_WORD.test(part)) classes.add(part);
  };
  /** Every string an expression made only of literals and choices between
   *  them can be, or null when it is made of anything else. With `holes`, a
   *  template's other parts are held open by a mark in place of their text. */
  const HOLE = "\u0000";
  const strings = (node: ts.Expression, holes = false): string[] | null => {
    if (ts.isParenthesizedExpression(node)) return strings(node.expression);
    if (ts.isStringLiteral(node) || ts.isNoSubstitutionTemplateLiteral(node)) return [node.text];
    if (ts.isConditionalExpression(node)) {
      const yes = strings(node.whenTrue);
      const no = strings(node.whenFalse);
      return yes && no ? [...yes, ...no] : null;
    }
    if (ts.isBinaryExpression(node) && node.operatorToken.kind === ts.SyntaxKind.AmpersandAmpersandToken) {
      const right = strings(node.right);
      return right ? ["", ...right] : null;
    }
    if (ts.isTemplateExpression(node)) {
      let all = [node.head.text];
      for (const span of node.templateSpans) {
        const part = strings(span.expression) ?? (holes ? [HOLE] : null);
        if (!part || all.length * part.length > 64) return null;
        all = all.flatMap((start) => part.map((middle) => start + middle + span.literal.text));
      }
      return all;
    }
    return null;
  };
  const isFunction = (node: ts.Node): node is ts.FunctionLikeDeclaration =>
    ts.isFunctionDeclaration(node) || ts.isArrowFunction(node) || ts.isFunctionExpression(node);

  const seen = new Set<ts.Node>();
  /** What a function can return, read as class values. */
  const readReturns = (fn: ts.FunctionLikeDeclaration) => {
    if (!fn.body) return;
    if (!ts.isBlock(fn.body)) { read(fn.body); return; }
    const visit = (node: ts.Node) => {
      if (ts.isReturnStatement(node)) read(node.expression);
      else if (!isFunction(node)) ts.forEachChild(node, visit);
    };
    visit(fn.body);
  };
  /** The value a declared name holds; false when the module does not declare it. */
  const readName = (name: string, called: boolean): boolean => {
    const nodes = declared.get(name);
    if (!nodes) return false;
    for (const node of nodes) {
      if (seen.has(node)) continue;
      seen.add(node);
      if (isFunction(node)) {
        if (called) readReturns(node);
        else unread.add(name);
      } else read(node);
    }
    return true;
  };

  function read(node: ts.Expression | undefined): void {
    if (!node) return;
    if (
      ts.isParenthesizedExpression(node) || ts.isAsExpression(node) ||
      ts.isNonNullExpression(node) || ts.isSatisfiesExpression(node)
    ) return read(node.expression);
    if (ts.isStringLiteral(node) || ts.isNoSubstitutionTemplateLiteral(node)) return words(node.text);
    if (ts.isTemplateExpression(node)) {
      // A part that is not a plain choice of strings is read on its own, and a
      // word it is joined to is a name built at run time.
      for (const span of node.templateSpans) if (!strings(span.expression)) read(span.expression);
      const values = strings(node, true) ??
        [[node.head.text, ...node.templateSpans.map((span) => span.literal.text)].join(` ${HOLE} `)];
      for (const value of values) {
        for (const part of value.split(/\s+/)) {
          if (!part.includes(HOLE)) words(part);
          else if (part !== HOLE) unread.add(text(node));
        }
      }
      return;
    }
    if (ts.isConditionalExpression(node)) { read(node.whenTrue); read(node.whenFalse); return; }
    if (ts.isBinaryExpression(node)) {
      const op = node.operatorToken.kind;
      if (op === ts.SyntaxKind.AmpersandAmpersandToken) return read(node.right);
      if (
        op === ts.SyntaxKind.BarBarToken || op === ts.SyntaxKind.QuestionQuestionToken ||
        op === ts.SyntaxKind.PlusToken
      ) { read(node.left); read(node.right); return; }
      unread.add(text(node));
      return;
    }
    if (ts.isArrayLiteralExpression(node)) {
      for (const element of node.elements) read(ts.isSpreadElement(element) ? element.expression : element);
      return;
    }
    if (ts.isObjectLiteralExpression(node)) {
      for (const property of node.properties) {
        if (ts.isPropertyAssignment(property)) read(property.initializer);
        else unread.add(text(property));
      }
      return;
    }
    if (ts.isCallExpression(node)) {
      const callee = node.expression;
      // `[a, b].filter(Boolean).join(" ")`, `name.trim()`: the value is the receiver's.
      if (ts.isPropertyAccessExpression(callee)) return read(callee.expression);
      // A function of this module gives what it returns; any other helper is
      // taken to join its arguments.
      if (ts.isIdentifier(callee) && readName(callee.text, true)) return;
      node.arguments.forEach((arg) => read(ts.isSpreadElement(arg) ? arg.expression : arg));
      return;
    }
    if (ts.isElementAccessExpression(node)) return read(node.expression);
    if (ts.isIdentifier(node)) {
      if (node.text !== "undefined" && !readName(node.text, false)) unread.add(node.text);
      return;
    }
    if (
      node.kind === ts.SyntaxKind.NullKeyword || node.kind === ts.SyntaxKind.TrueKeyword ||
      node.kind === ts.SyntaxKind.FalseKeyword || ts.isNumericLiteral(node)
    ) return;
    unread.add(text(node));
  }

  const visit = (node: ts.Node) => {
    if (ts.isJsxOpeningElement(node) || ts.isJsxSelfClosingElement(node)) {
      const tag = ts.isIdentifier(node.tagName) ? node.tagName.text : "";
      if (tag === "Button" || tag === "RouterLink") {
        // A later attribute wins, so a spread hides the class only after it.
        let named = false;
        for (const attribute of node.attributes.properties) {
          if (ts.isJsxSpreadAttribute(attribute)) {
            if (!named) unread.add(`...${text(attribute.expression)}`);
          } else if (ts.isIdentifier(attribute.name) && attribute.name.text === "className") {
            named = true;
            const value = attribute.initializer;
            read(value && ts.isJsxExpression(value) ? value.expression : value);
          }
        }
      }
    }
    ts.forEachChild(node, visit);
  };
  visit(sf);
  return { classes: [...classes], unread: [...unread] };
}

/** A selector's subject is a button no class of its own names: the `button`
 *  tag, or the primitive's own `.ui-btn` classes. `:not(.ui-btn)` says the
 *  rule is for other buttons. */
function subjectIsAnyButton(selector: string): boolean {
  const compounds = selector.split(/\s*[\s>+~]\s*(?![^(]*\))/);
  if (/:not\([^)]*\.ui-btn/.test(compounds[compounds.length - 1])) return false;
  const subject = subjectOf(selector);
  const classes = classesIn(subject);
  if (classes.some((name) => /^ui-btn(?:-|$)/.test(name))) return true;
  return classes.length === 0 && /(?:^|[\s,(])button(?![\w-])/.test(subject);
}

/** What repaints or resizes a `Button` or `RouterLink` from outside `src/ui/`,
 *  in three kinds of name:
 *   - `sheet :: selector`: a rule that declares paint or size and whose subject
 *     carries a class a module hands a button, or (in a sheet outside `ui/`)
 *     is the `button` tag alone or a `.ui-btn` class;
 *   - `module :: .class`: a module that hands a button a class such a rule paints;
 *   - `module :: className={...}`: a class the reading cannot follow. */
export function buttonRepaints(modules: readonly Source[], sheets: readonly Source[]): Map<string, string[]> {
  const found = new Map<string, string[]>();
  const wearers = new Map<string, string[]>();
  for (const [rel, text] of modules) {
    if (rel.startsWith("ui/")) continue;
    const { classes, unread } = classesOnButtons(text);
    for (const name of classes) {
      if (!name.startsWith("ui-")) wearers.set(name, [...(wearers.get(name) ?? []), rel]);
    }
    for (const part of unread) found.set(`${rel} :: className={${part}}`, [rel]);
  }
  const paintedBy = new Map<string, string[]>();
  for (const [rel, text] of sheets) {
    for (const rule of rules(text)) {
      const painted = [...rule.decls.keys()].filter((p) => BUTTON_PAINT.test(p));
      if (!painted.length) continue;
      const where = `${rel}:${rule.line} ${painted.join(", ")}`;
      for (const selector of rule.selectors) {
        const worn = classesIn(subjectOf(selector)).filter((name) => wearers.has(name));
        if (!worn.length && (rel.startsWith("ui/") || !subjectIsAnyButton(selector))) continue;
        addName(found, `${rel} :: ${selector}`, [where]);
        for (const name of worn) paintedBy.set(name, [...new Set([...(paintedBy.get(name) ?? []), where])]);
      }
    }
  }
  for (const [name, where] of paintedBy) {
    for (const rel of wearers.get(name)!) found.set(`${rel} :: .${name}`, where);
  }
  return found;
}

/* ---- Frozen name lists -------------------------------------------------- */

/** Names found and not listed, and names listed and no longer found. */
export function compareNames(list: readonly string[], found: ReadonlyMap<string, unknown>) {
  return {
    added: [...found.keys()].filter((name) => !list.includes(name)).sort(),
    stale: list.filter((name) => !found.has(name)),
  };
}
