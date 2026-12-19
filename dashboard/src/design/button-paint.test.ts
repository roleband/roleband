import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { SRC, buttonRepaints, classesOnButtons, compareNames, components, stylesheets } from "./recipes";

/* A screen places a Button; it does not repaint or resize it.
 *
 * `Button` and `RouterLink` pass any `className` through. Paint and size are
 * colour, ground, border or corner, shadow, type size, weight, leading or
 * tracking, height or padding. Placement and reveal stay open and are never
 * listed: margins, width, flex and grid placement, position, `opacity` and
 * `visibility`, the same line `primitive-states.test.ts` draws for a
 * primitive's states.
 *
 * A button here is `Button`, `RouterLink`, and any other tag the scan can see
 * wearing the primitive's own vocabulary: `ui-btn` with a variant or a size.
 * A tag that cannot be either primitive (an anchor that leaves the app, a
 * `JobLinkRow`) asks `buttonClasses()` for that look; spelling it out by hand
 * takes the paint without the component that owns its states, so it is a name
 * of its own. The modifier classes (`ui-btn-strong`, `ui-btn-quiet`,
 * `ui-btn-bar`, `ui-btn-bare`, `ui-btn-tile`, `ui-btn-tick`, `ui-btn-square`) are separate
 * recipes with their own sheets in `ui/` and are not the vocabulary.
 *
 * Four kinds of name are in scope, and each is frozen in
 * `button-paint-names.json`, exact match both ways:
 *   - `sheet :: selector`, a rule that declares paint or size on a button:
 *     its subject carries a class a module outside `src/ui/` hands a button,
 *     or, in a sheet outside `ui/`, is the `button` tag with no class of its
 *     own or one of the primitive's `.ui-btn` classes, which is how a parent
 *     repaints the buttons inside it. A second rule under a listed selector is
 *     `sheet :: selector #2`;
 *   - `module :: .class`, a module that hands a button a class such a rule
 *     paints, so a listed class is not free for the next button to wear;
 *   - `module :: className={...}`, a class value the scan cannot follow into
 *     its strings (a prop, an import, a name built at run time), so a class
 *     cannot reach a button unseen;
 *   - `module :: <tag class="...">`, a tag that is neither primitive wearing
 *     the vocabulary written out by hand.
 * A name that is not on the list fails, and a listed name that is no longer
 * found fails until its line is deleted. The list holds names, never a count,
 * because a count lets a new one in whenever an old one leaves in the same
 * change. Being on the list is an inventory entry, not an endorsement.
 */

const LIST = "design/button-paint-names.json";

describe("a screen does not repaint or resize a Button", () => {
  const list: string[] = JSON.parse(readFileSync(join(SRC, LIST), "utf8"));
  const found = buttonRepaints(components(), stylesheets());
  const { added, stale } = compareNames(list, found);

  it("keeps its list sorted and unique, so a diff reads as a diff", () => {
    expect(list).toEqual([...new Set(list)].sort());
  });

  it("finds no new repaint or resize of a Button or RouterLink", () => {
    expect(
      added,
      `These set the paint or size of a <Button> or <RouterLink> from outside ` +
        `src/ui/, or hand one a class the scan cannot read:\n  ` +
        added.map((name) => `${name}  (${found.get(name)!.join("; ")})`).join("\n  ") +
        `\nAdd a variant to ui/Button with its whole state set, or use an existing ` +
        `variant or modifier (docs/ui.md, "Button"). A tag that can be neither ` +
        `ui/Button nor ui/RouterLink takes its classes from buttonClasses() in ` +
        `ui/Button, never spelled out by hand. A class on a button may place ` +
        `it (margin, width, flex, grid, position) or reveal it (opacity, ` +
        `visibility). Write a button's class where the scan can read it: a ` +
        `literal, or a constant, table or function of the same module. None of ` +
        `this is a reason to add the name to ${LIST}.`,
    ).toEqual([]);
  });

  it("drops a listed name once it is no longer found", () => {
    expect(
      stale,
      `These entries in ${LIST} no longer name a repaint of a Button. Delete ` +
        `them in this change, so the slot cannot be filled again without ` +
        `notice:\n  ${stale.join("\n  ")}`,
    ).toEqual([]);
  });
});

describe("the button scan can see a repaint", () => {
  const screen = `
    export function Probe({ open }: { open: boolean }) {
      return (
        <div className="probe-row">
          <Button
            variant="link"
            onClick={() => open && go({ to: "x" })}
            className={\`probe-fold \${open ? "is-open" : ""}\`}
          >More</Button>
          <RouterLink to="/x" className="probe-place ui-btn-strong">Go</RouterLink>
          <Button className = "probe-spaced" variant="ghost">Wide</Button>
          <ButtonGroup className="probe-group" />
        </div>
      );
    }`;

  it("reads the literal classes handed to Button and RouterLink, and no other tag", () => {
    const { classes, unread } = classesOnButtons(screen);
    expect(classes.sort()).toEqual(["is-open", "probe-fold", "probe-place", "probe-spaced", "ui-btn-strong"]);
    expect(unread).toEqual([]);
  });

  const sheet = `
      .probe-fold { padding: 0; color: var(--app-text-muted); }
      .probe-row .probe-place { margin-inline-start: auto; width: 100%; opacity: 0; }
      .probe-row:hover .probe-place { opacity: 1; }
      .probe-fold:not(.probe-place) svg { color: var(--app-action); }`;
  const repaints = (css: string, tsx = screen, module = "features/probe/Probe.tsx") =>
    buttonRepaints([[module, tsx]], [["features/probe/probe.css", css]]);

  it("reports the rule that repaints and the module that wears it, and leaves placement and reveal alone", () => {
    const found = repaints(sheet);
    expect([...found.keys()]).toEqual([
      "features/probe/probe.css :: .probe-fold",
      "features/probe/Probe.tsx :: .probe-fold",
    ]);
    expect(found.get("features/probe/probe.css :: .probe-fold")).toEqual(["features/probe/probe.css:2 padding, color"]);
  });

  it("counts the font shorthand as a resize", () => {
    const found = repaints(".probe-spaced { font: var(--app-weight-ui) var(--app-type-title) / 1.2 var(--app-font-sans); }");
    expect(found.get("features/probe/probe.css :: .probe-spaced")).toEqual(["features/probe/probe.css:1 font"]);
  });

  it("does not read a class handed to a Button inside src/ui/, nor a ui- class in the primitive's own sheet", () => {
    expect(repaints(".probe-fold { padding: 0; }", screen, "ui/Probe.tsx").size).toBe(0);
    const own = buttonRepaints([["features/probe/Probe.tsx", screen]], [["ui/Button.css", ".ui-btn-strong { font-weight: 700; }"]]);
    expect(own.size).toBe(0);
  });

  it("names a repaint by its sheet, so a listed class is not free for another sheet to paint", () => {
    const first = buttonRepaints(
      [["features/probe/Probe.tsx", '<Button className="failed">Retry</Button>']],
      [["features/probe/probe.css", ".probe-actions .failed { color: var(--app-danger); }"]],
    );
    const second = buttonRepaints(
      [
        ["features/probe/Probe.tsx", '<Button className="failed">Retry</Button>'],
        ["features/other/Other.tsx", '<Button className={broken ? "failed" : ""}>Again</Button>'],
      ],
      [
        ["features/probe/probe.css", ".probe-actions .failed { color: var(--app-danger); }"],
        ["features/other/other.css", ".other-bar .failed { background: var(--app-danger); }"],
      ],
    );
    const fresh = [...second.keys()].filter((name) => !first.has(name));
    expect(fresh.sort()).toEqual([
      "features/other/Other.tsx :: .failed",
      "features/other/other.css :: .other-bar .failed",
    ]);
  });

  it("names a second rule under one selector, in the same sheet", () => {
    const twice = ".probe-fold { color: var(--app-text); }\n@media (min-width: 900px) { .probe-fold { padding: 0; } }";
    expect([...repaints(twice).keys()]).toEqual([
      "features/probe/probe.css :: .probe-fold",
      "features/probe/probe.css :: .probe-fold #2",
      "features/probe/Probe.tsx :: .probe-fold",
    ]);
  });

  it("reads a class through a constant, a table and a function of the module", () => {
    const indirect = `
      const FOLD = "probe-fold";
      const TONE = { calm: "probe-calm", loud: \`probe-loud \${FOLD}\` } as const;
      function placeClass(wide: boolean) {
        if (wide) return "probe-wide";
        return ["probe-place", wide && "probe-never"].filter(Boolean).join(" ");
      }
      const label = kind === "probe-compared" ? "a" : "b";
      export const Probe = ({ tone, wide }: Props) => (
        <>
          <Button className={FOLD}>A</Button>
          <Button className={cx(TONE[tone], placeClass(wide))}>B</Button>
          <Button className={\`probe-glued\${wide ? " probe-on" : ""}\`} aria-label={label}>C</Button>
        </>
      );`;
    const { classes, unread } = classesOnButtons(indirect);
    expect(classes.sort()).toEqual([
      "probe-calm", "probe-fold", "probe-glued", "probe-loud", "probe-never", "probe-on", "probe-place", "probe-wide",
    ]);
    expect(unread).toEqual([]);
    expect(repaints(".probe-row .probe-calm { color: var(--app-text); }", indirect).has(
      "features/probe/Probe.tsx :: .probe-calm",
    )).toBe(true);
  });

  it("reports a class it cannot follow: a prop, an import, a spread, a name built at run time", () => {
    const opaque = `
      import { sharedClass } from "./shared";
      export const Probe = ({ className, kind, ...rest }: Props) => (
        <>
          <Button className={className}>A</Button>
          <Button className={\`probe-fold \${sharedClass}\`}>B</Button>
          <Button className={\`probe-\${kind}\`}>C</Button>
          <Button {...rest}>D</Button>
          <Button {...rest} className="probe-fold">E</Button>
          <div className={className} {...rest} />
        </>
      );`;
    const { classes, unread } = classesOnButtons(opaque);
    expect(classes).toEqual(["probe-fold"]);
    expect(unread.sort()).toEqual(["...rest", "\`probe-\${kind}\`", "className", "kind", "sharedClass"]);
    expect([...repaints("", opaque).keys()].sort()).toEqual([
      "features/probe/Probe.tsx :: className={...rest}",
      "features/probe/Probe.tsx :: className={\`probe-\${kind}\`}",
      "features/probe/Probe.tsx :: className={className}",
      "features/probe/Probe.tsx :: className={kind}",
      "features/probe/Probe.tsx :: className={sharedClass}",
    ]);
  });

  it("reports a button repainted from a parent, by tag or by the primitive's class", () => {
    const fromParent = `
      .probe-bar button { color: var(--app-text); }
      .probe-bar > .ui-btn:hover { background: var(--app-surface-2); }
      .probe-bar .ui-btn-link { font-size: var(--app-type-meta); }
      .probe-bar :is(button, a) { border-radius: 0; }`;
    expect([...repaints(fromParent, "").keys()]).toEqual([
      "features/probe/probe.css :: .probe-bar button",
      "features/probe/probe.css :: .probe-bar > .ui-btn:hover",
      "features/probe/probe.css :: .probe-bar .ui-btn-link",
      "features/probe/probe.css :: .probe-bar :is(button, a)",
    ]);
  });

  it("reads a raw element wearing the primitive's vocabulary, and names it", () => {
    const raw = `
      export const Probe = () => (
        <>
          <a className="ui-btn ui-btn-primary ui-btn-md probe-apply" href={url} target="_blank">Apply</a>
          <button className="ui-btn ui-btn-icon ui-btn-sm" aria-label="Open" />
          <JobLinkRow className="ui-btn ui-btn-ghost ui-btn-sm" jobId={1} onOpen={open}>Details</JobLinkRow>
        </>
      );`;
    const { classes, painted } = classesOnButtons(raw);
    expect(classes).toContain("probe-apply");
    expect(painted).toEqual([
      '<a class="ui-btn ui-btn-md ui-btn-primary">',
      '<button class="ui-btn ui-btn-icon ui-btn-sm">',
      '<JobLinkRow class="ui-btn ui-btn-ghost ui-btn-sm">',
    ]);
    // The class it also wears comes under the paint rule, as a Button's would.
    expect([...repaints(".probe-row .probe-apply { padding: 0; }", raw).keys()]).toEqual([
      'features/probe/Probe.tsx :: <a class="ui-btn ui-btn-md ui-btn-primary">',
      'features/probe/Probe.tsx :: <button class="ui-btn ui-btn-icon ui-btn-sm">',
      'features/probe/Probe.tsx :: <JobLinkRow class="ui-btn ui-btn-ghost ui-btn-sm">',
      "features/probe/probe.css :: .probe-row .probe-apply",
      "features/probe/Probe.tsx :: .probe-apply",
    ]);
  });

  it("leaves a modifier recipe, a tag whose class value it cannot read, and every other tag alone", () => {
    const other = `
      export const Probe = ({ className, kind }: Props) => (
        <>
          <button className="ui-btn-quiet probe-aside" />
          <button className="ui-btn-tick app-upnext-tick" />
          <span className="ui-btn-tile-copy" />
          <a className="ui-btn" href={url}>Plain</a>
          <div className={className} />
          <div className={\`probe-\${kind}\`} />
        </>
      );`;
    const { classes, unread, painted } = classesOnButtons(other);
    expect(painted).toEqual([]);
    expect(classes).toEqual([]);
    expect(unread).toEqual([]);
  });

  it("reads buttonClasses() as the primitive handing over its look, not as a hand-written class", () => {
    const asked = `
      import { buttonClasses } from "../../ui/Button";
      export const Probe = ({ wide }: Props) => (
        <>
          <a className={buttonClasses("primary", "md", "probe-apply")} href={url}>Apply</a>
          <a className={buttonClasses("icon", "sm")} href={url} aria-label="Open" />
          <a className={buttonClasses(rank, "sm")} href={url}>Go</a>
        </>
      );`;
    const { classes, unread, painted } = classesOnButtons(asked);
    expect(painted).toEqual([]);
    expect(classes.sort()).toEqual(["probe-apply", "ui-btn", "ui-btn-icon", "ui-btn-md", "ui-btn-primary", "ui-btn-sm"]);
    // A variant the scan cannot read still has to be reported: the tag wears
    // the vocabulary, so its class value cannot reach it unseen.
    expect(unread).toEqual(["rank"]);
    expect([...repaints(".probe-row .probe-apply { color: var(--app-text); }", asked).keys()]).toEqual([
      "features/probe/Probe.tsx :: className={rank}",
      "features/probe/probe.css :: .probe-row .probe-apply",
      "features/probe/Probe.tsx :: .probe-apply",
    ]);
  });

  it("resolves a variant or size the module declares, so a same-module constant is not unread", () => {
    const named = `
      import { buttonClasses } from "../../ui/Button";
      const RANK = "primary" as const;
      const SIZE = wide ? "lg" : "md";
      export const Probe = () => (
        <>
          <a className={buttonClasses(RANK, SIZE, "probe-apply")} href={url}>Apply</a>
          <a className={buttonClasses(ROGUE, "sm")} href={url}>Go</a>
        </>
      );`;
    const { classes, unread, painted } = classesOnButtons(named);
    expect(classes.sort()).toEqual([
      "probe-apply", "ui-btn", "ui-btn-lg", "ui-btn-md", "ui-btn-primary", "ui-btn-sm",
    ]);
    // A name the module does not declare stays unread, as it does on a Button.
    expect(unread).toEqual(["ROGUE"]);
    expect(painted).toEqual([]);
  });

  it("reads the same constant for every tag, in either order", () => {
    const shared = (first: string, second: string) => `
      const LOOK = "ui-btn ui-btn-primary";
      export const Probe = () => (
        <>
          ${first}
          ${second}
        </>
      );`;
    const button = "<Button className={LOOK}>First</Button>";
    const anchor = "<a className={LOOK} href={url}>Second</a>";
    const named = ['<a class="ui-btn ui-btn-primary">'];
    expect(classesOnButtons(shared(button, anchor)).painted).toEqual(named);
    expect(classesOnButtons(shared(anchor, button)).painted).toEqual(named);
  });

  it("names the vocabulary a tag writes itself even when it also calls the recipe", () => {
    const both = `
      import { buttonClasses } from "../../ui/Button";
      export const Probe = () => (
        <a className={\`ui-btn ui-btn-primary \${buttonClasses("ghost", "sm")}\`} href={url}>Apply</a>
      );`;
    const { classes, painted } = classesOnButtons(both);
    expect(painted).toEqual(['<a class="ui-btn ui-btn-primary">']);
    expect(classes.sort()).toEqual(["ui-btn", "ui-btn-ghost", "ui-btn-primary", "ui-btn-sm"]);
  });

  it("reports a recipe call whose variant it cannot read, since the call hands over ui-btn itself", () => {
    const opaque = `
      import { buttonClasses } from "../../ui/Button";
      export const Probe = ({ variant, size }: Props) => (
        <a className={buttonClasses(variant, size)} href={url}>Go</a>
      );`;
    const { classes, unread, painted } = classesOnButtons(opaque);
    expect(classes).toEqual(["ui-btn"]);
    expect(unread.sort()).toEqual(["size", "variant"]);
    expect(painted).toEqual([]);
    expect([...repaints("", opaque).keys()].sort()).toEqual([
      "features/probe/Probe.tsx :: className={size}",
      "features/probe/Probe.tsx :: className={variant}",
    ]);
  });

  it("leaves a parent that only places its buttons, a button with a class of its own, and other elements", () => {
    const open = `
      .probe-bar button { margin-inline-start: auto; opacity: 0; }
      .probe-bar .ui-btn { width: 100%; }
      .probe-bar button.probe-chip { color: var(--app-text); }
      .probe-bar button:not(.ui-btn) { color: var(--app-text); }
      .probe-bar button svg { color: var(--app-action); }
      .probe-button, .probe-bar a { color: var(--app-text); }`;
    expect([...repaints(open, "").keys()]).toEqual([]);
  });
});
