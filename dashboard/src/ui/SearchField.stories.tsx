import { useState } from "react";
import type { Meta, StoryObj } from "@storybook/react-vite";
import { SearchField } from "./SearchField";
import { Kbd } from "./Kbd";

const meta = {
  title: "Primitives/SearchField",
  component: SearchField,
  tags: ["autodocs"],
  args: { label: "Search roles", value: "", onChange: () => {}, placeholder: "Search roles" },
  decorators: [(Story) => <div style={{ maxWidth: "360px" }}><Story /></div>],
} satisfies Meta<typeof SearchField>;

export default meta;

type Story = StoryObj<typeof meta>;

function Live({ size }: { size?: "sm" | "md" | "lg" }) {
  const [value, setValue] = useState("");
  return <SearchField label="Search roles" value={value} onChange={setValue} placeholder="Search roles" size={size} trailing={<Kbd>/</Kbd>} />;
}

/** Type into it: the focus ring has to sit inside the field's own edge. */
export const Working: Story = { render: () => <Live /> };

export const Sizes: Story = {
  render: () => (
    <div style={{ display: "grid", gap: "var(--app-space-3)" }}>
      <Live size="sm" />
      <Live size="md" />
      <Live size="lg" />
    </div>
  ),
};

/** Text longer than the field, which scrolls rather than widening it. */
export const LongValue: Story = {
  args: { value: "staff software engineer payments platform remote europe" },
};
