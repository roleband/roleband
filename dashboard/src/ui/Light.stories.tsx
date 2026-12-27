import type { Meta, StoryObj } from "@storybook/react-vite";
import { Light } from "./Light";
import "./smallLight.css";
import { drawSmallLight, FRAME, still } from "./smallLight";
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

/** The small drawing, for the top bar and an onboarding's field, at rest, at work and asleep. The
 *  code that moves him places his figure in the box he is laid in. */
export const Small: Story = {
  args: { scene: STANDS },
  render: () => (
    <div style={{ display: "flex", gap: "var(--app-space-4)" }}>
      {(["calm", "look", "asleep"] as const).map((name) => (
        <div key={name} style={{ position: "relative", width: FRAME.width, height: FRAME.height }}>
          <span className="ui-small-light" ref={(figure) => drawSmallLight(figure, still(name, { x: FRAME.middle, y: FRAME.ground }))} />
        </div>
      ))}
    </div>
  ),
};
