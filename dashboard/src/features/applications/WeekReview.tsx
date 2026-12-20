import { useMemo } from "react";
import { Link } from "react-router-dom";
import { api, type ApplicationBoard, type ApplicationWeek, type WeekDue } from "../../api";
import { date as formatDate } from "../../copy/format";
import {
  applicationsBoardLoadFailed,
  applicationsQuickOverdue,
  applicationsWeekByAssistant,
  applicationsWeekDue,
  applicationsWeekDueNone,
  applicationsWeekDueInterviews,
  applicationsWeekDueOverdue,
  applicationsWeekDueSteps,
  applicationsWeekEntered,
  applicationsWeekEnteredLabel,
  applicationsWeekFilterDue,
  applicationsWeekFilterMoved,
  applicationsWeekJoined,
  applicationsWeekLoadFailed,
  applicationsWeekLoading,
  applicationsWeekMove,
  applicationsWeekMoved,
  applicationsWeekMovedNone,
  applicationsWeekSpan,
  applicationsWeekStill,
  applicationsWeekStillNone,
  applicationsWeekStillSince,
} from "../../copy/gen/applications";
import { STAGE_LABEL, type StageSlug } from "../../copy/vocabulary";
import { companyName } from "../../format";
import { useJobWorkspace } from "../../context/JobWorkspace";
import { useAsyncResource, useRefetchOn, type AsyncResource } from "../../hooks/useAsyncResource";
import { AsyncBoundary, Button, CompanyIcon, Content, Icon, Msg } from "../../ui";
import { ResourceLoadState } from "../../ui/ResourceLoadState";
import { isFiltering } from "./filters";
import { NoMatches, PipelineEmpty } from "./PipelineEmpty";
import { PipelineToolbar } from "./PipelineToolbar";
import { useRoleLink } from "./roleLink";
import { daysSince } from "./board";
import { recordMoment } from "./recordDays";
import { stepWords } from "./stepWords";
import { useFilterParams } from "./useViewFilter";
import {
  WEEK_DUE_KINDS,
  WEEK_FILTERS,
  dueKind,
  matchesDue,
  matchesMove,
  matchesStill,
  weekCounts,
  type WeekCounts,
  type WeekDueKind,
  type WeekFilter,
  type WeekFilterKind,
} from "./weekFilters";

/* This week: the weekly review. What moved in the last seven days, what is
 * being worked on and did not move, and what is due in the next seven, read
 * from the record Insights' funnel counts (decision 0054). It reports the
 * person's own record and judges nothing. The moves keep the server's order,
 * newest first, and each says its day and clock time, as every history does,
 * so moves of one role on one day read in the order they were made.
 *
 * It filters as the Pipeline's other views do: the search, the Filters menu
 * and the chips of what is on in the Pipeline's row, kept in the address.
 * Under the span, a count of the moves into each stage is a shortcut to that
 * stage's filter, so a count is the rows it shows. */

/** The reviewed week, as local days: six days back and today. */
export function weekOf(now: Date): { start: Date; end: Date } {
  const y = now.getFullYear();
  const m = now.getMonth();
  const d = now.getDate();
  return { start: new Date(y, m, d - 6), end: new Date(y, m, d + 1) };
}

const stage = (slug: string) => STAGE_LABEL[slug as StageSlug];

type WeekMove = ApplicationWeek["moved"][number];

type Named = { job_id: number; company: string; title: string };

function RoleName({ role, stageNow }: { role: Named; stageNow: string }) {
  const link = useRoleLink();
  const company = companyName(role.company);
  return (
    <Link {...link({ ...role, stage: stageNow as StageSlug })} className="app-tile-open app-week-role">
      <CompanyIcon slug={role.company} display={company} size={16} />
      <span><Content text={company} /></span>
      <span className="app-week-title"><Content text={role.title} /></span>
    </Link>
  );
}

/** A move in words. While its stage is a filter that is on, the stage it went
 *  into is lit, so the rows say why they are there. One span, so the name's
 *  gap never splits the sentence. */
function MoveWords({ move, lit }: { move: WeekMove; lit: boolean }) {
  const to = stage(move.to_stage);
  if (!lit) {
    return (
      <span>
        {move.from_stage == null ? applicationsWeekJoined({ to }) : applicationsWeekMove({ from: stage(move.from_stage), to })}
      </span>
    );
  }
  const shown = <span className="app-week-lit">{to}</span>;
  return (
    <span>
      {move.from_stage == null
        ? <Msg of={applicationsWeekJoined} elems={{ to: shown }} />
        : <Msg of={applicationsWeekMove} args={{ from: stage(move.from_stage) }} elems={{ to: shown }} />}
    </span>
  );
}

/** Under Highlight, whether a row matches; unset when nothing fades. */
type Match = boolean | undefined;

function DueRow({ item, stageNow, now, match }: { item: WeekDue; stageNow: string; now: Date; match: Match }) {
  const at = new Date(item.at);
  const words = item.kind === "step" ? stepWords({ text: item.text, kind: item.step_kind }) : item.text;
  return (
    <li className="app-week-item" data-kind={item.kind} data-job-id={item.job_id} data-match={match}>
      <div className="app-week-what">
        <span className="app-week-name"><Content text={words} /></span>
        <RoleName role={item} stageNow={stageNow} />
      </div>
      <span className="app-week-when">
        {dueKind(item, now) === "overdue" ? applicationsWeekDueOverdue() : formatDate(at, "weekday")}
      </span>
    </li>
  );
}

const DUE_NAME: Record<WeekDueKind, () => string> = {
  overdue: applicationsQuickOverdue,
  step: applicationsWeekDueSteps,
  interview: applicationsWeekDueInterviews,
};

const isDueKind = (kind: WeekFilterKind): kind is WeekDueKind => (WEEK_DUE_KINDS as readonly string[]).includes(kind);
const kindName = (kind: WeekFilterKind) => (isDueKind(kind) ? DUE_NAME[kind]() : stage(kind));

interface WeekProps {
  week: ApplicationWeek;
  stages: ReadonlyMap<number, string>;
  now: Date;
  filter: WeekFilter;
  counts: WeekCounts;
  onToggle: (kind: WeekFilterKind) => void;
}

function Week({ week, stages, now, filter, counts, onToggle }: WeekProps) {
  const lastDay = new Date(new Date(week.end).getTime() - 1);
  const stageOf = (jobId: number) => stages.get(jobId) ?? "saved";
  const filtering = isFiltering(filter);
  const highlight = filtering && filter.mode === "highlight";
  // Show only drops the rows that do not match, and a section left with none
  // goes with them; Highlight keeps every row and marks which match.
  const pick = <T,>(rows: readonly T[], hit: (row: T) => boolean) =>
    rows
      .map((row) => ({ row, match: filtering ? hit(row) : true }))
      .filter(({ match }) => highlight || match)
      .map(({ row, match }) => ({ row, match: highlight ? match : undefined }));
  const moved = pick(week.moved, (m) => matchesMove(m, filter));
  const still = pick(week.still, (s) => matchesStill(s, filter));
  const due = pick(week.due, (d) => matchesDue(d, filter, now));
  // Shown only, a section stays while rows of it match; highlighted, every
  // section stays, as every row does.
  const shows = (rows: readonly unknown[]) => !filtering || highlight || rows.length > 0;
  const nothing = filtering && !shows(moved) && !shows(still) && !shows(due);
  return (
    <div className="app-week" data-highlight={highlight ? "" : undefined}>
      <div className="app-week-head">
        <h2 className="app-week-span">
          {applicationsWeekSpan({ start: formatDate(week.start, "day"), end: formatDate(lastDay, "day") })}
        </h2>
        {counts.moved.length > 0 && (
          <ul className="app-week-entered" aria-label={applicationsWeekEnteredLabel()}>
            {counts.moved.map(({ id, count }) => (
              <li key={id} data-stage={id}>
                <Button
                  size="sm"
                  className="ui-btn-bar ui-btn-bare app-week-count"
                  aria-pressed={filter.quick.includes(id)}
                  onClick={() => onToggle(id)}
                >
                  {applicationsWeekEntered({ stage: stage(id), count })}
                  {filter.quick.includes(id) && <Icon name="close" size={12} />}
                </Button>
              </li>
            ))}
          </ul>
        )}
      </div>

      {nothing && <NoMatches />}

      {shows(moved) && (
        <section className="app-week-section" aria-labelledby="week-moved">
          <h3 id="week-moved">{applicationsWeekMoved()}</h3>
          {moved.length === 0 ? (
            <p className="app-week-none">{applicationsWeekMovedNone()}</p>
          ) : (
            <ul className="app-week-list">
              {moved.map(({ row: m, match }) => (
                <li
                  className="app-week-item"
                  key={`${m.job_id}-${m.at}-${m.to_stage}`}
                  data-job-id={m.job_id}
                  data-match={match}
                >
                  <div className="app-week-what">
                    <span className="app-week-name">
                      <MoveWords move={m} lit={filter.quick.includes(m.to_stage as WeekFilterKind)} />
                      {m.actor === "agent" && <span className="app-week-actor">{applicationsWeekByAssistant()}</span>}
                    </span>
                    <RoleName role={m} stageNow={stageOf(m.job_id)} />
                  </div>
                  <time className="app-week-when" dateTime={m.at}>{recordMoment(m.at, now)}</time>
                </li>
              ))}
            </ul>
          )}
        </section>
      )}

      {shows(still) && (
        <section className="app-week-section" aria-labelledby="week-still">
          <h3 id="week-still">{applicationsWeekStill()}</h3>
          {still.length === 0 ? (
            <p className="app-week-none">{applicationsWeekStillNone()}</p>
          ) : (
            <ul className="app-week-list">
              {still.map(({ row: s, match }) => (
                <li className="app-week-item" key={s.job_id} data-job-id={s.job_id} data-match={match}>
                  <div className="app-week-what">
                    <span className="app-week-name">
                      {applicationsWeekStillSince({
                        stage: stage(s.stage),
                        days: daysSince(s.since, now),
                      })}
                    </span>
                    <RoleName role={s} stageNow={s.stage} />
                  </div>
                </li>
              ))}
            </ul>
          )}
        </section>
      )}

      {shows(due) && (
        <section className="app-week-section" aria-labelledby="week-due">
          <h3 id="week-due">{applicationsWeekDue()}</h3>
          {due.length === 0 ? (
            <p className="app-week-none">{applicationsWeekDueNone()}</p>
          ) : (
            <ul className="app-week-list">
              {due.map(({ row: item, match }) => (
                <DueRow
                  key={item.kind === "step" ? `step-${item.step_id}` : `interview-${item.interview_id}`}
                  item={item}
                  stageNow={stageOf(item.job_id)}
                  now={now}
                  match={match}
                />
              ))}
            </ul>
          )}
        </section>
      )}
    </div>
  );
}

/** The Pipeline's weekly review. The page lends it the applications, for the
 *  empty pipeline and the stage each role is at now, which decides the tab
 *  a role opens on; the week itself is its own read. */
export function WeekReview({ resource, now }: { resource: AsyncResource<ApplicationBoard>; now: Date }) {
  // The week moves at local midnight, not with the page's minute clock.
  const { start, end } = weekOf(now);
  const from = start.getTime();
  const to = end.getTime();
  const week = useAsyncResource<ApplicationWeek>(
    (signal) => api.week(new Date(from), new Date(to), signal),
    [from, to],
    { keep: "pipeline/week" },
  );
  // A role opened from the week is written over it: a step ticked or a stage
  // moved there is announced, and the week reads again as the board does.
  const { favVersion } = useJobWorkspace();
  useRefetchOn(favVersion, week.refresh);
  const stages = useMemo(
    () => new Map((resource.data?.applications ?? []).map((card) => [card.job_id, card.stage] as const)),
    [resource.data],
  );
  const [filter, setFilter] = useFilterParams(WEEK_FILTERS);
  const on = filter.quick;
  const counts = useMemo(() => weekCounts(week.data, now, on), [week.data, now, on]);
  const toggle = (kind: WeekFilterKind) =>
    setFilter({ quick: on.includes(kind) ? on.filter((k) => k !== kind) : [...on, kind] });
  // The counts mark a stage that is on only once they are drawn: while the
  // board or the week is still coming, or could not be read, the stage keeps
  // its chip, as a filter picked in the menu does.
  const countsDrawn = (resource.data?.applications.length ?? 0) > 0 && week.data != null;
  return (
    <>
      <PipelineToolbar
        filter={filter}
        onFilter={setFilter}
        groups={[
          { label: applicationsWeekFilterMoved(), items: counts.moved, inPlace: countsDrawn },
          { label: applicationsWeekFilterDue(), items: counts.due },
        ]}
        nameOf={kindName}
      />
      <AsyncBoundary
        resource={resource}
        failed={applicationsBoardLoadFailed()}
        isEmpty={(data) => data.applications.length === 0}
        empty={<PipelineEmpty />}
      >
        {() =>
          week.data ? (
            <Week week={week.data} stages={stages} now={now} filter={filter} counts={counts} onToggle={toggle} />
          ) : (
            <ResourceLoadState
              error={week.error}
              loading={applicationsWeekLoading()}
              failed={applicationsWeekLoadFailed()}
              onRetry={week.retry}
            />
          )
        }
      </AsyncBoundary>
    </>
  );
}
