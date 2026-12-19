import { useMemo } from "react";
import { Link } from "react-router-dom";
import { api, type ApplicationBoard, type ApplicationWeek, type WeekDue } from "../../api";
import { date as formatDate } from "../../copy/format";
import {
  applicationsBoardLoadFailed,
  applicationsWeekByAssistant,
  applicationsWeekDue,
  applicationsWeekDueNone,
  applicationsWeekDueOverdue,
  applicationsWeekEntered,
  applicationsWeekEnteredLabel,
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
import { AsyncBoundary, CompanyIcon, Content } from "../../ui";
import { ResourceLoadState } from "../../ui/ResourceLoadState";
import { PipelineEmpty } from "./PipelineEmpty";
import { useRoleLink } from "./roleLink";
import { daysSince } from "./board";
import { recordMoment } from "./recordDays";
import { stepWords } from "./stepWords";

/* This week: the weekly review. What moved in the last seven days, what is
 * being worked on and did not move, and what is due in the next seven, read
 * from the record Insights' funnel counts (decision 0054), so a week's moves
 * into a stage are the funnel's Reached over the same days. It reports the
 * person's own record and judges nothing. The moves keep the server's order,
 * newest first, and each says its day and clock time, as every history does,
 * so moves of one role on one day read in the order they were made. */

/** The reviewed week, as local days: six days back and today. */
export function weekOf(now: Date): { start: Date; end: Date } {
  const y = now.getFullYear();
  const m = now.getMonth();
  const d = now.getDate();
  return { start: new Date(y, m, d - 6), end: new Date(y, m, d + 1) };
}

const stage = (slug: string) => STAGE_LABEL[slug as StageSlug];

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

function DueRow({ item, stageNow }: { item: WeekDue; stageNow: string }) {
  const at = new Date(item.at);
  const words = item.kind === "step" ? stepWords({ text: item.text, kind: item.step_kind }) : item.text;
  return (
    <li className="app-week-item" data-kind={item.kind} data-job-id={item.job_id}>
      <div className="app-week-what">
        <span className="app-week-name"><Content text={words} /></span>
        <RoleName role={item} stageNow={stageNow} />
      </div>
      <span className="app-week-when">
        {item.kind === "step" && item.overdue ? applicationsWeekDueOverdue() : formatDate(at, "weekday")}
      </span>
    </li>
  );
}

function Week({ week, stages, now }: { week: ApplicationWeek; stages: ReadonlyMap<number, string>; now: Date }) {
  const lastDay = new Date(new Date(week.end).getTime() - 1);
  const stageOf = (jobId: number) => stages.get(jobId) ?? "saved";
  return (
    <div className="app-week">
      <h2 className="app-week-span">
        {applicationsWeekSpan({ start: formatDate(week.start, "day"), end: formatDate(lastDay, "day") })}
      </h2>

      <section className="app-week-section" aria-labelledby="week-moved">
        <h3 id="week-moved">{applicationsWeekMoved()}</h3>
        {week.entered.length > 0 && (
          <ul className="app-week-entered" aria-label={applicationsWeekEnteredLabel()}>
            {week.entered.map((e) => (
              <li key={e.stage} data-stage={e.stage}>
                {applicationsWeekEntered({ stage: stage(e.stage), count: e.count })}
              </li>
            ))}
          </ul>
        )}
        {week.moved.length === 0 ? (
          <p className="app-week-none">{applicationsWeekMovedNone()}</p>
        ) : (
          <ul className="app-week-list">
            {week.moved.map((m) => (
              <li className="app-week-item" key={`${m.job_id}-${m.at}-${m.to_stage}`} data-job-id={m.job_id}>
                <div className="app-week-what">
                  <span className="app-week-name">
                    {m.from_stage == null
                      ? applicationsWeekJoined({ to: stage(m.to_stage) })
                      : applicationsWeekMove({ from: stage(m.from_stage), to: stage(m.to_stage) })}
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

      <section className="app-week-section" aria-labelledby="week-still">
        <h3 id="week-still">{applicationsWeekStill()}</h3>
        {week.still.length === 0 ? (
          <p className="app-week-none">{applicationsWeekStillNone()}</p>
        ) : (
          <ul className="app-week-list">
            {week.still.map((s) => (
              <li className="app-week-item" key={s.job_id} data-job-id={s.job_id}>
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

      <section className="app-week-section" aria-labelledby="week-due">
        <h3 id="week-due">{applicationsWeekDue()}</h3>
        {week.due.length === 0 ? (
          <p className="app-week-none">{applicationsWeekDueNone()}</p>
        ) : (
          <ul className="app-week-list">
            {week.due.map((item) => (
              <DueRow
                key={item.kind === "step" ? `step-${item.step_id}` : `interview-${item.interview_id}`}
                item={item}
                stageNow={stageOf(item.job_id)}
              />
            ))}
          </ul>
        )}
      </section>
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
  return (
    <AsyncBoundary
      resource={resource}
      failed={applicationsBoardLoadFailed()}
      isEmpty={(data) => data.applications.length === 0}
      empty={<PipelineEmpty />}
    >
      {() =>
        week.data ? (
          <Week week={week.data} stages={stages} now={now} />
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
  );
}
