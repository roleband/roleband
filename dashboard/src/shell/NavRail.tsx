import {
  shellBrand,
  shellBrandLine,
  shellRailAria,
  shellRailCollapse,
  shellRailCollapseAria,
  shellRailExpand,
  shellRailExpandAria,
  shellRailFeaturesNew,
  shellRailItemCount,
  shellRailPicksUnseen,
  shellThemeAria,
  shellThemeDark,
  shellThemeLight,
  shellThemeTitle,
} from "../copy/gen/shell";
import { useEffect, useRef, type Ref } from "react";
import { Link, NavLink, useLocation } from "react-router-dom";
import { FEATURES_PATH, MENU, NAV_TABS, type MenuEntry, type MenuGroup } from "../navigation";
import { pipelineViewUnder } from "../routing/paths";
import { arrangement, listedMenu, markNewOpened, newUnseen } from "../hooks/sideBar";
import { useViewChoices, useViewChoicesRead } from "../hooks/viewChoices";
import { Icon, type IconName } from "../ui/Icon";
import { BrandMark } from "../ui/BrandMark";
import { BEHIND_COVER, BESIDE_COVER } from "../ui/Overlay";
import { CountBadge } from "../ui/CountBadge";
import { PipelineRailGroup } from "./PipelineRailGroup";
import { usePicksDot } from "../hooks/picksDot";
import { useRailArrange } from "./useRailArrange";

interface Props {
  expanded: boolean;
  onToggleExpanded: () => void;
  theme: string;
  onToggleTheme: () => void;
  /** Pressed on the Radar entry: the open board, whatever lens the Radar wears.
   *  A lens lives in memory, not the address, so a link to `/` alone keeps it. */
  onRadar?: () => void;
  /** The mark in the rail's corner, for the light that leaves it. */
  brand?: Ref<HTMLSpanElement>;
}

const FEATURES = NAV_TABS.find((tab) => tab.path === FEATURES_PATH)!;

/** The entry whose place is on screen. */
const entryAt = (pathname: string): MenuEntry | undefined =>
  MENU.find((entry) => entry.path && (entry.path === "/" ? pathname === "/" : pathname === entry.path || pathname.startsWith(`${entry.path}/`)));

export function NavRail({ expanded, onToggleExpanded, theme, onToggleTheme, onRadar, brand }: Props) {
  const unseenPick = usePicksDot();
  const choices = useViewChoices();
  const menu = listedMenu(choices);
  const featuresDot = newUnseen(choices);
  const location = useLocation();
  const navRef = useRef<HTMLElement>(null);
  const { arranging, cueing, dragging, handle, box, overlay } = useRailArrange(navRef, menu, arrangement(choices));
  // A role open beside the rail belongs to the Pipeline view under it, though
  // its address sits under its company: no other entry is the place then.
  const besideRole = pipelineViewUnder(location) != null;

  // Opening a place an update added is meeting it: its New tag goes. The mark
  // waits for the saved choices, so a place opened before they are read is
  // marked when they arrive.
  const choicesRead = useViewChoicesRead();
  useEffect(() => {
    const entry = entryAt(location.pathname);
    if (entry) markNewOpened(entry.id);
  }, [location.pathname, choicesRead]);

  /* The only marks on the rail: a dot, never a number. On Top picks when a
     pick arrived since it was last opened; on Features while it holds a new
     entry the person has not seen there. A count lit most days says nothing,
     so no other place carries one. The dot has no digits, so what it means
     goes into the item's name. */
  const mark = (path: string) =>
    path === "/top-picks" && unseenPick ? shellRailPicksUnseen() : path === FEATURES_PATH && featuresDot ? shellRailFeaturesNew() : null;

  const grip = arranging && expanded && <span className="rail-grip" aria-hidden="true"><Icon name="grip" size={14} /></span>;

  const link = (path: string, label: string, icon: IconName, extra: Record<string, unknown> = {}, end?: boolean) => {
    const marked = mark(path);
    /* One string for all three: the hover tooltip when the rail is
       collapsed (`data-tip`), the native one when it is expanded
       (`title`), and the accessible name. */
    const name = marked ? shellRailItemCount({ label, badge: marked }) : label;
    const entry = {
      to: path, className: `rail-item${extra["data-handle"] && arranging ? " can-move" : ""}`, "aria-label": name, "data-tip": name, title: name,
      onClick: path === "/" && !arranging ? onRadar : undefined,
      ...extra,
      children: (
        <>
          <Icon name={icon} size={18} />
          <span className="rail-label">{label}</span>
          {marked && <CountBadge className="rail-badge rail-badge-dot" />}
          {extra["data-handle"] ? grip : null}
        </>
      ),
    };
    return besideRole ? <Link key={path} {...entry} /> : <NavLink key={path} {...entry} end={end} />;
  };

  const item = (entry: MenuEntry) => {
    const props = handle(entry);
    if (entry.id === "theme") {
      return (
        <button
          key={entry.id}
          {...box(entry)}
          {...props}
          className={`rail-item${arranging ? " can-move" : ""}`}
          onClick={arranging ? undefined : onToggleTheme}
          aria-label={shellThemeAria()}
          data-tip={shellThemeTitle()}
          title={shellThemeTitle()}
        >
          <Icon name={theme === "dark" ? "sun" : "moon"} size={18} />
          <span className="rail-label">{theme === "dark" ? shellThemeLight() : shellThemeDark()}</span>
          {grip}
        </button>
      );
    }
    const tab = NAV_TABS.find((t) => t.path === entry.path)!;
    if (tab.path === "/pipeline") {
      return <PipelineRailGroup key={entry.id} tab={tab} expanded={expanded} box={box(entry)} handle={props} arranging={arranging} grip={grip} />;
    }
    return link(tab.path, tab.label, tab.icon, { ...box(entry), ...props }, tab.end);
  };

  const group = (name: MenuGroup) => menu[name].map(item);
  const classes = ["nav-rail", expanded ? "expanded" : "collapsed", arranging && "arranging", cueing && "cue-settle", dragging && "dragging"];

  return (
    <nav
      ref={navRef}
      className={classes.filter(Boolean).join(" ")}
      data-design-system="app"
      data-selection="chrome"
      aria-label={shellRailAria()}
      {...{ [BEHIND_COVER]: "", [BESIDE_COVER]: "" }}
    >
      <div className="rail-top">
        <div className="rail-brand">
          <BrandMark ref={brand} />
          <span className="brand-copy">
            <strong>{shellBrand()}</strong>
            <small>{shellBrandLine()}</small>
          </span>
        </div>
        <button
          className="rail-toggle"
          onClick={onToggleExpanded}
          aria-expanded={expanded}
          aria-label={expanded ? shellRailCollapseAria() : shellRailExpandAria()}
          title={expanded ? shellRailCollapseAria() : shellRailExpandAria()}
          data-tip={expanded ? shellRailCollapseAria() : shellRailExpandAria()}
        >
          <Icon name={expanded ? "panelCollapse" : "panelExpand"} size={17} />
          <span className="rail-toggle-label">{expanded ? shellRailCollapse() : shellRailExpand()}</span>
        </button>
        {/* Features closes the work under a short rule: it is the menu's own
            place, not one more place of work, and it never moves. */}
        <div className="rail-group" data-group="top">
          {group("top")}
          {menu.top.length > 0 && <div className="rail-sep" aria-hidden="true" />}
          {link(FEATURES.path, FEATURES.label, FEATURES.icon)}
        </div>
      </div>
      <div className="rail-group rail-bottom" data-group="foot">
        {group("foot")}
      </div>
      {overlay}
    </nav>
  );
}
