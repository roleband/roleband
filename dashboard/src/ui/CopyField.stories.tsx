import type { Meta, StoryObj } from "@storybook/react-vite";
import { SquareTerminal } from "lucide-react";
import { AssistantMark } from "./AssistantMark";
import { CopyField } from "./CopyField";

/* The whole field is the button. Press it and it wears the action's edge, a
 * tick and "Copied" for two seconds; the text wraps rather than clipping,
 * because what is to be said has to be read whole. */

const meta = {
  title: "Primitives/CopyField",
  component: CopyField,
  tags: ["autodocs"],
  args: { text: "roleband picks list --view near_misses" },
  decorators: [(Story) => <div style={{ maxWidth: "420px" }}><Story /></div>],
} satisfies Meta<typeof CopyField>;

export default meta;

type Story = StoryObj<typeof meta>;

/** Press it: the two seconds after a press are the state worth looking at. */
export const Command: Story = {};

/** A sentence for an assistant, long enough to wrap onto several lines. */
export const Sentence: Story = {
  args: {
    text: "Ask my assistant to compare this role against the two I saved last week and say which pays better once equity is counted.",
  },
};

/** No spaces to break at, the case that clips a field that is not careful. */
export const Unbroken: Story = {
  args: { text: "postings/2026/staff-software-engineer-payments-platform-remote-eu-12345" },
};

/** A sentence for an assistant, led by the marks of the apps it is said in. */
export const ForAssistants: Story = {
  args: {
    text: "Run `~/.local/bin/roleband connect --apply`, then set up my top picks.",
    lead: {
      mark: [
        <AssistantMark key="claude-code" app="claude-code" display="Claude Code" size={16} />,
        <AssistantMark key="codex" app="codex" display="Codex" size={16} />,
      ],
      label: "Works with Claude Code and Codex",
    },
  },
};

/** A command for Terminal, led by Terminal's glyph. */
export const ForTerminal: Story = {
  args: {
    text: "~/.local/bin/roleband connect claude-code --apply",
    lead: {
      mark: <SquareTerminal width={16} height={16} strokeWidth={2} aria-hidden="true" />,
      label: "In Terminal, for Claude Code",
    },
  },
};
