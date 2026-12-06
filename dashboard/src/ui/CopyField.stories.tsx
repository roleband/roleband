import type { Meta, StoryObj } from "@storybook/react-vite";
import { CopyField } from "./CopyField";

/* The whole field is the button. Press it and it wears the action's edge, a
 * tick and "Copied" for two seconds; the text wraps rather than clipping,
 * because what is to be said has to be read whole. */

const meta = {
  title: "Primitives/CopyField",
  component: CopyField,
  tags: ["autodocs"],
  args: { text: "roleband picks why --role 12345" },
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
