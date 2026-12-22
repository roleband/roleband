import { useState } from "react";
import type { Meta, StoryObj } from "@storybook/react-vite";
import { Dialog, DialogBody, DialogFoot, DialogHead } from "./Dialog";
import { Button } from "./Button";
import { PickList, pickListField } from "./PickList";
import { SearchField } from "./SearchField";

/* A question put over the screen. It traps focus and locks the page behind
 * it, so the thing to try here is Tab and Escape, not only the look. */

const meta = {
  title: "Primitives/Dialog",
  component: Dialog,
  tags: ["autodocs"],
  args: { isOpen: true, onClose: () => {}, label: "Stop following Northwind", children: null },
} satisfies Meta<typeof Dialog>;

export default meta;

type Story = StoryObj<typeof meta>;

/** Opens the window once the story has mounted. Closed, its button opens it
 *  again. */
const opens: Story["play"] = ({ canvas, userEvent }) => userEvent.click(canvas.getByRole("button"));

function Live({ surface, closeOnScrim }: { surface?: "glass" | "solid"; closeOnScrim?: boolean }) {
  const [open, setOpen] = useState(false);
  const close = () => setOpen(false);
  return (
    <>
      <Button variant="primary" onClick={() => setOpen(true)}>Open the dialog</Button>
      <Dialog
        isOpen={open}
        onClose={close}
        label="Stop following Northwind"
        size="small"
        surface={surface}
        closeOnScrim={closeOnScrim}
      >
        <DialogHead>
          <h2>Stop following Northwind?</h2>
        </DialogHead>
        <DialogBody>
          <p style={{ margin: 0, color: "var(--app-text-muted)" }}>
            Their open roles leave your Radar. What you already saved stays.
          </p>
        </DialogBody>
        <DialogFoot>
          <Button onClick={close}>Cancel</Button>
          <Button variant="danger" onClick={close}>Stop following</Button>
        </DialogFoot>
      </Dialog>
    </>
  );
}

/** Tab: focus may not leave the dialog. Escape and a press outside close it. */
export const Working: Story = { render: () => <Live />, play: opens };

/** Opaque, for a window whose content is read at length. */
export const Solid: Story = { render: () => <Live surface="solid" />, play: opens };

/** A question that must be answered: the scrim does not dismiss it. */
export const MustAnswer: Story = { render: () => <Live closeOnScrim={false} />, play: opens };

const ROLES = [
  "Staff Product Manager, Payments",
  "Director, Engineering, AI Search",
  "Agentic AI Software Engineering Manager, POps Engineering AI Foundation and Platform Reliability",
  "Head of Partnerships, Northern Europe",
  "Principal Designer",
  "Group Product Manager, Agent Platform and Open Source",
  "Engineering Manager, Guest and Host",
  "Product Lead",
  "Senior Data Scientist, Marketplace",
  "Lead Product Manager",
];

/** A window on the standard: medium width, a head, a body that alone
 *  scrolls, a pinned foot. Choosing a row is the second step in the same
 *  frame: its width and its top edge hold. Once a word is typed, only Cancel
 *  or Escape closes it: a press outside would lose the comment. */
function StandardSteps() {
  const [open, setOpen] = useState(true);
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  const [chosen, setChosen] = useState<string | null>(null);
  const [comment, setComment] = useState("");
  const items = ROLES.filter((role) => role.toLowerCase().includes(query.toLowerCase()));
  const list = { id: "story-roles", items, keyOf: (role: string) => role, active: Math.min(active, Math.max(items.length - 1, 0)), onActive: setActive, onPick: setChosen };
  return (
    <Dialog isOpen={open} onClose={() => setOpen(false)} label="Add a comment" size="medium" closeOnScrim={comment === ""}>
      <DialogHead>
        <h2>Add a comment</h2>
        {chosen
          ? <p style={{ margin: 0 }}>{chosen} <Button variant="link" onClick={() => setChosen(null)}>Change</Button></p>
          : <SearchField label="Find a role" placeholder="Search company or title…" value={query} onChange={(next) => { setQuery(next); setActive(0); }} {...pickListField(list)} />}
      </DialogHead>
      <DialogBody>
        {chosen
          ? <textarea aria-label="Comment" rows={4} style={{ width: "100%" }} value={comment} onChange={(event) => setComment(event.target.value)} />
          : <PickList {...list} label="Matching roles">{(role) => <span style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{role}</span>}</PickList>}
      </DialogBody>
      <DialogFoot>
        <Button onClick={() => setOpen(false)}>Cancel</Button>
        {chosen && <Button variant="primary" onClick={() => setOpen(false)}>Add comment</Button>}
      </DialogFoot>
    </Dialog>
  );
}

export const Standard: Story = { render: () => <StandardSteps /> };

/** One window on the standard, open on arrival, at the width asked for. Its
 *  body says the width so the three can be compared side by side. */
function Sized({ size, width }: { size: "small" | "medium" | "large"; width: number }) {
  const [open, setOpen] = useState(true);
  return (
    <Dialog isOpen={open} onClose={() => setOpen(false)} label={`A ${size} window`} size={size}>
      <DialogHead>
        <h2>A {size} window</h2>
      </DialogHead>
      <DialogBody>
        <p style={{ margin: 0 }}>{width} wide: {size === "small" ? "one short question or a confirmation" : size === "medium" ? "a form or a list to choose from, the size quick capture uses" : "a reader or a table"}.</p>
      </DialogBody>
      <DialogFoot>
        <Button onClick={() => setOpen(false)}>Cancel</Button>
        <Button variant="primary" onClick={() => setOpen(false)}>Done</Button>
      </DialogFoot>
    </Dialog>
  );
}

/** 440 wide. */
export const Small: Story = { render: () => <Sized size="small" width={440} /> };

/** 600 wide. */
export const Medium: Story = { render: () => <Sized size="medium" width={600} /> };

/** 720 wide. */
export const Large: Story = { render: () => <Sized size="large" width={720} /> };

/** A body far taller than the window: the head and the foot stay where they
 *  are and only the body scrolls, so Cancel and the primary are always in
 *  reach. */
function TallBodyWindow() {
  const [open, setOpen] = useState(true);
  return (
    <Dialog isOpen={open} onClose={() => setOpen(false)} label="A long body" size="medium">
      <DialogHead>
        <h2>A long body</h2>
      </DialogHead>
      <DialogBody>
        {Array.from({ length: 40 }, (_, i) => (
          <p key={i} style={{ margin: 0 }}>Paragraph {i + 1}: scroll the body; the foot below does not move.</p>
        ))}
      </DialogBody>
      <DialogFoot>
        <Button onClick={() => setOpen(false)}>Cancel</Button>
        <Button variant="primary" onClick={() => setOpen(false)}>Done</Button>
      </DialogFoot>
    </Dialog>
  );
}

export const TallBody: Story = { render: () => <TallBodyWindow /> };
