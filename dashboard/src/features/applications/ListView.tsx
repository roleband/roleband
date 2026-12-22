import { useViewChoices } from "../../hooks/viewChoices";
import { useCallback, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { Link, useLocation, useSearchParams } from "react-router-dom";
import type { ApplicationCard } from "../../api";
import { useJobActions, useJobWorkspace } from "../../context/JobWorkspace";
import type { StageSlug } from "../../copy/vocabulary";
import { daysAgo } from "../../copy/format";
import { BAND_LABEL, companyName, relDays } from "../../format";
import { usePayCoverage } from "../../payCoverage";
import { baseShown } from "../../payShown";
import { CompareBeacon } from "../../patterns/jobs/CompareBeacon";
import { StarButton } from "../../patterns/jobs/JobControls";
import { primaryLocation } from "../../patterns/jobs/location";
import { SortButton } from "../../patterns/jobs/SortButton";
import { AsyncBoundary, Badge, Button, CompanyIcon, Content, EmptyState, Icon, MenuItem } from "../../ui";
import {
  jobsCompare,
  jobsCompareFull,
  jobsCompareFullCap,
  jobsHeadLocation,
  jobsHeadPay,
  jobsHeadRole,
  jobsUnfollowedBadge,
} from "../../copy/gen/jobs";
import { sharedHide } from "../../copy/gen/shared";
import {
  applicationsFactPayNone,
  applicationsBoardLoadFailed,
  applicationsCardActions,
  applicationsCardPostingClosed,
  applicationsCardPostingMaybeMoved,
  applicationsCardPostingMoved,
  applicationsColumnHide,
  applicationsColumnMenu,
  applicationsFactLastActivity,
  applicationsFactLevel,
  applicationsFactPriority,
  applicationsFactsPosting,
  applicationsFactStarred,
  applicationsListColumnLeft,
  applicationsListClear,
  applicationsListClearBoard,
  applicationsListColumnRight,
  applicationsListHeadActions,
  applicationsListHeadNext,
  applicationsMenuLabel,
} from "../../copy/gen/applications";
import { beside, useFocusAfter } from "./focusAfter";
import { PRIORITY_LABEL, priorityOf } from "./priority";
import { PriorityMark } from "./PriorityMark";
import { NoMatches, PipelineEmpty } from "./PipelineEmpty";
import { useRoleLink } from "./roleLink";
import { daysInStage, daysSince, dueOf } from "./board";
import { DueBadge } from "./DueBadge";
import { VIEW_FILTERS, isFiltering, matches, quickCounts } from "./filters";
import {
  ALWAYS_SHOWN,
  DEFAULT_LAYOUT,
  FIRST_ORDER,
  placeColumn,
  placedBand,
  readListLayout,
  readSort,
  sortRows,
  stepColumn,
  changeListLayout,
  resetListLayout,
  writeSort,
  type ListColumn,
  type ListRow,
  type ListSort,
} from "./listRows";
import { PipelineToolbar, quickFilterMenu } from "./PipelineToolbar";
import { cardNoticeKind } from "./postingNotice";
import { CardComposer } from "./CardComposer";
import type { WordsKind } from "./CaptureParts";
import { StageMenu } from "./StageMenu";
import type { useBoardController } from "./useBoardController";
import { usePostings } from "./usePostings";
import { useStageAsk } from "./useStageAsk";
import { useReorder, ReorderMenu } from "./useReorder";
import { useViewFilter } from "./useViewFilter";
import { firstStepWords } from "./stepWords";


/** Each column's header, and the sort it chooses. A city is not a rank, so
 *  Location sorts nothing. */
const HEAD: Record<ListColumn, { name: () => string; sort?: ListSort; num?: boolean }> = {
  role: { name: jobsHeadRole, sort: "role" },
  pay: { name: jobsHeadPay, sort: "pay", num: true },
  location: { name: jobsHeadLocation },
  level: { name: applicationsFactLevel, sort: "level" },
  next: { name: applicationsListHeadNext, sort: "next" },
  posting: { name: applicationsFactsPosting, sort: "posting" },
  saved: { name: applicationsFactStarred, sort: "saved" },
  priority: { name: applicationsFactPriority, sort: "priority" },
  activity: { name: applicationsFactLastActivity, sort: "activity" },
};

/** The List's sort, kept in its own address beside its filter. Choosing a
 *  sort replaces the entry and keeps what the entry holds besides. */
function useListSort() {
  const [params, setParams] = useSearchParams();
  const { state } = useLocation();
  const { sort, order } = readSort(params);
  const choose = useCallback(
    (next: ListSort) => {
      setParams((current) => {
        const was = readSort(current);
        const nextOrder = was.sort === next ? (was.order === "asc" ? "desc" : "asc") : FIRST_ORDER[next];
        return writeSort(current, next, nextOrder);
      }, { replace: true, state });
    },
    [setParams, state],
  );
  return { sort, order, choose };
}

function NextStep({ card, now }: { card: ApplicationCard; now: Date }) {
  const due = dueOf(card);
  const step = firstStepWords(card);
  const what = due?.kind === "interview" ? card.next_interview?.label : step;
  if (!due && !step) return null;
  return (
    <span className="app-list-next">
      {what && <span className="app-list-next-what"><Content text={what} /></span>}
      {due && <DueBadge due={due} now={now} />}
    </span>
  );
}

interface RowActions {
  onMove: (card: ApplicationCard, stage: StageSlug) => void;
  /** The star: the role leaves the pipeline. */
  onRemove: (card: ApplicationCard) => void;
  onHide: (card: ApplicationCard) => void;
}

function Row({ row, now, columns, actions, match }: {
  row: ListRow;
  now: Date;
  columns: readonly ListColumn[];
  actions: RowActions;
  match?: boolean;
}) {
  const { card, job } = row;
  const { viewedIds, compareIds, compareFull, compareCap } = useJobWorkspace();
  const { toggleCompare } = useJobActions();
  const cover = usePayCoverage();
  const [menuButton, setMenuButton] = useState<HTMLButtonElement | null>(null);
  const [menuOpen, setMenuOpen] = useState(false);
  const [composing, setComposing] = useState<WordsKind | null>(null);
  const role = useRoleLink();
  const company = companyName(card.company);
  const unread = job != null && job.viewed_at == null && !viewedIds.has(card.job_id);
  const compareOn = compareIds.has(card.job_id);
  const full = compareFull && !compareOn;
  const fullReason = compareCap === undefined ? jobsCompareFull() : jobsCompareFullCap({ cap: compareCap });
  const fullReasonId = `app-list-full-${card.job_id}`;
  const base = job ? baseShown(job, cover) : null;
  const where = job ? primaryLocation(job.locations) : null;
  const band = placedBand(job);
  const mark = cardNoticeKind(card);
  // In Considering the stage began when the role was saved.
  const savedFor = daysInStage(card, now);
  const quietFor = card.last_activity_at ? daysSince(card.last_activity_at, now) : null;

  const cells: Record<ListColumn, () => ReactNode> = {
    role: () => (
      <th key="role" scope="row" className="app-list-role" data-col="role">
        <span className="app-list-company">
          <CompanyIcon slug={card.company} display={company} size={16} />
          <span data-selection="content"><Content text={company} /></span>
        </span>
        <Link {...role(card)} className="app-list-title" data-selection="content">
          <Content text={card.title} />
        </Link>
      </th>
    ),
    // A role with no base says so faintly, so a blank never reads as a load
    // that has not finished.
    pay: () => base && (
      <span className={base.text ? "comp" : "app-list-none"} title={base.hint}>
        {base.text || applicationsFactPayNone()}
        {base.hint && <span className="sr-only"> {base.hint}</span>}
      </span>
    ),
    location: () => where?.city && (
      <span title={where.others.length ? [where.city, ...where.others].join(" · ") : undefined}>
        <Content text={where.city} />
        {where.others.length > 0 && <span className="app-list-more"> +{where.others.length}</span>}
      </span>
    ),
    level: () => band && (BAND_LABEL[band] ?? band),
    next: () => <NextStep card={card} now={now} />,
    posting: () => mark === "closed"
      ? <Badge tone="danger" variant="tint" size="sm">{applicationsCardPostingClosed()}</Badge>
      : mark === "moved" || mark === "maybe_moved"
      ? (
        <Badge tone="neutral" variant="soft" shape="tag">
          {mark === "moved" ? applicationsCardPostingMoved() : applicationsCardPostingMaybeMoved()}
        </Badge>
      )
      : mark === "unscanned"
      ? <Badge tone="neutral" variant="soft" shape="tag">{jobsUnfollowedBadge()}</Badge>
      : job && <span className="app-list-age">{relDays(job.listed_days)}</span>,
    priority: () => (
      priorityOf(card) !== "none" && (
        <span className="app-list-priority">
          <PriorityMark level={priorityOf(card)} />
          {PRIORITY_LABEL[priorityOf(card)]()}
        </span>
      )
    ),
    saved: () => savedFor != null && <span className="app-list-age">{daysAgo(savedFor)}</span>,
    activity: () => quietFor != null && relDays(quietFor),
  };

  return (
    <tr
      className="app-list-row"
      data-job-id={card.job_id}
      data-unread={unread || undefined}
      data-match={match == null ? undefined : String(match)}
    >
      {columns.map((column) => column === "role"
        ? cells.role()
        : <td key={column} className={HEAD[column].num ? "num" : undefined} data-col={column}>{cells[column]()}</td>)}
      {/* Compare and the star stay in reach; every move, Hide among
          them, is in the menu. The star takes the role out of the pipeline,
          so the menu does not offer that again. */}
      <td className="app-list-actions">
        <span className="app-list-actions-set">
          {/* Full: still focusable, with the reason as its description. */}
          <Button
            variant="icon"
            size="sm"
            aria-label={jobsCompare()}
            aria-pressed={compareOn}
            aria-disabled={full || undefined}
            aria-describedby={full ? fullReasonId : undefined}
            title={full ? fullReason : jobsCompare()}
            onClick={() => {
              if (!full) toggleCompare(card.job_id);
            }}
          >
            <Icon name={compareOn ? "check" : "compare"} size={14} />
          </Button>
          {full && <span id={fullReasonId} className="sr-only">{fullReason}</span>}
          <StarButton on={card.starred} size={16} onToggle={() => actions.onRemove(card)} />
          <Button
            ref={setMenuButton}
            variant="icon"
            size="sm"
            className="app-list-menu"
            aria-label={applicationsCardActions({ title: card.title })}
            aria-haspopup="dialog"
            aria-expanded={menuOpen}
            onClick={() => setMenuOpen((open) => !open)}
          >
            <Icon name="more" size={14} />
          </Button>
          <StageMenu
            current={card.stage}
            label={applicationsMenuLabel({ title: card.title })}
            anchor={menuButton}
            isOpen={menuOpen}
            onClose={() => setMenuOpen(false)}
            onMove={(next) => {
              setMenuOpen(false);
              actions.onMove(card, next);
            }}
            onCapture={(kind) => {
              // The menu's button opened all this, and the composer gives the
              // keyboard back to it: it is the composer's opener, not the menu.
              menuButton?.focus();
              setMenuOpen(false);
              setComposing(kind);
            }}
          >
            <MenuItem
              onSelect={() => {
                setMenuOpen(false);
                actions.onHide(card);
              }}
            >
              {sharedHide()}
            </MenuItem>
          </StageMenu>
          <CardComposer card={card} kind={composing} anchor={menuButton} align="end" onClose={() => setComposing(null)} />
        </span>
      </td>
      <td className="app-list-margin" aria-hidden="true" />
    </tr>
  );
}

/** Whether the table is wider than its frame, so it scrolls sideways, and
 *  how wide the frame's own vertical scrollbar is: a scrollbar that takes
 *  room (one that does not overlay) stands at the frame's right edge, past
 *  the pinned margin, and the compare beacon steps in by its width to stay in
 *  the margin. The frame is a node, not a ref: it mounts only once the
 *  applications load. */
function useOverflowing(node: HTMLDivElement | null, version: unknown) {
  const [overflowing, setOverflowing] = useState(false);
  const [scrollbar, setScrollbar] = useState(0);
  useLayoutEffect(() => {
    if (!node) return;
    const measure = () => {
      setOverflowing(node.scrollWidth > node.clientWidth + 1);
      setScrollbar(Math.max(0, node.offsetWidth - node.clientWidth));
    };
    measure();
    const observer = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(measure);
    observer?.observe(node);
    if (node.firstElementChild) observer?.observe(node.firstElementChild);
    return () => observer?.disconnect();
  }, [node, version]);
  return { overflowing, scrollbar };
}

/** The List: the backlog, every role still in Considering, as a row of a
 * table with its posting's facts beside it. A role leaves it the moment work
 * on it starts, for the Board. It owns its filter, its sort and its columns;
 * the page lends it only the applications. A row's title opens the
 * application, and its last cell holds Compare, the star and a menu with
 * the moves a role in Considering can make. A header sorts, drags to a new place,
 * and its menu moves or hides it. */
export function ListView({ board, now }: {
  board: ReturnType<typeof useBoardController>;
  /** The page's clock, so a row's due date reads as the board's does. */
  now: Date;
}) {
  const { resource, move, remove, dismiss } = board;
  const cards = useMemo(() => board.cards.filter((card) => card.stage === "saved"), [board.cards]);
  const [filter, setFilter] = useViewFilter("list");
  const { sort, order, choose } = useListSort();
  // Read each render from the view choices, so a read that answers after the
  // table drew arranges it.
  useViewChoices();
  const layout = readListLayout();
  const counts = useMemo(() => quickCounts(cards, now, VIEW_FILTERS.list), [cards, now]);
  const postings = usePostings(cards);
  const host = useRef<HTMLDivElement>(null);
  // A row that leaves the List hands focus to the role beside it, or to the
  // search when it was the last; a hidden column to the column beside it.
  const focusAfter = useFocusAfter();
  const search = () => document.querySelector<HTMLElement>(".app-pipeline-toolbar .app-pipeline-search input");
  const rowOf = (jobId: number) => host.current?.querySelector(`tr[data-job-id="${jobId}"]`);
  const besideRow = (jobId: number) => {
    const row = rowOf(jobId);
    return beside(row, row?.parentElement?.children ?? [], ".app-list-title");
  };
  const leaving = (jobId: number) => {
    const next = besideRow(jobId);
    focusAfter(() => next ?? search());
  };
  // A move out of Considering takes the row away; one that changes nothing
  // leaves focus on the row's own menu.
  const moveKeepingFocus: typeof move = (card, stage, interview) => {
    const next = besideRow(card.job_id);
    const follow = () => focusAfter(() => rowOf(card.job_id)?.querySelector<HTMLElement>(".app-list-menu") ?? next ?? search());
    // A move that asks for an interview waits in its form, which keeps focus
    // until the move lands.
    if (!interview) {
      follow();
      return move(card, stage);
    }
    return move(card, stage, interview).then((moved) => {
      if (moved) follow();
      return moved;
    });
  };
  const { ask, dialog } = useStageAsk(moveKeepingFocus);
  const [frame, setFrame] = useState<HTMLDivElement | null>(null);
  const filtering = isFiltering(filter);
  const highlight = filtering && filter.mode === "highlight";
  const shown = layout.order.filter((column) => !layout.hidden.includes(column));
  const { overflowing, scrollbar } = useOverflowing(frame, shown.join());
  const asFirst = layout.order.join() === DEFAULT_LAYOUT.order.join()
    && [...layout.hidden].sort().join() === [...DEFAULT_LAYOUT.hidden].sort().join();

  const actions: RowActions = {
    onMove: ask,
    onRemove: (card) => {
      leaving(card.job_id);
      remove(card);
    },
    onHide: (card) => {
      leaving(card.job_id);
      dismiss(card);
    },
  };
  const hideKeepingFocus = (column: ListColumn) => {
    const heads = host.current?.querySelectorAll("thead th[data-col]") ?? [];
    const here = host.current?.querySelector(`thead th[data-col="${column}"]`);
    const next = beside(here, heads, ".app-list-head-menu");
    focusAfter(() => next ?? document.querySelector<HTMLElement>(".app-pipeline-toolbar .app-columns-button"));
    changeListLayout((was) => ({ ...was, hidden: [...was.hidden, column] }));
  };

  const all = sortRows(cards.map((card) => ({ card, job: postings.get(card.job_id) })), sort, order, now, companyName);
  const rows = filtering && !highlight ? all.filter((row) => matches(row.card, filter, now)) : all;

  const dnd = useReorder<ListColumn>({
    axis: "x",
    onPlace: (column, over, side) => changeListLayout((was) => ({ ...was, order: placeColumn(was, column, over, side) })),
  });

  const head = (column: ListColumn, index: number) => {
    const { name, sort: key, num } = HEAD[column];
    const label = name();
    const active = key != null && sort === key;
    return (
      <th
        key={column}
        scope="col"
        className={num ? "num" : undefined}
        data-col={column}
        aria-sort={active ? (order === "asc" ? "ascending" : "descending") : undefined}
        {...dnd.itemProps(column)}
      >
        <span className="app-list-head">
          {key ? (
            <SortButton shown={label} spoken={label} active={active} order={order} onSort={() => choose(key)} />
          ) : <span className="app-list-head-name">{label}</span>}
          <ReorderMenu
            label={applicationsColumnMenu({ column: label })}
            icon="more"
            className="app-list-head-menu"
            back={{ icon: "arrowLeft", text: applicationsListColumnLeft() }}
            forward={{ icon: "arrowRight", text: applicationsListColumnRight() }}
            first={index === 0}
            last={index === shown.length - 1}
            draggable={false}
            onStep={(by) => changeListLayout((was) => ({ ...was, order: stepColumn(was, column, by) }))}
            extra={column === ALWAYS_SHOWN ? undefined : { icon: "eyeOff", text: applicationsColumnHide(), onSelect: () => hideKeepingFocus(column) }}
          />
        </span>
      </th>
    );
  };

  return (
    <>
      <PipelineToolbar
        filter={filter}
        onFilter={setFilter}
        {...quickFilterMenu(counts)}
        columns={{
          all: layout.order.filter((column) => column !== ALWAYS_SHOWN).map((column) => ({ id: column, name: HEAD[column].name() })),
          hidden: layout.hidden,
          onHide: (column, hide) => changeListLayout((was) => ({
            ...was, hidden: hide ? [...was.hidden, column] : was.hidden.filter((one) => one !== column),
          })),
          onShowAll: () => changeListLayout((was) => ({ ...was, hidden: [] })),
          anchored: true,
          onReset: resetListLayout,
          asFirst,
        }}
      />
      <AsyncBoundary
        resource={resource}
        failed={applicationsBoardLoadFailed()}
        isEmpty={(data) => data.applications.length === 0}
        empty={<PipelineEmpty />}
      >
        {() => cards.length === 0 ? (
          <EmptyState title={applicationsListClear()}>
            <Link to="/pipeline/board">{applicationsListClearBoard()}</Link>
          </EmptyState>
        ) : rows.length === 0 ? (
          <NoMatches />
        ) : (
          <div
            className="app-list-host job-margin-host"
            ref={host}
            style={scrollbar ? ({ "--app-list-scrollbar": `${scrollbar}px` } as React.CSSProperties) : undefined}
          >
            <div className="app-list-scroll" ref={setFrame} data-overflowing={overflowing || undefined}>
              <table className="data-table app-list" data-highlight={highlight ? "" : undefined} data-dragging={dnd.dragging ? "" : undefined}>
                <thead data-selection="chrome">
                  <tr>
                    {shown.map(head)}
                    <th scope="col" className="app-list-actions"><span className="sr-only">{applicationsListHeadActions()}</span></th>
                    <td className="app-list-margin" aria-hidden="true" />
                  </tr>
                </thead>
                <tbody>
                  {rows.map((row) => (
                    <Row
                      key={row.card.job_id}
                      row={row}
                      now={now}
                      columns={shown}
                      actions={actions}
                      match={highlight ? matches(row.card, filter, now) : undefined}
                    />
                  ))}
                </tbody>
              </table>
            </div>
            <CompareBeacon host={host} anchorVersion={rows} />
          </div>
        )}
      </AsyncBoundary>
      {dialog}
    </>
  );
}
