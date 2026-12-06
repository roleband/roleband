import type { Meta, StoryObj } from "@storybook/react-vite";
import { ProgressBar } from "./ProgressBar";

/* `value` and `max` travel together or not at all (the props are a union), so
 * each story states a whole set rather than inheriting a partial one. */

const meta: Meta<typeof ProgressBar> = {
  title: "Primitives/ProgressBar",
  component: ProgressBar,
  tags: ["autodocs"],
  decorators: [(Story) => <div style={{ width: "320px" }}><Story /></div>],
};

export default meta;

type Story = StoryObj<typeof ProgressBar>;

export const Partway: Story = { args: { label: "Companies scanned", value: 37, max: 120 } };

/** No value at all: work is happening and its end is not yet known. */
export const Indeterminate: Story = { args: { label: "Scanning" } };

/** The ends, where a rounded bar is most likely to misdraw. */
export const Ends: Story = {
  args: { label: "Companies scanned", value: 0, max: 120 },
  render: () => (
    <div style={{ display: "grid", gap: "var(--app-space-3)" }}>
      <ProgressBar label="None done" value={0} max={120} />
      <ProgressBar label="One done" value={1} max={120} />
      <ProgressBar label="All done" value={120} max={120} />
    </div>
  ),
};

/** A value past its maximum is clamped rather than overflowing its track. */
export const OverMax: Story = { args: { label: "Companies scanned", value: 400, max: 120 } };
