import { type RefObject, useEffect, useRef } from "react";
import { useLocation } from "react-router-dom";
import { prefersReducedMotion } from "../hooks/reducedMotion";

/** The places a link inside the app sends the person to do one thing, named
 *  by the link's hash. The screen that holds each place lands on it. */
export const LANDINGS = {
  /** Settings › AI: the Assistant apps card, to connect an app. */
  assistantApps: "assistant-apps",
  /** Settings › AI: the Assistant apps card, to choose what apps may do. */
  assistantAccess: "assistant-access",
  /** Settings › Followed companies: Add more companies, at the register's end. */
  addCompanies: "add-companies",
  /** Settings › Plugins: the Stock prices card, to add its key. */
  stockPrices: "stock-prices",
} as const;

export type Landing = (typeof LANDINGS)[keyof typeof LANDINGS];

/** A screen's path with the place a link lands on. */
export function landingPath(path: string, landing: Landing): string {
  return `${path}#${landing}`;
}

/** The arrivals that have landed, by the router's location: one object per
 *  navigation, the same for every component under it. Kept outside the
 *  component, so a screen that remounts its section after the landing (a load
 *  above it swaps a skeleton for content) does not land a second time. */
const landedAt = new WeakMap<object, Set<Landing>>();

/** Lands a link on its place: when the address names `landing`, the section
 *  scrolls to the top of its screen and the control the person came for takes
 *  focus, so a person who followed the link sees what it promised and the
 *  keyboard starts there. Once per arrival: a re-render, a remount, or the
 *  person scrolling away never pulls the page back.
 *
 *  `ready` holds the landing until the section shows what it lands on (a
 *  control a load still disables cannot take focus). `action` names that
 *  control; without one, the section's heading takes focus. */
export function useLanding(
  landing: Landing,
  section: RefObject<HTMLElement | null>,
  action: () => HTMLElement | null | undefined,
  ready = true,
): void {
  const location = useLocation();
  const pick = useRef(action);
  pick.current = action;

  useEffect(() => {
    const landed = landedAt.get(location) ?? new Set<Landing>();
    if (!ready || location.hash !== `#${landing}` || landed.has(landing)) return;
    const place = section.current;
    if (!place) return;
    landed.add(landing);
    landedAt.set(location, landed);
    const behavior: ScrollBehavior = prefersReducedMotion() ? "auto" : "smooth";
    place.scrollIntoView?.({ block: "start", behavior });
    const target = pick.current() ?? place.querySelector<HTMLElement>("h2, h3");
    if (target) {
      if (!target.matches("a[href], button, input, select, textarea, [tabindex]")) target.tabIndex = -1;
      // `focusVisible` shows the ring a link followed by a click would otherwise
      // leave off, where the browser takes the option; the scroll is the one above.
      target.focus({ preventScroll: true, focusVisible: true } as FocusOptions);
    }
    const hold = holdInPlace(place, behavior);
    return () => {
      // Torn down before the screen settled and before the person moved
      // (React's development double run, or a remount while loading): the
      // arrival is not over, so the next run lands again.
      if (hold.holding()) landed.delete(landing);
      hold.end();
    };
  }, [ready, location, landing, section]);
}

/** How long a landed place is kept at the top while the screen settles. */
const SETTLE_MS = 2000;

/** Keeps a landed place at the top while what stands above it finishes
 *  loading: a card above that grows after the scroll would push the place
 *  down the screen. Ends at the person's first scroll, click or key, so a
 *  screen they have started to read is never moved under them. */
function holdInPlace(place: HTMLElement, behavior: ScrollBehavior): { end: () => void; holding: () => boolean } {
  const scroller = scrollerOf(place);
  if (!scroller || typeof ResizeObserver === "undefined") return { end: () => {}, holding: () => false };
  let holding = true;
  // The same scroll as the landing's: a newer smooth scroll takes over the one
  // in flight and heads for the place's new spot, where an instant jump during
  // the animation would be overtaken by it in some engines.
  const watch = new ResizeObserver(() => place.scrollIntoView({ block: "start", behavior }));
  for (const child of Array.from(scroller.children)) watch.observe(child);
  const inputs = ["wheel", "touchstart", "pointerdown", "keydown"] as const;
  const end = () => {
    holding = false;
    watch.disconnect();
    window.clearTimeout(timer);
    for (const input of inputs) scroller.removeEventListener(input, moved, true);
  };
  // The person's input also stops the landing's smooth scroll where it stands:
  // an input that scrolls nothing (a key at the screen's top) leaves the
  // browser's animation running, which would carry the screen away from them.
  const moved = () => {
    if (holding) scroller.scrollTo({ top: scroller.scrollTop, behavior: "instant" });
    end();
  };
  for (const input of inputs) scroller.addEventListener(input, moved, { capture: true, passive: true });
  const timer = window.setTimeout(end, SETTLE_MS);
  return { end, holding: () => holding };
}

/** The element that scrolls `el`: a screen scrolls its own `main`, never the window. */
function scrollerOf(el: HTMLElement): HTMLElement | null {
  for (let node = el.parentElement; node; node = node.parentElement) {
    const { overflowY } = getComputedStyle(node);
    if (overflowY === "auto" || overflowY === "scroll") return node;
  }
  return null;
}

/** The links that land, one per place. */
export const ASSISTANT_APPS_PATH = landingPath("/settings/intelligence", LANDINGS.assistantApps);
/** The search parameter that names the one app a link to Assistant apps is about. */
export const ASSISTANT_APP_PARAM = "app";
/** Assistant apps, landing on one app's button: a note about that app's connection. */
export function assistantAppPath(app: string): string {
  return landingPath(`/settings/intelligence?${new URLSearchParams({ [ASSISTANT_APP_PARAM]: app })}`, LANDINGS.assistantApps);
}
export const ASSISTANT_ACCESS_PATH = landingPath("/settings/intelligence", LANDINGS.assistantAccess);
export const ADD_COMPANIES_PATH = landingPath("/settings/companies", LANDINGS.addCompanies);
export const STOCK_PRICES_PATH = landingPath("/settings/plugins", LANDINGS.stockPrices);
