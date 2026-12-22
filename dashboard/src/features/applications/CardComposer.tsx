import { type FormEvent, useEffect, useRef, useState } from "react";
import type { ApplicationCard } from "../../api";
import {
  applicationsCaptureComment,
  applicationsCaptureCommentAdd,
  applicationsCaptureFailed,
  applicationsCaptureFailedOn,
  applicationsCaptureStep,
  applicationsCaptureStepAdd,
  applicationsCommentPlaceholder,
  applicationsComposerComment,
  applicationsComposerStep,
  applicationsWsNextAdd,
} from "../../copy/gen/applications";
import { companyName } from "../../format";
import { Button, CompanyIcon, Content, Msg, Popover, useToast } from "../../ui";
import "../../design/materials/register-material.css";
import { COMMENT_MAX, DueChips, SAVE_KEYS_ARIA, SaveKeys, STEP_MAX, useSaveOnKeys, type WordsKind, useWordsWrite } from "./CaptureParts";
import { GrowField } from "./GrowField";
import "./quickCapture.css";
import { draftGuard } from "./draftGuard";
import { useUnsavedWords } from "./unsavedWords";

/**
 * A next step or a comment written on a role in sight: a board card or a
 * List row, from its menu. It opens by the card, and may stand over the
 * cards around it, so it leads with the role it writes on: its mark and its
 * title. Then the field, a due day for a step, and the primary. Cmd or Ctrl
 * and Enter saves and the role reads again in place; Escape closes and drops
 * the words. A failed write keeps the composer and the words. Words left any
 * other way (the board went, another composer opened) wait for this role's
 * next composer of their kind.
 */
export function CardComposer({ card, kind, anchor, align = "start", onClose }: {
  card: ApplicationCard;
  /** Null while closed. */
  kind: WordsKind | null;
  anchor: HTMLElement | null;
  align?: "start" | "end";
  onClose: () => void;
}) {
  const draft = useUnsavedWords<{ text: string; day: string }>(`capture:${card.job_id}:${kind}`);
  const { saving } = draft;
  const { text, day } = draft.words ?? { text: "", day: "" };
  const type = (next: { text: string; day: string }) => {
    draft.type(next.text || next.day ? next : null);
    setFailed(false);
  };
  const [failed, setFailed] = useState(false);
  const field = useRef<HTMLTextAreaElement>(null);
  const form = useRef<HTMLFormElement>(null);
  useSaveOnKeys(form);
  const writeWords = useWordsWrite();
  const { toast } = useToast();
  /** Counts the openings, so a write that settles after the next one began
   *  (the menu stays reachable while the words are written) leaves it be. */
  const opening = useRef(0);

  // Each opening starts on the field.
  useEffect(() => {
    if (kind == null) return;
    opening.current += 1;
    setFailed(false);
    field.current?.focus();
  }, [kind]);
  // A composer that has gone says nothing itself.
  useEffect(() => () => void (opening.current += 1), []);

  const ready = text.trim() !== "" && !saving;
  const { dismiss, closeOnScrim } = draftGuard({ changed: text.trim() !== "" || day !== "", saving, onClose: () => {
    draft.type(null);
    onClose();
  } });
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (!ready || kind == null) return;
    setFailed(false);
    const mine = opening.current;
    const here = () => mine === opening.current;
    void draft.send(
      async (sent) => {
        try {
          await writeWords(card, kind, sent.text.trim(), sent.day);
          return true;
        } catch {
          // Said beside the words while they are in sight, and apart after.
          if (here()) setFailed(true);
          else toast({ key: "capture", tone: "error", text: <Msg of={applicationsCaptureFailedOn} elems={{ title: <Content text={card.title} /> }} /> });
          return false;
        }
      },
      () => {
        if (here()) onClose();
      },
    );
  };

  return (
    <Popover
      isOpen={kind != null}
      onClose={dismiss}
      closeOnScrim={closeOnScrim}
      anchor={anchor}
      align={align}
      label={kind === "step" ? applicationsComposerStep({ title: card.title }) : applicationsComposerComment({ title: card.title })}
      className="app-overlay capture-composer"
    >
      {kind != null && (
        <form className="ledger-form capture-composer-form" onSubmit={submit} ref={form} noValidate>
          <p className="capture-composer-role">
            <CompanyIcon slug={card.company} display={companyName(card.company)} size={20} />
            <span className="capture-composer-title"><Content text={card.title} /></span>
          </p>
          <GrowField
            aria-label={kind === "step" ? applicationsCaptureStep() : applicationsCaptureComment()}
            placeholder={kind === "step" ? applicationsWsNextAdd() : applicationsCommentPlaceholder()}
            className="capture-words"
            rows={kind === "step" ? 2 : 3}
            lines={kind === "comment"}
            maxLength={kind === "step" ? STEP_MAX : COMMENT_MAX}
            value={text}
            onChange={(next) => type({ text: next, day })}
            disabled={saving}
            fieldRef={field}
          />
          {kind === "step" && (
            <DueChips
              day={day}
              onDay={(next) => type({ text, day: next })}
              disabled={saving}
            />
          )}
          {failed && <p className="ledger-form-error" role="alert">{applicationsCaptureFailed()}</p>}
          <div className="capture-composer-foot">
            <Button type="submit" variant="primary" disabled={!ready} aria-keyshortcuts={SAVE_KEYS_ARIA}>
              {kind === "step" ? applicationsCaptureStepAdd() : applicationsCaptureCommentAdd()}
              <SaveKeys />
            </Button>
          </div>
        </form>
      )}
    </Popover>
  );
}
