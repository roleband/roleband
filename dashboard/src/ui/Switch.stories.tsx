import { useState } from "react";
import type { Meta, StoryObj } from "@storybook/react-vite";
import { Switch } from "./Switch";

const meta = {
  title: "Primitives/Switch",
  component: Switch,
  tags: ["autodocs"],
  args: { checked: true, onChange: () => {}, label: "Daily scan" },
} satisfies Meta<typeof Switch>;

export default meta;

type Story = StoryObj<typeof meta>;

function Live() {
  const [on, setOn] = useState(true);
  return <Switch checked={on} onChange={setOn} label="Daily scan">Daily scan</Switch>;
}

/** The one to click: the knob has to travel, and the label has to be part of
 *  the target. */
export const Working: Story = { render: () => <Live /> };

/** Every state side by side, which is how a drifted off-state is caught. */
export const States: Story = {
  render: () => (
    <div style={{ display: "grid", gap: "var(--app-space-3)", color: "var(--app-text)" }}>
      <Switch checked={false} onChange={() => {}}>Off</Switch>
      <Switch checked onChange={() => {}}>On</Switch>
      <Switch checked={false} onChange={() => {}} indeterminate>Some of them</Switch>
      <Switch checked={false} onChange={() => {}} disabled>Off and disabled</Switch>
      <Switch checked onChange={() => {}} disabled title="Set by your administrator">On and disabled</Switch>
    </div>
  ),
};

/** A label long enough to wrap, which must not drag the knob out of line. */
export const LongLabel: Story = {
  render: () => (
    <div style={{ maxWidth: "320px" }}>
      <Switch checked onChange={() => {}}>
        Read each posting in full, which is slower and kinder to a board that rate-limits
      </Switch>
    </div>
  ),
};
