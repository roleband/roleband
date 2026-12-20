import { useCallback, useEffect, useRef, useState } from "react";
import { DEFAULT_FILTERS, api, type Job, type PassCode, type PassedOver } from "../../api";
import {
  picksPassBelowLevel,
  picksPassHardRule,
  picksPassHardRuleNamed,
  picksPassNotBetter,
  picksPassNotReal,
  picksPassOffDirection,
  picksPassOther,
  picksPassOutOfReach,
  picksPassedBack,
  picksPassedClose,
  picksPassedEmpty,
  picksPassedEmptyTitle,
  picksPassedHeading,
  picksPassedLoadFailed,
  picksPassedLoading,
  picksPassedRead,
  picksPassedRuled,
  picksPassedShowAll,
  picksPassedSummary,
} from "../../copy/gen/picks";
import { number } from "../../copy/format";
import { list as joined } from "../../copy/format/display";
import { radarSaveFailed, radarUnsaveFailed } from "../../copy/gen/radar";
import { useJobActions, useJobWorkspace } from "../../context/JobWorkspace";
import { useSaveCommand } from "../../context/useSaveCommand";
import { useAsyncResource } from "../../hooks/useAsyncResource";
import { holdRead } from "../../hooks/useRoleSaves";
import { PageHeader } from "../../patterns/PageHeader";
import { JobCard } from "../../patterns/jobs/JobCard";
import { JobList } from "../../patterns/jobs/JobList";
import { useRowStageMenu, type RowPaint } from "../../patterns/jobs/rowStageMenu";
import { AsyncBoundary, Button, Content, EmptyState, Msg, RouterLink, useToast } from "../../ui";
import { PickReasons } from "./TopPicksScreen";
import "../../patterns/jobs/job-page.css";
import "./board-shell.css";
import "./top-picks.css";

const TOP_PICKS_PATH = "/top-picks";
/** The near misses shown before Show all. */
const FIRST_NEAR_MISSES = 3;

const PASS_LABEL: Record<Exclude<PassCode, "hard_rule">, () => string> = {
  off_direction: picksPassOffDirection,
  below_level: picksPassBelowLevel,
  out_of_reach: picksPassOutOfReach,
  not_better: picksPassNotBetter,
  not_real: picksPassNotReal,
  other: picksPassOther,
};

interface PassedOverData {
  passed: PassedOver;
  /** The rows of the near misses, by id. */
  rows: Map<number, Job>;
}

async function load(signal: AbortSignal): Promise<PassedOverData> {
  const passed = await api.picksPassed(signal);
  // By id, a role is listed whatever its status.
  const ids = [...new Set(passed.near_misses.map((miss) => miss.job_id))];
  const rows = ids.length === 0
    ? []
    : (await api.jobs({ ...DEFAULT_FILTERS, ids, status: "", sort: "first_seen", limit: Math.min(ids.length, 500) }, signal)).items;
  return { passed, rows: new Map(rows.map((row) => [row.id, row])) };
}

/* Passed over: what the person's assistant read this week and did not pick.
   The near misses come first, each with the one thing that failed; then the
   passes by why, and what the hard rules ruled out before any reading. The
   picks the person removed are not here: they are Top picks' Hidden. It
   is a page of Top picks: the rail keeps Top picks marked and the top bar
   names the page. */
export function PassedOverScreen() {
  const data = useAsyncResource(load, []);
  const { refresh } = data;
  const reread = useCallback(() => void refresh({ preserveData: true }), [refresh]);
  return (
    <main className="main passed-over job-margin-page" data-design-system="app">
      <PageHeader title={picksPassedHeading()} offScreen />
      <AsyncBoundary resource={data} loading={picksPassedLoading()} failed={picksPassedLoadFailed()}>
        {(loaded) => <PassedOverPage data={loaded} reread={reread} />}
      </AsyncBoundary>
    </main>
  );
}

function PassedOverPage({ data, reread }: { data: PassedOverData; reread: () => void }) {
  const { passed, rows } = data;
  const [allNear, setAllNear] = useState(false);
  const { toast } = useToast();
  const { viewedIds, compareIds, compareFull, compareCap } = useJobWorkspace();
  const { openJob, toggleCompare } = useJobActions();
  // Whether each role is saved, and its stage, as this page painted them.
  const [painted, setPainted] = useState<ReadonlyMap<number, RowPaint>>(new Map());
  const shown = useCallback((job: Job): Job => ({ ...job, ...painted.get(job.id) }), [painted]);
  // Each paint of a role takes the next number, so a read asked for after a
  // failed write knows whether a newer paint came since.
  const paintSeq = useRef(new Map<number, number>());
  const paintRow = useCallback((jobId: number, patch: RowPaint) => {
    paintSeq.current.set(jobId, (paintSeq.current.get(jobId) ?? 0) + 1);
    setPainted((prev) => new Map(prev).set(jobId, { ...prev.get(jobId), ...patch }));
  }, []);
  const findRow = useCallback((jobId: number) => {
    const job = rows.get(jobId);
    return job && shown(job);
  }, [rows, shown]);
  // A failed write reads the page again. The role's paint gives way to the
  // rows that read brings, unless the role was painted again since or one of
  // its writes was in flight at either end of the read (the answer may
  // predate it; that write's own outcome decides). A read that fails leaves
  // the data as it was, so the paint stays.
  const awaitingRead = useRef(new Map<number, number>());
  const rereadRow = useCallback((jobId: number) => {
    // The failed write has settled by now: one still in flight is newer.
    if (!holdRead(jobId)) awaitingRead.current.set(jobId, paintSeq.current.get(jobId) ?? 0);
    reread();
  }, [reread]);
  useEffect(() => {
    const given = [...awaitingRead.current]
      .filter(([jobId, seq]) => (paintSeq.current.get(jobId) ?? 0) === seq && !holdRead(jobId));
    awaitingRead.current.clear();
    if (given.length === 0) return;
    setPainted((prev) => {
      const next = new Map(prev);
      for (const [jobId] of given) next.delete(jobId);
      return next;
    });
  }, [data]);
  const stageMenu = useRowStageMenu({ find: findRow, paint: paintRow, reread: rereadRow });
  const openStageMenu = stageMenu.open;

  // A confirmed save refreshes the header counts and tells every reader of
  // the saved state. This page's own read does not follow it, so its rows stay put.
  const saveRole = useSaveCommand();

  const toggleFav = useCallback((job: Job, star: HTMLElement | null) => {
    // A saved role's star opens its stage menu, the role page's, on the row.
    if (openStageMenu(job, star)) return;
    const was = job.is_favorite;
    const next = !was;
    saveRole({
      jobId: job.id, was, next,
      show: (on) => paintRow(job.id, on ? { is_favorite: true, pipeline_stage: job.pipeline_stage ?? "saved" } : { is_favorite: false, pipeline_stage: null }),
      send: () => api.setFavorite(job.id, next),
    }).catch(() => toast({
      key: "passed-over",
      text: <Msg of={next ? radarSaveFailed : radarUnsaveFailed} elems={{ title: <Content text={job.title} /> }} />,
    }));
  }, [openStageMenu, paintRow, saveRole, toast]);

  const row = (listed: Job, under: React.ReactNode) => {
    const job = shown(listed);
    return (
      <JobCard
        key={job.id}
        job={job}
        newMark={false}
        viewed={job.viewed_at != null || viewedIds.has(job.id)}
        onOpen={() => openJob(job.id, job.company)}
        onToggleFav={(star) => toggleFav(job, star)}
        stageMenuOpen={stageMenu.openFor === job.id}
        under={under}
        compareOn={compareIds.has(job.id)}
        onToggleCompare={() => toggleCompare(job.id)}
        compareDisabled={compareFull}
        compareCap={compareCap}
      />
    );
  };

  const nearRows = passed.near_misses.flatMap((miss) => {
    const job = rows.get(miss.job_id);
    return job ? [{ miss, job }] : [];
  });
  const shownNear = allNear ? nearRows : nearRows.slice(0, FIRST_NEAR_MISSES);
  const readAndPassed = passed.passes.reduce((sum, group) => sum + group.count, 0);
  // The rules are the brief's own words: content inside the label.
  const passLabel = (code: PassCode) => code === "hard_rule"
    ? (passed.judged_rules.length > 0
      ? <Msg of={picksPassHardRuleNamed} elems={{ rules: <Content text={joined(passed.judged_rules, "or")} /> }} />
      : picksPassHardRule())
    : PASS_LABEL[code]();

  const back = <RouterLink variant="link" to={TOP_PICKS_PATH}>{picksPassedBack()}</RouterLink>;
  const nothing = nearRows.length === 0 && readAndPassed === 0 && passed.ruled_out === 0;

  return (
    <>
      {nothing ? (
        <EmptyState title={picksPassedEmptyTitle()} actions={back}>{picksPassedEmpty()}</EmptyState>
      ) : (
        <p className="passed-summary">
          {passed.passed_this_week > 0 && <span>{picksPassedSummary({ count: passed.passed_this_week })}</span>}
          {back}
        </p>
      )}

      {nearRows.length > 0 && (
        <section className="passed-section" aria-labelledby="passed-close">
          <h2 id="passed-close" className="search-section-head">{picksPassedClose({ count: nearRows.length })}</h2>
          <JobList columns={false}>
            {shownNear.map(({ miss, job }) => row(job, <PickReasons reasons={[miss.reason]} />))}
          </JobList>
          {!allNear && nearRows.length > FIRST_NEAR_MISSES && (
            <p className="passed-more">
              <Button variant="link" className="ui-btn-quiet" onClick={() => setAllNear(true)}>
                {picksPassedShowAll({ count: nearRows.length })}
              </Button>
            </p>
          )}
        </section>
      )}

      {readAndPassed > 0 && (
        <section className="passed-section" aria-labelledby="passed-read">
          <h2 id="passed-read" className="search-section-head">{picksPassedRead({ count: readAndPassed })}</h2>
          <ul className="passed-tally">
            {passed.passes.map((group) => (
              <li key={group.code}><span>{passLabel(group.code)}</span><span className="passed-count">{number(group.count)}</span></li>
            ))}
          </ul>
        </section>
      )}

      {passed.ruled_out > 0 && (
        <section className="passed-section" aria-labelledby="passed-ruled">
          <h2 id="passed-ruled" className="search-section-head">{picksPassedRuled({ count: passed.ruled_out })}</h2>
          <ul className="passed-tally">
            {passed.ruled_out_by_rule.map((rule) => (
              <li key={rule.rule}><Content text={rule.rule} /><span className="passed-count">{number(rule.count)}</span></li>
            ))}
          </ul>
        </section>
      )}
      {stageMenu.menu}
    </>
  );
}
