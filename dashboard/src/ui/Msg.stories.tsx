import type { Meta, StoryObj } from "@storybook/react-vite";
import { Msg } from "./Msg";
import { RouterLink } from "./RouterLink";

/* How a sentence keeps a link, a number or a mark inside it and still gets
 * translated. The message is one function that decides where each element
 * falls, so a language that puts the link last says so itself. The two
 * messages below are one sentence in two word orders, to make that visible
 * without reading the catalog.
 *
 * The rule this exists to keep: never build a sentence by concatenating a
 * fragment with an element, because word order is part of the translation.
 */

const english = (a: { link: string; count: number }) => `Open ${a.link} to see ${a.count} roles.`;
const reordered = (a: { link: string; count: number }) => `${a.count} roles: see them in ${a.link}.`;

const meta = {
  title: "Primitives/Msg",
  component: Msg,
  tags: ["autodocs"],
  args: { of: english, elems: {} },
} satisfies Meta<typeof Msg>;

export default meta;

type Story = StoryObj<typeof meta>;

/** A link inside the sentence, placed where the message puts it. */
export const WithALink: Story = {
  render: () => (
    <p style={{ color: "var(--app-text)" }}>
      <Msg of={english} args={{ count: 42 }} elems={{ link: <RouterLink to="/saved" variant="link">Saved</RouterLink> }} />
    </p>
  ),
};

/** The same elements, a different word order: nothing about the call changes. */
export const AnotherWordOrder: Story = {
  render: () => (
    <p style={{ color: "var(--app-text)" }}>
      <Msg of={reordered} args={{ count: 42 }} elems={{ link: <RouterLink to="/saved" variant="link">Saved</RouterLink> }} />
    </p>
  ),
};

/** A number handed in as an element is formatted for the region, not pasted. */
export const ANumber: Story = {
  render: () => (
    <p style={{ color: "var(--app-text)" }}>
      <Msg of={english} elems={{ link: <RouterLink to="/saved" variant="link">Saved</RouterLink>, count: 1234567 }} />
    </p>
  ),
};
