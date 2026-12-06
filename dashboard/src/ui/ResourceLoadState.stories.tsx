import type { Meta, StoryObj } from "@storybook/react-vite";
import { ResourceLoadState } from "./ResourceLoadState";

/* The three answers a screen can give about a request it made. Each line is
 * handed in whole from the catalog: this primitive never assembles a sentence
 * out of a noun, because an assembled sentence cannot be translated. */

const meta = {
  title: "Primitives/ResourceLoadState",
  component: ResourceLoadState,
  tags: ["autodocs"],
  args: { error: null },
} satisfies Meta<typeof ResourceLoadState>;

export default meta;

type Story = StoryObj<typeof meta>;

export const Loading: Story = { args: { loading: "Loading your saved roles…" } };

/** A failure with the way out. An error with no retry is the state this
 *  component exists to end. */
export const Failed: Story = {
  args: {
    error: new Error("Network request failed"),
    failed: "Couldn't load your saved roles",
    onRetry: () => {},
  },
};

/** Gone is not failed: there is nothing to try again for, so no Try again. */
export const Gone: Story = {
  args: { error: new Error("404"), gone: "That role is no longer listed." },
};
