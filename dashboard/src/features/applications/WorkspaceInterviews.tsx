import { useEffect, useRef, type ReactNode, type RefObject } from "react";
import type { ApplicationCard, ApplicationInterview, ApplicationProposal } from "../../api";
import { Button, Content, ExternalLink, Icon, RouterLink, type IconName } from "../../ui";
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
  applicationsRoundNoDate,
  applicationsRoundPrep,
  applicationsRoundPrepTick,
  applicationsWsInterviewsPast,
  applicationsWsRoundPrepare,
} from "../../copy/gen/applications";
import { AddToCalendar } from "./AddToCalendar";
import { FoldedRows } from "./FoldedRows";
import { OutcomeAsk, type Outcome } from "./OutcomeAsk";
import { FORMAT_LABEL, OUTCOME_LABEL, interviewPast, interviewWhen } from "./interviewWords";
import { newestFirst } from "./RecordTimeline";
import { recordMoment } from "./recordDays";
import { columnAround, useRowMotion } from "./rowMotion";
import { roundChecklist, type PrepItem } from "./roundPrep";


/** The rounds, what is to come first. A round behind the reader that has no
 *  outcome yet asks how it went, above the rest, until the person says. The
 *  next round to come in the sequence leads, with its day, time and format,
 *  its call link, a file for the person's calendar once it has a date, and
 *  its preparation: the checklist built from the role, ticked for this round
 *  alone, and its notes, or with nothing written yet, the way to start them.
 *  Each later round is one line, its name and its day. A round with an
 *  outcome is finished: the finished ones fold under one line that says how
 *  many, and open as their history, the newest first. Over the rounds, the
 *  changes to them that wait for the person's answer. */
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
  const box = useRef<HTMLDivElement>(null);
  const ghosts = useRef<HTMLDivElement>(null);
  // The finished rounds open and fold as the done steps do (rowMotion.ts):
  // the rounds, the add line, the fold's line and every block around this one
  // in the page's column make room or close up, and the history's rows come
  // in as they do.
  const motion = useRowMotion({
    scope: () => box.current,
    layer: () => ghosts.current,
    movable: (scope) => [
      ...scope.querySelectorAll<HTMLElement>(".app-ws-rounds > li, .app-ws-addline, .app-ws-done-toggle, .app-ws-past > li"),
      ...columnAround(scope),
    ],
  });
  const rounds = [...interviews].sort((a, b) => a.position - b.position);
  const finished = rounds.filter((one) => one.outcome);
  const asking = rounds.filter((one) => !one.outcome && interviewPast(one, now));
  const [next, ...later] = rounds.filter((one) => !one.outcome && !interviewPast(one, now));
  const past = useRef<HTMLDivElement>(null);
  const pressed = useRef<Pressed | null>(null);
  useFocusKept(rounds, pressed, {
    fold: () => past.current?.querySelector<HTMLElement>(":scope > .app-ws-done-toggle"),
    edit: (id) => box.current?.querySelector<HTMLElement>(`[data-round-id="${id}"] [data-round-edit]`),
  });
  const edit = (interview: ApplicationInterview) => (
    <Button
      variant="icon"
      size="sm"
      className="app-row-tool"
      data-round-edit=""
      aria-label={applicationsInterviewEditLabel({ label: interview.label })}
      onClick={() => onEdit(interview)}
    >
      <Icon name="edit" size={14} />
    </Button>
  );
  const when = (interview: ApplicationInterview) => interview.format
    ? applicationsNextInterviewMeta({ when: interviewWhen(interview, now), format: FORMAT_LABEL[interview.format]() })
    : interviewWhen(interview, now);

  return (
    <div className="app-ws-interviews" ref={box}>
      {proposals.length > 0 && onProposal && <Proposals proposals={proposals} rounds={rounds} now={now} onProposal={onProposal} />}
      {(asking.length > 0 || next) && (
        <ol className="app-ws-rounds">
          {asking.map((interview) => (
            <li key={interview.id} className="app-ws-round" data-round-id={interview.id} data-asking="">
              <div className="app-ws-round-head">
                <span className="app-ws-round-name"><Content text={interview.label} /></span>
                {edit(interview)}
                <OutcomeAsk interview={interview} onOutcome={(outcome) => onOutcome(interview, outcome)} />
              </div>
              <div className="app-ws-round-line">
                <span className="app-ws-round-when">{when(interview)}</span>
              </div>
              {interview.notes && <p className="app-ws-round-notes"><Content text={interview.notes} /></p>}
            </li>
          ))}
          {next && (
            <li
              key={next.id}
              className="app-ws-round"
              data-round-id={next.id}
              data-next=""
              data-undated={next.scheduled_at == null || undefined}
            >
              <div className="app-ws-round-head">
                <span className="app-ws-round-name"><Content text={next.label} /></span>
                {edit(next)}
                <AddToCalendar interview={next} role={role} />
              </div>
              <div className="app-ws-round-line">
                <span className="app-ws-round-when">{when(next)}</span>
                {next.link && (
                  <ExternalLink href={next.link} label={applicationsNextInterviewJoinLabel({ label: next.label })}>
                    {applicationsNextInterviewJoin()}
                  </ExternalLink>
                )}
              </div>
              {prep.length > 0 && <Checklist interview={next} items={prep} onPrepared={onPrepared} />}
              {next.notes ? (
                <p className="app-ws-round-notes"><Content text={next.notes} /></p>
              ) : (
                <Button variant="link" className="ui-btn-quiet app-ws-round-prepare" onClick={(event) => {
                  pressed.current = { id: next.id, control: event.currentTarget };
                  onEdit(next, "notes");
                }}>
                  {applicationsWsRoundPrepare()}
                </Button>
              )}
            </li>
          )}
          {later.map((interview) => (
            <li
              key={interview.id}
              className="app-ws-round"
              data-round-id={interview.id}
              data-later=""
              data-undated={interview.scheduled_at == null || undefined}
            >
              <span className="app-ws-round-name"><Content text={interview.label} /></span>
              {edit(interview)}
              <AddToCalendar interview={interview} role={role} />
              <span className="app-ws-round-when">{when(interview)}</span>
            </li>
          ))}
        </ol>
      )}
      <div className="app-ws-rounds-foot">
        <AddInterview onAdd={onAdd} />
        <FoldedRows count={finished.length} words={applicationsWsInterviewsPast({ count: finished.length })} motion={motion} box={past}>
          {(listId) => <PastRounds id={listId} rounds={finished} now={now} edit={edit} />}
        </FoldedRows>
      </div>
      <div ref={ghosts} className="app-row-ghosts" aria-hidden="true" />
    </div>
  );
}

/** The Prepare the person pressed, and the round it is for. */
interface Pressed {
  id: number;
  control: HTMLElement;
}

/** A save can take away the control it was made from, and the focus would
 *  fall to the top of the page. A round that gets its outcome leaves the rows
 *  above for the fold, with its question or its edit: the fold's line takes
 *  the focus. A round's Prepare goes once the round has notes: its edit takes
 *  it. Either waits until the focus is let go: a dialog still open keeps it
 *  until it closes. Focus the person has since moved elsewhere stays where it
 *  is, and a control that has not taken it within a moment is let go. */
function useFocusKept(
  rounds: readonly ApplicationInterview[],
  pressed: RefObject<Pressed | null>,
  to: { fold: () => HTMLElement | null | undefined; edit: (id: number) => HTMLElement | null | undefined },
) {
  const open = useRef<ReadonlySet<number> | null>(null);
  const until = useRef<number | null>(null);
  /** The round whose edit takes the focus; null is the fold's line. */
  const round = useRef<number | null>(null);
  // Every render, on purpose: the dialog that closes after the round has
  // changed draws this block again, and the focus is let go only then.
  useEffect(() => {
    const was = open.current;
    open.current = new Set(rounds.filter((one) => !one.outcome).map((one) => one.id));
    const gone = pressed.current && !pressed.current.control.isConnected ? pressed.current.id : null;
    if (gone != null) pressed.current = null;
    if (was && rounds.some((one) => one.outcome && was.has(one.id))) {
      round.current = null;
      until.current = performance.now() + PATIENCE_MS;
    } else if (gone != null) {
      round.current = gone;
      until.current = performance.now() + PATIENCE_MS;
    }
    if (until.current == null) return;
    if (performance.now() > until.current) {
      until.current = null;
      return;
    }
    const active = document.activeElement;
    if (active && active !== document.body && active.isConnected) return;
    const target = round.current == null ? to.fold() : to.edit(round.current);
    if (!target) return;
    until.current = null;
    target.focus();
  });
}

const PATIENCE_MS = 1500;

/** How a finished round went, as its mark. */
const OUTCOME_MARK: Record<Outcome, IconName> = {
  passed: "checkCircle",
  not_passed: "xCircle",
  cancelled: "minusCircle",
};

/** The finished rounds as their history: the newest first, each headed by
 *  its outcome's mark, a hairline joining the marks, then its day and time,
 *  its name and its notes. The moments share one column as wide as the
 *  widest and never wrap; the name and notes wrap in theirs. A round that
 *  never got a date follows the dated ones and says so in the moments'
 *  column. */
function PastRounds({ id, rounds, now, edit }: {
  id: string;
  rounds: readonly ApplicationInterview[];
  now: Date;
  edit: (interview: ApplicationInterview) => ReactNode;
}) {
  return (
    <ol id={id} className="app-ws-past">
      {newestFirst(rounds, (round) => round.scheduled_at).map((round) => {
        const outcome = round.outcome!;
        const said = OUTCOME_LABEL[outcome]();
        return (
          <li key={round.id} className="app-ws-past-round" data-round-id={round.id} data-outcome={outcome}>
            <span className="app-ws-past-mark" role="img" aria-label={said} title={said}>
              <Icon name={OUTCOME_MARK[outcome]} size={16} />
            </span>
            {round.scheduled_at ? (
              <time className="app-ws-past-when" dateTime={round.scheduled_at}>{recordMoment(round.scheduled_at, now, round.all_day)}</time>
            ) : (
              <span className="app-ws-past-when">{applicationsRoundNoDate()}</span>
            )}
            <span className="app-ws-past-head">
              <span className="app-ws-past-name"><Content text={round.label} /></span>
              {edit(round)}
            </span>
            {round.notes && <p className="app-ws-past-notes"><Content text={round.notes} /></p>}
          </li>
        );
      })}
    </ol>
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
            {item.to ? <RouterLink variant="link" to={item.to} newTab>{item.text}</RouterLink> : item.text}
          </span>
        </li>
      ))}
    </ul>
  );
}

/** A proposal said as one line: the new round, or which round moves or is
 *  cancelled. A round gone since the proposal was made is named by nothing. */
function proposalWords(proposal: ApplicationProposal, rounds: readonly ApplicationInterview[], now: Date): string {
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
