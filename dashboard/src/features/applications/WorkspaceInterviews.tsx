import { Link } from "react-router-dom";
import type { ApplicationCard, ApplicationInterview } from "../../api";
import { Button, Content, ExternalLink, Icon } from "../../ui";
import {
  applicationsInterviewAdd,
  applicationsInterviewEditLabel,
  applicationsNextInterviewJoin,
  applicationsNextInterviewJoinLabel,
  applicationsNextInterviewMeta,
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
 *  start them. */
export function Interviews({ interviews, role, now, prep, onAdd, onEdit, onOutcome, onPrepared }: {
  interviews: readonly ApplicationInterview[];
  role: Pick<ApplicationCard, "job_id" | "company" | "title">;
  now: Date;
  /** What a round to come is prepared from (`prepChecklist`). */
  prep: readonly PrepItem[];
  onAdd: () => void;
  onEdit: (interview: ApplicationInterview, at?: "notes") => void;
  onOutcome: (interview: ApplicationInterview, outcome: Outcome) => void;
  onPrepared: (interview: ApplicationInterview, prepared: string[]) => void;
}) {
  // With no round yet the block is its one line: the way to add one.
  if (interviews.length === 0) return <AddInterview onAdd={onAdd} />;

  const rounds = [...interviews].sort((a, b) => a.position - b.position);
  return (
    <>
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
          {item.to
            ? <Link to={item.to} className="app-ws-prep-words">{item.text}</Link>
            : <span className="app-ws-prep-words">{item.text}</span>}
        </li>
      ))}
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
