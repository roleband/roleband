import type { Meta, StoryObj } from "@storybook/react-vite";
import { ExternalLink } from "./ExternalLink";

const meta = {
  title: "Primitives/ExternalLink",
  component: ExternalLink,
  tags: ["autodocs"],
  args: { href: "https://example.com/careers/12345", children: "Open the posting" },
} satisfies Meta<typeof ExternalLink>;

export default meta;

type Story = StoryObj<typeof meta>;

export const Link: Story = {};

/** When several links on a screen read the same, each needs a name of its
 *  own that starts with the words shown. */
export const Named: Story = {
  args: { children: "Apply", label: "Apply at Northwind" },
};

/** In running text, where the link must not break the line's rhythm. */
export const InASentence: Story = {
  render: (args) => (
    <p style={{ color: "var(--app-text)", maxWidth: "420px" }}>
      The posting is on the company's own board. <ExternalLink {...args} /> to read it there.
    </p>
  ),
};
