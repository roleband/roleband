import { useState } from "react";
import type { Meta, StoryObj } from "@storybook/react-vite";
import { TimeField, clockText } from "./TimeField";

/* A time of day, typed or picked. The minute is minutes after midnight, and
 * the list is every half hour plus whatever the person already has. */

const meta = {
  title: "Primitives/TimeField",
  component: TimeField,
  tags: ["autodocs"],
  args: { label: "Scan at", minute: 6 * 60 + 15, step: 300, locked: false, saving: false, onCommit: () => {} },
} satisfies Meta<typeof TimeField>;

export default meta;

type Story = StoryObj<typeof meta>;

/** Opens the list of times once the story has mounted. */
const opens: Story["play"] = ({ canvas, userEvent }) => userEvent.click(canvas.getByRole("button"));

function Live({ hint, framed }: { hint?: boolean; framed?: boolean }) {
  const [minute, setMinute] = useState<number>(6 * 60 + 15);
  return (
    <TimeField
      label="Scan at"
      minute={minute}
      step={300}
      locked={false}
      saving={false}
      onCommit={setMinute}
      framed={framed}
      hint={hint ? (m) => (m < 7 * 60 ? "before you wake" : "") : undefined}
    />
  );
}

/** Pick from the list, or close it and type. */
export const Working: Story = { render: () => <Live framed />, play: opens };

/** A note beside each time in the list. */
export const Hinted: Story = { render: () => <Live hint framed />, play: opens };

/** Unframed, for a row that is the control. */
export const Unframed: Story = { render: () => <Live /> };

/** Not an editable control at all. */
export const Locked: Story = { args: { locked: true } };

/** A save is out: the field keeps focus but takes no edit. */
export const Saving: Story = { args: { saving: true } };

/** No time set yet. */
export const Empty: Story = { args: { minute: null } };

/** The clock text the field shows, at the hours worth checking. */
export const ClockText: Story = {
  render: () => (
    <ul style={{ color: "var(--app-text)", fontFamily: "var(--app-font-mono)" }}>
      {[0, 1, 9 * 60, 12 * 60, 13 * 60 + 5, 23 * 60 + 59].map((m) => <li key={m}>{clockText(m)}</li>)}
    </ul>
  ),
};
