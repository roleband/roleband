import { useId, useMemo, useRef, useState } from "react";
import type { ApplicationCard, ApplicationCvNotes, ApplicationDetail } from "../../api";
import { companyName } from "../../format";
import { HandOff, inSentence, useAssistants } from "../../patterns/assistantInvite/HandOff";
import { Button, Icon, Popover } from "../../ui";
import {
  applicationsCvAskNotes,
  applicationsCvBack,
  applicationsCvBackSay,
  applicationsCvBackSentence,
  applicationsCvDraft,
  applicationsCvDraftSoon,
  applicationsCvEarlier,
  applicationsCvFit,
  applicationsCvLine,
  applicationsCvLinePage,
  applicationsCvMarkSentUndo,
  applicationsCvMissing,
  applicationsCvNoNotes,
  applicationsCvNoScore,
  applicationsCvNotChecked,
  applicationsCvRead,
  applicationsCvReady,
  applicationsCvScoreSaid,
  applicationsCvStrong,
  applicationsCvThin,
  applicationsCvTurn,
  applicationsCvUse,
  applicationsCvUsual,
  applicationsCvUsualScored,
  applicationsDocumentsSent,
} from "../../copy/gen/applications";
import { CvPages } from "./CvPages";
import { STANDINGS, ofEarlierCv, pointNames, shownScore, tabCv, type ShownScore } from "./cvNotes";
import { recordMoment } from "./recordDays";
import "./cvTab.css";

/* The CV tab: a role's CV against its posting, as the person's assistant noted
 * it. The app judges none of it. What is left to answer leads, then each thing
 * the posting asks with the CV's own lines; the CV itself stands beside them,
 * under its score, and stays in view. Nothing is written or changed here: the
 * work is done in the person's chat. */

const GROUP: Record<(typeof STANDINGS)[number], () => string> = {
  strong: applicationsCvStrong,
  thin: applicationsCvThin,
  missing: applicationsCvMissing,
};

type Point = ApplicationCvNotes["points"][number];

/** Back to the person's assistant, with the sentence that finds the notes. */
function BackToChat({ card, primary }: { card: ApplicationCard; primary: boolean }) {
  const [at, setAt] = useState<HTMLElement | null>(null);
  const assistants = useAssistants(at != null);
  return (
    <>
      <Button variant={primary ? "primary" : "ghost"} aria-haspopup="dialog" aria-expanded={at != null} onClick={(event) => setAt(event.currentTarget)}>
        {applicationsCvBack()}
      </Button>
      <Popover isOpen={at != null && assistants != null} onClose={() => setAt(null)} anchor={at} label={applicationsCvBack()} className="app-overlay app-cv-back">
        <p>{applicationsCvBackSay()}</p>
        <HandOff
          sentence={applicationsCvBackSentence({ id: card.job_id, title: inSentence(card.title), company: inSentence(companyName(card.company)) })}
          hosts={assistants?.hosts ?? []}
        />
      </Popover>
    </>
  );
}

/** One thing the posting asks. Pressed, it is read in full and its lines
 *  stand out on the CV's pages. */
function PointRow({ point, on, onPress }: { point: Point; on: boolean; onPress: () => void }) {
  return (
    <li className="app-cv-point" data-on={on ? "" : undefined}>
      <span className="app-cv-mark" data-standing={point.standing} aria-hidden="true" />
      <div>
        <button type="button" className="app-cv-asks" aria-pressed={on} onClick={onPress}><span>{point.asks}</span></button>
        {point.lines.map((line, index) => (
          <p className="app-cv-line" key={index}>
            {line.text}{" "}
            {(line.page != null || line.place) && (
              <small>
                · {line.page == null ? line.place : line.place
                  ? applicationsCvLine({ page: line.page, place: line.place })
                  : applicationsCvLinePage({ page: line.page })}
              </small>
            )}
          </p>
        ))}
        {point.note && <p className="app-cv-note">{point.note}</p>}
      </div>
    </li>
  );
}

export function CvMain({ card, detail, chosen, onChoose, now }: {
  card: ApplicationCard;
  detail: ApplicationDetail;
  /** The point the person is on, by its name (`pointNames`). */
  chosen: string | null;
  onChoose: (point: string | null) => void;
  now: Date;
}) {
  const ids = useId();
  const notes = detail.cv_notes;
  const cv = tabCv(detail);
  if (!notes) {
    return (
      <div className="app-cv-tab">
        <p className="app-cv-none">{applicationsCvNoNotes()} {applicationsCvAskNotes()}</p>
        <div className="app-cv-acts"><BackToChat card={card} primary={false} /></div>
      </div>
    );
  }
  const waits = notes.open.length > 0;
  const earlier = ofEarlierCv(notes, cv?.doc ?? null);
  const names = pointNames(notes.points);
  return (
    <div className="app-cv-tab">
      {/* A CV that went is past answering. */}
      {cv?.state !== "sent" && (
        <section className="app-cv-turn" aria-labelledby={waits ? `${ids}-turn` : undefined}>
          {waits && (
            <>
              <h2 id={`${ids}-turn`} className="eyebrow app-cv-label">{applicationsCvTurn()}</h2>
              <ul className="app-cv-questions">
                {notes.open.map((one, index) => (
                  <li key={index}>
                    <Icon name="help" size={16} />
                    <p>{one.question}{one.why && <small>{one.why}</small>}</p>
                  </li>
                ))}
              </ul>
            </>
          )}
          <div className="app-cv-acts">
            <BackToChat card={card} primary={waits} />
            <time dateTime={notes.saved_at}>{recordMoment(notes.saved_at, now)}</time>
          </div>
        </section>
      )}
      {earlier && notes.points.length > 0 && <p className="app-cv-none">{applicationsCvEarlier()}</p>}
      {STANDINGS.map((standing) => {
        const group = notes.points.map((point, index) => ({ point, index })).filter(({ point }) => point.standing === standing);
        return group.length > 0 && (
          <section key={standing} aria-labelledby={`${ids}-${standing}`}>
            <h2 id={`${ids}-${standing}`} className="eyebrow app-cv-label app-cv-group">{GROUP[standing]()}</h2>
            <ul className="app-cv-points">
              {group.map(({ point, index }) => (
                <PointRow key={names[index]} point={point} on={chosen === names[index]} onPress={() => onChoose(chosen === names[index] ? null : names[index])} />
              ))}
            </ul>
          </section>
        );
      })}
      {!earlier && notes.quotes === "not_checked" && notes.points.some((point) => point.lines.length > 0) && (
        <p className="app-cv-none">{applicationsCvNotChecked()}</p>
      )}
    </div>
  );
}

const RING = { size: 56, radius: 24.5, stroke: 5 };

/** The score of the CV beside it: a ring filled to it with the number inside,
 *  what it is, and what the person's usual CV scored. */
function CvScore({ shown }: { shown: ShownScore }) {
  const score = shown.of === "none" ? null : shown.score;
  const usual = shown.of === "draft" ? shown.usual : null;
  const around = 2 * Math.PI * RING.radius;
  const middle = RING.size / 2;
  return (
    <div className="app-cv-score">
      <div className="app-cv-dial" role="img" aria-label={score == null ? applicationsCvNoScore() : applicationsCvScoreSaid({ score })}>
        <svg viewBox={`0 0 ${RING.size} ${RING.size}`}>
          <circle className="app-cv-ring" data-none={score == null ? "" : undefined} cx={middle} cy={middle} r={RING.radius} />
          {score != null && score > 0 && (
            <circle className="app-cv-ring-fill" cx={middle} cy={middle} r={RING.radius} strokeDasharray={`${(score / 100) * around} ${around}`}
                    transform={`rotate(-90 ${middle} ${middle})`} />
          )}
        </svg>
        {score != null && <span>{score}</span>}
      </div>
      <p>
        <strong>{score == null ? applicationsCvNoScore() : applicationsCvFit()}</strong>
        {score == null && <span>{applicationsCvAskNotes()}</span>}
        {shown.of === "usual" && <span>{applicationsCvUsual()}</span>}
        {usual != null && <span>{applicationsCvUsualScored({ score: usual })}</span>}
      </p>
    </div>
  );
}

export function CvAside({ card, detail, chosen, now, onRead, onUse, onUndo }: {
  card: ApplicationCard;
  detail: ApplicationDetail;
  chosen: string | null;
  now: Date;
  /** Opens the CV on the tab to read. */
  onRead: () => void;
  /** The person takes this CV as the one to send. */
  onUse: () => Promise<boolean>;
  onUndo: () => Promise<boolean>;
}) {
  const notes = detail.cv_notes;
  const cv = tabCv(detail);
  const shown = shownScore(notes, cv?.doc ?? null);
  // Taken here, Use this CV stays in its place as Undo, as it does in the reader.
  const [took, setTook] = useState<number | null>(null);
  const busy = useRef(false);
  const about = notes != null && cv != null && notes.document_id === cv.doc.id;
  const quotes = useMemo(
    () => (about ? [...new Map(notes.points.flatMap((point) => point.lines.map((line) => [line.text, line] as const))).values()] : []),
    [about, notes],
  );
  const on = useMemo(
    () => new Set(about && chosen != null ? notes.points[pointNames(notes.points).indexOf(chosen)]?.lines.map((line) => line.text) : []),
    [about, notes, chosen],
  );
  const press = async (act: () => Promise<boolean>, took: number | null) => {
    // Not a disabled button: that would lose the keyboard its place.
    if (busy.current) return;
    busy.current = true;
    try {
      if (await act()) setTook(took);
    } finally {
      busy.current = false;
    }
  };
  const undoable = cv?.state === "ready" && took === cv.doc.id;
  const words = { waiting: applicationsCvDraft, ready: applicationsCvReady, sent: applicationsDocumentsSent };
  return (
    <section className="app-cv-side" aria-label={cv ? words[cv.state]() : applicationsCvDraft()}>
      <div className="app-cv-side-head">
        <h2 className="eyebrow app-cv-label">{cv ? words[cv.state]() : applicationsCvDraft()}</h2>
        {cv && <time dateTime={cv.at}>{recordMoment(cv.at, now)}</time>}
      </div>
      {/* Once it went nothing can change, so no score weighs on it. */}
      {shown && cv?.state !== "sent" && <CvScore shown={shown} />}
      {cv ? (
        <CvPages key={cv.doc.id} jobId={card.job_id} doc={cv.doc} quotes={quotes} chosen={on} onOpen={onRead} />
      ) : (
        <div className="app-cv-soon">{applicationsCvDraftSoon()}</div>
      )}
      {cv && (
        <div className="app-cv-acts">
          {(cv.state === "waiting" || undoable) && (
            <Button
              variant={undoable || notes?.open.length ? "ghost" : "primary"}
              onClick={(event) => {
                // Undo takes this button's place as the choice lands, and the
                // second press of a double click is not for it.
                if (event.detail > 1) return;
                void (undoable ? press(onUndo, null) : press(onUse, cv.doc.id));
              }}
            >
              {undoable && <Icon name="undo" size={16} />}
              {undoable ? applicationsCvMarkSentUndo() : applicationsCvUse()}
            </Button>
          )}
          <Button variant="ghost" onClick={onRead}>{applicationsCvRead()}</Button>
        </div>
      )}
    </section>
  );
}
