import type { Meta, StoryObj } from "@storybook/react-vite";
import { EmptyState } from "./EmptyState";
import { Button } from "./Button";

/* Nothing to show, said in a way that offers the way out. The three variants
 * are three amounts of room, not three moods. */

const meta = {
  title: "Primitives/EmptyState",
  component: EmptyState,
  tags: ["autodocs"],
  args: { title: "No roles match these filters" },
  decorators: [(Story) => <div style={{ maxWidth: "720px" }}><Story /></div>],
} satisfies Meta<typeof EmptyState>;

export default meta;

type Story = StoryObj<typeof meta>;

/** `page` owns a screen's whole content column. */
export const Page: Story = {
  args: {
    children: "Widen the pay floor, or clear a filter or two.",
    actions: <Button variant="primary">Clear filters</Button>,
  },
};

/** `inline` is a few words where a list would have been. */
export const Inline: Story = {
  args: { variant: "inline", children: "Nothing here yet." },
};

/** `preview` stands in for a chart or a table that has no data behind it
 *  yet, with the silhouette of the thing that is missing. */
export const PreviewChart: Story = {
  args: { variant: "preview", art: "chart", title: "No history yet", children: "Come back after a few scans." },
};

export const PreviewRows: Story = {
  args: { variant: "preview", art: "rows", title: "No applications yet", children: "A role you apply to shows up here.", actions: <Button variant="primary">Open the Radar</Button> },
};
