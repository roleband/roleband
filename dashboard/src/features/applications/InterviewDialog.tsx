import { FormEvent, KeyboardEvent, useEffect, useId, useRef, useState } from "react";
import type { ApplicationCard, ApplicationInterview, InterviewWrite } from "../../api";
import { timeZone, timestamp } from "../../copy/format";
import { STAGE_LABEL } from "../../copy/vocabulary";
import { companyName } from "../../format";
import { Button, Dialog, FilterChip, Icon, Select, useEscapeLayer } from "../../ui";
import "../../design/materials/register-material.css";
import {
  applicationsInterviewAdd,
  applicationsInterviewAddTitle,
  applicationsInterviewCancel,
  applicationsWsNextDueClear,
  applicationsInterviewDayMissing,
  applicationsInterviewDefaultLabel,
  applicationsCommentDelete,
  applicationsInterviewDelete,
  applicationsInterviewDeleteConfirm,
  applicationsInterviewEditSubmit,
  applicationsInterviewEditTitle,
  applicationsInterviewFailed,
  applicationsInterviewFor,
  applicationsInterviewFormat,
  applicationsInterviewFormatOnsite,
  applicationsInterviewFormatPhone,
  applicationsInterviewFormatVideo,
  applicationsInterviewLink,
  applicationsInterviewLinkInvalid,
  applicationsInterviewLinkPlaceholder,
  applicationsInterviewNotes,
  applicationsInterviewOptional,
  applicationsInterviewOutcome,
  applicationsInterviewOutcomeCancelled,
  applicationsInterviewOutcomeNone,
  applicationsInterviewOutcomeNotPassed,
  applicationsInterviewOutcomePassed,
  applicationsInterviewRound,
  applicationsInterviewRoundAdd,
  applicationsInterviewRoundFinal,
  applicationsInterviewRoundHiringManager,
  applicationsInterviewRoundName,
  applicationsInterviewRoundPanel,
  applicationsInterviewRoundRecruiter,
  applicationsInterviewRoundTechnical,
  applicationsInterviewSubmit,
  applicationsInterviewTitle,
  applicationsInterviewWhenDay,
  applicationsInterviewWhenTimed,
  applicationsInterviewZone,
  applicationsMoveFailed,
  applicationsRoundNoDate,
} from "../../copy/gen/applications";
import { ClockPicker } from "./ClockPicker";
import { clockLabel, parseClock } from "./clock";
import { DayPicker } from "./DayPicker";
import { dayKey, fromDayKey } from "./monthGrid";
import { interviewOutline, interviewPast, notesToKeep } from "./interviewWords";

type FormatChoice = "" | "video" | "phone" | "onsite";
type OutcomeChoice = "" | "passed" | "not_passed" | "cancelled";

const pad = (n: number) => String(n).padStart(2, "0");

const FORMATS: readonly [Exclude<FormatChoice, "">, () => string][] = [
  ["video", applicationsInterviewFormatVideo],
  ["phone", applicationsInterviewFormatPhone],
  ["onsite", applicationsInterviewFormatOnsite],
];

const ROUNDS = [
  applicationsInterviewRoundRecruiter,
  applicationsInterviewRoundHiringManager,
  applicationsInterviewRoundTechnical,
  applicationsInterviewRoundPanel,
  applicationsInterviewRoundFinal,
];

/** A stored interview as the form's fields: its day and clock in the
 *  reader's own zone, no clock for an all-day one, and neither for a round
 *  with no date yet. The name saved for a round left unnamed reads as no
 *  round, so it is not offered as one. */
function fieldsOf(interview: ApplicationInterview) {
  const at = interview.scheduled_at == null ? null : new Date(interview.scheduled_at);
  return {
    label: interview.label === applicationsInterviewDefaultLabel() ? "" : interview.label,
    day: at ? dayKey(at) : "",
    clock: !at || interview.all_day ? "" : `${pad(at.getHours())}:${pad(at.getMinutes())}`,
    format: (interview.format ?? "") as FormatChoice,
    link: interview.link ?? "",
    outcome: (interview.outcome ?? "") as OutcomeChoice,
    notes: interview.notes ?? "",
  };
}

/** The rule the server holds a meeting link to: empty, or a web address with
 *  its scheme and host. A bare host is refused rather than given a scheme,
 *  as `meet.google.com/x` could be a path as well as a site. */
function isWebLink(text: string): boolean {
  const link = text.trim();
  if (!link) return true;
  try {
    const url = new URL(link);
    return (url.protocol === "http:" || url.protocol === "https:") && url.host !== "";
  } catch {
    return false;
  }
}

/** The interview a move into Interviewing records. A date with no time is an
 *  all-day interview, held at the reader's own midnight so no zone moves its
 *  day; no date is a round whose date is not known yet. Exported for the
 *  tests: the instant sent is the contract. */
export function interviewFrom(fields: {
  label: string;
  day: string;
  clock: string;
  format: FormatChoice;
  link: string;
}): InterviewWrite {
  const common = {
    label: fields.label.trim() || applicationsInterviewDefaultLabel(),
    format: fields.format || null,
    link: fields.link.trim() || null,
  };
  if (!fields.day) return { ...common, scheduled_at: null, all_day: false };
  const [year, month, dayOfMonth] = fields.day.split("-").map(Number);
  const [hours, minutes] = fields.clock ? fields.clock.split(":").map(Number) : [0, 0];
  const at = new Date(year, month - 1, dayOfMonth, hours, minutes);
  return { ...common, scheduled_at: at.toISOString(), all_day: !fields.clock };
}

export interface InterviewDialogProps {
  card: ApplicationCard;
  /** The interview to change. Absent, the dialog adds one. */
  interview?: ApplicationInterview;
  /** The interview is the condition of a move into Interviewing. */
  moving?: boolean;
  onCancel: () => void;
  /** Saves the interview. The form waits for the answer: it closes when the
   *  caller takes it away, and on `false` stays open with what was typed and
   *  says the save failed. */
  onSubmit: (interview: InterviewWrite) => Promise<boolean>;
  /** Offered only when changing a stored interview. */
  onDelete?: () => void;
  /** Opens with the caret in the notes, under the outline's first line when
   *  the notes start from it. */
  startAt?: "notes";
  /** What a coming round's empty notes start from: the notes of the round
   *  before it (`notesToStartFrom`). Absent, the outline. */
  startFrom?: string;
}

/**
 * One interview's form, in three uses: the entry condition of a move into
 * Interviewing (Cancel leaves the card where it was), adding one, and
 * changing one, where its outcome and notes are recorded.
 *
 * When comes first: a day from the month and, beside it, a time or none yet;
 * a round whose date is not known yet is saved with neither, and a time needs
 * its day. Under Optional, the round and the format are one
 * click each: a plus after the common rounds names another in place, and a
 * video interview opens the field for its link. The head and the actions hold
 * still while the middle scrolls, so the way to save is always in reach.
 */
export function InterviewDialog({ card, interview, moving = false, onCancel, onSubmit, onDelete, startAt, startFrom }: InterviewDialogProps) {
  const [now] = useState(() => new Date());
  const [initial] = useState(() => (interview ? fieldsOf(interview) : null));
  // A coming round with nothing written yet starts its notes from the round
  // before it, else the outline.
  const [outline] = useState(() =>
    interview && !interview.notes && !interviewPast(interview, now) ? (startFrom ?? interviewOutline()) : "");
  const [label, setLabel] = useState(initial?.label ?? "");
  const [day, setDay] = useState(initial?.day ?? "");
  const [clockText, setClockText] = useState(initial?.clock ? clockLabel(initial.clock) : "");
  const [format, setFormat] = useState<FormatChoice>(initial?.format ?? "");
  const [link, setLink] = useState(initial?.link ?? "");
  const [outcome, setOutcome] = useState<OutcomeChoice>(initial?.outcome ?? "");
  const [notes, setNotes] = useState(initial?.notes || outline);
  const [naming, setNaming] = useState(false);
  const [draft, setDraft] = useState("");
  const addRound = useRef<HTMLButtonElement>(null);
  const nameField = useRef<HTMLInputElement>(null);
  const backToPlus = useRef(false);
  const [tried, setTried] = useState(false);
  const [saving, setSaving] = useState(false);
  const [failed, setFailed] = useState(false);
  const open = useRef(true);
  useEffect(() => {
    // Set again on mount: StrictMode runs the cleanup once before the form is used.
    open.current = true;
    return () => {
      open.current = false;
    };
  }, []);
  const [deleting, setDeleting] = useState(false);
  const keepButton = useRef<HTMLButtonElement>(null);
  const deleteButton = useRef<HTMLButtonElement>(null);
  const deleteAsked = useRef(false);
  const roundId = useId();
  const formatId = useId();
  const dayErrorId = useId();
  const linkErrorId = useId();
  const editing = interview != null;
  const title = moving ? applicationsInterviewTitle() : editing ? applicationsInterviewEditTitle() : applicationsInterviewAddTitle();

  const clock = clockText.trim() ? parseClock(clockText) : "";
  // A time is a time on a day: one without its day is asked for the day.
  const missingDay = tried && !day && !!clock;
  const badClock = tried && clock == null;
  const linkOk = isWebLink(link);
  const badLink = tried && !linkOk;

  const summary = !day
    ? applicationsRoundNoDate()
    : clock
      ? applicationsInterviewWhenTimed({
        date: timestamp(fromDayKey(day), { weekday: "short", month: "short", day: "numeric" }),
        time: clockLabel(clock),
      })
      : applicationsInterviewWhenDay({ date: timestamp(fromDayKey(day), { weekday: "short", month: "short", day: "numeric" }) });

  // A form holding changes closes only by Cancel or Escape, never by a press
  // outside; while its save is on its way nothing closes it, so a failure is
  // said beside what was typed.
  const [first] = useState(() => [label, day, clockText, format, link, outcome, notes].join("\u0000"));
  const changed = [label, day, clockText, format, link, outcome, notes].join("\u0000") !== first;
  const dismiss = () => {
    if (!saving) onCancel();
  };

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (saving) return;
    setTried(true);
    if ((!day && clock) || clock == null || !linkOk) return;
    const write = interviewFrom({ label, day, clock, format, link });
    setSaving(true);
    setFailed(false);
    const saved = await onSubmit(editing ? { ...write, outcome: outcome || null, notes: notesToKeep(notes, outline) } : write);
    // A save that landed closes the form from outside; one that failed keeps
    // it, and what was typed, with the failure said beside Save.
    if (!open.current || saved) return;
    setSaving(false);
    setFailed(true);
  };
  const rounds = ROUNDS.map((round) => round());
  const named = label.trim();
  const custom = named && !rounds.includes(named) ? named : "";
  const toggleRound = (name: string) => setLabel(named === name ? "" : name);
  // A name typed after the plus is kept on Enter or on leaving the field.
  // While the field is open it is the topmost Escape layer, so Escape drops
  // the name and leaves the dialog open. A key that closes the field hands
  // focus back to the plus, which takes its place.
  useEffect(() => {
    if (naming) {
      nameField.current?.focus();
    } else if (backToPlus.current) {
      backToPlus.current = false;
      addRound.current?.focus();
    }
  }, [naming]);
  const keepName = () => {
    if (draft.trim()) setLabel(draft.trim());
    setDraft("");
    setNaming(false);
  };
  useEscapeLayer(naming, () => {
    backToPlus.current = true;
    setDraft("");
    setNaming(false);
  });
  // Deleting asks first, in the actions' place: the question takes the
  // safe answer's focus, Escape answers it, and either answer hands focus
  // back to where the reader was.
  useEffect(() => {
    if (deleting) {
      deleteAsked.current = true;
      keepButton.current?.focus();
    } else if (deleteAsked.current) {
      deleteAsked.current = false;
      deleteButton.current?.focus();
    }
  }, [deleting]);
  useEscapeLayer(deleting, () => setDeleting(false));

  // A ref, not an effect: the dialog keeps a focus its content took as it
  // mounted, and hands focus to its first control otherwise.
  const caretPlaced = useRef(false);
  const placeCaret = (field: HTMLTextAreaElement | null) => {
    if (!field || startAt !== "notes" || caretPlaced.current) return;
    caretPlaced.current = true;
    const at = outline && outline === interviewOutline() ? outline.indexOf("\n") + 1 : field.value.length;
    field.focus();
    field.setSelectionRange(at, at);
  };

  const onNameKey = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key !== "Enter") return;
    event.preventDefault();
    backToPlus.current = true;
    keepName();
  };

  return (
    <Dialog isOpen onClose={dismiss} closeOnScrim={!changed && !saving} label={title} width={560} className="app-overlay app-interview-dialog">
      <form className="ledger-form app-interview-form" onSubmit={(event) => void submit(event)} noValidate>
        <header className="app-interview-head">
          <h3>{title}</h3>
          <p className="app-interview-note">{applicationsInterviewFor({ company: companyName(card.company), title: card.title })}</p>
          <p className="app-interview-summary" data-empty={!day || undefined} aria-live="polite">
            <Icon name="calendar" size={18} />
            <span>{summary}</span>
          </p>
        </header>

        <div className="app-interview-body">
          <div className="app-interview-when">
            <div>
              <DayPicker value={day} onChange={setDay} now={now} />
              {missingDay && (
                <p id={dayErrorId} className="app-interview-error" role="alert">{applicationsInterviewDayMissing()}</p>
              )}
            </div>
            <ClockPicker text={clockText} onText={setClockText} invalid={badClock} />
          </div>
          <p className="app-interview-zone">
            {applicationsInterviewZone({ zone: timeZone(now) })}
            {day && (
              <Button
                variant="link"
                className="ui-btn-quiet app-interview-date-clear"
                onClick={() => {
                  setDay("");
                  setClockText("");
                }}
              >
                {applicationsWsNextDueClear()}
              </Button>
            )}
          </p>

          <section className="app-interview-optional" aria-label={applicationsInterviewOptional()}>
            <p className="ledger-form-group-label app-interview-optional-head" aria-hidden="true">{applicationsInterviewOptional()}</p>
            <div className="app-interview-field">
              <p id={roundId} className="ledger-form-group-label app-interview-label" data-selection="chrome">{applicationsInterviewRound()}</p>
              <div className="app-interview-picks" role="group" aria-labelledby={roundId}>
                {rounds.map((name) => (
                  <FilterChip key={name} selected={named === name} onClick={() => toggleRound(name)}>{name}</FilterChip>
                ))}
                {custom && (
                  <FilterChip selected className="app-interview-custom" title={custom} onClick={() => setLabel("")}>
                    <span>{custom}</span>
                  </FilterChip>
                )}
                {naming ? (
                  <input
                    ref={nameField}
                    className="app-interview-name"
                    value={draft}
                    maxLength={120}
                    aria-label={applicationsInterviewRoundName()}
                    placeholder={applicationsInterviewRoundName()}
                    onChange={(event) => setDraft(event.target.value)}
                    onKeyDown={onNameKey}
                    onBlur={keepName}
                  />
                ) : (
                  <Button
                    ref={addRound}
                    size="sm"
                    className="app-interview-add"
                    aria-label={applicationsInterviewRoundAdd()}
                    title={applicationsInterviewRoundAdd()}
                    onClick={() => setNaming(true)}
                  >
                    <Icon name="plus" size={14} />
                  </Button>
                )}
              </div>
            </div>
            <div className="app-interview-field">
              <p id={formatId} className="ledger-form-group-label app-interview-label" data-selection="chrome">{applicationsInterviewFormat()}</p>
              <div className="app-interview-picks" role="group" aria-labelledby={formatId}>
                {FORMATS.map(([value, name]) => (
                  <FilterChip key={value} selected={format === value} onClick={() => setFormat(format === value ? "" : value)}>
                    {name()}
                  </FilterChip>
                ))}
              </div>
              {(format === "video" || link) && (
                <input
                  type="url"
                  value={link}
                  aria-label={applicationsInterviewLink()}
                  aria-invalid={badLink || undefined}
                  aria-describedby={badLink ? linkErrorId : undefined}
                  placeholder={applicationsInterviewLinkPlaceholder()}
                  onChange={(event) => setLink(event.target.value)}
                />
              )}
              {badLink && (
                <p id={linkErrorId} className="app-interview-error" role="alert">{applicationsInterviewLinkInvalid()}</p>
              )}
            </div>
            {editing && (
              <>
                <div className="app-interview-field">
                  <label htmlFor="app-interview-outcome">{applicationsInterviewOutcome()}</label>
                  <Select
                    id="app-interview-outcome"
                    label={applicationsInterviewOutcome()}
                    value={outcome}
                    onChange={setOutcome}
                    options={[
                      { value: "", label: applicationsInterviewOutcomeNone() },
                      { value: "passed", label: applicationsInterviewOutcomePassed() },
                      { value: "not_passed", label: applicationsInterviewOutcomeNotPassed() },
                      { value: "cancelled", label: applicationsInterviewOutcomeCancelled() },
                    ]}
                  />
                </div>
                <div className="app-interview-field">
                  <label htmlFor="app-interview-notes">{applicationsInterviewNotes()}</label>
                  <textarea
                    ref={placeCaret}
                    id="app-interview-notes"
                    rows={6}
                    maxLength={20_000}
                    value={notes}
                    onChange={(event) => setNotes(event.target.value)}
                  />
                </div>
              </>
            )}
          </section>
        </div>

        {deleting && onDelete ? (
          <div className="app-interview-actions" role="group" aria-label={applicationsInterviewDeleteConfirm()}>
            <p className="app-interview-confirm">{applicationsInterviewDeleteConfirm()}</p>
            <Button ref={keepButton} variant="ghost" onClick={() => setDeleting(false)}>{applicationsInterviewCancel()}</Button>
            <Button variant="danger" disabled={saving} onClick={() => { if (!saving) onDelete(); }}>{applicationsCommentDelete()}</Button>
          </div>
        ) : (
          <div className="app-interview-actions">
            {failed && (
              <p className="app-interview-failed" role="alert">
                {moving ? applicationsMoveFailed({ title: card.title }) : applicationsInterviewFailed()}
              </p>
            )}
            {editing && onDelete && (
              <Button ref={deleteButton} variant="ghost" className="app-interview-delete" disabled={saving} onClick={() => setDeleting(true)}>
                {applicationsInterviewDelete()}
              </Button>
            )}
            <Button variant="ghost" onClick={dismiss} disabled={saving}>{applicationsInterviewCancel()}</Button>
            <Button variant="primary" type="submit" aria-disabled={saving || undefined} aria-busy={saving || undefined}>
              {moving
                ? applicationsInterviewSubmit({ stage: STAGE_LABEL.interviewing })
                : editing ? applicationsInterviewEditSubmit() : applicationsInterviewAdd()}
            </Button>
          </div>
        )}
      </form>
    </Dialog>
  );
}
