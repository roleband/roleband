import { useState } from "react";
import type { Meta, StoryObj } from "@storybook/react-vite";
import { Sheet } from "./Sheet";
import { Button } from "./Button";

/* A panel docked to an edge of the viewport. Same overlay contract as a
 * dialog; the question it answers is which edge, and how it behaves when the
 * frame is narrow. Each story arrives open: its sheet is opened once the story
 * has mounted. */

const meta = {
  title: "Primitives/Sheet",
  component: Sheet,
  tags: ["autodocs"],
  args: { isOpen: true, onClose: () => {}, label: "Filters", children: null },
  play: ({ canvas, userEvent }) => userEvent.click(canvas.getByRole("button")),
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
