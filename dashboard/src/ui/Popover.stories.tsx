import { useRef, useState } from "react";
import type { Meta, StoryObj } from "@storybook/react-vite";
import { Popover } from "./Popover";
import { Button } from "./Button";

/* A panel attached to the thing that opened it. It needs a real element to
 * hang from, so every story here holds a ref to its own trigger. Each arrives
 * open: its panel is opened once the story has mounted. */

const meta = {
  title: "Primitives/Popover",
  component: Popover,
  tags: ["autodocs"],
  args: { isOpen: false, onClose: () => {}, anchor: null, label: "Pay filter", children: null },
  play: ({ canvas, userEvent }) => userEvent.click(canvas.getByRole("button")),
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
    <div style={{ display: "flex", justifyContent: align === "end" ? "flex-end" : "flex-start" }}>
      <Button ref={setAnchor} variant="primary" onClick={() => setOpen((was) => !was)}>
        Pay {align === "end" ? "(end)" : "(start)"}
      </Button>
      <Popover isOpen={open} onClose={() => setOpen(false)} anchor={anchor} label="Pay filter" align={align}>
        {panel}
      </Popover>
    </div>
  );
}

/** Lined up with the anchor's start edge. */
export const FromTheStart: Story = { render: () => <Live /> };

/** Lined up with its end edge, which is what a right-hand control wants. */
export const FromTheEnd: Story = { render: () => <Live align="end" /> };

/** Opened by hover, and by pressing the opener, so a keyboard reaches it too.
 *  The card itself takes no focus and catches no clicks: the opener owns both
 *  opening and closing. */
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
      <Button ref={setAnchor} onClick={() => setOpen(true)}>Hover me</Button>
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

export const HoverCard: Story = {
  render: () => <OnHover />,
  play: ({ canvas, userEvent }) => userEvent.hover(canvas.getByRole("button")),
};
