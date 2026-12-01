import { Suspense, lazy, useState } from "react";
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

const InterviewDialog = lazy(() => import("./InterviewDialogLazy"));

/**
 * The posting bar's one control for where the person stands with the role.
 * Off the board it is the star, the way in. On it, the star becomes the
 * filled star with a small arrow in the same place, which opens the
 * pipeline's stage menu, with the same rule for leaving (only from
 * Considering; past it the way out is Withdrawn). The stage's word is read in
 * the posting's Pipeline section and its tabs, so the bar names it only in the
 * star's label and tooltip; how long the role has stood in its stage, and
 * what waits, are read there too.
 */
export function PostingStage({
  application,
  onSave,
  open,
  onOpen,
}: {
  application: PostingApplication;
  /** Saves a role that is not on the board. */
  onSave: () => void;
  /** The stage menu is open: the M key opens it too. */
  open: boolean;
  onOpen: (open: boolean) => void;
}) {
  const { card, reached, move, remove } = application;
  const [anchor, setAnchor] = useState<HTMLButtonElement | null>(null);
  const setOpen = onOpen;
  const [asking, setAsking] = useState(false);

  // Off the board the star is the stage button with its menu's arrow kept
  // but not shown, so saving shows the arrow in room already kept: the star
  // stays under the pointer and nothing beside it moves.
  if (!card) {
    return (
      <Button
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
    setOpen(false);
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
  return (
    <>
      <Button
        ref={setAnchor}
        variant="icon"
        size="sm"
        className="star-btn jd-stage"
        data-ended={ending ? "" : undefined}
        aria-haspopup="dialog"
        aria-expanded={open}
        aria-keyshortcuts="m"
        aria-label={named}
        title={named}
        onClick={() => setOpen(!open)}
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
        anchor={anchor}
        isOpen={open}
        onClose={() => setOpen(false)}
        onMove={choose}
        reached={reached}
      >
        {card.stage === "saved" && card.starred && (
          <MenuItem
            onSelect={() => {
              setOpen(false);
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
