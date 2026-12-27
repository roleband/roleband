import { useLayoutEffect, useRef } from "react";
import { usePrefersReducedMotion } from "../../hooks/reducedMotion";
import { lightOnPage } from "../../ui/lightOnPage";
import { drawSmallLight, type Place } from "../../ui/smallLight";
import { FieldWalk, LANTERN, type FieldMood } from "./fieldWalk";
import "../../ui/smallLight.css";
import "./fieldLight.css";

/* The light on an onboarding's field of dots (AssistantInvite, DotField). He stands with his lantern
 * at one dot, and the dots around it shine. Before setup begins he goes where the person points in
 * the field. While roles are read his lantern is at the one being read, and for a pick a sealed
 * letter flies from it to the card. He is decoration: the figure, the caption and the status line
 * say the same. */

const COLUMNS = 20;
const DOT = 6;
/** How many steps a letter's flight takes, how long each, and how high it goes. */
const FLIGHT = { steps: 20, ms: 55, rise: 34 };
const LETTER = { width: 17, height: 12 };

/** The middle of a dot, in the pixels of a field this wide. */
function dotAt(index: number, width: number, height: number, rows: number): Place {
  const across = (width - DOT) / (COLUMNS - 1);
  const down = rows > 1 ? (height - DOT) / (rows - 1) : 0;
  return { x: DOT / 2 + (index % COLUMNS) * across, y: DOT / 2 + Math.floor(index / COLUMNS) * down };
}

/** `dot`: where his lantern belongs. `answered`: how much of the answers is saved. `picks`: how many
 *  the run has, when that is known; each new one sends a letter to `card`, whose mark swells as it
 *  lands. */
export function FieldLight({ mood, dot, rows, answered, picks, card }: {
  mood: FieldMood;
  dot: number;
  rows: number;
  answered: number;
  picks?: number;
  card?: React.RefObject<HTMLElement | null>;
}) {
  const layer = useRef<HTMLDivElement>(null);
  const figure = useRef<HTMLSpanElement>(null);
  const letter = useRef<HTMLSpanElement>(null);
  const walk = useRef<FieldWalk | null>(null);
  const led = useRef<Place | null>(null);
  const reduced = usePrefersReducedMotion();
  useLayoutEffect(lightOnPage, []);

  // Begun anew when reduced motion is turned on or off, which ends a flight under way.
  useLayoutEffect(() => {
    const node = layer.current!;
    const paper = letter.current!;
    let flight: number | undefined;
    let landing: Animation | undefined;
    const fly = (from: Place) => {
      const mark = card?.current?.querySelector<HTMLElement>(".invite-glow");
      if (!mark) return;
      const here = node.getBoundingClientRect();
      const there = mark.getBoundingClientRect();
      const to = { x: there.left + there.width / 2 - here.left, y: there.top + there.height / 2 - here.top };
      let n = 0;
      window.clearTimeout(flight);
      const step = () => {
        const share = n / FLIGHT.steps;
        const x = from.x + (to.x - from.x) * share - LETTER.width / 2;
        const y = from.y + (to.y - from.y) * share - Math.sin(share * Math.PI) * FLIGHT.rise - LETTER.height / 2;
        paper.hidden = n > FLIGHT.steps;
        paper.style.transform = `translate(${Math.round(x)}px, ${Math.round(y)}px)`;
        if (n++ > FLIGHT.steps) {
          landing = mark.animate?.([{ transform: "scale(1)" }, { transform: "scale(2.2)" }, { transform: "scale(1)" }], { duration: 480, easing: "ease-out" });
          return;
        }
        flight = window.setTimeout(step, FLIGHT.ms);
      };
      step();
    };
    const one = new FieldWalk((step, burns) => {
      drawSmallLight(figure.current, step);
      node.toggleAttribute("data-dark", !burns);
      node.style.setProperty("--lantern-x", `${step.x + LANTERN.x}px`);
      node.style.setProperty("--lantern-y", `${step.y + LANTERN.y}px`);
    }, fly);
    walk.current = one;
    const follow = () => one.hide(document.visibilityState === "hidden");
    follow();
    document.addEventListener("visibilitychange", follow);
    return () => {
      document.removeEventListener("visibilitychange", follow);
      window.clearTimeout(flight);
      landing?.cancel();
      paper.hidden = true;
      one.stop();
      walk.current = null;
    };
  }, [card, reduced]);

  useLayoutEffect(() => {
    const node = layer.current!;
    const place = () => {
      const { offsetWidth: width, offsetHeight: height } = node;
      const lantern = (mood === "waits" ? led.current : null) ?? dotAt(dot, width, height, rows);
      walk.current?.set({ mood, lantern, answered, picks, still: reduced });
    };
    if (mood !== "waits") led.current = null;
    place();
    const watch = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(place);
    watch?.observe(node);
    // Led by the pointer only while nothing goes on: at work he is where the work is.
    const field = node.parentElement;
    const lead = (event: PointerEvent) => {
      const box = node.getBoundingClientRect();
      const inside = (value: number, most: number) => Math.max(0, Math.min(most, value));
      led.current = { x: inside(event.clientX - box.left, box.width), y: inside(event.clientY - box.top, box.height) };
      place();
    };
    const leads = mood === "waits" && !reduced;
    if (leads) field?.addEventListener("pointermove", lead);
    return () => {
      watch?.disconnect();
      if (leads) field?.removeEventListener("pointermove", lead);
    };
  }, [mood, dot, rows, answered, picks, reduced]);

  return (
    <div ref={layer} className="field-light" aria-hidden="true">
      <div className="field-light-dots" />
      <span ref={figure} className="ui-small-light" />
      <span ref={letter} className="field-light-letter" hidden />
    </div>
  );
}
