import { useState } from "react";
import type { Meta, StoryObj } from "@storybook/react-vite";
import { Select } from "./Select";

const OPTIONS = [
  { value: "day", label: "Every day" },
  { value: "week", label: "Every week" },
  { value: "month", label: "Every month" },
  { value: "never", label: "Never", disabled: true },
] as const;

const meta = {
  title: "Primitives/Select",
  component: Select,
  tags: ["autodocs"],
  args: { label: "How often", value: "day", options: OPTIONS, onChange: () => {} },
} satisfies Meta<typeof Select>;

export default meta;

type Story = StoryObj<typeof meta>;

function Live() {
  const [value, setValue] = useState<string>("day");
  return <Select label="How often" value={value} onChange={setValue} options={OPTIONS} />;
}

export const Working: Story = { render: () => <Live /> };

export const Disabled: Story = { args: { disabled: true } };

/** A description is both the accessible description and the hover title: why
 *  the choice reads as it does. */
export const Described: Story = {
  args: { description: "A scan reads every company you follow." },
};

/** An option longer than the control, which must not widen the row it sits in:
 *  the row is here, narrow, with something after the select to be pushed. */
export const LongOption: Story = {
  args: {
    value: "long",
    options: [{ value: "long", label: "Every day at a time the machine is usually awake" }],
  },
  render: (args) => (
    <div style={{ display: "flex", alignItems: "center", gap: "var(--app-space-3)", width: "320px", border: "1px dashed var(--app-border)", padding: "var(--app-space-3)" }}>
      <Select {...args} />
      <span style={{ color: "var(--app-text-muted)", whiteSpace: "nowrap" }}>after it</span>
    </div>
  ),
};
