import type { Meta, StoryObj } from "@storybook/react-vite";
import { Spinner } from "./Spinner";

const meta = {
  title: "Primitives/Spinner",
  component: Spinner,
  tags: ["autodocs"],
  args: { label: "Loading your saved roles" },
} satisfies Meta<typeof Spinner>;

export default meta;

type Story = StoryObj<typeof meta>;

export const Medium: Story = {};

/** `sm` is for a spinner inside a control or a dense row. */
export const Small: Story = { args: { size: "sm" } };

/** The label is the accessible name, so a spinner is never a silent wait. */
export const BothSizes: Story = {
  render: (args) => (
    <span style={{ display: "inline-flex", alignItems: "center", gap: "var(--app-space-3)" }}>
      <Spinner {...args} size="sm" />
      <Spinner {...args} size="md" />
    </span>
  ),
};
