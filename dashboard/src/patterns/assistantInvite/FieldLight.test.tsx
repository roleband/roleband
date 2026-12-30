import { act, render } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { LANTERN } from "./fieldWalk";
import { FieldLight } from "./FieldLight";
import { FRAME } from "../../ui/smallLight";

/* jsdom lays nothing out, so the field's size and its one dot's place are given here. */

const DOT = { left: 173, top: 0, size: 6 };
/** Mounted before its styles apply, the layer is a plain block: as wide as the page and of no height. */
const UNSTYLED = { width: 362, height: 0 };
const STYLED = { width: 188, height: 134 };
let field = UNSTYLED;
let watching: { node: Element; tell: () => void }[] = [];
/** The browser's word that the light's layer changed size, to whoever watches it at that moment. */
const resized = () => watching.filter(({ node }) => node.matches(".field-light")).forEach(({ tell }) => tell());

beforeEach(() => {
  vi.useFakeTimers();
  field = UNSTYLED;
  watching = [];
  vi.stubGlobal("ResizeObserver", class {
    constructor(private readonly tell: () => void) {}
    observe(node: Element) { watching.push({ node, tell: this.tell }); }
    disconnect() { watching = watching.filter(({ tell }) => tell !== this.tell); }
  });
  const measured = (name: string, of: (node: HTMLElement) => number) =>
    vi.spyOn(HTMLElement.prototype, name as "offsetWidth", "get").mockImplementation(function (this: HTMLElement) { return of(this); });
  const isDot = (node: HTMLElement) => node.tagName === "I" && field.height > 0;
  measured("offsetWidth", (node) => (isDot(node) ? DOT.size : field.width));
  measured("offsetHeight", (node) => (isDot(node) ? DOT.size : field.height));
  measured("offsetLeft", (node) => (isDot(node) ? DOT.left : 0));
  measured("offsetTop", (node) => (isDot(node) ? DOT.top : 0));
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

function open() {
  const { container } = render(
    <div>
      <div className="invite-dots"><i /></div>
      <FieldLight mood="reads" dot={0} answered={0} picks={0} />
    </div>,
  );
  return () => container.querySelector<HTMLElement>(".ui-small-light")!.style.transform;
}

const AT_THE_DOT = `translate(${DOT.left + DOT.size / 2 - LANTERN.x - FRAME.middle}px, ${DOT.top + DOT.size / 2 - LANTERN.y - FRAME.ground}px)`;

it("stands at the dot from the first, on a field that has its size", () => {
  field = STYLED;
  expect(open()()).toBe(AT_THE_DOT);
});

it("stands nowhere on a field whose styles are not in, and at the dot, with no walk there, once they are", () => {
  const place = open();
  // An observer tells of the size it begins with, too.
  act(resized);
  vi.advanceTimersByTime(1_500);
  expect(place()).toBe("");
  field = STYLED;
  act(resized);
  expect(place()).toBe(AT_THE_DOT);
});
