import type { Meta, StoryObj } from "@storybook/react-vite";
import { BrandMark } from "./BrandMark";

/* The radar mark. It paints in `currentColor`, so what it does at each size
 * and on each ground is the whole question. */

const meta = {
  title: "Primitives/BrandMark",
  component: BrandMark,
  tags: ["autodocs"],
} satisfies Meta<typeof BrandMark>;

export default meta;

type Story = StoryObj<typeof meta>;

export const Mark: Story = {
  render: () => <span style={{ display: "inline-block", width: "96px", color: "var(--app-text)" }}><BrandMark /></span>,
};

/** The sizes it is drawn at, where its strokes are closest to merging. */
export const Sizes: Story = {
  render: () => (
    <div style={{ display: "flex", gap: "var(--app-space-4)", alignItems: "flex-end", color: "var(--app-text)" }}>
      {[16, 24, 40, 64, 96].map((size) => (
        <span key={size} style={{ display: "inline-block", width: `${size}px` }}><BrandMark /></span>
      ))}
    </div>
  ),
};

/** In the brand colour, where the mark is the app rather than an icon. */
export const Brand: Story = {
  render: () => <span style={{ display: "inline-block", width: "96px", color: "var(--app-brand)" }}><BrandMark /></span>,
};
