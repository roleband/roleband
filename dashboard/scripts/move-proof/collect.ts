/* What the capture reads from a page. `settle` and `collectStyles` run inside
   the page (`page.evaluate` sends their source), so each is self-contained:
   no imports, no closures over this module. */

export interface CapturedElement {
  key: string;
  tag: string;
  /** Every computed longhand whose value differs from the tag's default. */
  props: Record<string, string>;
}

export interface Capture {
  /** Per tag, the computed longhands of a bare element in an unstyled
   *  document: what a property not listed on an element is. */
  defaults: Record<string, Record<string, string>>;
  elements: CapturedElement[];
}

/** Brings every running animation and transition to a fixed frame: a finite
 *  one to its end, an endless one (a spinner) to its start, so two captures
 *  of the same screen read the same values. */
export function settle(): void {
  for (const animation of document.getAnimations()) {
    const timing = animation.effect?.getComputedTiming();
    if (timing && timing.endTime !== Infinity) animation.finish();
    else {
      animation.pause();
      animation.currentTime = 0;
    }
  }
  (document.activeElement as HTMLElement | null)?.blur?.();
}

/** Every element under `<html>`, keyed by its place in the tree (tag and index
 *  among siblings of the same tag, with its test id and role when it has
 *  them; never a class name, since classes are what a move changes), with its
 *  computed style, its box, and its `::before` and `::after` when they draw. */
export function collectStyles(): Capture {
  const SKIP = new Set(["script", "style", "link", "meta", "title", "head", "noscript", "template"]);
  const SVG = "http://www.w3.org/2000/svg";
  const tagOf = (element: Element) =>
    element.namespaceURI === SVG ? `svg:${element.localName}` : element.localName;

  const read = (style: CSSStyleDeclaration): Record<string, string> => {
    const out: Record<string, string> = {};
    for (let i = 0; i < style.length; i += 1) {
      const name = style.item(i);
      if (name.startsWith("--")) continue;
      out[name] = style.getPropertyValue(name);
    }
    return out;
  };

  const keyOf = (element: Element, parentKey: string): string => {
    let index = 0;
    for (let sibling = element.previousElementSibling; sibling; sibling = sibling.previousElementSibling) {
      if (sibling.localName === element.localName) index += 1;
    }
    let segment = `${element.localName}:${index}`;
    const testId = element.getAttribute("data-testid");
    const role = element.getAttribute("role");
    if (testId) segment += `[testid=${testId}]`;
    if (role) segment += `[role=${role}]`;
    return parentKey ? `${parentKey} > ${segment}` : segment;
  };

  const box = (element: Element) => {
    const r = element.getBoundingClientRect();
    const n = (v: number) => String(Math.round(v * 100) / 100);
    return `${n(r.x)} ${n(r.y)} ${n(r.width)} ${n(r.height)}`;
  };

  // Read everything before the probe frame below joins the document: an extra
  // element under <body> could change what `:last-child` and its kin match.
  const raw: Array<{ key: string; tag: string; props: Record<string, string> }> = [];
  const visit = (element: Element, parentKey: string) => {
    if (SKIP.has(element.localName)) return;
    const key = keyOf(element, parentKey);
    raw.push({ key, tag: tagOf(element), props: { "@box": box(element), ...read(getComputedStyle(element)) } });
    for (const pseudo of ["::before", "::after"] as const) {
      const style = getComputedStyle(element, pseudo);
      const content = style.getPropertyValue("content");
      if (content === "none" || content === "normal") continue;
      raw.push({ key: `${key}${pseudo}`, tag: tagOf(element), props: read(style) });
    }
    for (const child of element.children) visit(child, key);
  };
  visit(document.documentElement, "");

  const probe = document.createElement("iframe");
  probe.style.cssText = "position:absolute;width:0;height:0;border:0;visibility:hidden";
  document.documentElement.append(probe);
  const blank = probe.contentDocument!;
  const svgRoot = blank.createElementNS(SVG, "svg");
  blank.body.append(svgRoot);
  const defaults: Record<string, Record<string, string>> = {};
  for (const { tag } of raw) {
    if (defaults[tag]) continue;
    const svg = tag.startsWith("svg:");
    const name = svg ? tag.slice(4) : tag;
    const bare = svg ? blank.createElementNS(SVG, name) : blank.createElement(name);
    (svg && name !== "svg" ? svgRoot : blank.body).append(bare);
    defaults[tag] = read(probe.contentWindow!.getComputedStyle(bare));
    bare.remove();
  }
  probe.remove();

  const elements: CapturedElement[] = raw.map(({ key, tag, props }) => {
    const base = defaults[tag];
    const kept: Record<string, string> = {};
    for (const [name, value] of Object.entries(props)) if (base[name] !== value) kept[name] = value;
    return { key, tag, props: kept };
  });
  return { defaults, elements };
}
