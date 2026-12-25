import { useState } from "react";
import type { Meta, StoryObj } from "@storybook/react-vite";
import { Tip } from "./Tip";

/* A tip its caller opens beside an element: drawn open here, as the caller
 * draws it. A few words sit tight; a list takes the inset of a small panel. */

function Beside({ roomy, children, foot }: { roomy?: boolean; children: React.ReactNode; foot?: boolean }) {
  const [anchor, setAnchor] = useState<HTMLElement | null>(null);
  return (
    <span
      ref={setAnchor}
      style={{ color: "var(--app-text)", ...(foot ? { position: "fixed", bottom: "var(--app-space-2)" } : {}) }}
    >
      Gone quiet
      {anchor && <Tip anchor={anchor} roomy={roomy} onDismiss={() => setAnchor(null)}>{children}</Tip>}
    </span>
  );
}

const meta = {
  title: "Primitives/Tip",
  component: Beside,
  tags: ["autodocs"],
  args: { children: "Applied 37 days ago" },
} satisfies Meta<typeof Beside>;

export default meta;

type Story = StoryObj<typeof meta>;

export const AFewWords: Story = {};

export const AList: Story = {
  args: {
    roomy: true,
    children: (
      <>
        <p className="eyebrow">Next steps</p>
        <div>Read the last two papers from the controls group</div>
        <div>Ask Dana who runs the Seattle office</div>
      </>
    ),
  },
};

/** More than the window holds: cut at the window, its foot fading out. */
export const TallerThanTheWindow: Story = {
  args: {
    roomy: true,
    children: Array.from({ length: 60 }, (_, at) => <div key={at}>Read the last two papers from the controls group</div>),
  },
};

/** Near the window's foot, where it opens above what it names. */
export const NearTheFoot: Story = { args: { foot: true } };
