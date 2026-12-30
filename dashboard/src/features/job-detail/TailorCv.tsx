import type { Job } from "../../api";
import { companyName } from "../../format";
import { HandOff, inSentence, useAssistants } from "../../patterns/assistantInvite/HandOff";
import { Icon } from "../../ui/Icon";
import { Popover } from "../../ui/Popover";
import { RouterLink } from "../../ui/RouterLink";
import {
  roleJobDetailTailorBack,
  roleJobDetailTailorConnect,
  roleJobDetailTailorConnectLink,
  roleJobDetailTailorHeading,
  roleJobDetailTailorMoves,
  roleJobDetailTailorSentence,
} from "../../copy/gen/role";
import { STAGE_LABEL } from "../../copy/vocabulary";
/** Settings › AI: where an assistant is connected. */
import { ASSISTANT_APPS_PATH } from "../../routing/landing";

/**
 * Tailor CV hands the role to the person's assistant: a button that opens it
 * with one sentence typed in, or that sentence to copy. The assistant reads the
 * posting and the person's background through the `roleband` command and puts
 * its draft on the role; no conversation happens here. The role's number is in
 * the sentence so the assistant reads this posting and no other.
 *
 * Opening this changes nothing. Taking the sentence is starting the CV, and
 * `onStart` moves a role still in Considering, or outside the pipeline, to
 * Researching; the last line says so before it happens. With no assistant set
 * up, the hand-off gives way to the step that sets one up; when the engine
 * could not say, both show.
 */
export function TailorCvPopover({ job, anchor, moves, onStart, onClose }: {
  job: Job;
  /** The control that opened it: the end's first step, or the Workspace's. */
  anchor: HTMLElement | null;
  /** Starting will move the role to Researching. */
  moves: boolean;
  onStart: () => void;
  onClose: () => void;
}) {
  const open = anchor != null;
  const assistants = useAssistants(open);
  const sentence = roleJobDetailTailorSentence({ id: job.id, title: inSentence(job.title), company: inSentence(companyName(job.company)) });
  const connect = (
    <RouterLink to={ASSISTANT_APPS_PATH} variant="link" onClick={onClose}>
      {roleJobDetailTailorConnectLink()} <Icon name="arrowRight" size={13} />
    </RouterLink>
  );

  return (
    <Popover isOpen={open} onClose={onClose} anchor={anchor} align="end" label={roleJobDetailTailorHeading()} className="app-overlay jd-tailor-pop">
      <h2>{roleJobDetailTailorHeading()}</h2>
      {assistants?.ready === "none" && (
        <>
          <p>{roleJobDetailTailorConnect()}</p>
          {connect}
        </>
      )}
      {(assistants?.ready === "ready" || assistants?.ready === "unknown") && (
        <>
          <p>{roleJobDetailTailorBack({ adds: assistants.adds ? "yes" : "no" })}</p>
          <HandOff sentence={sentence} hosts={assistants.hosts} onStart={onStart} />
          {moves && (
            <p>{roleJobDetailTailorMoves({ ways: assistants.hosts.length > 0 ? "either" : "copy", stage: STAGE_LABEL.researching })}</p>
          )}
          {assistants.ready === "unknown" && connect}
        </>
      )}
    </Popover>
  );
}
