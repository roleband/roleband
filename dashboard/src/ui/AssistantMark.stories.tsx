import type { Meta, StoryObj } from "@storybook/react-vite";
import { AssistantMark } from "./AssistantMark";

const meta = {
  title: "Primitives/AssistantMark",
  component: AssistantMark,
  tags: ["autodocs"],
  args: { app: "claude-code", display: "Claude Code", size: 20 },
} satisfies Meta<typeof AssistantMark>;

export default meta;

type Story = StoryObj<typeof meta>;

export const ClaudeCode: Story = {};

export const Codex: Story = { args: { app: "codex", display: "Codex" } };

/** `lit` is the mark at work, in its own colour. */
export const Both: Story = {
  render: (args) => (
    <div style={{ display: "flex", gap: "var(--app-space-4)", alignItems: "center", color: "var(--app-text)" }}>
      <AssistantMark {...args} app="claude-code" display="Claude Code" />
      <AssistantMark {...args} app="claude-code" display="Claude Code" lit />
      <AssistantMark {...args} app="codex" display="Codex" />
      <AssistantMark {...args} app="codex" display="Codex" lit />
    </div>
  ),
};
