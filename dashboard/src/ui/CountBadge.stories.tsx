import type { Meta, StoryObj } from "@storybook/react-vite";
import { CountBadge } from "./CountBadge";

const meta = {
  title: "Primitives/CountBadge",
  component: CountBadge,
  tags: ["autodocs"],
  args: { className: "ui-badge ui-badge-neutral ui-badge-soft ui-badge-sm", children: 12 },
} satisfies Meta<typeof CountBadge>;

export default meta;

type Story = StoryObj<typeof meta>;

export const Count: Story = {};

/** The widths a count badge has to hold without changing the row's height. */
export const Widths: Story = {
  render: (args) => (
    <span style={{ display: "inline-flex", alignItems: "center", gap: "var(--app-space-2)" }}>
      {[1, 12, 148, 2048].map((n) => <CountBadge key={n} {...args}>{n}</CountBadge>)}
    </span>
  ),
};
