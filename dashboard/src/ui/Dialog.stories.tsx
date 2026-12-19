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

function Body({ onClose }: { onClose: () => void }) {
  return (
    <div style={{ display: "grid", gap: "var(--app-space-4)", color: "var(--app-text)" }}>
      <h2 style={{ font: "inherit", fontSize: "var(--app-type-body)" }}>Stop following Northwind?</h2>
      <p style={{ color: "var(--app-text-muted)" }}>
        Their open roles leave your Board. What you already saved stays.
      </p>
      <div style={{ display: "flex", gap: "var(--app-space-2)", justifyContent: "flex-end" }}>
        <Button onClick={onClose}>Cancel</Button>
        <Button variant="danger" onClick={onClose}>Stop following</Button>
      </div>
    </div>
  );
}

function Live({ surface, closeOnScrim }: { surface?: "glass" | "solid"; closeOnScrim?: boolean }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <Button variant="primary" onClick={() => setOpen(true)}>Open the dialog</Button>
      <Dialog
        isOpen={open}
        onClose={() => setOpen(false)}
        label="Stop following Northwind"
        surface={surface}
        closeOnScrim={closeOnScrim}
      >
        <Body onClose={() => setOpen(false)} />
      </Dialog>
    </>
  );
}

/** Open it, then Tab: focus may not leave the dialog. */
export const Working: Story = { render: () => <Live /> };

export const Solid: Story = { render: () => <Live surface="solid" /> };

/** A question that must be answered: the scrim does not dismiss it. */
export const MustAnswer: Story = { render: () => <Live closeOnScrim={false} /> };

/** Open on arrival, for looking at the surface itself. It still closes: a Docs
 *  page renders its stories inline, and a modal that cannot be dismissed would
 *  hold the reader's focus and scroll until they reloaded. */
function OpenOnArrival() {
  const [open, setOpen] = useState(true);
  return (
    <Dialog isOpen={open} onClose={() => setOpen(false)} label="Stop following Northwind">
      <Body onClose={() => setOpen(false)} />
    </Dialog>
  );
}

export const Open: Story = { render: () => <OpenOnArrival /> };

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
 *  frame: its width and its top edge hold. */
function StandardSteps() {
  const [open, setOpen] = useState(true);
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  const [chosen, setChosen] = useState<string | null>(null);
  const items = ROLES.filter((role) => role.toLowerCase().includes(query.toLowerCase()));
  const list = { id: "story-roles", items, keyOf: (role: string) => role, active: Math.min(active, Math.max(items.length - 1, 0)), onActive: setActive, onPick: setChosen };
  return (
    <Dialog isOpen={open} onClose={() => setOpen(false)} label="Add a comment" size="medium">
      <DialogHead>
        <h2>Add a comment</h2>
        {chosen
          ? <p style={{ margin: 0 }}>{chosen} <Button variant="link" onClick={() => setChosen(null)}>Change</Button></p>
          : <SearchField label="Find a role" placeholder="Search company or title…" value={query} onChange={(next) => { setQuery(next); setActive(0); }} {...pickListField(list)} />}
      </DialogHead>
      <DialogBody>
        {chosen
          ? <textarea aria-label="Comment" rows={4} style={{ width: "100%" }} />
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
        <p style={{ margin: 0 }}>{width} wide: {size === "small" ? "one short question or a confirmation" : size === "medium" ? "a field and a choice, the size quick capture uses" : "a form with several groups side by side"}.</p>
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
