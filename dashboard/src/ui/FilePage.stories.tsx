import type { Meta, StoryObj } from "@storybook/react-vite";
import { FileDrop, FilePage } from "./FilePage";

/* A document as a thing on the desk: a page you can open, and an empty page
 * you can drop a file onto. */

const meta = {
  title: "Primitives/FilePage",
  component: FilePage,
  tags: ["autodocs"],
  args: { label: "Open the CV", onOpen: () => {} },
} satisfies Meta<typeof FilePage>;

export default meta;

type Story = StoryObj<typeof meta>;

export const Page: Story = {};

/** The two marks a page can carry in its corner, and the corner action that
 *  appears under the pointer. `note` says what the mark means, on hover and to
 *  a screen reader: a mark never comes without it. */
export const Marks: Story = {
  render: (args) => (
    <div style={{ display: "flex", gap: "var(--app-space-4)" }}>
      <FilePage {...args} />
      <FilePage {...args} mark="ready" note="Ready to send" />
      <FilePage {...args} mark="sent" note="Sent" />
      <FilePage {...args} mark="ready" note="Ready to send" corner={{ label: "Download the CV", onPress: () => {} }} />
    </div>
  ),
};

/** The empty page, which takes a drop or a press. */
export const Drop: Story = {
  render: () => (
    <FileDrop
      description="Add a CV you made"
      dropText="Drop it here"
      accept="application/pdf"
      onFile={() => {}}
    >
      No CV yet
    </FileDrop>
  ),
};

/** A file is on its way: the page takes no other. */
export const Busy: Story = {
  render: () => (
    <FileDrop description="Add a CV you made" dropText="Drop it here" accept="application/pdf" onFile={() => {}} busy>
      Reading your CV…
    </FileDrop>
  ),
};
