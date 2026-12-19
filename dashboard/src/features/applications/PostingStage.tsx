import { Suspense, lazy, useEffect, useRef, useState } from "react";
import type { InterviewWrite } from "../../api";
import type { StageSlug } from "../../copy/vocabulary";
import { Button, Icon, MenuItem } from "../../ui";
import {
  applicationsMenuRemove,
  applicationsStageMenuLabel,
  applicationsStageStar,
} from "../../copy/gen/applications";
import { jobsSave } from "../../copy/gen/jobs";
import { StageMenu } from "./StageMenu";
import { stageName } from "./StageLabel";
import type { PostingApplication } from "./usePostingApplication";

/** Where the stage menu is open from: the bar's star, or the Pipeline block's
 *  Stage row. One menu serves both, so only one is ever open. */
export type StageMenuAt = "bar" | "row";

const InterviewDialog = lazy(() => import("./InterviewDialogLazy"));

/**
 * The posting bar's one control for where the person stands with the role.
 * Off the board it is the star, the way in. On it, the star becomes the
 * filled star with a small arrow in the same place, which opens the
 * pipeline's stage menu, with the same rule for leaving (only from
 * Considering; past it the way out is Withdrawn). The stage's word is read in
 * the posting's Pipeline section and its tabs, so the bar names it only in the
 * star's label and tooltip; how long the role has stood in its stage, and
 * what waits, are read there too. The Pipeline section's Stage row opens the
 * same menu, anchored to the row, and a move from either is the same move.
 */
export function PostingStage({
  application,
  onSave,
  openAt,
  onOpen,
  row,
}: {
  application: PostingApplication;
  /** Saves a role that is not on the board. */
  onSave: () => void;
  /** Where the stage menu is open from, or null while it is shut: the M key
   *  opens it at the bar. */
  openAt: StageMenuAt | null;
  onOpen: (at: StageMenuAt | null) => void;
  /** The Stage row's value, the menu's anchor while it is open from there. */
  row: HTMLElement | null;
}) {
  const { card, move, remove } = application;
  const [anchor, setAnchor] = useState<HTMLButtonElement | null>(null);
  const close = () => onOpen(null);
  const [asking, setAsking] = useState(false);
  // Remove takes the Pipeline block, and with it the Stage row, off the page,
  // so a menu opened from the row has no opener left to hand focus back to.
  // The star stays, so focus goes there once the role has left.
  const refocus = useRef(false);
  const saved = card != null;
  useEffect(() => {
    if (saved || !refocus.current) return;
    refocus.current = false;
    anchor?.focus();
  }, [saved, anchor]);

  // Off the board the star is the stage button with its menu's arrow kept
  // but not shown, so saving shows the arrow in room already kept: the star
  // stays under the pointer and nothing beside it moves.
  if (!card) {
    return (
      <Button
        ref={setAnchor}
        variant="icon"
        size="sm"
        className="star-btn jd-stage"
        aria-pressed={false}
        aria-label={jobsSave()}
        title={jobsSave()}
        onClick={onSave}
      >
        <span className="jd-stage-mark">
          <Icon name="star" size={20} />
        </span>
        <Icon name="chevronDown" size={12} />
      </Button>
    );
  }

  const ending = card.ended_at_stage;
  const label = stageName(card);

  const choose = (stage: StageSlug) => {
    close();
    // Interviewing asks for the interview's date first, as everywhere in the pipeline.
    if (stage === "interviewing" && card.stage !== "interviewing") setAsking(true);
    else void move(card, stage);
  };
  const submitInterview = async (interview: InterviewWrite) => {
    const moved = await move(card, "interviewing", interview);
    if (moved) setAsking(false);
    return moved;
  };

  const named = applicationsStageStar({ stage: label });
  // From the row the menu lines up with the start of the row's words, as the
  // priority's does one row lower.
  const fromRow = openAt === "row" && row != null;
  return (
    <>
      <Button
        ref={setAnchor}
        variant="icon"
        size="sm"
        className="star-btn jd-stage"
        data-ended={ending ? "" : undefined}
        aria-haspopup="dialog"
        aria-expanded={openAt === "bar"}
        aria-keyshortcuts="m"
        aria-label={named}
        title={named}
        onClick={() => onOpen(openAt === "bar" ? null : "bar")}
      >
        {/* The saved star, as the radar row draws it: the role is in the
            pipeline because it is saved, at every stage and after an ending. */}
        <span className="jd-stage-star">
          <Icon name="star" size={20} filled />
        </span>
        <Icon name="chevronDown" size={12} />
      </Button>
      <StageMenu
        current={card.stage}
        endedAt={card.ended_at_stage}
        label={applicationsStageMenuLabel({ title: card.title })}
        anchor={fromRow ? row : anchor}
        align={fromRow ? "start" : "end"}
        isOpen={openAt === "bar" || fromRow}
        onClose={close}
        onMove={choose}
      >
        {card.stage === "saved" && card.starred && (
          <MenuItem
            onSelect={() => {
              refocus.current = true;
              close();
              remove();
            }}
          >
            {applicationsMenuRemove()}
          </MenuItem>
        )}
      </StageMenu>
      {asking && (
        <Suspense fallback={null}>
          <InterviewDialog card={card} moving onCancel={() => setAsking(false)} onSubmit={submitInterview} />
        </Suspense>
      )}
    </>
  );
}
