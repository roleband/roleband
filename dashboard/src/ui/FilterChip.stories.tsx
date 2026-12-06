import { useState } from "react";
import type { Meta, StoryObj } from "@storybook/react-vite";
import { FilterChip } from "./FilterChip";

const meta = {
  title: "Primitives/FilterChip",
  component: FilterChip,
  tags: ["autodocs"],
  args: { children: "Remote" },
} satisfies Meta<typeof FilterChip>;

export default meta;

type Story = StoryObj<typeof meta>;

export const Unselected: Story = {};

export const Selected: Story = { args: { selected: true } };

function Row() {
  const [on, setOn] = useState<string[]>(["Remote"]);
  const toggle = (name: string) =>
    setOn((previous) => (previous.includes(name) ? previous.filter((x) => x !== name) : [...previous, name]));
  return (
    <div style={{ display: "flex", gap: "var(--app-space-2)", flexWrap: "wrap" }}>
      {["Remote", "Hybrid", "On site", "Senior", "Staff", "Principal"].map((name) => (
        <FilterChip key={name} selected={on.includes(name)} onClick={() => toggle(name)}>
          {name}
        </FilterChip>
      ))}
    </div>
  );
}

/** Pressing is the state: `aria-pressed`, not a second component. */
export const Pressable: Story = { render: () => <Row /> };
