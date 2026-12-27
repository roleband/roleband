import { api, type ApplicationFunnel, type FunnelStage } from "../../api";
import { percent } from "../../copy/format";
import {
  insightsFunnelApplications,
  insightsFunnelDays,
  insightsFunnelEmpty,
  insightsFunnelEmptyHint,
  insightsFunnelEnded,
  insightsFunnelEndings,
  insightsFunnelHeading,
  insightsFunnelHereNow,
  insightsFunnelLoadFailed,
  insightsFunnelLoading,
  insightsFunnelOpen,
  insightsFunnelOpenRadar,
  insightsFunnelReached,
  insightsFunnelReachedShare,
  insightsFunnelStage,
  insightsFunnelStopped,
  insightsFunnelStoppedItem,
  insightsFunnelTime,
  insightsFunnelTimeNone,
  insightsFunnelTimeOver,
} from "../../copy/gen/insights";
import { STAGE_LABEL, type StageSlug } from "../../copy/vocabulary";
import { useAsyncResource } from "../../hooks/useAsyncResource";
import { EmptyState, GREETS, RouterLink } from "../../ui";
import { ResourceLoadState } from "../../ui/ResourceLoadState";
import { InsightHero, n } from "./InsightHero";

/* The Pipeline tab: the person's own applications counted by the rules of
 * decision 0054. It reports the record and judges nothing: no target, no
 * rate called good or bad. Insights lists no roles, so it names stages only;
 * the weekly review in the Pipeline names the roles. */

/** Keyed by the server's own list of endings, so an ending it adds or drops
 *  is a type error here rather than a stage drawn on the wrong side. */
const ENDING: Record<FunnelStage["stopped"][number]["ending"], true> = {
  accepted: true, declined: true, withdrawn: true, rejected: true, role_closed: true,
};
const ENDINGS: ReadonlySet<string> = new Set(Object.keys(ENDING));

function StageRow({ stage, total }: { stage: FunnelStage; total: number }) {
  const ending = ENDINGS.has(stage.stage);
  const share = total > 0 ? stage.reached / total : 0;
  return (
    <tr data-stage={stage.stage}>
      <th scope="row">{STAGE_LABEL[stage.stage as StageSlug]}</th>
      <td className="num">
        <span className="funnel-reached">
          <span className="bar-track" role="img" aria-label={insightsFunnelReachedShare({ share: percent(share) })}>
            <span className="bar-fill" style={{ width: `${share * 100}%` }} />
          </span>
          <span>{n(stage.reached)}</span>
        </span>
      </td>
      <td className="num">{n(stage.here_now)}</td>
      <td className="num">
        {ending ? null : stage.time_in_stage ? (
          <>
            {insightsFunnelDays({ days: stage.time_in_stage.median_days })}
            <span className="funnel-sub">{insightsFunnelTimeOver({ count: stage.time_in_stage.measured })}</span>
          </>
        ) : (
          <span className="funnel-none">{insightsFunnelTimeNone()}</span>
        )}
      </td>
      <td>
        {stage.stopped.length > 0 && (
          <ul className="funnel-stopped">
            {stage.stopped.map((s) => (
              <li key={s.ending}>
                {insightsFunnelStoppedItem({ ending: STAGE_LABEL[s.ending], count: s.count })}
              </li>
            ))}
          </ul>
        )}
      </td>
    </tr>
  );
}

export function FunnelPanel() {
  const { data, error, retry } = useAsyncResource<ApplicationFunnel>(api.funnel, [], { keep: "stats/funnel" });

  if (!data) {
    return (
      <ResourceLoadState error={error} loading={insightsFunnelLoading()} failed={insightsFunnelLoadFailed()} onRetry={retry} />
    );
  }
  if (data.applications === 0) {
    return (
      <EmptyState
        title={insightsFunnelEmpty()}
        light={GREETS}
        actions={<RouterLink variant="link" to="/">{insightsFunnelOpenRadar()}</RouterLink>}
      >
        {insightsFunnelEmptyHint()}
      </EmptyState>
    );
  }
  const moving = data.stages.filter((s) => !ENDINGS.has(s.stage));
  const endings = data.stages.filter((s) => ENDINGS.has(s.stage));
  const ended = endings.reduce((sum, s) => sum + s.here_now, 0);

  return (
    <>
      <InsightHero
        tab="pipeline"
        figure={insightsFunnelApplications({ count: data.applications })}
        kpis={[
          { label: insightsFunnelOpen(), value: n(data.applications - ended) },
          { label: insightsFunnelEnded(), value: n(ended) },
        ]}
      />
      <section className="panel funnel-panel" aria-labelledby="funnel-heading">
        <h3 id="funnel-heading">{insightsFunnelHeading()}</h3>
        <table className="data-table funnel-table">
          <thead>
            <tr>
              <th scope="col">{insightsFunnelStage()}</th>
              <th scope="col" className="num">{insightsFunnelReached()}</th>
              <th scope="col" className="num">{insightsFunnelHereNow()}</th>
              <th scope="col" className="num">{insightsFunnelTime()}</th>
              <th scope="col">{insightsFunnelStopped()}</th>
            </tr>
          </thead>
          <tbody>
            {moving.map((stage) => <StageRow key={stage.stage} stage={stage} total={data.applications} />)}
          </tbody>
          <tbody className="funnel-endings">
            <tr>
              <th scope="rowgroup" colSpan={5} className="funnel-group">{insightsFunnelEndings()}</th>
            </tr>
            {endings.map((stage) => <StageRow key={stage.stage} stage={stage} total={data.applications} />)}
          </tbody>
        </table>
      </section>
    </>
  );
}
