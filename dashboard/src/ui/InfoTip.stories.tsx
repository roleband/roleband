import type { Meta, StoryObj } from "@storybook/react-vite";
import { InfoTip } from "./InfoTip";

/* The question mark beside a label. Its default name comes from the copy
 * catalog, so switch the language in the toolbar to see it change. */

const meta = {
  title: "Primitives/InfoTip",
  component: InfoTip,
  tags: ["autodocs"],
  args: { children: "Pay is what the company published, converted to your currency at today's rate." },
} satisfies Meta<typeof InfoTip>;

export default meta;

type Story = StoryObj<typeof meta>;

export const BesideALabel: Story = {
  render: (args) => (
    <span style={{ display: "inline-flex", alignItems: "center", gap: "var(--app-space-1)", color: "var(--app-text)" }}>
      Pay floor <InfoTip {...args} />
    </span>
  ),
};

/** At both edges of the frame, where the tip has to flip rather than clip. */
export const AtTheEdges: Story = {
  render: (args) => (
    <div style={{ display: "flex", justifyContent: "space-between", width: "100%", color: "var(--app-text)" }}>
      <span>Start <InfoTip {...args} /></span>
      <span>End <InfoTip {...args} align="end" /></span>
    </div>
  ),
};

/** Enough words to make the tip's own width and wrapping the question. */
export const Long: Story = {
  args: {
    children:
      "A level is read from the posting's own words where the company publishes one, and inferred from the title where it does not. An inferred level carries a dashed edge, and never counts towards a pay comparison.",
  },
  render: (args) => (
    <span style={{ display: "inline-flex", alignItems: "center", gap: "var(--app-space-1)", color: "var(--app-text)" }}>
      Level <InfoTip {...args} />
    </span>
  ),
};
