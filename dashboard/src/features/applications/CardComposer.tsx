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

/**
 * A next step or a comment written on a role in sight: a board card or a
 * List row, from its menu. It opens by the card, and may stand over the
 * cards around it, so it leads with the role it writes on: its mark and its
 * title. Then the field, a due day for a step, and the primary. Cmd or Ctrl
 * and Enter saves and the role reads again in place; Escape closes. A failed
 * write keeps the composer and the words.
 */
export function CardComposer({ card, kind, anchor, align = "start", onClose }: {
  card: ApplicationCard;
  /** Null while closed. */
  kind: WordsKind | null;
  anchor: HTMLElement | null;
  align?: "start" | "end";
  onClose: () => void;
}) {
  const [text, setText] = useState("");
  const [day, setDay] = useState("");
  const [saving, setSaving] = useState(false);
  const [failed, setFailed] = useState(false);
  const field = useRef<HTMLTextAreaElement>(null);
  const form = useRef<HTMLFormElement>(null);
  useSaveOnKeys(form);
  const writeWords = useWordsWrite();
  const { toast } = useToast();
  /** Counts the openings, so a write that settles after the next one began
   *  (the menu stays reachable while the words are written) leaves it be. */
  const opening = useRef(0);

  // Each opening starts empty, on the field.
  useEffect(() => {
    if (kind == null) return;
    opening.current += 1;
    setText("");
    setDay("");
    setFailed(false);
    setSaving(false);
    field.current?.focus();
  }, [kind]);

  const ready = text.trim() !== "" && !saving;
  const { dismiss, closeOnScrim } = draftGuard({ changed: text.trim() !== "" || day !== "", saving, onClose });
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!ready || kind == null) return;
    setSaving(true);
    setFailed(false);
    const mine = opening.current;
    try {
      await writeWords(card, kind, text.trim(), day);
      if (mine !== opening.current) return;
      // Done before closing: the composer stays mounted, and its next opening
      // focuses a field that saving would still hold disabled.
      setSaving(false);
      onClose();
    } catch {
      if (mine !== opening.current) {
        // Its words left with the opening, so the failure is said apart.
        toast({ key: "capture", tone: "error", text: <Msg of={applicationsCaptureFailedOn} elems={{ title: <Content text={card.title} /> }} /> });
        return;
      }
      setFailed(true);
      setSaving(false);
    }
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
        <form className="ledger-form capture-composer-form" onSubmit={(event) => void submit(event)} ref={form} noValidate>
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
            onChange={(next) => {
              setText(next);
              setFailed(false);
            }}
            disabled={saving}
            fieldRef={field}
          />
          {kind === "step" && (
            <DueChips
              day={day}
              onDay={(next) => {
                setDay(next);
                setFailed(false);
              }}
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
