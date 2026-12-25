import { useContext, useEffect, useRef, useState, type RefObject } from "react";
import { createPortal } from "react-dom";
import { useMissionActions } from "../../context/MissionState";
import { number } from "../../copy/format";
import { sharedFilters, sharedFiltersCount } from "../../copy/gen/shared";
import {
  applicationsCardPostingClosed,
  applicationsColumnHideLast,
  applicationsColumns,
  applicationsColumnsHidden,
  applicationsColumnsShow,
  applicationsColumnsShowAll,
  applicationsFilterHighlightInstead,
  applicationsFilterMenu,
  applicationsFilterQuick,
  applicationsFilterRemove,
  applicationsFilterReset,
  applicationsFilterWhile,
  applicationsListColumnsReset,
  applicationsModeHighlight,
  applicationsModeHighlightHint,
  applicationsModeOnly,
  applicationsModeOnlyHint,
  applicationsQuickDueWeek,
  applicationsQuickHighPriority,
  applicationsQuickNeedsNext,
  applicationsQuickOverdue,
  applicationsQuickQuiet,
  applicationsQuickStalled,
  applicationsSearchLabel,
  applicationsSearchPlaceholder,
} from "../../copy/gen/applications";
import { Button, FilterChip, Icon, Kbd, Menu, MenuCheck, MenuGroup, MenuItem, MenuRadio, SearchField } from "../../ui";
import { useFocusAfter } from "./focusAfter";
import { isFiltering, type FilterMode, type QuickCount, type QuickFilter, type ViewFilter } from "./filters";
import { PipelineRowContext } from "./pipelineRow";

const QUICK_LABEL: Record<QuickFilter, () => string> = {
  overdue: applicationsQuickOverdue,
  due_week: applicationsQuickDueWeek,
  needs_next: applicationsQuickNeedsNext,
  quiet: applicationsQuickQuiet,
  stalled: applicationsQuickStalled,
  high_priority: applicationsQuickHighPriority,
  posting_closed: applicationsCardPostingClosed,
};

const MODES: readonly [FilterMode, () => string, () => string][] = [
  ["only", applicationsModeOnly, applicationsModeOnlyHint],
  ["highlight", applicationsModeHighlight, applicationsModeHighlightHint],
];

export interface ColumnChoice<C extends string> {
  id: C;
  name: string;
  /** How many the column holds, where that is a fact worth showing. */
  count?: number;
}

/** One group of the Filters menu: a heading and the kinds under it, each
 *  with how many it would match on its own. */
export interface FilterMenuGroup<K extends string> {
  label: string;
  items: readonly { id: K; count: number }[];
  /** The view shows these kinds on its page, pressed while on, and takes
   *  them off there: a chip would show the same filter twice. */
  inPlace?: boolean;
}

/** The Filters menu of a view that filters by the quick filters: one group. */
export function quickFilterMenu(counts: readonly QuickCount[]): Pick<PipelineToolbarProps<string, QuickFilter>, "groups" | "nameOf"> {
  return {
    groups: [{ label: applicationsFilterQuick(), items: counts.map(({ quick, count }) => ({ id: quick, count })) }],
    nameOf: (quick) => QUICK_LABEL[quick](),
  };
}

export interface PipelineToolbarProps<C extends string = string, K extends string = QuickFilter> {
  filter: ViewFilter<K>;
  onFilter: (next: Partial<ViewFilter<K>>) => void;
  /** The kinds the view offers, in groups. The menu lists these and no others. */
  groups: readonly FilterMenuGroup<K>[];
  /** A kind's name, for its menu row and its chip. */
  nameOf: (id: K) => string;
  /** The view's columns, for the Columns menu. Up next has none. */
  columns?: {
    all: readonly ColumnChoice<C>[];
    hidden: readonly C[];
    /** Hides one column, or shows it again. What was done, not the list it
     *  leaves: the saved list may differ from the one drawn. */
    onHide: (column: C, hide: boolean) => void;
    onShowAll: () => void;
    /** A column outside the menu always shows (the List's role), so every
     *  column in it can hide. Unset, the last shown one stays. */
    anchored?: boolean;
    /** Puts back the first order and hidden set; given where columns move. */
    onReset?: () => void;
    /** Whether the columns stand as they first did, so Reset has nothing to do. */
    asFirst?: boolean;
  };
  /** The toolbar's own row, where the view stands with no place around it.
   *  In the Pipeline the row is the place's (`PipelineRowContext`). */
  toolbarRef?: RefObject<HTMLDivElement | null>;
}

/**
 * A pipeline view's tools: the search, while filtering the way to fade
 * instead and the way back, the menus, and on a line under them the filters
 * that are on. A quick filter shows as a chip only while it is on, and only
 * where nothing on the page already shows it on, so the tools hold what
 * narrows the view and nothing else. Each view draws its own, over its own
 * filter, into the Pipeline's one row beside the views.
 */
export function PipelineToolbar<C extends string, K extends string = QuickFilter>({
  filter, onFilter, groups, nameOf, columns, toolbarRef,
}: PipelineToolbarProps<C, K>) {
  const { screenSearchRef } = useMissionActions();
  const [filterButton, setFilterButton] = useState<HTMLButtonElement | null>(null);
  const [columnsButton, setColumnsButton] = useState<HTMLButtonElement | null>(null);
  const [open, setOpen] = useState<"filter" | "columns" | null>(null);
  const focusAfter = useFocusAfter();
  const filtering = isFiltering(filter);
  const toggleQuick = (quick: K) =>
    onFilter({ quick: filter.quick.includes(quick) ? filter.quick.filter((q) => q !== quick) : [...filter.quick, quick] });
  const highlight = filter.mode === "highlight";
  const inPlace = new Set(groups.filter((group) => group.inPlace).flatMap((group) => group.items.map(({ id }) => id)));
  const chips = filter.quick.filter((quick) => !inPlace.has(quick));
  const place = useContext(PipelineRowContext);
  // The field holds what is typed and the address follows it: the address
  // changes a render later, so a key that arrives first would otherwise find
  // the field put back to the older word and lose the letters before it.
  // `sent` holds the words on their way to the address, oldest first; a
  // query that is not one of them came from elsewhere (Reset all, the
  // browser's Back) and the field takes it. An answer is matched with the
  // oldest word it could be: a word typed, deleted and typed again is on its
  // way twice, and its first answer must not also stand for the later one.
  // Once the address says what the field does, nothing is on its way.
  const [typed, setTyped] = useState(filter.query);
  const sent = useRef<string[]>([]);
  const field = useRef(filter.query);
  useEffect(() => {
    const at = sent.current.indexOf(filter.query);
    if (at >= 0) {
      sent.current = filter.query === field.current ? [] : sent.current.slice(at + 1);
      return;
    }
    sent.current = [];
    field.current = filter.query;
    setTyped(filter.query);
  }, [filter.query]);
  const search = (query: string) => {
    sent.current.push(query);
    field.current = query;
    setTyped(query);
    onFilter({ query });
  };

  const tools = (
    <>
      <SearchField
        ref={screenSearchRef}
        className="app-pipeline-search"
        label={applicationsSearchLabel()}
        placeholder={applicationsSearchPlaceholder()}
        value={typed}
        onChange={search}
        trailing={<Kbd>/</Kbd>}
      />
      {filtering && (
        <div className="app-filter-ways" data-in-row={chips.length === 0 && filter.quick.length > 0 ? "" : undefined}>
          <Button variant="link" className="ui-btn-quiet" onClick={() => onFilter({ mode: highlight ? "only" : "highlight" })}>
            {highlight ? applicationsModeOnly() : applicationsFilterHighlightInstead()}
          </Button>
          <span className="app-filter-sep" aria-hidden="true">·</span>
          <Button
            variant="link"
            className="ui-btn-quiet"
            onClick={() => {
              focusAfter(() => filterButton);
              onFilter({ quick: [], query: "" });
            }}
          >
            {applicationsFilterReset()}
          </Button>
        </div>
      )}
      {chips.map((quick) => (
        <FilterChip
          key={quick}
          selected
          className="app-filter-chip"
          aria-label={applicationsFilterRemove({ filter: nameOf(quick) })}
          onClick={(event) => {
            // The chip leaves with its filter: the chip beside it takes
            // focus, or the Filters button when it was the last.
            const chips = [...(event.currentTarget.parentElement?.querySelectorAll<HTMLElement>(":scope > .app-filter-chip") ?? [])];
            const at = chips.indexOf(event.currentTarget);
            const next = chips[at + 1] ?? chips[at - 1];
            focusAfter(() => next ?? filterButton);
            toggleQuick(quick);
          }}
        >
          {nameOf(quick)}
          <Icon name="close" size={12} />
        </FilterChip>
      ))}

      <div className="app-pipeline-tools">
        <Button
          ref={setFilterButton}
          className="app-filters-button"
          aria-haspopup="dialog"
          aria-expanded={open === "filter"}
          onClick={() => setOpen(open === "filter" ? null : "filter")}
        >
          <Icon name="sliders" size={14} />{" "}
          {filter.quick.length > 0 ? sharedFiltersCount({ count: filter.quick.length }) : sharedFilters()}
        </Button>
        {columns && (
          <Button
            ref={setColumnsButton}
            className="app-columns-button"
            aria-haspopup="dialog"
            aria-expanded={open === "columns"}
            aria-label={columns.hidden.length ? applicationsColumnsHidden({ count: columns.hidden.length }) : undefined}
            onClick={() => setOpen(open === "columns" ? null : "columns")}
          >
            <Icon name="columns" size={14} /> {applicationsColumns()}
            {/* A space between the label and the count, so the text shown
                reads as the start of the button's spoken name. */}
            {columns.hidden.length > 0 && " "}
            {columns.hidden.length > 0 && (
              <span className="app-columns-hidden" aria-hidden="true">
                <Icon name="eyeOff" size={13} />
                {number(columns.hidden.length)}
              </span>
            )}
          </Button>
        )}
      </div>

      <Menu isOpen={open === "filter"} onClose={() => setOpen(null)} anchor={filterButton} label={applicationsFilterMenu()}>
        {groups.filter((group) => group.items.length > 0).map((group) => (
          <MenuGroup key={group.label} label={group.label}>
            {group.items.map(({ id, count }) => (
              <MenuCheck
                key={id}
                checked={filter.quick.includes(id)}
                onChange={() => toggleQuick(id)}
                count={number(count)}
              >
                {nameOf(id)}
              </MenuCheck>
            ))}
          </MenuGroup>
        ))}
        <MenuGroup label={applicationsFilterWhile()}>
          {MODES.map(([mode, label, hint]) => (
            <MenuRadio
              key={mode}
              name="app-filter-mode"
              checked={filter.mode === mode}
              onChange={() => onFilter({ mode })}
              hint={hint()}
            >
              {label()}
            </MenuRadio>
          ))}
        </MenuGroup>
      </Menu>

      {columns && (
        <Menu isOpen={open === "columns"} onClose={() => setOpen(null)} anchor={columnsButton} label={applicationsColumns()}>
          <MenuGroup label={applicationsColumnsShow()}>
            {columns.all.map((column) => {
              const shown = !columns.hidden.includes(column.id);
              // The last shown column cannot go: a view always shows one.
              const last = !columns.anchored && shown && columns.hidden.length === columns.all.length - 1;
              return (
                <MenuCheck
                  key={column.id}
                  checked={shown}
                  disabled={last}
                  title={last ? applicationsColumnHideLast() : undefined}
                  count={column.count == null ? undefined : number(column.count)}
                  onChange={() => columns.onHide(column.id, shown)}
                >
                  {column.name}
                </MenuCheck>
              );
            })}
          </MenuGroup>
          <MenuGroup>
            <MenuItem icon="eye" disabled={columns.hidden.length === 0} onSelect={columns.onShowAll}>
              {applicationsColumnsShowAll()}
            </MenuItem>
            {columns.onReset && (
              <MenuItem icon="undo" disabled={columns.asFirst} onSelect={columns.onReset}>
                {applicationsListColumnsReset()}
              </MenuItem>
            )}
          </MenuGroup>
        </Menu>
      )}
    </>
  );
  if (place) return place.slot ? createPortal(tools, place.slot) : null;
  return <div className="app-toolbar app-pipeline-toolbar" data-selection="chrome" ref={toolbarRef}>{tools}</div>;
}
