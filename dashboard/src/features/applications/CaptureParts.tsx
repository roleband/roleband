import { type RefObject, useEffect, useId, useRef, useState } from "react";
import { api, type ApplicationCard } from "../../api";
import { date as formatDate } from "../../copy/format";
import {
  applicationsCaptureCommentAdded,
  applicationsCaptureDue,
  applicationsCaptureDuePick,
  applicationsCaptureDueToday,
  applicationsCaptureDueTomorrow,
  applicationsCaptureDueWeek,
  applicationsCaptureStepAdded,
} from "../../copy/gen/applications";
import { Content, FilterChip, Kbd, Msg, useToast } from "../../ui";
import { DayPicker } from "./DayPicker";
import { dayKey, dueFromDay, fromDayKey, shiftDay } from "./monthGrid";
import { modKey } from "./notesStyles";
import { useRoleWrite } from "./useRoleWrite";
import { composing } from "../../ui/composing";

/** What a capture writes on a role that is in sight or chosen. */
export type WordsKind = "step" | "comment";

/** The server's longest step and comment (`StepWrite`, `CommentWrite`). */
export const STEP_MAX = 2_000;
export const COMMENT_MAX = 20_000;

/** The save key's hint, worn inside a capture's primary: the modifier as the
 *  person's keyboard names it, then Return. */
export function SaveKeys() {
  return <Kbd>{modKey()} ↵</Kbd>;
}

/** The ARIA name of the same keys, for the primary that answers them. */
export const SAVE_KEYS_ARIA = /* not copy */ "Meta+Enter Control+Enter";

/** Cmd or Ctrl and Enter saves from anywhere in a capture's form: the words,
 *  a due chip, a day of the month. The document hears the key after the
 *  form's own controls have, so a key the field has already answered (its
 *  own save) is left alone. */
export function useSaveOnKeys(form: RefObject<HTMLFormElement | null>) {
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const at = form.current;
      if (!at || event.defaultPrevented || composing(event)) return;
      if (event.key !== "Enter" || !(event.metaKey || event.ctrlKey)) return;
      if (!(event.target instanceof Node) || !at.contains(event.target)) return;
      event.preventDefault();
      at.requestSubmit();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [form]);
}

/**
 * A next step's day, from four chips: Today, Tomorrow, Next week, or a day
 * picked in the month the interview form picks its day from, drawn in place
 * under the chips rather than in a pop-up. The chip in force is pressed; a
 * press on it again takes the day away, since a step may have none.
 */
export function DueChips({ day, onDay, disabled }: {
  /** "YYYY-MM-DD", or "" for no day. */
  day: string;
  onDay: (day: string) => void;
  disabled?: boolean;
}) {
  const [now] = useState(() => new Date());
  const [picking, setPicking] = useState(false);
  const labelId = useId();
  const month = useRef<HTMLDivElement>(null);
  const pickChip = useRef<HTMLButtonElement>(null);
  // The month opens with the keyboard on its one day stop: the day set, else
  // today, as the Workspace's day field opens it.
  useEffect(() => {
    if (picking) month.current?.querySelector<HTMLElement>('.app-month-day[tabindex="0"]')?.focus();
  }, [picking]);
  const quick = [
    { key: dayKey(now), name: applicationsCaptureDueToday() },
    { key: dayKey(shiftDay(now, 1)), name: applicationsCaptureDueTomorrow() },
    { key: dayKey(shiftDay(now, 7)), name: applicationsCaptureDueWeek() },
  ];
  const picked = day !== "" && !quick.some((chip) => chip.key === day);
  return (
    <div className="capture-due">
      <div className="capture-due-row" role="group" aria-labelledby={labelId}>
        <p id={labelId} className="ledger-form-group-label capture-due-label" data-selection="chrome">{applicationsCaptureDue()}</p>
        {quick.map((chip) => (
          <FilterChip
            key={chip.key}
            selected={day === chip.key}
            disabled={disabled}
            onClick={() => {
              setPicking(false);
              onDay(day === chip.key ? "" : chip.key);
            }}
          >
            {chip.name}
          </FilterChip>
        ))}
        <FilterChip
          ref={pickChip}
          selected={picked}
          aria-expanded={picking}
          disabled={disabled}
          onClick={() => {
            if (picked && !picking) {
              onDay("");
              return;
            }
            setPicking((was) => !was);
          }}
        >
          {picked ? formatDate(fromDayKey(day), "weekday") : applicationsCaptureDuePick()}
        </FilterChip>
      </div>
      {picking && (
        // Inert while the words are being written, as the chips are disabled:
        // a day picked then would not go with the write under way.
        <div ref={month} className="capture-due-month" inert={disabled}>
          <DayPicker
            value={day}
            onChange={onDay}
            onChoose={() => {
              // The chosen day's button leaves with the month: the keyboard
              // goes back to the chip that now names the day.
              setPicking(false);
              pickChip.current?.focus();
            }}
            now={now}
          />
        </div>
      )}
    </div>
  );
}

/** Writes a capture's words on a role, through the role's save command as
 *  the Workspace's own fields do, and says so in a toast once it lands. It
 *  rejects when the write did not land, so the caller keeps the words. */
export function useWordsWrite() {
  const { writeRole } = useRoleWrite();
  const { toast } = useToast();
  return async (
    role: Pick<ApplicationCard, "job_id" | "starred" | "title">,
    kind: WordsKind,
    words: string,
    day: string,
  ) => {
    await writeRole(
      role,
      kind === "step"
        ? () => api.addStep(role.job_id, { text: words, due: day ? dueFromDay(day) : null })
        : () => api.addComment(role.job_id, words),
    );
    toast({
      key: "capture",
      text: (
        <Msg
          of={kind === "step" ? applicationsCaptureStepAdded : applicationsCaptureCommentAdded}
          elems={{ title: <Content text={role.title} /> }}
        />
      ),
    });
  };
}
