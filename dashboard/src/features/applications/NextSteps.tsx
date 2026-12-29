import { type FormEvent, type RefObject, useEffect, useId, useRef, useState } from "react";
import type { ApplicationStep } from "../../api";
import { date as formatDate } from "../../copy/format";
import { recordDay } from "./recordDays";
import { Button, Content, Icon, useEscapeLayer } from "../../ui";
import {
  applicationsInterviewCancel,
  applicationsNextSave,
  applicationsUpnextDoneLabel,
  applicationsWsNextAdd,
  applicationsWsNextDelete,
  applicationsWsNextDeleteConfirm,
  applicationsWsNextDeleteLabel,
  applicationsWsNextDoneFold,
  applicationsWsNextEdit,
  applicationsWsNextRemove,
} from "../../copy/gen/applications";
import { dueOfStep } from "./board";
import { DueBadge } from "./DueBadge";
import { DueField } from "./DueField";
import { keyboardIsIn, useFocusAfter } from "./focusAfter";
import { GrowField } from "./GrowField";
import { dayKey, dueFromDay } from "./monthGrid";
import { FoldedRows } from "./FoldedRows";
import { columnAround, useRowMotion, type RowMotion } from "./rowMotion";
import { stepWords } from "./stepWords";
import { dropUnsavedWords, useUnsavedWords, type UnsavedWords } from "./unsavedWords";

/** What a step's form holds: its words, and its day as "YYYY-MM-DD" or "". */
interface StepDraft {
  text: string;
  day: string;
}

const NOTHING_TYPED: StepDraft = { text: "", day: "" };

/** Where a step's edit keeps its unsaved words. */
const editField = (jobId: number, step: ApplicationStep) => `step:${jobId}:${step.id}`;

function StepForm({ id, draft, initial = NOTHING_TYPED, now, placeholder, label, focusFirst, onSave, onSaved, onCancel, onRemove }: {
  /** The words field's id, for a label beside the form. */
  id?: string;
  draft: UnsavedWords<StepDraft>;
  /** What the form shows until something is typed in it: an edit's step. */
  initial?: StepDraft;
  now: Date;
  placeholder?: string;
  label: string;
  focusFirst: boolean;
  onSave: (text: string, day: string) => Promise<boolean>;
  /** Runs as an edit closes, once its save landed with nothing typed since:
   *  `here` while the keyboard has not gone elsewhere. */
  onSaved?: (here: boolean) => void;
  /** An edit's way out; without it the form is the add line. */
  onCancel?: () => void;
  /** Takes the step off the list with nothing kept: for one added by mistake. */
  onRemove?: () => void;
}) {
  const { text, day } = draft.words ?? initial;
  // An add line left empty holds nothing; an edit stays open without words.
  const type = (next: StepDraft) => draft.type(onCancel || next.text || next.day ? next : null);
  const field = useRef<HTMLTextAreaElement>(null);
  const form = useRef<HTMLFormElement>(null);
  const dueId = useId();

  useEffect(() => {
    if (focusFirst) field.current?.focus();
  }, [focusFirst]);

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (!text.trim()) return;
    type({ text, day });
    void draft.send((sent) => onSave(sent.text.trim(), sent.day), () => onSaved?.(keyboardIsIn(form.current)));
  };
  // While an edit is open, Escape leaves it as it was, and the posting under
  // it stays.
  useEscapeLayer(onCancel != null, onCancel);

  // The words take the whole width and grow with what is typed; the day and
  // the buttons wait on the line below.
  return (
    <form className="app-ws-step-form" onSubmit={submit} ref={form}>
      <GrowField
        id={id}
        fieldRef={field}
        className="app-ws-step-input"
        aria-label={label}
        placeholder={placeholder}
        rows={1}
        maxLength={2_000}
        value={text}
        onChange={(words) => type({ text: words, day })}
      />
      {/* An edit always offers its way out, whatever is typed. */}
      {(text.trim() || day || onCancel) && (
        <div className="app-ws-step-actions">
          <DueField id={dueId} day={day} onDay={(next) => type({ text, day: next })} now={now} />
          <span className="app-tile-spacer" />
          {onRemove && <Button variant="ghost" size="sm" onClick={onRemove}>{applicationsWsNextRemove()}</Button>}
          {onCancel && <Button variant="ghost" size="sm" onClick={onCancel}>{applicationsInterviewCancel()}</Button>}
          <Button variant="ghost" size="sm" className="ui-btn-strong" type="submit" disabled={!text.trim() || draft.saving}>
            {applicationsNextSave()}
          </Button>
        </div>
      )}
    </form>
  );
}

/** One open step: a tick to finish it, its words, its day and the button
 *  that changes it. Long words wrap in their own column; the tick, the day and
 *  the button stay level with the first line. The CV step's words are the way
 *  to do it: Tailor your CV hands the role to the person's assistant, and
 *  Review your CV opens the CV it made. */
function StepRow({ step, now, editRef, onFinish, onEdit, onTailor, onReview }: {
  step: ApplicationStep;
  now: Date;
  editRef: RefObject<HTMLButtonElement | null>;
  onFinish: () => void;
  onEdit: () => void;
  onTailor?: (at: HTMLElement) => void;
  onReview?: () => void;
}) {
  const due = dueOfStep(step);
  const words = stepWords(step);
  return (
    <div className="app-ws-step">
      <Button
        variant="icon"
        size="sm"
        className="ui-btn-tick app-upnext-tick"
        aria-label={applicationsUpnextDoneLabel({ step: words })}
        aria-pressed={false}
        onClick={onFinish}
      >
        <Icon name="check" size={12} />
      </Button>
      <span className="app-ws-step-words">
        {step.kind === "tailor_cv" && onTailor ? (
          <Button variant="link" aria-haspopup="dialog" onClick={(event) => onTailor(event.currentTarget)}>{words}</Button>
        ) : step.kind === "review_cv" && onReview ? (
          <Button variant="link" aria-haspopup="dialog" onClick={onReview}>{words}</Button>
        ) : <Content text={words} />}
      </span>
      {due && <span className="app-ws-step-due"><DueBadge due={due} now={now} /></span>}
      <Button
        ref={editRef}
        variant="icon"
        size="sm"
        className="app-row-tool"
        aria-label={applicationsWsNextEdit({ step: words })}
        onClick={onEdit}
      >
        <Icon name="edit" size={14} />
      </Button>
    </div>
  );
}

/** One open step: its row, or the form that changes it in place. */
function OpenStep({ jobId, step, now, open, onOpen, onEdit, onFinish, onRemove, onTailor, onReview, outside }: {
  jobId: number;
  step: ApplicationStep;
  now: Date;
  /** The person opened this step's edit. Words typed and not saved yet hold
   *  it open too, as the steps come back to the page or another edit opens. */
  open: boolean;
  onOpen: (open: boolean) => void;
  onEdit: (step: ApplicationStep, text: string, due: string | null) => Promise<boolean>;
  onFinish: () => void;
  onRemove: () => void;
  onTailor?: (at: HTMLElement) => void;
  onReview?: () => void;
  /** Where the keyboard goes when the step has left the list as its edit closes. */
  outside: () => HTMLElement | null;
}) {
  const draft = useUnsavedWords<StepDraft>(editField(jobId, step));
  const editButton = useRef<HTMLButtonElement | null>(null);
  const focusAfter = useFocusAfter();
  const shut = (here: boolean) => {
    if (here) focusAfter(() => editButton.current ?? outside());
    onOpen(false);
  };
  if (!open && draft.words == null) {
    return (
      <StepRow
        step={step}
        now={now}
        editRef={editButton}
        onFinish={onFinish}
        onEdit={() => onOpen(true)}
        onTailor={onTailor}
        onReview={onReview}
      />
    );
  }
  return (
    <StepForm
      draft={draft}
      initial={{ text: stepWords(step), day: step.due ? dayKey(new Date(step.due)) : "" }}
      now={now}
      label={applicationsWsNextEdit({ step: stepWords(step) })}
      focusFirst={open}
      // The engine's step keeps its kind while its words stand as
      // shown: only new words make it the person's own.
      onSave={(text, day) => onEdit(step, text === stepWords(step) ? step.text : text, day ? dueFromDay(day) : null)}
      onSaved={shut}
      onCancel={() => {
        shut(true);
        draft.type(null);
      }}
      onRemove={onRemove}
    />
  );
}

/** One step that is done: its tick, pressed, opens it again; its words are
 *  struck through, with the day it was done; its delete asks first. */
function DoneRow({ step, now, onReopen, onDelete }: {
  step: ApplicationStep;
  now: Date;
  onReopen: () => void;
  onDelete: () => void;
}) {
  const [confirming, setConfirming] = useState(false);
  const bin = useRef<HTMLButtonElement>(null);
  const words = stepWords(step);
  // Leaving the question puts the focus back on the bin that asked it, as the
  // question's own buttons go with it.
  const keep = () => {
    setConfirming(false);
    bin.current?.focus();
  };
  // While the delete question is open, Escape leaves just that.
  useEscapeLayer(confirming, keep);
  return (
    <>
      <div className="app-ws-step" data-done="">
        <Button
          variant="icon"
          size="sm"
          className="ui-btn-tick app-upnext-tick"
          aria-label={applicationsUpnextDoneLabel({ step: words })}
          aria-pressed
          onClick={onReopen}
        >
          <Icon name="check" size={12} />
        </Button>
        <span className="app-ws-step-words"><Content text={words} /></span>
        {step.done_at && (
          <time className="app-ws-step-when" dateTime={step.done_at} title={formatDate(step.done_at, "full")}>
            {recordDay(step.done_at, now)}
          </time>
        )}
        <Button
          ref={bin}
          variant="icon"
          size="sm"
          className="app-row-tool"
          aria-label={applicationsWsNextDeleteLabel({ step: words })}
          onClick={() => setConfirming(true)}
        >
          <Icon name="trash" size={14} />
        </Button>
      </div>
      {confirming && (
        <div className="app-comment-confirm app-ws-step-confirm" role="group" aria-label={applicationsWsNextDeleteConfirm()}>
          <span>{applicationsWsNextDeleteConfirm()}</span>
          <Button variant="ghost" size="sm" onClick={keep}>{applicationsInterviewCancel()}</Button>
          <Button
            variant="danger"
            size="sm"
            onClick={() => {
              setConfirming(false);
              onDelete();
            }}
          >
            {applicationsWsNextDelete()}
          </Button>
        </div>
      )}
    </>
  );
}

/** The steps already done, the latest first, folded under one line that says
 *  how many. */
function DoneSteps({ done, now, onReopen, onRemove, outside, motion, openRow }: {
  done: readonly ApplicationStep[];
  now: Date;
  /** The steps' motion: a step opened again comes back into the list, and
   *  the done steps open and fold. */
  motion: RowMotion;
  /** The row a step has among the open ones, once drawn there. */
  openRow: (step: ApplicationStep) => HTMLElement | null;
  onReopen: (step: ApplicationStep) => Promise<boolean>;
  onRemove: (step: ApplicationStep) => Promise<boolean>;
  /** Where the keyboard goes once no done step is left. */
  outside: () => HTMLElement | null;
}) {
  const box = useRef<HTMLDivElement>(null);
  const focusAfter = useFocusAfter();
  /** Where the keyboard goes when a step leaves this list: the done step after
   *  it, else the one before, else out of the list. */
  const nextFocus = (step: ApplicationStep) => {
    const at = done.findIndex((one) => one.id === step.id);
    const neighbour = done[at + 1] ?? done[at - 1];
    return () =>
      (neighbour && box.current?.querySelector<HTMLElement>(`[data-step-id="${neighbour.id}"] .ui-btn-tick`)) || outside();
  };
  return (
    <FoldedRows count={done.length} words={applicationsWsNextDoneFold({ count: done.length })} motion={motion} box={box}>
      {(listId) => (
        <ul id={listId} className="app-ws-step-list">
          {done.map((step) => (
            <li key={step.id} data-step-id={step.id}>
              <DoneRow
                now={now}
                step={step}
                onReopen={() => {
                  focusAfter(nextFocus(step));
                  motion.reopen(
                    box.current?.querySelector<HTMLElement>(`li[data-step-id="${step.id}"]`) ?? null,
                    () => openRow(step),
                  );
                  void onReopen(step);
                }}
                onDelete={() => {
                  focusAfter(nextFocus(step));
                  void onRemove(step);
                }}
              />
            </li>
          ))}
        </ul>
      )}
    </FoldedRows>
  );
}

/** Every open next step, soonest first, steps with no day last in the order
 *  added; one at a time is changed in place, and one holding words not saved
 *  yet stays open beside it. The line under the last is where the next one is
 *  typed. A ticked step moves to the done steps folded under
 *  it, where its tick opens it again and its delete takes it off for good. */
export function NextSteps({ jobId, steps, done, now, onAdd, onEdit, onFinish, onReopen, onRemove, onTailor, onReview }: {
  /** The role: a step typed and not saved waits under it. */
  jobId: number;
  steps: readonly ApplicationStep[];
  done: readonly ApplicationStep[];
  now: Date;
  onAdd: (text: string, due: string | null) => Promise<boolean>;
  onEdit: (step: ApplicationStep, text: string, due: string | null) => Promise<boolean>;
  onFinish: (step: ApplicationStep) => void;
  onReopen: (step: ApplicationStep) => Promise<boolean>;
  onRemove: (step: ApplicationStep) => Promise<boolean>;
  /** Hands the role to the person's assistant, from the Tailor your CV step. */
  onTailor?: (at: HTMLElement) => void;
  /** Opens the CV the person's assistant made, from the Review your CV step. */
  onReview?: () => void;
}) {
  const adding = useUnsavedWords<StepDraft>(`step:${jobId}`);
  // The step whose edit the person opened last.
  const [editing, setEditing] = useState<number | null>(null);
  const box = useRef<HTMLDivElement>(null);
  const ghosts = useRef<HTMLDivElement>(null);
  const openList = useRef<HTMLUListElement>(null);
  const openRow = (step: ApplicationStep) =>
    openList.current?.querySelector<HTMLElement>(`li[data-step-id="${step.id}"]`) ?? null;
  // A ticked step finishes in its place and the list closes up under it, and
  // the done steps open and fold the same way (rowMotion.ts). What moves: the
  // steps, the add line, the done steps, and every block around this one in
  // the page's column.
  const rows = useRowMotion({
    scope: () => box.current,
    layer: () => ghosts.current,
    movable: (scope) => [
      ...scope.querySelectorAll<HTMLElement>(".app-ws-step-list > li, .app-ws-step-add, .app-ws-done-toggle"),
      ...columnAround(scope),
    ],
  });
  const addId = useId();
  const focusAfter = useFocusAfter();
  const addField = () => box.current?.querySelector<HTMLElement>(".app-ws-step-add textarea") ?? null;
  /** Where the keyboard goes when a step leaves the list: the step after it,
   *  else the one before, else the line that adds one. */
  const nextFocus = (step: ApplicationStep) => {
    const at = steps.findIndex((one) => one.id === step.id);
    const neighbour = steps[at + 1] ?? steps[at - 1];
    return () =>
      (neighbour && box.current?.querySelector<HTMLElement>(`[data-step-id="${neighbour.id}"] .ui-btn-tick`)) || addField();
  };

  return (
    <div className="app-ws-steps" ref={box}>
      {steps.length > 0 && (
        <ul className="app-ws-step-list" ref={openList}>
          {steps.map((step) => (
            <li key={step.id} data-step-id={step.id}>
              <OpenStep
                jobId={jobId}
                step={step}
                now={now}
                open={editing === step.id}
                // A close leaves an edit opened since on another step alone.
                onOpen={(open) => setEditing((was) => (open ? step.id : was === step.id ? null : was))}
                onEdit={onEdit}
                onFinish={() => {
                  focusAfter(nextFocus(step));
                  const row = openRow(step);
                  if (row) rows.finish(row, () => openRow(step));
                  onFinish(step);
                }}
                onRemove={async () => {
                  focusAfter(nextFocus(step));
                  if (await onRemove(step)) dropUnsavedWords(editField(jobId, step));
                }}
                onTailor={onTailor}
                onReview={onReview}
                outside={addField}
              />
            </li>
          ))}
        </ul>
      )}
      {/* The line that adds a step is a row of the list: a plus stands where a
          step's tick does, so the field reads as one more step, never as part
          of the step above. The plus is the field's own label, for the pointer. */}
      <div className="app-ws-step-add">
        <label className="app-ws-step-plus" htmlFor={addId} aria-hidden="true">
          <Icon name="plus" size={14} />
        </label>
        <StepForm
          id={addId}
          draft={adding}
          now={now}
          placeholder={applicationsWsNextAdd()}
          label={applicationsWsNextAdd()}
          focusFirst={false}
          onSave={(text, day) => onAdd(text, day ? dueFromDay(day) : null)}
        />
      </div>
      <DoneSteps done={done} now={now} onReopen={onReopen} onRemove={onRemove} outside={addField} motion={rows} openRow={openRow} />
      <div ref={ghosts} className="app-row-ghosts" aria-hidden="true" />
    </div>
  );
}
