import type { Meta, StoryObj } from "@storybook/react-vite";
import { Kbd } from "./Kbd";

/* A key is a thing you press, not a word you quote, so its legend is not copy
 * and does not change with the language. */

const meta = {
  title: "Primitives/Kbd",
  component: Kbd,
  tags: ["autodocs"],
  args: { children: "K" },
} satisfies Meta<typeof Kbd>;

export default meta;

type Story = StoryObj<typeof meta>;

export const OneKey: Story = {};

/** A chord is keys beside each other, each in its own box. */
export const Chord: Story = {
  render: () => (
    <span style={{ display: "inline-flex", alignItems: "center", gap: "var(--app-space-1)" }}>
      <Kbd>⌘</Kbd>
      <Kbd>⇧</Kbd>
      <Kbd>K</Kbd>
    </span>
  ),
};

/** Glyph keys and word keys share a row, where their heights have to agree. */
export const InALine: Story = {
  render: () => (
    <p style={{ color: "var(--app-text)" }}>
      Press <Kbd>⌘</Kbd><Kbd>K</Kbd> for the palette, <Kbd>Esc</Kbd> to close it, <Kbd>↵</Kbd> to choose.
    </p>
  ),
};
