import type { Meta, StoryObj } from "@storybook/react-vite";
import { Abbr } from "./Abbr";
import { Button } from "./Button";

/* A short form with its full words a hover or a focus away. The tip is placed
 * in the top layer, so the thing to look at here is what happens at the edge
 * of the frame: it may not be clipped by whatever the abbreviation sits in. */

const meta = {
  title: "Primitives/Abbr",
  component: Abbr,
  tags: ["autodocs"],
  args: { short: "TC", full: "Total compensation" },
} satisfies Meta<typeof Abbr>;

export default meta;

type Story = StoryObj<typeof meta>;

export const Hover: Story = {};

/** At the frame's edges, where a tip is most likely to be clipped or to leave
 *  the viewport. Hover each one. */
export const AtTheEdges: Story = {
  render: (args) => (
    <div style={{ display: "flex", justifyContent: "space-between", width: "100%", color: "var(--app-text)" }}>
      <Abbr {...args} />
      <Abbr {...args} short="OTE" full="On-target earnings" />
      <Abbr {...args} short="RSU" full="Restricted stock units" />
    </div>
  ),
};

/** Inside a control, where the control holds the focus and opens the tip. */
export const InsideAControl: Story = {
  render: (args) => (
    <Button variant="ghost" size="sm">
      Sort by <Abbr {...args} />
    </Button>
  ),
};
