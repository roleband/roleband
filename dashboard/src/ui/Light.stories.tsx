import type { Meta, StoryObj } from "@storybook/react-vite";
import { Light } from "./Light";
import { GREETS, LOOKS_ABOUT, POINTS, STANDS } from "./lightScenes";

/* The light with his lantern, on the page itself. Each scene plays once as it opens; press the
 * reload button to see it again. */

const meta = {
  title: "Primitives/Light",
  component: Light,
  tags: ["autodocs"],
} satisfies Meta<typeof Light>;

export default meta;

type Story = StoryObj<typeof meta>;

/** A page a person may meet every day: he is there, and blinks. */
export const Stands: Story = { args: { scene: STANDS } };

/** An empty page opens. */
export const Greets: Story = { args: { scene: GREETS } };

/** Filters hid everything. */
export const LooksAbout: Story = { args: { scene: LOOKS_ABOUT } };

/** The way out is under the pointer. */
export const Points: Story = { args: { scene: POINTS } };
