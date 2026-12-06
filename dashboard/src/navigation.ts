import {
  shellNavRadar,
  shellNavTopPicks,
  shellNavPipeline,
  shellNavProfile,
  shellNavInsights,
  shellNavCompanies,
  shellNavDuplicates,
  shellNavNotifications,
  shellNavSettings,
  shellNavFeatures,
  shellNavTheme,
} from "./copy/gen/shell";
import type { IconName } from "./ui/Icon";
// Sub-tab constants live in a leaf module (navTabs) so section components can
// import them without forming a cycle.
import { PIPELINE_TABS, PROFILE_TABS, SETTINGS_TABS, STATISTICS_TABS, SubTabDef } from "./navTabs";

export type { SubTabDef };

/**
 * Navigation METADATA — paths, labels, icons, sub-tabs. No components, no JSX,
 * no feature imports.
 *
 * This module and `routeRegistry.tsx` are two files because one file would
 * make a visit to any route evaluate every screen in the product: the rail,
 * the breadcrumb and the command palette all need the labels, so importing
 * the labels would import the elements, and importing the elements every
 * feature and its CSS. Nothing here reaches a screen, so the three chrome
 * consumers cost nothing but this table.
 */
export interface NavTabDef {
  path: string;
  label: string;
  icon: IconName;
  /** Exact-match the path (the Board owns "/", which prefixes everything). */
  end?: boolean;
  /** Multi-view sections declare their path sub-tabs here so the router, the
   *  section shell, the breadcrumb and the palette derive from one list. */
  tabs?: SubTabDef[];
  /** Default sub-tab a section index (`/statistics`) redirects to. */
  indexRedirect?: string;
  /** Entity sections mount `${path}/:<entityParam>?`, one route with an
   *  optional segment (e.g. company -> `/company/:slug?`), preserving deep links
   *  without remounting the screen when a pick adds the segment. */
  entityParam?: string;
}

/** The page where the person chooses what the side bar lists. Not an entry
 *  of `MENU`: it is always listed, last in the top group. */
export const FEATURES_PATH = "/features";

// Single source of truth for navigation. The header, the rail, the palette and
// the router all derive from this list, so adding a tab is a line here plus a
// loader in routeRegistry.tsx.
//
// The table's order is the palette's. What the side bar lists, and in what
// order, is the person's (`MENU` below).
//
// A rail entry is a PLACE with standing content — a list, a queue with a
// backlog, settings. A view of something chosen elsewhere (one role, a
// selection) is a cover opened from where the choosing happens, and is not
// listed: a Compare entry would advertise an empty room (docs/ui.md "Cover").
export const NAV_TABS: NavTabDef[] = [
  { path: "/", get label() { return shellNavRadar(); }, icon: "grid", end: true },
  { path: "/top-picks", get label() { return shellNavTopPicks(); }, icon: "crosshair" },
  { path: "/pipeline", get label() { return shellNavPipeline(); }, icon: "star", tabs: PIPELINE_TABS, indexRedirect: "list" },
  { path: "/profile", get label() { return shellNavProfile(); }, icon: "person", tabs: PROFILE_TABS, indexRedirect: "direction" },
  {
    path: "/statistics",
    get label() { return shellNavInsights(); },
    icon: "chart",
    tabs: STATISTICS_TABS,
    indexRedirect: "overview",
  },
  {
    path: "/company",
    get label() { return shellNavCompanies(); },
    icon: "building",
    entityParam: "slug",
  },
  {
    path: "/review",
    get label() { return shellNavDuplicates(); },
    icon: "files",
  },
  { path: "/notifications", get label() { return shellNavNotifications(); }, icon: "bell" },
  {
    path: "/settings",
    get label() { return shellNavSettings(); },
    icon: "gear",
    tabs: SETTINGS_TABS,
    indexRedirect: "companies",
  },
  { path: FEATURES_PATH, get label() { return shellNavFeatures(); }, icon: "blocks" },
];

export type MenuGroup = "top" | "foot";
/** The Features page's panels: the daily work, research, upkeep, and what is
 *  about the person and the app. */
export type FeatureSection = "work" | "research" | "upkeep" | "you";

/** One entry the side bar may list. Its switch is the view choice
 *  `sidebar.<id>`; where it stands is the person's `sidebar.order`. */
export interface MenuEntry {
  id: string;
  /** The place it opens; the light and dark switch opens none. */
  path?: string;
  /** The group it stands in until the person moves it. */
  group: MenuGroup;
  /** Whether it is listed before the person answers. */
  shown: boolean;
  section: FeatureSection;
  /** Set by the version that adds the entry, so the Features page marks it
   *  New and its side bar entry wears a dot until the page is opened. */
  isNew?: boolean;
}

/** The side bar's entries, in the order of a new install. The table's order
 *  is also the Features page's within each of its panels. Off means off the
 *  side bar only: the place still opens from the Features page, the palette
 *  and every link to it. */
export const MENU: MenuEntry[] = [
  { id: "radar", path: "/", group: "top", shown: true, section: "work" },
  { id: "top-picks", path: "/top-picks", group: "top", shown: true, section: "work" },
  { id: "pipeline", path: "/pipeline", group: "top", shown: true, section: "work" },
  // Research is listed by the person who wants it; a new install keeps the
  // side bar to the daily work.
  { id: "insights", path: "/statistics", group: "top", shown: false, section: "research" },
  { id: "companies", path: "/company", group: "top", shown: false, section: "research" },
  // A queue that always has a backlog: listed only for the person who works it.
  { id: "duplicates", path: "/review", group: "top", shown: false, section: "upkeep" },
  // The top bar's bell holds the same list and count, and opens this page.
  { id: "notifications", path: "/notifications", group: "top", shown: false, section: "upkeep" },
  { id: "profile", path: "/profile", group: "foot", shown: true, section: "you" },
  { id: "settings", path: "/settings", group: "foot", shown: true, section: "you" },
  { id: "theme", group: "foot", shown: true, section: "you" },
];

/** What an entry is called and drawn with: its place's, or the theme
 *  switch's own. */
export function entryLabel(entry: MenuEntry): string {
  return entry.path ? NAV_TABS.find((tab) => tab.path === entry.path)!.label : shellNavTheme();
}

export function entryIcon(entry: MenuEntry): IconName {
  return entry.path ? NAV_TABS.find((tab) => tab.path === entry.path)!.icon : "moon";
}
