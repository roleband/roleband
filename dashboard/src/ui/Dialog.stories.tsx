import { useState } from "react";
import type { Meta, StoryObj } from "@storybook/react-vite";
import { Dialog } from "./Dialog";
import { Button } from "./Button";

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
