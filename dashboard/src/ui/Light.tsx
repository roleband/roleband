import { useLayoutEffect, useRef } from "react";
import { usePrefersReducedMotion } from "../hooks/reducedMotion";
import { lightOnPage } from "./lightOnPage";
import type { LightScene, LightStep } from "./lightScenes";
import "./Light.css";

/* The light with his lantern, drawn from the sheet every app plays. He is decoration, hidden from
 * readers: the words beside him say the same.
 *
 * A step is painted straight onto the element, ten a second at most, so nothing around him renders
 * again. He holds still in a hidden tab, and shows one picture under reduced motion. */
export function Light({ scene }: { scene: LightScene }) {
  const figure = useRef<HTMLSpanElement>(null);
  const column = useRef(0);
  const reduced = usePrefersReducedMotion();
  useLayoutEffect(lightOnPage, []);

  useLayoutEffect(() => {
    const paint = (step: LightStep) => {
      column.current = step.column;
      figure.current?.style.setProperty("--light-frame", String(step.frame));
      figure.current?.style.setProperty("--light-column", String(step.column));
    };
    const { opening, rest, still } = scene(column.current);
    if (reduced) {
      paint(still);
      return;
    }
    const steps = [...opening, ...rest];
    let at = 0;
    let timer: number | undefined;
    const play = () => {
      paint(steps[at]);
      // The last picture of a rest that does not go round stays, with no timer behind it.
      if (at === steps.length - 1 && rest.length === 1) return;
      timer = window.setTimeout(() => {
        at = at + 1 < steps.length ? at + 1 : opening.length;
        play();
      }, steps[at].ms);
    };
    const follow = () => {
      window.clearTimeout(timer);
      if (document.visibilityState !== "hidden") play();
    };
    paint(steps[0]);
    follow();
    document.addEventListener("visibilitychange", follow);
    return () => {
      window.clearTimeout(timer);
      document.removeEventListener("visibilitychange", follow);
    };
  }, [scene, reduced]);

  return <span className="ui-light" aria-hidden="true"><span ref={figure} className="ui-light-figure" /></span>;
}
