import type { Meta, StoryObj } from "@storybook/react-vite";
import { BrandMark } from "./BrandMark";

/* The product's mark. It has one size and its own colours, so the question is the ground: he
 * stands on it with no tile, and only a light one lays a shadow under him. */

const meta = {
  title: "Primitives/BrandMark",
  component: BrandMark,
  tags: ["autodocs"],
} satisfies Meta<typeof BrandMark>;

export default meta;

type Story = StoryObj<typeof meta>;

export const Mark: Story = {};
