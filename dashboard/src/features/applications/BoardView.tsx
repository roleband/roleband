import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type CSSProperties } from "react";
import type { ApplicationCard } from "../../api";
import { STAGE_LABEL } from "../../copy/vocabulary";
import { useViewChoices } from "../../hooks/viewChoices";
import { AsyncBoundary, Button, Icon, Menu, MenuGroup, MenuItem } from "../../ui";
import {
  applicationsBoardLoadFailed,
  applicationsBoardScrollBack,
  applicationsBoardScrollOn,
  applicationsColumnCountOf,
  applicationsColumnHide,
  applicationsColumnHideLast,
  applicationsColumnMenu,
} from "../../copy/gen/applications";
import { ApplicationTile } from "./ApplicationTile";
import { useBoardTravel } from "./boardTravel";
import { COLUMNS, byStage, type ColumnDef, type ColumnId } from "./board";
import { columnName, readHiddenColumns, writeHiddenColumns } from "./columnView";
import { VIEW_FILTERS, isFiltering, matches, quickCounts } from "./filters";
import { beside, useFocusAfter } from "./focusAfter";
import { NoMatches, PipelineEmpty } from "./PipelineEmpty";
import { PipelineToolbar, quickFilterMenu } from "./PipelineToolbar";
import { StageRing } from "./StageRing";
import type { useBoardController } from "./useBoardController";
import { useCardDrag } from "./useCardDrag";
import { stepColumns, useScrollEdges } from "./useScrollEdges";
import { useStageAsk } from "./useStageAsk";
import { useViewFilter } from "./useViewFilter";

/** How long a moved card wears its mark in its new place, from the move:
 *  the travel there (`--app-duration-slow`), a hold of 400 ms, and the fade
 *  (`--app-duration-slow` again), as `.app-tile[data-landed]::after` plays
 *  them in applications.css. Under reduced motion the mark holds as long and
 *  goes at once. */
const LANDED_MS = 260 + 400 + 260;

/** One column's ⋯ menu. Hiding is the one thing it does; the last shown
 *  column cannot hide, so the board is never empty of columns. */
function ColumnMenu({ name, last, onHide }: { name: string; last: boolean; onHide: () => void }) {
  const [button, setButton] = useState<HTMLButtonElement | null>(null);
  const [open, setOpen] = useState(false);
  const label = applicationsColumnMenu({ column: name });
  return (
    <>
      <Button
        ref={setButton}
        variant="icon"
        size="sm"
        className="app-column-menu"
        aria-label={label}
        aria-haspopup="dialog"
        aria-expanded={open}
        onClick={() => setOpen((was) => !was)}
      >
        <Icon name="more" size={16} />
      </Button>
      <Menu isOpen={open} onClose={() => setOpen(false)} anchor={button} label={label}>
        <MenuGroup>
          <MenuItem
            icon="eyeOff"
            disabled={last}
            title={last ? applicationsColumnHideLast() : undefined}
            onSelect={() => {
              setOpen(false);
              onHide();
            }}
          >
            {applicationsColumnHide()}
          </MenuItem>
        </MenuGroup>
      </Menu>
    </>
  );
}

/** The Board: every starred or pursued role as a card in the column of its
 *  stage. It owns its filter, its columns and its moves; the page lends it
 *  only the applications. */
export function BoardView({ board, now }: {
  board: ReturnType<typeof useBoardController>;
  /** The page's clock, so every card measures from the same instant. */
  now: Date;
}) {
  const { cards, resource, move, remove } = board;
  const [filter, setFilter] = useViewFilter("board");
  // Read each render from the view choices, so a read that answers after the
  // board drew hides the columns the person hid.
  useViewChoices();
  const hidden = readHiddenColumns();
  const groups = useMemo(() => byStage(cards, now), [cards, now]);
  const counts = useMemo(() => quickCounts(cards, now, VIEW_FILTERS.board), [cards, now]);
  const filtering = isFiltering(filter);
  const highlight = filter.mode === "highlight";
  /** Cards that do not match leave the board, rather than fade. */
  const narrowed = filtering && !highlight;
  const hits = (card: ApplicationCard) => matches(card, filter, now);
  /** The filters leave nothing on the whole board: one line says so above
   *  it, in place of a "No matches." in every column. */
  const nothingMatches = narrowed && cards.length > 0 && !cards.some(hits);
  const setHidden = (next: ColumnId[]) => writeHiddenColumns(next);

  // A card that leaves its column takes focus with it: the moved card's menu
  // takes it in its new column, or, where it is not drawn (a hidden column, a
  // filter it no longer matches), the card that stood beside it.
  const scroller = useRef<HTMLDivElement | null>(null);
  const [scrollNode, setScrollNode] = useState<HTMLDivElement | null>(null);
  const setScroller = useCallback((node: HTMLDivElement | null) => {
    scroller.current = node;
    setScrollNode(node);
  }, []);
  const edges = useScrollEdges(scrollNode);
  const focusAfter = useFocusAfter();
  // A moved card leaves the column the person is looking at for a place its
  // new column's order picks, so it wears the ring there for a moment.
  const [landed, setLanded] = useState<{ jobId: number } | null>(null);
  useEffect(() => {
    if (!landed) return;
    const timer = window.setTimeout(() => setLanded(null), LANDED_MS);
    return () => window.clearTimeout(timer);
  }, [landed]);
  // A moved card is seen going to its new place (boardTravel.ts).
  const travel = useBoardTravel(scroller);
  const besideCard = (jobId: number) => {
    const tile = scroller.current?.querySelector(`.app-tile[data-job-id="${jobId}"]`);
    const column = tile?.closest(".app-column");
    return beside(tile, column?.querySelectorAll(".app-tile") ?? [], ".app-tile-menu")
      ?? column?.querySelector<HTMLElement>(".app-column-menu");
  };
  const moveKeepingFocus: typeof move = (card, stage, interview) => {
    const fallback = besideCard(card.job_id);
    // Focus follows the card only when the move takes it away: from the card
    // itself, or from the menu or form that moved it, which close. A drag
    // takes the focus from wherever it was (useCardDrag), so after a move made
    // by pointer no control holds it, and no key pressed next lights a ring.
    const active = document.activeElement;
    const keep = active != null && active !== document.body
      && (active.closest(`.app-tile[data-job-id="${card.job_id}"]`) != null || active.closest('[role="dialog"]') != null);
    const follow = () => {
      setLanded({ jobId: card.job_id });
      if (keep) focusAfter(() => scroller.current?.querySelector<HTMLElement>(
        `[data-drop-stage="${stage}"] .app-tile[data-job-id="${card.job_id}"] .app-tile-menu`,
      ) ?? fallback);
    };
    const settled = travel.hold(card.job_id, { defer: interview != null });
    // A move that asks for an interview waits in its form, which keeps focus
    // until the move lands; only then does focus follow the card.
    if (!interview) {
      follow();
      return move(card, stage).finally(settled);
    }
    return move(card, stage, interview).then((moved) => {
      if (moved) follow();
      return moved;
    }).finally(settled);
  };
  const removeKeepingFocus = (card: ApplicationCard) => {
    const fallback = besideCard(card.job_id);
    focusAfter(() => fallback);
    remove(card);
  };
  const hideKeepingFocus = (column: ColumnId) => {
    const sections = scroller.current?.querySelectorAll(".app-column") ?? [];
    const here = scroller.current?.querySelector(`[data-drop-column="${column}"]`);
    const fallback = beside(here, sections, ".app-column-menu");
    focusAfter(() => fallback ?? document.querySelector<HTMLElement>(".app-pipeline-toolbar .app-columns-button"));
    setHidden([...hidden, column]);
  };

  const { ask, dialog } = useStageAsk(moveKeepingFocus);
  // A drop is a move like the menu's, and asks for the same.
  const { drag, handlers } = useCardDrag(scroller, ask, (card) => travel.hold(card.job_id, { carried: true })());
  // A card taken in hand mid-journey stays under the pointer.
  const carrying = drag?.jobId;
  useLayoutEffect(() => {
    if (carrying != null) travel.stop(carrying);
  }, [carrying, travel]);
  /** The stage a drop now would move the dragged card to. */
  const landing = drag && drag.target !== drag.stage ? drag.target : null;

  const shown = COLUMNS.filter((column) => !hidden.includes(column.id));
  const columnTotal = (column: ColumnDef) => column.stages.reduce((sum, stage) => sum + (groups.get(stage)?.length ?? 0), 0);

  return (
    <>
      <PipelineToolbar
        filter={filter}
        onFilter={setFilter}
        {...quickFilterMenu(counts)}
        columns={{
          all: COLUMNS.map((column) => ({ id: column.id, name: columnName(column.id), count: columnTotal(column) })),
          hidden,
          onHidden: setHidden,
        }}
      />
      <AsyncBoundary
        resource={resource}
        failed={applicationsBoardLoadFailed()}
        skeleton={<div className="app-board" aria-hidden="true" />}
        isEmpty={(data) => data.applications.length === 0}
        empty={<PipelineEmpty />}
      >
        {() => (
          <>
            {nothingMatches && <NoMatches />}
            {/* The board scrolls inside a frame that fills the window. An
                edge with more board past it fades, and a button there steps
                one column; the buttons are for a pointer, as Tab already
                brings every card into view. */}
            <div
              className="app-board-frame"
              data-more-back={edges.back || undefined}
              data-more-on={edges.on || undefined}
              data-under={edges.under || undefined}
              style={{ "--app-board-bar-x": `${edges.barX}px`, "--app-board-bar-y": `${edges.barY}px` } as CSSProperties}
            >
              <div className="app-board-scroll" ref={setScroller}>
                <div className="app-board" data-dragging={drag ? "" : undefined} data-highlight={filtering && highlight ? "" : undefined}>
                  {shown.map((column) => {
                    const name = columnName(column.id);
                    const all = columnTotal(column);
                    const matched = column.stages.reduce((sum, stage) => sum + (groups.get(stage) ?? []).filter(hits).length, 0);
                    const sectioned = column.stages.length > 1;
                    return (
                      <section
                        key={column.id}
                        className="app-column"
                        aria-labelledby={`app-column-${column.id}`}
                        data-drop-column={column.id}
                        data-drop-target={!sectioned && landing != null && column.stages.includes(landing) ? "" : undefined}
                      >
                        <div className="app-column-head">
                          <StageRing stage={column.stages[0]} />
                          <h2 id={`app-column-${column.id}`} className="app-column-name">{name}</h2>
                          <span className="app-column-count">
                            {filtering ? applicationsColumnCountOf({ count: matched, total: all }) : all}
                          </span>
                          <ColumnMenu name={name} last={shown.length === 1} onHide={() => hideKeepingFocus(column.id)} />
                        </div>
                        {column.stages.map((stage) => {
                          const every = groups.get(stage) ?? [];
                          const list = narrowed ? every.filter(hits) : every;
                          // A section the filter empties stays as a drop target,
                          // with nothing drawn: the column's line says what matched.
                          const quiet = sectioned && narrowed && list.length === 0;
                          return (
                            <div
                              key={stage}
                              className="app-section"
                              role={sectioned ? "group" : undefined}
                              aria-label={sectioned ? STAGE_LABEL[stage] : undefined}
                              data-drop-stage={stage}
                              data-drop-target={sectioned && landing === stage ? "" : undefined}
                              data-empty={sectioned && every.length === 0 ? "" : undefined}
                            >
                              {sectioned && !quiet && (
                                <h3 className="app-section-name" aria-hidden="true">
                                  {STAGE_LABEL[stage]} <span className="app-column-count">{list.length}</span>
                                </h3>
                              )}
                              {/* An empty lane is its name and its 0, and
                                  a lane the filter empties its "0 of n":
                                  neither is said again in words. */}
                              {list.map((card) => (
                                <ApplicationTile
                                  key={card.job_id}
                                  card={card}
                                  now={now}
                                  onMove={ask}
                                  onRemove={removeKeepingFocus}
                                  drag={handlers(card)}
                                  dragged={drag?.jobId === card.job_id ? drag : null}
                                  match={filtering && highlight ? hits(card) : undefined}
                                  landed={landed?.jobId === card.job_id}
                                />
                              ))}
                            </div>
                          );
                        })}
                      </section>
                    );
                  })}
                </div>
              </div>
              {edges.back && (
                <Button
                  variant="icon"
                  size="sm"
                  className="app-board-step"
                  data-side="back"
                  tabIndex={-1}
                  aria-label={applicationsBoardScrollBack()}
                  onClick={() => scrollNode && stepColumns(scrollNode, -1, ".app-column")}
                >
                  <Icon name="chevronLeft" size={16} />
                </Button>
              )}
              {edges.on && (
                <Button
                  variant="icon"
                  size="sm"
                  className="app-board-step"
                  data-side="on"
                  tabIndex={-1}
                  aria-label={applicationsBoardScrollOn()}
                  onClick={() => scrollNode && stepColumns(scrollNode, 1, ".app-column")}
                >
                  <Icon name="chevronRight" size={16} />
                </Button>
              )}
            </div>
          </>
        )}
      </AsyncBoundary>
      {dialog}
    </>
  );
}
