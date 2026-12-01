import { useEffect, useRef, type RefObject } from "react";
import { prefersReducedMotion } from "../../hooks/reducedMotion";

/* What answers the posting's scroll, beside the text itself.
 *
 * - The role in the bar. Once the posting's heading has left the scroll box,
 *   the bar's middle carries the title, the company and the level, starting
 *   at the heading's own left edge so it reads as the heading risen into the
 *   bar. The bar's actions end on the text's right edge, so on a wide
 *   window they stay beside the text they act on.
 * - More like this. It stands open at the top of a posting and folds as the
 *   side column travels to its stop line, shut by the time the column is
 *   held. The pay copy grows later, so the column has made room for it before
 *   it grows: a column that grew first would outrun its room and be pushed up
 *   past its stop line, taking the copy with it.
 * - The pay panel's small copy. The panel leads the page; as its last part
 *   leaves, the copy grows at the top of the side column and its figure comes
 *   down from the panel's size.
 *
 * The fold and the copy follow the scroll, forward and back, so their state is
 * the scroll position's and nothing else's. A posting with its Posting and
 * Workspace tabs held under the bar names them (`under`): the panel has left
 * once it passes beneath them, and the column stops under them.
 *
 * All of it is written straight to the elements: a scroll frame renders
 * nothing. The one thing told to the screen is the moment More like this has
 * folded shut and the moment it starts to open (`onReading`): the person is
 * reading, or back at the top. The fold follows the scroll only while
 * `followFold` holds; the person's own choice (folded everywhere, or opened
 * while reading) is the screen's to draw.
 */

/** How much of the panel's exit the copy grows over, in pixels. */
const HANDOVER = 170;

export function useReadingChrome(
  scrollRef: RefObject<HTMLElement | null>,
  { title, main, dock, role, under = null, fold = null, followFold = true }: {
    title: HTMLElement | null;
    main: HTMLElement | null;
    dock: HTMLElement | null;
    role: HTMLElement | null;
    under?: HTMLElement | null;
    fold?: HTMLElement | null;
    followFold?: boolean;
  },
  onReading?: (reading: boolean) => void,
): void {
  const told = useRef(onReading);
  const follow = useRef(followFold);
  // The fold's share last written, so a scroll that leaves it alone writes nothing.
  const foldShown = useRef(-1);
  const readNow = useRef<(() => void) | null>(null);
  useEffect(() => {
    told.current = onReading;
    follow.current = followFold;
  });

  useEffect(() => {
    const scroller = scrollRef.current;
    if (!scroller || !title) return;
    const calm = prefersReducedMotion();
    let reading = false;
    let shown = -1;

    const read = () => {
      const box = scroller.getBoundingClientRect();
      const top = box.top;
      const below = Math.max(top, under?.getBoundingClientRect().bottom ?? -Infinity);

      if (role) {
        const heading = title.getBoundingClientRect();
        const gap = heading.left - role.getBoundingClientRect().left;
        role.style.paddingLeft = `${Math.max(0, gap).toFixed(2)}px`;
        // A heading with no box yet has not left: it has not arrived.
        role.toggleAttribute("data-shown", heading.height > 0 && heading.bottom <= top);
        // The bar spans the window while the text stops at its width step: the
        // bar's actions end where the text ends, and Back keeps the window's
        // edge, so the title above still rises onto the heading's line.
        const bar = role.closest<HTMLElement>(".cover-bar");
        const frame = scroller.querySelector<HTMLElement>(".jd-container");
        if (bar && frame) {
          const textEnd = frame.getBoundingClientRect().right - parseFloat(getComputedStyle(frame).paddingRight);
          const end = bar.getBoundingClientRect().right - textEnd;
          bar.style.setProperty("--jd-bar-end", `${Math.max(0, end).toFixed(2)}px`);
        }
      }

      if (fold) {
        const column = fold.closest<HTMLElement>(".jd-aside");
        const grid = column?.parentElement;
        let progress = 0;
        // In one column the side column is not held, and follows the text open.
        const style = column ? getComputedStyle(column) : null;
        if (column && grid && main && style?.position === "sticky") {
          // How far the page scrolls before the column reaches its stop line.
          const travel = grid.getBoundingClientRect().top - top - parseFloat(style.top) + scroller.scrollTop;
          // A column taller than the text sets the page's length, and folding
          // it shortens the page. That is safe while the folded page still
          // scrolls past the fold's end; a page shorter than that would pull
          // the scroll back and open the fold again. Measured on the column
          // open and without the copy, which the fold and the copy moving do
          // not change, so neither can flip it.
          const row = grid.getBoundingClientRect().height;
          const floor = parseFloat(grid.style.minHeight) || 0;
          const shut = column.getBoundingClientRect().height
            - (dock?.getBoundingClientRect().height ?? 0)
            - fold.getBoundingClientRect().height;
          const reach = scroller.scrollHeight - row - scroller.clientHeight
            + Math.max(main.getBoundingClientRect().height, shut, floor);
          if (reach >= travel) {
            progress = travel > 0 ? Math.min(1, Math.max(0, scroller.scrollTop / travel)) : scroller.scrollTop > 0 ? 1 : 0;
          }
        }
        // Asked for less motion, it shuts at once halfway along.
        if (calm) progress = progress >= 0.5 ? 1 : 0;
        if (!follow.current) {
          foldShown.current = -1;
        } else if (progress !== foldShown.current) {
          foldShown.current = progress;
          // Part of the way and shut alike, the row's share is the scroll's;
          // only wholly open does the fold go back to its own rules.
          fold.toggleAttribute("data-folding", progress > 0);
          fold.style.gridTemplateRows = progress > 0 ? `${(1 - progress).toFixed(4)}fr` : "";
          if (progress > 0) fold.style.setProperty("--jd-fold", progress.toFixed(4));
          else fold.style.removeProperty("--jd-fold");
        }
        if ((progress >= 1) !== reading) {
          reading = progress >= 1;
          told.current?.(reading);
        }
      }

      if (dock) {
        const panel = main?.querySelector(".pkg-panel") ?? null;
        let progress = 0;
        // No panel, or a side column that follows the text in one column: nothing docks.
        if (dock.offsetParent !== null && panel) {
          progress = Math.min(1, Math.max(0, (below + HANDOVER - panel.getBoundingClientRect().bottom) / HANDOVER));
        }
        if (calm) progress = progress >= 1 ? 1 : 0;
        // Only on a change: the handover is a few dozen frames of a scroll
        // that is otherwise all 0 or all 1, and the row size is layout, so
        // writing it again for the same value would lay the column out for
        // nothing.
        if (progress !== shown) {
          shown = progress;
          dock.style.gridTemplateRows = `${progress.toFixed(4)}fr`;
          dock.style.setProperty("--jd-dock", progress.toFixed(4));
        }
      }
    };

    readNow.current = read;
    read();
    scroller.addEventListener("scroll", read, { passive: true });
    window.addEventListener("resize", read);
    const seen = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(read);
    seen?.observe(scroller);
    // What the box scrolls: when it grows a scrollbar, the heading moves.
    if (scroller.firstElementChild) seen?.observe(scroller.firstElementChild);
    if (main) seen?.observe(main);
    return () => {
      readNow.current = null;
      scroller.removeEventListener("scroll", read);
      window.removeEventListener("resize", read);
      seen?.disconnect();
      if (reading) told.current?.(false);
    };
  }, [scrollRef, title, main, dock, role, under, fold]);

  // The person's own choice takes the fold back from the scroll: its rules
  // draw it again, with their transition. Given back, the scroll sets it.
  useEffect(() => {
    if (!fold) return;
    if (!followFold) {
      fold.removeAttribute("data-folding");
      fold.style.gridTemplateRows = "";
      fold.style.removeProperty("--jd-fold");
      foldShown.current = -1;
    } else {
      readNow.current?.();
    }
  }, [fold, followFold]);
}
