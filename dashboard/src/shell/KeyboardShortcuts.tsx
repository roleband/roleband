import { Button, Icon, Kbd, Sheet } from "../ui";
import "./KeyboardShortcuts.css";
import {
  shortcutsKeyboardShortcutsAddInterview,
  shortcutsKeyboardShortcutsAddToCompareOrTake,
  shortcutsKeyboardShortcutsAnywhere,
  shortcutsKeyboardShortcutsArranging,
  shortcutsKeyboardShortcutsMoveEntry,
  shortcutsKeyboardShortcutsClose,
  shortcutsKeyboardShortcutsCloseWhatIsOnTop,
  shortcutsKeyboardShortcutsChangeStage,
  shortcutsKeyboardShortcutsAltF10,
  shortcutsKeyboardShortcutsCtrlK,
  shortcutsKeyboardShortcutsDifferentRoles,
  shortcutsKeyboardShortcutsKeyboardShortcuts,
  shortcutsKeyboardShortcutsKeyboardShortcuts2,
  shortcutsKeyboardShortcutsLinkWords,
  shortcutsKeyboardShortcutsNextRole,
  shortcutsKeyboardShortcutsNotes,
  shortcutsKeyboardShortcutsOnARoleInA,
  shortcutsKeyboardShortcutsOpenTheCommandPalette,
  shortcutsKeyboardShortcutsOpenTheRole,
  shortcutsKeyboardShortcutsMenuAddComment,
  shortcutsKeyboardShortcutsMenuAddStep,
  shortcutsKeyboardShortcutsPickStage,
  shortcutsKeyboardShortcutsRoleMenu,
  shortcutsKeyboardShortcutsPipeline,
  shortcutsKeyboardShortcutsPossibleDuplicates,
  shortcutsKeyboardShortcutsPreviousRole,
  shortcutsKeyboardShortcutsRelatedRoles,
  shortcutsKeyboardShortcutsSameRole,
  shortcutsKeyboardShortcutsSaveItOrUnsaveIt,
  shortcutsKeyboardShortcutsSearchRoles,
  shortcutsKeyboardShortcutsShowTheseShortcuts,
  shortcutsKeyboardShortcutsToTheBar,
} from "../copy/gen/shortcuts";

/* Every key the app answers to, in one sheet (docs/ui.md "Keys"), so `j`/`k`,
 * `s` and `c` on the radar are said somewhere. Opened by `?`
 * anywhere outside a text field, and by name from the command palette.
 *
 * The shell loads this lazily on first open, so the list costs the startup
 * chunk nothing. The keys themselves are answered where they act — App (the
 * palette, `/`, `?`), JobList (`j`/`k`), JobCard (Enter, `s`, `c`),
 * ReviewScreen (D/T/N), the notes page (⌘ K over selected words, Alt F10, features/applications/NotesEditor.tsx), the pipeline's part of a posting (`m`, `i`, features/applications/usePostingPipeline.tsx) StageMenu (1 to 5, and `n` and `c` on a Board card or a List row) and the side bar's arrange mode (the arrows, shell/useRailArrange.tsx), so a key added there belongs here in the same change.
 */

interface Shortcut {
  keys: string[];
  does: string;
}

const GROUPS: Array<{ title: string; shortcuts: Shortcut[] }> = [
  {
    get title() { return shortcutsKeyboardShortcutsAnywhere(); },
    shortcuts: [
      { get keys() { return ["⌘ K", shortcutsKeyboardShortcutsCtrlK()]; }, get does() { return shortcutsKeyboardShortcutsOpenTheCommandPalette(); } },
      { keys: ["/"], get does() { return shortcutsKeyboardShortcutsSearchRoles(); } },
      { keys: ["?"], get does() { return shortcutsKeyboardShortcutsShowTheseShortcuts(); } },
      { keys: ["esc"], get does() { return shortcutsKeyboardShortcutsCloseWhatIsOnTop(); } },
    ],
  },
  {
    get title() { return shortcutsKeyboardShortcutsOnARoleInA(); },
    shortcuts: [
      { keys: ["j", "↓"], get does() { return shortcutsKeyboardShortcutsNextRole(); } },
      { keys: ["k", "↑"], get does() { return shortcutsKeyboardShortcutsPreviousRole(); } },
      { keys: ["↵"], get does() { return shortcutsKeyboardShortcutsOpenTheRole(); } },
      { keys: ["s"], get does() { return shortcutsKeyboardShortcutsSaveItOrUnsaveIt(); } },
      { keys: ["c"], get does() { return shortcutsKeyboardShortcutsAddToCompareOrTake(); } },
    ],
  },
  {
    get title() { return shortcutsKeyboardShortcutsPipeline(); },
    shortcuts: [
      { keys: ["m"], get does() { return shortcutsKeyboardShortcutsChangeStage(); } },
      { keys: ["1–5"], get does() { return shortcutsKeyboardShortcutsPickStage(); } },
      { keys: ["i"], get does() { return shortcutsKeyboardShortcutsAddInterview(); } },
    ],
  },
  {
    get title() { return shortcutsKeyboardShortcutsRoleMenu(); },
    shortcuts: [
      { keys: ["n"], get does() { return shortcutsKeyboardShortcutsMenuAddStep(); } },
      { keys: ["c"], get does() { return shortcutsKeyboardShortcutsMenuAddComment(); } },
    ],
  },
  {
    get title() { return shortcutsKeyboardShortcutsNotes(); },
    shortcuts: [
      { get keys() { return ["⌘ K", shortcutsKeyboardShortcutsCtrlK()]; }, get does() { return shortcutsKeyboardShortcutsLinkWords(); } },
      { get keys() { return [shortcutsKeyboardShortcutsAltF10()]; }, get does() { return shortcutsKeyboardShortcutsToTheBar(); } },
    ],
  },
  {
    get title() { return shortcutsKeyboardShortcutsArranging(); },
    shortcuts: [
      { keys: ["↑", "↓"], get does() { return shortcutsKeyboardShortcutsMoveEntry(); } },
    ],
  },
  {
    // Worded as Review's own console labels its three answers.
    get title() { return shortcutsKeyboardShortcutsPossibleDuplicates(); },
    shortcuts: [
      { keys: ["D"], get does() { return shortcutsKeyboardShortcutsSameRole(); } },
      { keys: ["T"], get does() { return shortcutsKeyboardShortcutsRelatedRoles(); } },
      { keys: ["N"], get does() { return shortcutsKeyboardShortcutsDifferentRoles(); } },
    ],
  },
];

export function KeyboardShortcuts({ onClose }: { onClose: () => void }) {
  return (
    <Sheet isOpen onClose={onClose} label={shortcutsKeyboardShortcutsKeyboardShortcuts2()} className="shortcuts-sheet app-overlay">
      <div className="shortcuts-head">
        <h2>{shortcutsKeyboardShortcutsKeyboardShortcuts()}</h2>
        <Button variant="icon" size="sm" aria-label={shortcutsKeyboardShortcutsClose()} onClick={onClose}>
          <Icon name="close" size={16} />
        </Button>
      </div>
      {GROUPS.map((group) => (
        <section key={group.title} className="shortcuts-group">
          <h3>{group.title}</h3>
          <dl className="shortcuts-list">
            {group.shortcuts.map(({ keys, does }) => (
              <div key={does} className="shortcuts-row">
                <dt>
                  {keys.map((key) => (
                    <Kbd key={key}>{key}</Kbd>
                  ))}
                </dt>
                <dd>{does}</dd>
              </div>
            ))}
          </dl>
        </section>
      ))}
    </Sheet>
  );
}
