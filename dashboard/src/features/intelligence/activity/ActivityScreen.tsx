import { useEffect, useMemo, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api, isNotFound } from "../../../api";
import type { ActivityApp, ActivityCategory, ActivityPage } from "../../../api/agentActivity";
import { useAsyncResource } from "../../../hooks/useAsyncResource";
import { useMeasuredCssSize } from "../../../hooks/useMeasuredCssSize";
import { PageHeader } from "../../../patterns/PageHeader";
import { useSearchParam } from "../../../routing/useSearchParam";
import {
  AsyncBoundary, Button, EmptyState, GREETS, LOOKS_ABOUT, FilterChip, Icon, Menu, MenuGroup, MenuRadio, RouterLink, SEARCH_DEBOUNCE_MS, SearchField,
} from "../../../ui";
import { ActivityInspector, ActivityInspectorNote } from "./ActivityInspector";
import { ActivityList } from "./ActivityList";
import { CATEGORIES, categoryName } from "./activityText";
import "./activity.css";
import {
  aiAssistantsCardAppClaudeCode,
  aiAssistantsCardAppCodexApp,
  aiAssistantsCardAppOtherApp,
} from "../../../copy/gen/ai";
import {
  activityAppAny,
  activityAppMenu,
  activityCategoryAny,
  activityCategoryMenu,
  activityCustomize,
  activityEmptyBody,
  activityEmptyTitle,
  activityEntryFailed,
  activityEntryLoading,
  activityEntryMissing,
  activityEyebrow,
  activityFilters,
  activityKindAll,
  activityKindChanges,
  activityKindReads,
  activityKindRefused,
  activityLoadFailed,
  activityLoading,
  activityRangeAll,
  activityRangeMenu,
  activityRangeMonth,
  activityRangeToday,
  activityRangeWeek,
  activityRefreshFailed,
  activitySearch,
  activityTitle,
} from "../../../copy/gen/activity";
import { ASSISTANT_ACCESS_PATH } from "../../../routing/landing";

/** The engine's page size: the list asks for its default. */
const PAGE_SIZE = 50;

const KINDS = ["all", "change", "read", "refused"] as const;
type KindFilter = (typeof KINDS)[number];
const KIND_LABEL: Record<KindFilter, () => string> = {
  all: activityKindAll,
  change: activityKindChanges,
  read: activityKindReads,
  refused: activityKindRefused,
};

const ANY = "any";
const CATEGORY_OPTIONS = [ANY, ...CATEGORIES] as const;

/** The apps an entry can name, as the Assistant apps card names them. */
const APPS = [ANY, "claude-code", "codex", "other"] as const;
const APP_LABEL: Record<ActivityApp, () => string> = {
  "claude-code": aiAssistantsCardAppClaudeCode,
  codex: aiAssistantsCardAppCodexApp,
  other: aiAssistantsCardAppOtherApp,
};

const RANGES = ["today", "week", "month", "all"] as const;
type Range = (typeof RANGES)[number];
const RANGE_LABEL: Record<Range, () => string> = {
  today: activityRangeToday,
  week: activityRangeWeek,
  month: activityRangeMonth,
  all: activityRangeAll,
};
/** Days before today a range starts on: today counts as the first. */
const RANGE_DAYS: Record<Exclude<Range, "all">, number> = { today: 0, week: 6, month: 29 };

/** Where a range starts: the reader's own midnight, `days` days back. */
function rangeStart(range: Range, now: Date): string | null {
  if (range === "all") return null;
  const start = new Date(now.getFullYear(), now.getMonth(), now.getDate() - RANGE_DAYS[range]);
  return start.toISOString();
}

const localMidnight = (now: Date) => new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();

/** The reader's local midnight, moving on to the next one while the screen
 *  stays open. A timer never fires early; the margin covers a clock that
 *  lands a little short of the day's edge. */
function useLocalMidnight(): number {
  const [midnight, setMidnight] = useState(() => localMidnight(new Date()));
  useEffect(() => {
    const today = new Date(midnight);
    const next = new Date(today.getFullYear(), today.getMonth(), today.getDate() + 1).getTime();
    const id = window.setTimeout(() => setMidnight(localMidnight(new Date())), next - Date.now() + 1000);
    return () => window.clearTimeout(id);
  }, [midnight]);
  return midnight;
}

/** An entry the address names that is not on the loaded page (a link from
 *  an older one): read on its own, never swapped for one that is. */
function NamedEntry({ id }: { id: number }) {
  const entry = useAsyncResource((signal) => api.agentActivityEntry(id, signal), [id]);
  if (entry.data) return <ActivityInspector entry={entry.data} />;
  if (entry.error) {
    return <ActivityInspectorNote>{isNotFound(entry.error) ? activityEntryMissing() : activityEntryFailed()}</ActivityInspectorNote>;
  }
  return <ActivityInspectorNote busy>{activityEntryLoading()}</ActivityInspectorNote>;
}

/** The entry id an `?entry=` names, or null for none or one no entry can have. */
function entryId(value: string | null): number | null {
  return value !== null && /^[1-9]\d{0,15}$/.test(value) ? Number(value) : null;
}

/** The Activity screen: every read, change and refusal by a connected
 *  assistant app, newest first, a page of 50 at a time, with the picked
 *  entry in the inspector beside the list. Filters live in the address
 *  (`?kind=`, `?category=`, `?app=`, `?range=`), as does the picked entry (`?entry=`);
 *  the search and the page stay in memory. */
export function ActivityScreen() {
  const [kind, setKind] = useSearchParam("kind", { options: KINDS, fallback: "all" });
  const [category, setCategory] = useSearchParam("category", { options: CATEGORY_OPTIONS, fallback: ANY });
  const [app, setApp] = useSearchParam("app", { options: APPS, fallback: ANY });
  const [range, setRange] = useSearchParam("range", { options: RANGES, fallback: "month" });
  const [searchParams] = useSearchParams();
  const [search, setSearch] = useState("");
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState<"category" | "app" | "range" | null>(null);
  const [categoryButton, setCategoryButton] = useState<HTMLButtonElement | null>(null);
  const [appButton, setAppButton] = useState<HTMLButtonElement | null>(null);
  const [rangeButton, setRangeButton] = useState<HTMLButtonElement | null>(null);
  const root = useRef<HTMLElement>(null);
  const toolbarRef = useRef<HTMLDivElement>(null);
  useMeasuredCssSize({ rootRef: root, elementRef: toolbarRef, property: "--activity-toolbar-h" });

  useEffect(() => {
    const id = window.setTimeout(() => setQuery(search.trim()), SEARCH_DEBOUNCE_MS);
    return () => window.clearTimeout(id);
  }, [search]);

  // Read once per range and day: a start that moved on every render would
  // refetch forever, and one that stayed put past midnight would name yesterday.
  const today = useLocalMidnight();
  const since = useMemo(() => rangeStart(range, new Date(today)), [range, today]);
  // The pages read so far, by the cursor each was read with. Any filter edit
  // starts over at the newest: a cursor belongs to the list it was read from.
  const filterKey = [kind, category, app, since, query].join("\u001f");
  const [paging, setPaging] = useState<{ key: string; cursors: (string | null)[] }>({ key: filterKey, cursors: [null] });
  if (paging.key !== filterKey) {
    // Drop the old stack, not just hide it: coming back to a filter is a new list.
    setPaging({ key: filterKey, cursors: [null] });
  }
  const cursors = paging.key === filterKey ? paging.cursors : [null];
  const cursor = cursors[cursors.length - 1];
  const pageIndex = cursors.length - 1;

  const list = useAsyncResource<ActivityPage>(
    (signal) => api.agentActivity({
      q: query || null,
      kind,
      category: category === ANY ? null : (category as ActivityCategory),
      host: app === ANY ? null : app,
      since,
      cursor,
    }, signal),
    [kind, category, app, since, query, cursor],
  );

  const narrowed = kind !== "all" || category !== ANY || app !== ANY || range !== "month" || query !== "";
  const picked = entryId(searchParams.get("entry"));
  const emptyState = (
    <EmptyState title={activityEmptyTitle({ choice: narrowed ? "yes" : "no" })} light={narrowed ? LOOKS_ABOUT : GREETS}>
      {activityEmptyBody({ choice: narrowed ? "yes" : "no" })}
    </EmptyState>
  );

  return (
    <main className="main activity-screen" data-design-system="app" ref={root}>
      <PageHeader
        eyebrow={activityEyebrow()}
        title={activityTitle()}
        actions={(
          <RouterLink variant="ghost" to={ASSISTANT_ACCESS_PATH}>
            {activityCustomize()}
          </RouterLink>
        )}
      />

      <div
        className="activity-toolbar app-toolbar"
        role="toolbar"
        aria-label={activityFilters()}
        data-selection="chrome"
        ref={toolbarRef}
      >
        <SearchField
          className="activity-search"
          label={activitySearch()}
          placeholder={activitySearch()}
          value={search}
          onChange={setSearch}
        />
        <span className="activity-toolbar-rule" aria-hidden="true" />
        {KINDS.map((option) => (
          <FilterChip key={option} selected={kind === option} onClick={() => setKind(option)}>
            {KIND_LABEL[option]()}
          </FilterChip>
        ))}
        <span className="activity-toolbar-rule" aria-hidden="true" />
        <Button
          ref={setCategoryButton}
          aria-haspopup="dialog"
          aria-expanded={open === "category"}
          onClick={() => setOpen(open === "category" ? null : "category")}
        >
          {category === ANY ? activityCategoryAny() : categoryName(category)} <Icon name="chevronDown" size={14} />
        </Button>
        <Button
          ref={setAppButton}
          aria-haspopup="dialog"
          aria-expanded={open === "app"}
          onClick={() => setOpen(open === "app" ? null : "app")}
        >
          {app === ANY ? activityAppAny() : APP_LABEL[app]()} <Icon name="chevronDown" size={14} />
        </Button>
        <Button
          ref={setRangeButton}
          aria-haspopup="dialog"
          aria-expanded={open === "range"}
          onClick={() => setOpen(open === "range" ? null : "range")}
        >
          {RANGE_LABEL[range]()} <Icon name="chevronDown" size={14} />
        </Button>
      </div>

      <Menu isOpen={open === "category"} onClose={() => setOpen(null)} anchor={categoryButton} label={activityCategoryMenu()} align="start">
        <MenuGroup>
          {CATEGORY_OPTIONS.map((option) => (
            <MenuRadio
              key={option}
              name="activity-category"
              checked={category === option}
              onChange={() => { setCategory(option); setOpen(null); }}
            >
              {option === ANY ? activityCategoryAny() : categoryName(option)}
            </MenuRadio>
          ))}
        </MenuGroup>
      </Menu>
      <Menu isOpen={open === "app"} onClose={() => setOpen(null)} anchor={appButton} label={activityAppMenu()} align="start">
        <MenuGroup>
          {APPS.map((option) => (
            <MenuRadio
              key={option}
              name="activity-app"
              checked={app === option}
              onChange={() => { setApp(option); setOpen(null); }}
            >
              {option === ANY ? activityAppAny() : APP_LABEL[option]()}
            </MenuRadio>
          ))}
        </MenuGroup>
      </Menu>
      <Menu isOpen={open === "range"} onClose={() => setOpen(null)} anchor={rangeButton} label={activityRangeMenu()} align="start">
        <MenuGroup>
          {RANGES.map((option) => (
            <MenuRadio
              key={option}
              name="activity-range"
              checked={range === option}
              onChange={() => { setRange(option); setOpen(null); }}
            >
              {RANGE_LABEL[option]()}
            </MenuRadio>
          ))}
        </MenuGroup>
      </Menu>

      <AsyncBoundary
        resource={list}
        loading={activityLoading()}
        failed={activityLoadFailed()}
        refreshFailed={activityRefreshFailed()}
        // An empty list still has room for an entry a link names.
        isEmpty={(page) => page.items.length === 0 && picked === null}
        empty={emptyState}
      >
        {(page) => {
          if (page.items.length === 0) {
            return (
              <div className="activity-split">
                {emptyState}
                {picked !== null && <NamedEntry id={picked} />}
              </div>
            );
          }
          // No entry named: the newest is picked. One named off this page is
          // read on its own, and no row is marked.
          const selected = picked === null ? page.items[0] : page.items.find((item) => item.id === picked);
          return (
            <div className="activity-split">
              <ActivityList
                page={page}
                first={pageIndex * PAGE_SIZE + 1}
                selectedId={selected?.id ?? null}
                onOlder={page.next_cursor
                  ? () => setPaging({ key: filterKey, cursors: [...cursors, page.next_cursor] })
                  : undefined}
                onNewer={pageIndex > 0
                  ? () => setPaging({ key: filterKey, cursors: cursors.slice(0, -1) })
                  : undefined}
              />
              {selected ? <ActivityInspector entry={selected} /> : picked !== null && <NamedEntry id={picked} />}
            </div>
          );
        }}
      </AsyncBoundary>
    </main>
  );
}
