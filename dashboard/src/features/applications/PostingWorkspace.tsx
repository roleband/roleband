import type { Job, JobDetail } from "../../api";
import { useViewChoices, useViewChoicesAnswered } from "../../hooks/viewChoices";
import { Button, Icon, RouterLink } from "../../ui";
import {
  applicationsCrossingDismiss,
  applicationsCrossingPay,
  applicationsCrossingReopened,
  applicationsOpenMoved,
  applicationsReadPosting,
} from "../../copy/gen/applications";
import { crossingKey, latestCrossing, readDismissed, dismissCrossing, type Crossing } from "./crossings";
import { postingNotice } from "./postingNotice";
import { useRoleLink } from "./roleLink";
import { prepChecklist } from "./roundPrep";
import { Workspace, type WorkspaceProps } from "./Workspace";
import "./applications.css";

const CROSSING_TEXT: Record<Crossing["kind"], (args: { days: number }) => string> = {
  reopened: applicationsCrossingReopened,
  pay: applicationsCrossingPay,
};

/**
 * A posting's Workspace tab: what the posting's own state asks the person to
 * know, else what changed on it since they applied, when something did and
 * they have not put it away, then their own work on the role. Its own chunk,
 * which carries the pipeline's stylesheet, so a posting outside the pipeline
 * loads none of it.
 */
export default function PostingWorkspace({ job, onShowPosting, ...workspace }: WorkspaceProps & {
  /** The detail carries the posting's lifecycle; the row alone has none. */
  job: Job | JobDetail;
  onShowPosting: () => void;
}) {
  // Read each render from the view choices: a read that answers late shows
  // what was put away. Until it answers the line waits, so putting one away
  // always adds to what was put away before and never replaces it.
  useViewChoices();
  const answered = useViewChoicesAnswered();
  const dismissed = readDismissed();
  const lifecycle = ("lifecycle" in job && job.lifecycle) || [];
  // The posting's state leads: beside "the posting closed" a line about its
  // pay or its reposting is noise, and a closing cannot be put away.
  const card = workspace.detail.application;
  const role = useRoleLink();
  const relisted = card.moved_to ? role({ ...card, job_id: card.moved_to.job_id }, "posting") : null;
  const notice = postingNotice(job, workspace.now, card.moved_to);
  const crossing = notice ? null : latestCrossing(lifecycle, workspace.detail.stages_reached);
  const crossingId = crossing ? crossingKey(job.id, crossing) : null;

  return (
    <>
      {notice && (
        <div className="app-alert" data-tone={notice.kind === "closed" ? "danger" : undefined} role="status">
          <Icon name={notice.kind === "closed" ? "alert" : "info"} size={16} />
          <span className="app-alert-text">{notice.text}</span>
          {relisted ? (
            <RouterLink variant="link" to={relisted.to} state={relisted.state}>
              {applicationsOpenMoved()}
            </RouterLink>
          ) : (
            <Button variant="link" onClick={onShowPosting}>{applicationsReadPosting()}</Button>
          )}
        </div>
      )}
      {answered && crossing && crossingId && !dismissed.has(crossingId) && (
        <div className="app-alert" role="status">
          <Icon name="info" size={16} />
          <span className="app-alert-text">{CROSSING_TEXT[crossing.kind]({ days: crossing.days })}</span>
          <Button variant="link" onClick={onShowPosting}>{applicationsReadPosting()}</Button>
          <Button variant="icon" size="sm" aria-label={applicationsCrossingDismiss()} onClick={() => dismissCrossing(crossingId)}>
            <Icon name="close" size={14} />
          </Button>
        </div>
      )}
      <Workspace {...workspace} prep={prepChecklist(job)} />
    </>
  );
}
