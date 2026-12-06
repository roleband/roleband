import type { Meta, StoryObj } from "@storybook/react-vite";
import { RouterLink } from "./RouterLink";

/* A move to another screen that looks like a button. It keeps the anchor's
 * semantics, so the browser's own "open in a new tab" still works; a `Button`
 * with an onClick that navigates does not. */

const meta = {
  title: "Primitives/RouterLink",
  component: RouterLink,
  tags: ["autodocs"],
  args: { to: "/board", children: "Open the Board" },
} satisfies Meta<typeof RouterLink>;

export default meta;

type Story = StoryObj<typeof meta>;

export const Ghost: Story = {};

/** It borrows the button's variants, so a link and the button beside it
 *  cannot drift apart. */
export const AsVariants: Story = {
  render: (args) => (
    <div style={{ display: "flex", gap: "var(--app-space-3)", alignItems: "center" }}>
      <RouterLink {...args} variant="primary">Primary</RouterLink>
      <RouterLink {...args} variant="ghost">Ghost</RouterLink>
      <RouterLink {...args} variant="link">Link</RouterLink>
    </div>
  ),
};
