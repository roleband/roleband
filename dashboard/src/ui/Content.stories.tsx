import type { Meta, StoryObj } from "@storybook/react-vite";
import { Content, Diagnostic } from "./Content";

/* The only two ways third-party text reaches a screen. `Content` is a
 * posting's or a company's own words: marked so a page translator leaves it
 * alone and so a right-to-left name sets itself. `Diagnostic` is machine text
 * a person may have to quote back, which is English whatever the app is in. */

const meta = {
  title: "Primitives/Content",
  component: Content,
  tags: ["autodocs"],
  args: { text: "Staff Software Engineer, Payments Platform" },
} satisfies Meta<typeof Content>;

export default meta;

type Story = StoryObj<typeof meta>;

export const SomeonesWords: Story = {};

/** A search's match, marked where it falls. */
export const Highlighted: Story = { args: { highlight: "payments" } };

/** `dir="auto"` means the text decides, so a right-to-left title sets itself
 *  without the screen around it knowing. */
export const RightToLeft: Story = {
  args: { text: "مهندس برمجيات أول", lang: "ar" },
};

/** Machine text a person may have to repeat: never translated, never wrapped
 *  in the app's voice. */
export const MachineText: Story = {
  args: { text: "unused" },
  render: () => <Diagnostic text="ECONNREFUSED 127.0.0.1:8010" />,
};
