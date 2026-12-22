import { useState } from "react";
import type { Meta, StoryObj } from "@storybook/react-vite";
import { Segmented } from "./Segmented";

const OPTIONS = [
  { value: "all", label: "All" },
  { value: "new", label: "New" },
  { value: "saved", label: "Saved" },
] as const;

const meta = {
  title: "Primitives/Segmented",
  component: Segmented,
  tags: ["autodocs"],
  args: { label: "Which roles", value: "all", options: OPTIONS, onChange: () => {} },
} satisfies Meta<typeof Segmented>;

export default meta;

type Story = StoryObj<typeof meta>;

function Live() {
  const [value, setValue] = useState<string>("all");
  return <Segmented label="Which roles" value={value} onChange={setValue} options={OPTIONS} />;
}

/** The selected segment moves; the group keeps its width. */
export const Working: Story = { render: () => <Live /> };

export const WithDisabled: Story = {
  args: {
    options: [...OPTIONS, { value: "archived", label: "Archived", disabled: true }],
  },
};

/** Two segments and five, so the group's growth is visible. */
export const Widths: Story = {
  render: () => (
    <div style={{ display: "grid", gap: "var(--app-space-3)", justifyItems: "start" }}>
      <Segmented label="Two" value="a" onChange={() => {}} options={[{ value: "a", label: "Pay" }, { value: "b", label: "Level" }]} />
      <Segmented
        label="Five"
        value="Pay"
        onChange={() => {}}
        options={["Pay", "Level", "Place", "Company", "Posted"].map((label) => ({ value: label, label }))}
      />
    </div>
  ),
};
