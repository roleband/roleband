import type { ApplicationCard, ApplicationInterview, ApplicationProposal } from "../../api";
import { Button, Content, ExternalLink, Icon, RouterLink } from "../../ui";
import {
  applicationsInterviewAdd,
  applicationsInterviewEditLabel,
  applicationsNextInterviewJoin,
  applicationsNextInterviewJoinLabel,
  applicationsNextInterviewMeta,
  applicationsProposalAccept,
  applicationsProposalAcceptLabel,
  applicationsProposalAdd,
  applicationsProposalCancel,
  applicationsProposalDate,
  applicationsProposalDismiss,
  applicationsProposalDismissLabel,
  applicationsProposalFromCalendar,
  applicationsProposalFromMail,
  applicationsProposals,
  applicationsRoundPlace,
  applicationsRoundPrep,
  applicationsRoundPrepTick,
  applicationsWsRoundPrepare,
} from "../../copy/gen/applications";
import { AddToCalendar } from "./AddToCalendar";
import { OutcomeAsk, type Outcome } from "./OutcomeAsk";
import { FORMAT_LABEL, OUTCOME_LABEL, interviewPast, interviewWhen } from "./interviewWords";
import { roundChecklist, type PrepItem } from "./roundPrep";


/** Every round in its place in the sequence, the first first, whatever its
 *  date: one behind the reader asks how it went until the person says; one to
 *  come offers a file for the person's calendar and its call link, once it has
 *  a date, and its preparation: the checklist built from the role, ticked for
 *  this round alone, and its notes, or with nothing written yet, the way to
 *  start them. Over the rounds, the changes to them that wait for the
 *  person's answer. */
export function Interviews({ interviews, proposals = [], role, now, prep, onAdd, onEdit, onOutcome, onPrepared, onProposal }: {
  interviews: readonly ApplicationInterview[];
  /** Proposed changes to the rounds, the oldest first. */
  proposals?: readonly ApplicationProposal[];
  role: Pick<ApplicationCard, "job_id" | "company" | "title">;
  now: Date;
  /** What a round to come is prepared from (`prepChecklist`). */
  prep: readonly PrepItem[];
  onAdd: () => void;
  onEdit: (interview: ApplicationInterview, at?: "notes") => void;
  onOutcome: (interview: ApplicationInterview, outcome: Outcome) => void;
  onPrepared: (interview: ApplicationInterview, prepared: string[]) => void;
  onProposal?: (proposal: ApplicationProposal, answer: "accept" | "dismiss") => void;
}) {
  const rounds = [...interviews].sort((a, b) => a.position - b.position);
  const asked = proposals.length > 0 && onProposal
    ? <Proposals proposals={proposals} rounds={rounds} now={now} onProposal={onProposal} />
    : null;
  // With no round yet the block is its one line: the way to add one.
  if (interviews.length === 0) return <>{asked}<AddInterview onAdd={onAdd} /></>;

  return (
    <>
    {asked}
    <ol className="app-ws-rounds">
      {rounds.map((interview) => {
          const upcoming = !interviewPast(interview, now);
          const preparing = upcoming && !interview.outcome;
          const when = interview.format
            ? applicationsNextInterviewMeta({ when: interviewWhen(interview, now), format: FORMAT_LABEL[interview.format]() })
            : interviewWhen(interview, now);
          return (
            <li
              key={interview.id}
              className="app-ws-round"
              data-round-id={interview.id}
              data-past={upcoming ? undefined : true}
              data-undated={interview.scheduled_at == null || undefined}
            >
              <div className="app-ws-round-head">
                <span className="app-ws-round-place" aria-hidden="true">{applicationsRoundPlace({ place: interview.position })}</span>
                <span className="app-ws-round-name"><Content text={interview.label} /></span>
                <span className="app-ws-round-when">{when}</span>
                <Button
                  variant="icon"
                  size="sm"
                  className="app-row-tool"
                  aria-label={applicationsInterviewEditLabel({ label: interview.label })}
                  onClick={() => onEdit(interview)}
                >
                  <Icon name="edit" size={14} />
                </Button>
                {upcoming && <AddToCalendar interview={interview} role={role} />}
                <span className="app-tile-spacer" />
                {upcoming && interview.link && (
                  <ExternalLink href={interview.link} label={applicationsNextInterviewJoinLabel({ label: interview.label })}>
                    {applicationsNextInterviewJoin()}
                  </ExternalLink>
                )}
                {!upcoming && !interview.outcome && <OutcomeAsk interview={interview} onOutcome={(outcome) => onOutcome(interview, outcome)} />}
                {interview.outcome && <span className="app-ws-round-outcome">{OUTCOME_LABEL[interview.outcome]()}</span>}
              </div>
              {preparing && prep.length > 0 && (
                <Checklist interview={interview} items={prep} onPrepared={onPrepared} />
              )}
              {interview.notes ? (
                <p className="app-ws-round-notes"><Content text={interview.notes} /></p>
              ) : upcoming && (
                <Button variant="link" className="ui-btn-quiet app-ws-round-prepare" onClick={() => onEdit(interview, "notes")}>
                  {applicationsWsRoundPrepare()}
                </Button>
              )}
            </li>
          );
        })}
    </ol>
    <AddInterview onAdd={onAdd} />
    </>
  );
}

/** One round's preparation: each item a tick of its own, kept with this
 *  round. Unticking keeps every other key the round holds, those the role no
 *  longer offers among them. */
function Checklist({ interview, items, onPrepared }: {
  interview: ApplicationInterview;
  items: readonly PrepItem[];
  onPrepared: (interview: ApplicationInterview, prepared: string[]) => void;
}) {
  const toggle = (key: string, done: boolean) =>
    onPrepared(interview, done ? interview.prepared.filter((one) => one !== key) : [...interview.prepared, key]);
  return (
    <ul className="app-ws-prep" aria-label={applicationsRoundPrep({ label: interview.label })}>
      {roundChecklist(items, interview.prepared).map((item) => (
        <li key={item.key} className="app-ws-prep-item" data-done={item.done || undefined}>
          <Button
            variant="icon"
            size="sm"
            className="ui-btn-tick"
            aria-label={applicationsRoundPrepTick({ item: item.text })}
            aria-pressed={item.done}
            onClick={() => toggle(item.key, item.done)}
          >
            <Icon name="check" size={12} />
          </Button>
          <span className="app-ws-prep-words">
            {item.to ? <RouterLink variant="link" to={item.to}>{item.text}</RouterLink> : item.text}
          </span>
        </li>
      ))}
    </ul>
  );
}

/** A proposal said as one line: the new round, or which round moves or is
 *  cancelled. A round gone since the proposal was made is named by nothing. */
export function proposalWords(proposal: ApplicationProposal, rounds: readonly ApplicationInterview[], now: Date): string {
  const when = (scheduledAt: string | null | undefined, allDay: boolean | undefined) =>
    interviewWhen({ scheduled_at: scheduledAt ?? null, all_day: allDay ?? false }, now);
  if (proposal.kind === "round_add") {
    return applicationsProposalAdd({ label: proposal.fields.label ?? "", when: when(proposal.fields.scheduled_at, proposal.fields.all_day) });
  }
  const label = rounds.find((round) => round.id === proposal.interview_id)?.label ?? "";
  return proposal.kind === "round_date"
    ? applicationsProposalDate({ label, when: when(proposal.fields.scheduled_at, proposal.fields.all_day) })
    : applicationsProposalCancel({ label });
}

/** The changes to the rounds that wait for the person: what each asks,
 *  where it came from and why, and the two answers. */
function Proposals({ proposals, rounds, now, onProposal }: {
  proposals: readonly ApplicationProposal[];
  rounds: readonly ApplicationInterview[];
  now: Date;
  onProposal: (proposal: ApplicationProposal, answer: "accept" | "dismiss") => void;
}) {
  return (
    <ul className="app-ws-proposals" aria-label={applicationsProposals()}>
      {proposals.map((proposal) => {
        const what = proposalWords(proposal, rounds, now);
        return (
          <li key={proposal.id} className="app-ws-proposal" data-proposal-id={proposal.id}>
            <span className="app-ws-proposal-what"><Content text={what} /></span>
            <span className="app-ws-proposal-from">
              {proposal.source === "calendar" ? applicationsProposalFromCalendar() : applicationsProposalFromMail()}
            </span>
            {proposal.reason && <p className="app-ws-proposal-reason"><Content text={proposal.reason} /></p>}
            <span className="app-ws-proposal-answers">
              <Button variant="primary" size="sm" aria-label={applicationsProposalAcceptLabel({ what })}
                      onClick={() => onProposal(proposal, "accept")}>
                {applicationsProposalAccept()}
              </Button>
              <Button size="sm" aria-label={applicationsProposalDismissLabel({ what })}
                      onClick={() => onProposal(proposal, "dismiss")}>
                {applicationsProposalDismiss()}
              </Button>
            </span>
          </li>
        );
      })}
    </ul>
  );
}

/** The block's add line, under its rounds: a plus where a step's tick
 *  stands, and the words. */
function AddInterview({ onAdd }: { onAdd: () => void }) {
  return (
    <Button variant="link" className="ui-btn-quiet app-ws-addline" onClick={onAdd}>
      <Icon name="plus" size={14} />
      {applicationsInterviewAdd()}
    </Button>
  );
}
