import { useState } from "react";
import type { Meta, StoryObj } from "@storybook/react-vite";
import { Menu, MenuCheck, MenuGroup, MenuItem, MenuRadio } from "./Menu";
import { Button } from "./Button";
import { Kbd } from "./Kbd";

/* The row grammar of a menu: plain rows, rows with a tick, and rows that are
 * one choice out of several. Arrow keys, Home and End walk the rows, which is
 * the part worth trying rather than looking at. A row stands inside the glass
 * by the difference of their corners, so the first and the last row sit as
 * far from its edge.
 *
 * Every story arrives open: its menu is opened once the story has mounted. */

const meta = {
  title: "Primitives/Menu",
  component: Menu,
  tags: ["autodocs"],
  args: { isOpen: false, onClose: () => {}, anchor: null, label: "Role actions", children: null },
  play: ({ canvas, userEvent }) => userEvent.click(canvas.getByRole("button")),
} satisfies Meta<typeof Menu>;

export default meta;

type Story = StoryObj<typeof meta>;

/** The button stands at the right, where a menu's button does in the app: the
 *  menu lines up with the button's end. */
function Opener({ children, label }: { children: (close: () => void) => React.ReactNode; label: string }) {
  const [anchor, setAnchor] = useState<HTMLElement | null>(null);
  const [open, setOpen] = useState(false);
  return (
    <div style={{ display: "flex", justifyContent: "flex-end" }}>
      <Button ref={setAnchor} variant="ghost" onClick={() => setOpen((was) => !was)}>{label}</Button>
      <Menu isOpen={open} onClose={() => setOpen(false)} anchor={anchor} label={label}>
        {children(() => setOpen(false))}
      </Menu>
    </div>
  );
}

/** Rows, a disabled row that says why, a detail, and a shortcut: `shortcut`
 *  names the key to a screen reader and `detail` draws it, as a plain faint
 *  character, so a row with a key passes both. */
export const Items: Story = {
  render: () => (
    <Opener label="Role actions">
      {(close) => (
        <>
          <MenuItem onSelect={close} icon="external">Open the posting</MenuItem>
          <MenuItem onSelect={close} icon="copy">Copy the link</MenuItem>
          <MenuItem onSelect={close} icon="calendar" detail="3 days ago">Mark as applied</MenuItem>
          <MenuItem onSelect={close} shortcut="d" detail={<Kbd>D</Kbd>}>Dismiss</MenuItem>
          <MenuItem onSelect={close} disabled title="Nothing to undo">Undo</MenuItem>
        </>
      )}
    </Opener>
  ),
};

/** A menu of one row is that row: it fills the glass to its edge and takes
 *  its corner, and its focus ring is drawn inside. */
export const OneRow: Story = {
  render: () => (
    <Opener label="Applied column">
      {(close) => (
        <MenuGroup>
          <MenuItem onSelect={close} icon="eyeOff">Hide this column</MenuItem>
        </MenuGroup>
      )}
    </Opener>
  ),
};

/** A hint under the name makes the row taller and parts it with a hairline,
 *  so each reads as its own choice. */
export const Hinted: Story = {
  render: () => (
    <Opener label="How widely">
      {(close) => (
        <>
          <MenuItem onSelect={close} hint="Only the companies you follow." current>Narrow</MenuItem>
          <MenuItem onSelect={close} hint="Every company in the directory, which takes longer.">Wide</MenuItem>
        </>
      )}
    </Opener>
  ),
};

/** Groups whose rows say what they are: no heading is drawn, each named group
 *  keeps its name for a screen reader, the names start on one edge, and the
 *  keys stand in one column before the tick's place. The stage menu's shape. */
export const NamedGroups: Story = {
  render: () => (
    <Opener label="Move Staff Engineer">
      {(close) => (
        <>
          <MenuGroup>
            <MenuItem onSelect={close} shortcut="n" detail={<Kbd>N</Kbd>}>Add a next step</MenuItem>
            <MenuItem onSelect={close} shortcut="c" detail={<Kbd>C</Kbd>}>Add a comment</MenuItem>
          </MenuGroup>
          <MenuGroup name="Move to">
            {["Considering", "Researching", "Applied", "Interviewing", "Offer"].map((stage, at) => (
              <MenuItem key={stage} onSelect={close} current={at === 2} shortcut={String(at + 1)} detail={<Kbd>{at + 1}</Kbd>}>
                {stage}
              </MenuItem>
            ))}
          </MenuGroup>
          <MenuGroup name="Endings">
            {["Withdrawn", "Rejected", "Role closed"].map((ending) => (
              <MenuItem key={ending} onSelect={close}>{ending}</MenuItem>
            ))}
          </MenuGroup>
        </>
      )}
    </Opener>
  ),
};

/** Ticks and radios, grouped under their headings. */
export const ChecksAndRadios: Story = {
  render: () => <Choices />,
};

function Choices() {
  const [shown, setShown] = useState<string[]>(["pay"]);
  const [sort, setSort] = useState("posted");
  const toggle = (key: string) =>
    setShown((was) => (was.includes(key) ? was.filter((x) => x !== key) : [...was, key]));
  return (
    <Opener label="Columns and order">
      {() => (
        <>
          <MenuGroup label="Show">
            {[["pay", "Pay"], ["level", "Level"], ["place", "Place"]].map(([key, name]) => (
              <MenuCheck key={key} checked={shown.includes(key)} onChange={() => toggle(key)} count={12}>
                {name}
              </MenuCheck>
            ))}
          </MenuGroup>
          <MenuGroup label="Order">
            {[["posted", "Newest"], ["pay", "Best paid"]].map(([key, name]) => (
              <MenuRadio key={key} name="order" checked={sort === key} onChange={() => setSort(key)}>
                {name}
              </MenuRadio>
            ))}
          </MenuGroup>
        </>
      )}
    </Opener>
  );
}
