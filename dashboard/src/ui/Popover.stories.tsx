import { useRef, useState } from "react";
import type { Meta, StoryObj } from "@storybook/react-vite";
import { Popover } from "./Popover";
import { Button } from "./Button";

/* A panel attached to the thing that opened it. It needs a real element to
 * hang from, so every story here holds a ref to its own trigger. */

const meta = {
  title: "Primitives/Popover",
  component: Popover,
  tags: ["autodocs"],
  args: { isOpen: false, onClose: () => {}, anchor: null, label: "Pay filter", children: null },
} satisfies Meta<typeof Popover>;

export default meta;

type Story = StoryObj<typeof meta>;

const panel = (
  <div style={{ display: "grid", gap: "var(--app-space-2)", padding: "var(--app-space-3)", color: "var(--app-text)" }}>
    <p>Anything a filter needs room for.</p>
    <Button size="sm">A focusable thing</Button>
  </div>
);

function Live({ align }: { align?: "start" | "end" }) {
  const [anchor, setAnchor] = useState<HTMLElement | null>(null);
  const [open, setOpen] = useState(false);
  return (
    <>
      <Button ref={setAnchor} variant="primary" onClick={() => setOpen((was) => !was)}>
        Pay {align === "end" ? "(end)" : "(start)"}
      </Button>
      <Popover isOpen={open} onClose={() => setOpen(false)} anchor={anchor} label="Pay filter" align={align}>
        {panel}
      </Popover>
    </>
  );
}

/** Lined up with the anchor's start edge. */
export const FromTheStart: Story = { render: () => <Live /> };

/** Lined up with its end edge, which is what a right-hand control wants. */
export const FromTheEnd: Story = { render: () => <Live align="end" /> };

/** Opened by hover: it takes no focus and catches no clicks, so the opener
 *  owns closing it. */
function OnHover() {
  const [anchor, setAnchor] = useState<HTMLElement | null>(null);
  const [open, setOpen] = useState(false);
  const timer = useRef<number | null>(null);
  return (
    <span
      onPointerEnter={() => {
        if (timer.current) window.clearTimeout(timer.current);
        setOpen(true);
      }}
      onPointerLeave={() => {
        timer.current = window.setTimeout(() => setOpen(false), 120);
      }}
    >
      <Button ref={setAnchor}>Hover me</Button>
      <Popover
        isOpen={open}
        onClose={() => setOpen(false)}
        anchor={anchor}
        label="A hover card"
        takeFocus={false}
        closeOnScrim={false}
      >
        {panel}
      </Popover>
    </span>
  );
}

export const HoverCard: Story = { render: () => <OnHover /> };
