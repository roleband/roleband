import { useCallback, useContext, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import type { ApplicationBoard, ApplicationCalendarItem, ApplicationCard, ApplicationCardInterview, ApplicationStep } from "../../api";
import { date as formatDate, time as formatTime } from "../../copy/format";
import { companyName } from "../../format";
import type { AsyncResource } from "../../hooks/useAsyncResource";
import { prefersReducedMotion } from "../../hooks/reducedMotion";
import { useMeasuredCssSize } from "../../hooks/useMeasuredCssSize";
import { AsyncBoundary, Button, CompanyIcon, Content, ExternalLink, Icon } from "../../ui";
import {
  applicationsBoardLoadFailed,
  applicationsMonthLegendInterview,
  applicationsNextInterviewJoin,
  applicationsNextInterviewJoinLabel,
  applicationsNextInterviewMeta,
  applicationsUpnextAllDay,
  applicationsUpnextDay,
  applicationsUpnextDoneLabel,
  applicationsUpnextEmpty,
  applicationsUpnextOutcome,
  applicationsUpnextOverdue,
  applicationsUpnextStepWhen,
} from "../../copy/gen/applications";
import { useRoleLink } from "./roleLink";
import { NoMatches, PipelineEmpty } from "./PipelineEmpty";
import { AddToCalendar } from "./AddToCalendar";
import { DueBadge } from "./DueBadge";
import { upNext, type UpNextItem } from "./dueByDay";
import { beside, useFocusAfter } from "./focusAfter";
import { FORMAT_LABEL, OUTCOME_LABEL } from "./interviewWords";
import { VIEW_FILTERS, isFiltering, matches, quickCounts } from "./filters";
import { dayKey } from "./monthGrid";
import { OutcomeAsk } from "./OutcomeAsk";
import { PipelineRowContext } from "./pipelineRow";
import { PipelineToolbar, quickFilterMenu } from "./PipelineToolbar";
import { useRowMotion } from "./rowMotion";
import { UpNextMonth } from "./UpNextMonth";
import { useViewFilter } from "./useViewFilter";
import { stepWords } from "./stepWords";

/** The key a calendar item and an Up next row share when they are one thing. */
const itemKey = (item: UpNextItem) =>
  item.kind === "step" ? `step-${item.step.id}` : `interview-${item.interview.id}`;
const calendarKey = (item: ApplicationCalendarItem) =>
  item.kind === "interview" ? `interview-${item.interview_id}` : `step-${item.step_id}`;

const NO_CARDS: readonly ApplicationCard[] = [];

type Outcome = keyof typeof OUTCOME_LABEL;

/** What Up next can do to a row in place; the page lends it the board's own
 *  writes. */
export interface UpNextActions {
  onFinishStep: (card: ApplicationCard, step: ApplicationStep) => void;
  onSetOutcome: (card: ApplicationCard, interview: ApplicationCardInterview, outcome: Outcome) => void;
}

/** The right side of a row: when it falls, and the one thing to do there. A
 *  row sits under its day, so a coming round says only its time; a step says
 *  it is due by the day's end, or how late it is. */
function RowSide({ item, now, actions }: { item: UpNextItem; now: Date; actions: UpNextActions }) {
  if (item.kind === "step") {
    return item.at.getTime() < now.getTime()
      ? <DueBadge due={{ kind: "step", at: item.at, on: item.at }} now={now} />
      : <span className="app-upnext-when">{applicationsUpnextStepWhen()}</span>;
  }
  const { interview, card } = item;
  if (item.kind === "outcome") {
    return (
      <>
        <span className="app-upnext-when">{formatDate(item.at, "weekday")}</span>
        <OutcomeAsk interview={interview} onOutcome={(outcome) => actions.onSetOutcome(card, interview, outcome)} />
      </>
    );
  }
  const when = interview.all_day ? applicationsUpnextAllDay() : formatTime(item.at);
  return (
    <>
      {/* Before the time, so every row's time ends on one edge. */}
      <AddToCalendar interview={interview} role={card} />
      <span className="app-upnext-when">
        {interview.format ? applicationsNextInterviewMeta({ when, format: FORMAT_LABEL[interview.format]() }) : when}
      </span>
      {interview.link && (
        <ExternalLink href={interview.link} label={applicationsNextInterviewJoinLabel({ label: interview.label })}>
          {applicationsNextInterviewJoin()}
        </ExternalLink>
      )}
    </>
  );
}

function ItemRow({ item, now, match, picked, actions }: {
  item: UpNextItem;
  now: Date;
  match?: boolean;
  picked: boolean;
  actions: UpNextActions;
}) {
  const role = useRoleLink();
  const { card } = item;
  const company = companyName(card.company);
  const step = item.kind === "step" ? stepWords(item.step) : "";
  return (
    <li
      className="app-upnext-item"
      data-kind={item.kind}
      data-job-id={card.job_id}
      data-step-id={item.kind === "step" ? item.step.id : undefined}
      data-match={match == null ? undefined : String(match)}
      data-picked={picked || undefined}
    >
      {item.kind === "step" ? (
        <Button
          variant="icon"
          size="sm"
          className="ui-btn-tick app-upnext-tick"
          aria-label={applicationsUpnextDoneLabel({ step })}
          onClick={() => item.kind === "step" && actions.onFinishStep(card, item.step)}
        >
          <Icon name="check" size={14} />
        </Button>
      ) : (
        <span className="app-upnext-mark" role="img" aria-label={applicationsMonthLegendInterview()}>
          <Icon name="calendar" size={14} />
        </span>
      )}
      <div className="app-upnext-what">
        <span className="app-upnext-name">
          <Content text={item.kind === "step" ? step : item.interview.label} />
        </span>
        <Link {...role(card, "workspace")} className="app-tile-open app-upnext-role">
          <CompanyIcon slug={card.company} display={company} size={16} />
          <span>{company}</span>
          <span className="app-upnext-title"><Content text={card.title} /></span>
        </Link>
      </div>
      <div className="app-upnext-side">
        <RowSide item={item} now={now} actions={actions} />
      </div>
    </li>
  );
}

/** The pipeline's daily door: every interview and dated next step, by the
 *  day it falls on, with what is overdue first, beside the month they fall
 *  in. A day picked in the month marks its rows here and, on a click, brings
 *  the first of them into view. Each row opens its application. It owns its
 *  filter, which matches a row by the application it belongs to, in the list
 *  and the month alike; the page lends it only the applications. */
export function UpNext({ resource, now, actions }: {
  resource: AsyncResource<ApplicationBoard>;
  /** The page's clock, so a row says the same day the board's card does. */
  now: Date;
  actions: UpNextActions;
}) {
  const [filter, setFilter] = useViewFilter("up_next");
  const filtering = isFiltering(filter);
  const highlight = filtering && filter.mode === "highlight";
  const hits = (item: UpNextItem) => matches(item.card, filter, now);
  // Read once per (applications, clock): the list, its counts and the month's
  // marks all come from this one grouping.
  const cards = resource.data?.applications ?? NO_CARDS;
  const all = useMemo(() => upNext(cards, now), [cards, now]);
  // The quick filters count the applications that have a row here.
  const counts = useMemo(
    () => quickCounts([...new Set(all.flatMap((day) => day.items.map((item) => item.card)))], now, VIEW_FILTERS.up_next),
    [all, now],
  );
  const days = useMemo(
    () => filtering && !highlight
      ? all.map((day) => ({ ...day, items: day.items.filter((item) => matches(item.card, filter, now)) })).filter((day) => day.items.length > 0)
      : all,
    [all, filter, filtering, highlight, now],
  );
  const listed = useMemo(() => new Set(days.flatMap((day) => day.items.map(itemKey))), [days]);
  const inAgenda = useCallback((item: ApplicationCalendarItem) => listed.has(calendarKey(item)), [listed]);
  const keep = (card: ApplicationCard) => {
    if (!filtering) return { shown: true };
    const hit = matches(card, filter, now);
    return highlight ? { shown: true, match: hit } : { shown: hit };
  };
  // The day picked in the month, and how many times a pick asked to be
  // scrolled to: picking the same day again brings it back into view.
  const [picked, setPicked] = useState({ day: dayKey(now), scrolls: 0 });
  const agendaRef = useRef<HTMLDivElement>(null);
  // The month and a picked day's heading sit under the docked toolbar.
  const place = useContext(PipelineRowContext);
  const toolbar = useRef<HTMLDivElement>(null);
  const docked = useRef<HTMLElement | null>(null);
  const split = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    docked.current = place ? place.row : toolbar.current;
  });
  useMeasuredCssSize({ rootRef: split, elementRef: docked, property: "--app-upnext-toolbar-h" });
  useEffect(() => {
    if (!picked.scrolls) return;
    const row = agendaRef.current?.querySelector<HTMLElement>(".app-upnext-item[data-picked]");
    row?.closest("section")?.scrollIntoView({
      block: "start",
      behavior: prefersReducedMotion() ? "auto" : "smooth",
    });
  }, [picked.scrolls]);
  const pickDay = (day: Date, { scroll }: { scroll: boolean }) =>
    setPicked((was) => ({ day: dayKey(day), scrolls: was.scrolls + (scroll ? 1 : 0) }));
  const focusAfter = useFocusAfter();
  // A ticked step finishes in its place and the days under it close up
  // (rowMotion.ts); a day it alone fills goes with it.
  const ghosts = useRef<HTMLDivElement>(null);
  const rows = useRowMotion({
    scope: () => agendaRef.current,
    layer: () => ghosts.current,
    movable: (scope) => [...scope.querySelectorAll<HTMLElement>(".app-upnext-day-name, .app-upnext-item")],
  });
  // A tick or an outcome takes its row away: the keyboard goes on to the row
  // after, else the one before, read while the row is still drawn, and only
  // once the row has gone, so a write that keeps it leaves focus where it is.
  const rowActions = useMemo<UpNextActions>(() => {
    // A tick is pressed in its row. An outcome is chosen in the menu its
    // row's question opens, which stands outside the row: that row is found
    // by the role it belongs to.
    // The rows listed, less the copies of finished ones still fading out in
    // the layer beside them: those are inert and never take focus.
    const live = (selector: string) => [...(agendaRef.current?.querySelectorAll<HTMLElement>(selector) ?? [])]
      .filter((row) => !row.closest(".app-row-ghosts"));
    const handOn = (row = document.activeElement?.closest(".app-upnext-item")) => {
      const next = beside(row, live(".app-upnext-item"), "button, a[href]");
      if (row && next) focusAfter(() => (row.isConnected ? null : next));
    };
    return {
      onFinishStep: (card, step) => {
        handOn();
        const listed = () => live(`.app-upnext-item[data-step-id="${step.id}"]`)[0] ?? null;
        const row = listed();
        const day = row?.closest<HTMLElement>(".app-upnext-day");
        const alone = day != null && day.querySelectorAll(".app-upnext-item").length < 2;
        if (row) rows.finish(alone ? day : row, listed);
        actions.onFinishStep(card, step);
      },
      onSetOutcome: (card, interview, outcome) => {
        handOn(live(`.app-upnext-item[data-kind="outcome"][data-job-id="${card.job_id}"]`)[0]);
        actions.onSetOutcome(card, interview, outcome);
      },
    };
  }, [actions, focusAfter, rows]);

  return (
    <>
      <PipelineToolbar toolbarRef={toolbar} filter={filter} onFilter={setFilter} {...quickFilterMenu(counts)} />
      <AsyncBoundary
        resource={resource}
        failed={applicationsBoardLoadFailed()}
        isEmpty={(data) => data.applications.length === 0}
        empty={<PipelineEmpty />}
      >
        {(board) => (
          <div className="app-upnext-split" ref={split}>
            <div className="app-upnext-list" ref={agendaRef}>
              {agenda()}
              <div ref={ghosts} className="app-row-ghosts" aria-hidden="true" />
            </div>
            <UpNextMonth
              cards={board.applications}
              now={now}
              picked={picked.day}
              keep={keep}
              inAgenda={inAgenda}
              onPickDay={pickDay}
            />
          </div>
        )}
      </AsyncBoundary>
    </>
  );

  function agenda() {
    if (all.length === 0) {
      return <p className="app-column-empty app-upnext-empty">{applicationsUpnextEmpty()}</p>;
    }
    if (days.length === 0) return <NoMatches />;
    return (
      <div className="app-upnext" data-highlight={highlight ? "" : undefined}>
        {days.map((day) => {
          const first = day.items[0].at;
          const heading = day.key === "overdue"
            ? applicationsUpnextOverdue()
            : day.key === "outcome"
              ? applicationsUpnextOutcome()
              : applicationsUpnextDay({ offset: day.key, date: formatDate(first, "weekday") });
          const id = `app-upnext-${day.key}`;
          return (
            <section key={String(day.key)} className="app-upnext-day" aria-labelledby={id} data-overdue={day.key === "overdue" || undefined}>
              <h2 id={id} className="app-upnext-day-name">{heading}</h2>
              <ul>
                {day.items.map((item) => (
                  <ItemRow
                    key={itemKey(item)}
                    item={item}
                    now={now}
                    actions={rowActions}
                    match={highlight ? hits(item) : undefined}
                    picked={picked.day === dayKey(item.at)}
                  />
                ))}
              </ul>
            </section>
          );
        })}
      </div>
    );
  }
}
