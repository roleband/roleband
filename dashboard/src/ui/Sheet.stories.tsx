import { useState } from "react";
import type { Meta, StoryObj } from "@storybook/react-vite";
import { Sheet } from "./Sheet";
import { Button } from "./Button";

/* A panel docked to an edge of the viewport. Same overlay contract as a
 * dialog; the question it answers is which edge, and how it behaves when the
 * frame is narrow. */

const meta = {
  title: "Primitives/Sheet",
  component: Sheet,
  tags: ["autodocs"],
  args: { isOpen: true, onClose: () => {}, label: "Filters", children: null },
} satisfies Meta<typeof Sheet>;

export default meta;

type Story = StoryObj<typeof meta>;

const body = (
  <div style={{ display: "grid", gap: "var(--app-space-3)", color: "var(--app-text)", padding: "var(--app-space-4)" }}>
    <h2 style={{ font: "inherit", fontSize: "var(--app-type-body)" }}>Filters</h2>
    <p style={{ color: "var(--app-text-muted)" }}>What the sheet holds.</p>
  </div>
);

function Live({ side }: { side?: "right" | "left" | "bottom" }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <Button variant="primary" onClick={() => setOpen(true)}>Open the {side ?? "right"} sheet</Button>
      <Sheet isOpen={open} onClose={() => setOpen(false)} label="Filters" side={side}>
        {body}
      </Sheet>
    </>
  );
}

export const Right: Story = { render: () => <Live /> };
export const Left: Story = { render: () => <Live side="left" /> };
export const Bottom: Story = { render: () => <Live side="bottom" /> };

/** Open on arrival. It still closes, for the reason the Docs page gives every
 *  such story: its stories render inline, and a modal nothing dismisses would
 *  hold focus and scroll until the page was reloaded. */
function OpenOnArrival() {
  const [open, setOpen] = useState(true);
  return (
    <Sheet isOpen={open} onClose={() => setOpen(false)} label="Filters">
      {body}
    </Sheet>
  );
}

export const Open: Story = { render: () => <OpenOnArrival /> };
