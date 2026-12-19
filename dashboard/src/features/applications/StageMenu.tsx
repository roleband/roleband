import { useEffect, type ReactNode } from "react";
import { STAGE_LABEL, type StageSlug } from "../../copy/vocabulary";
import { recordDay } from "./recordDays";
import { Kbd, Menu, MenuGroup, MenuItem } from "../../ui";
import {
  applicationsColumnClosed,
  applicationsColumnDecided,
  applicationsMenuAddComment,
  applicationsMenuAddStep,
  applicationsMenuMoveTo,
} from "../../copy/gen/applications";
import { CLOSED_STAGES, DECIDED_STAGES, MOVING_STAGES, boardStage, reachableEndings } from "./board";

export interface StageMenuProps {
  current: StageSlug;
  /** For an ended role, the stage it ended from: it decides which other
   *  endings the menu offers. */
  endedAt?: StageSlug | null;
  label: string;
  anchor: HTMLElement | null;
  isOpen: boolean;
  onClose: () => void;
  onMove: (stage: StageSlug) => void;
  /** When the application reached each stage. A stage it skipped has no date. */
  reached?: ReadonlyMap<StageSlug, string>;
  /** A last group below the stages, such as leaving the pipeline. */
  children?: ReactNode;
  /** Writes on the role from where it is in sight: given, the menu leads with
   *  Add a next step and Add a comment, which `n` and `c` choose while it is
   *  open. */
  onCapture?: (kind: "step" | "comment") => void;
}

/** The letter keys of a menu's captures. */
const CAPTURE_KEYS = { n: "step", c: "comment" } as const;

/** Every stage an application can move to from where it is, the one path
 *  that needs no pointer, shared by a list row, a board card and the
 *  application page. The moving stages are always offered and answer to the
 *  number keys 1 to 5 while the menu is open; an ending only where it can
 *  happen (`reachableEndings`), and a group with none is left out. The
 *  current stage carries a tick, and choosing it changes nothing. A card or a
 *  row also offers its captures above the stages, on `n` and `c`. */
export function StageMenu({ current, endedAt = null, label, anchor, isOpen, onClose, onMove, reached, children, onCapture }: StageMenuProps) {
  useEffect(() => {
    if (!isOpen) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.metaKey || event.ctrlKey || event.altKey) return;
      // A field the keyboard reached while the menu is open keeps its letters
      // and digits.
      const target = event.target instanceof HTMLElement ? event.target : null;
      if (target?.isContentEditable || target?.closest("input, textarea, select")) return;
      const capture = onCapture ? CAPTURE_KEYS[event.key.toLowerCase() as keyof typeof CAPTURE_KEYS] : undefined;
      if (capture && onCapture) {
        event.preventDefault();
        onCapture(capture);
        return;
      }
      const stage = MOVING_STAGES[Number(event.key) - 1];
      if (!stage) return;
      event.preventDefault();
      onMove(stage);
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [isOpen, onMove, onCapture]);

  const endings = reachableEndings(current, endedAt);
  const group = (heading: string, stages: readonly StageSlug[], keyed: boolean) => stages.length > 0 && (
    <MenuGroup label={heading}>
      {stages.map((stage, index) => {
        const on = reached?.get(stage);
        return (
          <MenuItem
            key={stage}
            current={stage === boardStage(current)}
            shortcut={keyed ? String(index + 1) : undefined}
            lead={keyed ? <Kbd>{index + 1}</Kbd> : undefined}
            detail={on ? recordDay(on, new Date()) : undefined}
            onSelect={() => onMove(stage)}
          >
            {STAGE_LABEL[stage]}
          </MenuItem>
        );
      })}
    </MenuGroup>
  );

  return (
    <Menu isOpen={isOpen} onClose={onClose} anchor={anchor} label={label}>
      {onCapture && (
        <MenuGroup>
          <MenuItem shortcut="n" lead={<Kbd>N</Kbd>} onSelect={() => onCapture("step")}>{applicationsMenuAddStep()}</MenuItem>
          <MenuItem shortcut="c" lead={<Kbd>C</Kbd>} onSelect={() => onCapture("comment")}>{applicationsMenuAddComment()}</MenuItem>
        </MenuGroup>
      )}
      {group(applicationsMenuMoveTo(), MOVING_STAGES, true)}
      {group(applicationsColumnDecided(), DECIDED_STAGES.filter((stage) => endings.has(stage)), false)}
      {group(applicationsColumnClosed(), CLOSED_STAGES.filter((stage) => endings.has(stage)), false)}
      {children && <MenuGroup>{children}</MenuGroup>}
    </Menu>
  );
}
