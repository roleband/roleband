import type { MouseEvent, ReactNode } from "react";
import { Link, NavLink, useLocation, useNavigate } from "react-router-dom";
import type { NavTabDef } from "../navigation";
import { useMediaQuery } from "../hooks/useMediaQuery";
import { pipelineViewUnder } from "../routing/paths";
import { Icon, type IconName } from "../ui/Icon";
import type { HandleProps } from "./useRailArrange";

/** Each view's mark: not started yet, columns of cards, what is due by day,
 *  the week's movement. */
const VIEW_ICON: Record<string, IconName> = {
  list: "circleDashed", board: "board", "up-next": "calendarClock", week: "activity",
};

/** The width at which the rail becomes the dock (shell.css): the dock has no
 *  star, and lists the views as entries of their own. */
const DOCK_QUERY = "(max-width: 860px)";

/* The Pipeline in the rail: its star, and in the expanded rail its views.
 *
 * The star is the Pipeline's entry: a press opens it at its first view,
 * Considering. In the Pipeline the star is marked as the place; its
 * `aria-current` is "true", not "page", since the page is the view.
 *
 * Collapsed, the star stands alone: the page's own tabs switch between the
 * views. Expanded, the views are named under it on a line set in from it, with
 * the one on screen marked too, so the rail says where the person is at both
 * levels. They drop in one after another as the rail widens (shell.css).
 *
 * A role opened from a view is a page of the Pipeline (patterns/Cover beside
 * the rail): the star stays marked and the view under the role stays marked
 * too, and pressing that view goes back to its address as it was left, filter
 * included, rather than opening afresh or stepping to the previous posting.
 *
 * While the side bar is arranged the star is what moves, and the views move
 * with it: the whole group is the entry. */
export function PipelineRailGroup({ tab, expanded, box, handle, arranging = false, grip }: {
  tab: NavTabDef;
  expanded: boolean;
  /** The entry's outer element, as the side bar arranges it. */
  box?: Record<string, string | undefined>;
  /** What the star takes while the side bar is arranged. */
  handle?: HandleProps;
  arranging?: boolean;
  grip?: ReactNode;
}) {
  const location = useLocation();
  const { pathname } = location;
  const navigate = useNavigate();
  const background = (location.state as { backgroundLocation?: { search?: unknown } } | null)?.backgroundLocation;
  // The view as it was left: its address, search included, whichever postings
  // the person has stepped through since.
  const viewSearch = typeof background?.search === "string" ? background.search : "";
  const docked = useMediaQuery(DOCK_QUERY);
  const under = pipelineViewUnder(location);
  const within = under != null || pathname === tab.path || pathname.startsWith(`${tab.path}/`);
  const views = tab.tabs ?? [];
  // While the side bar is arranged a view is part of what moves: a press on
  // it takes hold of the group, as a press on the star does. The star is the
  // one stop for the keyboard, so the arrows move the group from one place.
  const hold = arranging && handle
    ? {
        draggable: false as const, tabIndex: -1, onPointerDown: handle.onPointerDown,
        onClickCapture: handle.onClickCapture, onAuxClickCapture: handle.onAuxClickCapture,
      }
    : null;

  const backToView = (to: string) => (event: MouseEvent) => {
    // Held to be moved, or asked for in a tab of its own: not a press that goes back.
    if (event.defaultPrevented || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    navigate({ pathname: to, search: viewSearch });
  };

  return (
    <div className="rail-family" {...box}>
      <Link
        {...handle}
        to={`${tab.path}/${views[0]?.slug ?? ""}`}
        className={`rail-item rail-family-star${arranging ? " can-move" : ""}`}
        aria-current={within ? "true" : undefined}
        aria-label={tab.label}
        data-tip={tab.label}
        title={tab.label}
      >
        <Icon name={tab.icon} size={18} />
        {expanded && <span className="rail-label">{tab.label}</span>}
        {grip}
      </Link>
      {(expanded || docked) && (
        <div className="rail-well">
          {views.map((view) => {
            const to = `${tab.path}/${view.slug}`;
            const entry = {
              to, className: "rail-item rail-sub", "aria-label": view.label, title: view.label,
              children: <><Icon name={VIEW_ICON[view.slug] ?? "circleDashed"} size={16} /><span className="rail-label">{view.label}</span></>,
            };
            // The view under an open role: marked as the place, not the page,
            // and a press goes back to it.
            return under === to
              ? <Link key={view.slug} {...entry} {...hold} aria-current="true" onClick={backToView(to)} />
              : <NavLink key={view.slug} {...entry} {...hold} />;
          })}
        </div>
      )}
    </div>
  );
}
