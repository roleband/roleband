import { useContext, type Ref } from "react";
import { applicationsStageStar } from "../../copy/gen/applications";
import { STAGE_LABEL, type StageSlug } from "../../copy/vocabulary";
import {
  jobsSave,
  jobsSaveTitle,
  jobsSaved,
  jobsSavedTitle,
} from "../../copy/gen/jobs";
import { Button, Icon } from "../../ui";
import { RowStageMenuSlot } from "./rowStageMenuSlot";

// Controls that ACT on a job. Read-only chips are ./JobBadges.
export function StarButton({
  on,
  onToggle,
  size = 18,
  shortcut,
  menu = false,
  stage,
  menuOpen = false,
  buttonRef,
}: {
  on: boolean;
  /** The press, given the star's own element. */
  onToggle: (star: HTMLButtonElement) => void;
  size?: number;
  /** The key that does the same on the surface around this star, named in its
   *  tooltip. Only where a key really does it: a job row answers `s`, a
   *  comparison column does not. */
  shortcut?: string;
  /** A lit star opens the role's stage menu, as the role page's does, and
   *  says so: where the surface handles the menu and the app offers it. */
  menu?: boolean;
  /** The role's stage in the pipeline, named while the star opens the menu. */
  stage?: StageSlug | null;
  /** Whether the stage menu this star opens is open. */
  menuOpen?: boolean;
  /** The star's own element, which the stage menu is anchored to. */
  buttonRef?: Ref<HTMLButtonElement>;
}) {
  const offered = useContext(RowStageMenuSlot) != null;
  const opensMenu = on && menu && offered;
  const named = opensMenu ? applicationsStageStar({ stage: STAGE_LABEL[stage ?? "saved"] }) : null;
  return (
    <Button
      ref={buttonRef}
      variant="icon"
      size="sm"
      className="star-btn"
      onClick={(e) => {
        e.stopPropagation();
        onToggle(e.currentTarget);
      }}
      aria-pressed={opensMenu ? undefined : on}
      data-chosen={opensMenu ? "" : undefined}
      aria-haspopup={opensMenu ? "dialog" : undefined}
      aria-expanded={opensMenu ? menuOpen : undefined}
      aria-label={named ?? jobsSave()}
      title={named ?? (shortcut ? (on ? jobsSavedTitle : jobsSaveTitle)({ key: shortcut }) : on ? jobsSaved() : jobsSave())}
    >
      {/* `filled`: the saved state reads as a solid star, unsaved as an
          outline. */}
      <Icon name="star" size={size} filled={on} />
    </Button>
  );
}
