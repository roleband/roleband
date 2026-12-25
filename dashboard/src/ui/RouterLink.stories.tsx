import type { Meta, StoryObj } from "@storybook/react-vite";
import { RouterLink } from "./RouterLink";

/* A move to another screen that looks like a button. It keeps the anchor's
 * semantics, so the browser's own "open in a new tab" still works; a `Button`
 * with an onClick that navigates does not. */

const meta = {
  title: "Primitives/RouterLink",
  component: RouterLink,
  tags: ["autodocs"],
  args: { to: "/", children: "Open the Radar" },
} satisfies Meta<typeof RouterLink>;

export default meta;

type Story = StoryObj<typeof meta>;

export const Ghost: Story = {};

/** Something to read beside unfinished work opens a new tab, and says so. The
 *  words wrap in a narrow column; the glyph stays with the last of them. */
export const NewTab: Story = {
  args: { variant: "link", newTab: true, children: "Read up on Northwind Autonomous Robotics" },
  render: (args) => (
    <div style={{ display: "grid", gap: "var(--app-space-3)" }}>
      <RouterLink {...args} />
      <p style={{ width: "160px" }}><RouterLink {...args} /></p>
    </div>
  ),
};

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
