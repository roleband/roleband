import { useEffect, useRef, useState } from "react";
import type { SystemStatus } from "../../api";
import { useSyncStatus } from "../../context/SyncState";
import {
  lightCorner,
  lightMenuAria,
  lightPlays,
  lightStill,
  lightTitle,
} from "../../copy/gen/light";
import { usePrefersReducedMotion } from "../../hooks/reducedMotion";
import { chooseTopBarLight, TOP_BAR_LIGHT, useTopBarLight, type TopBarLightChoice } from "../../hooks/topBarLight";
import { Menu, MenuItem } from "../../ui/Menu";
import { BEHIND_COVER } from "../../ui/Overlay";
import { useLightOnPage } from "../../ui/lightOnPage";
import { FRAME, REACH, type Place, type Room } from "./moves";
import { Performer, type Mood, type Waits } from "./performer";
import "./TopBarLight.css";

/* The light out of his corner: he jumps over the window's top edge into the free part of the top bar,
 * and plays there. The bar never learns of it. He is drawn on a layer of his own that takes no
 * press but on his body, and stays between the page's title and the bar's controls. While he is out
 * his corner is empty; while something covers the bar he is in it. */

/** Less than this for his middle to move in, and he stays in his corner. */
const ROOM_MIN = 48;

const WORDS: Record<TopBarLightChoice, () => string> = { plays: lightPlays, still: lightStill, corner: lightCorner };

/** What the scan says of him, or null while nothing is known. What needs the person outranks a scan
 *  that runs, and that outranks what waits, as in the Mac's menu bar. */
export function moodOf(status: SystemStatus | null, syncing: boolean): Mood | null {
  if (!status) return null;
  const hold = status.launcher?.status.hold;
  if (hold?.kind === "attention") return "needs";
  if (syncing || status.running) return "works";
  if (hold || status.scheduler.held_all || status.jobs?.some((job) => job.key === "scan" && job.reason)) return "waits";
  return "free";
}

export default function TopBarLight({ corner, free, waits }: {
  /** The mark in the rail, his place while he is still. */
  corner: HTMLElement | null;
  /** The bar's empty stretch, between its title and its controls. */
  free: HTMLElement | null;
  waits?: Waits;
}) {
  const { status, syncing } = useSyncStatus();
  const choice = useTopBarLight();
  const reduced = usePrefersReducedMotion();
  const onPage = useLightOnPage();
  const mood = moodOf(status, syncing);
  const layer = useRef<HTMLDivElement>(null);
  const figure = useRef<HTMLDivElement>(null);
  const performer = useRef<Performer | null>(null);
  const [covered, setCovered] = useState(false);
  const [body, setBody] = useState<HTMLElement | null>(null);
  const [menu, setMenu] = useState<HTMLElement | null>(null);
  const asked = useRef(false);

  // Under a cover the bar is inert and out of sight, and so is he (ui/Overlay, BEHIND_COVER).
  useEffect(() => {
    const node = layer.current!;
    const read = () => setCovered(node.hasAttribute("inert"));
    const watch = new MutationObserver(read);
    watch.observe(node, { attributes: true, attributeFilter: ["inert"] });
    return () => watch.disconnect();
  }, []);

  const goes = !reduced && !onPage && choice !== "corner" && mood !== null;
  const away = !corner || !free || covered;
  useEffect(() => {
    if (away) return;
    const one = new Performer((step) => {
      corner.toggleAttribute("data-away", step !== null);
      const node = figure.current;
      if (!node) return;
      node.hidden = step === null;
      if (!step) return;
      node.style.setProperty("--light-frame", String(step.frame));
      node.style.transform = `translate(${step.x - FRAME.middle}px, ${step.y - FRAME.ground}px)`;
    }, waits);
    performer.current = one;
    const follow = () => one.hold("hidden", document.visibilityState === "hidden");
    follow();
    document.addEventListener("visibilitychange", follow);
    return () => {
      document.removeEventListener("visibilitychange", follow);
      performer.current = null;
      one.stop();
    };
  }, [away, corner, free, waits]);

  useEffect(() => {
    if (away) return;
    const place = () => {
      const from = corner.getBoundingClientRect();
      const gap = free.getBoundingClientRect();
      const bar = free.parentElement!.getBoundingClientRect();
      const room: Room = { left: Math.ceil(gap.left) + REACH.left, right: Math.floor(gap.right) - REACH.right, floor: Math.round(bar.bottom) - 3 };
      const home: Place = { x: Math.round(from.left) + FRAME.middle, y: Math.round(from.top) + FRAME.ground };
      // A rail that is not drawn (a phone's) has no corner to leave.
      const fits = from.width > 0 && room.right - room.left >= ROOM_MIN;
      performer.current?.set({ corner: home, room: goes && fits ? room : null, mood: mood ?? "free", still: choice === "still" }, asked.current);
      asked.current = false;
    };
    place();
    const watch = new ResizeObserver(place);
    watch.observe(free);
    watch.observe(corner);
    window.addEventListener("resize", place);
    return () => {
      watch.disconnect();
      window.removeEventListener("resize", place);
    };
  }, [away, corner, free, waits, goes, mood, choice]);

  useEffect(() => performer.current?.hold("menu", menu !== null), [menu]);

  // On his body in the bar and on the mark in his corner alike.
  useEffect(() => {
    const open = (event: MouseEvent) => {
      event.preventDefault();
      setMenu(event.currentTarget as HTMLElement);
    };
    const touch = () => performer.current?.touch();
    corner?.addEventListener("contextmenu", open);
    body?.addEventListener("contextmenu", open);
    body?.addEventListener("click", touch);
    return () => {
      corner?.removeEventListener("contextmenu", open);
      body?.removeEventListener("contextmenu", open);
      body?.removeEventListener("click", touch);
    };
  }, [corner, body]);

  const choose = (next: TopBarLightChoice) => {
    asked.current = true;
    void chooseTopBarLight(next);
    setMenu(null);
  };

  return (
    <>
      <div ref={layer} className="top-bar-light" {...{ [BEHIND_COVER]: "" }}>
        <div ref={figure} className="top-bar-light-figure" aria-hidden="true" hidden>
          <span ref={setBody} className="top-bar-light-body" title={lightTitle()} />
        </div>
      </div>
      <Menu isOpen={menu !== null} onClose={() => setMenu(null)} anchor={menu} label={lightMenuAria()} align="start">
        {/* What he does now is on screen, so the menu holds only the other two. */}
        {TOP_BAR_LIGHT.filter((one) => one !== choice).map((one) => (
          <MenuItem key={one} onSelect={() => choose(one)}>{WORDS[one]()}</MenuItem>
        ))}
      </Menu>
    </>
  );
}
