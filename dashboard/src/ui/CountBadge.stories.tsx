import type { Meta, StoryObj } from "@storybook/react-vite";
import { CountBadge } from "./CountBadge";
import { TabBar } from "./TabBar";

/* A count on a navigation item. `CountBadge.css` holds the whole recipe and the
 * `className` names a placement, which sets only where the count sits and its
 * colours. So a placement is the one thing this entry cannot invent: it shows
 * the badge in a real one, `ui-tabbar-badge`, whose sheet arrives with the
 * TabBar the counts are rendered in.
 */

const meta = {
  title: "Primitives/CountBadge",
  component: CountBadge,
  tags: ["autodocs"],
  args: { className: "ui-tabbar-badge", children: 12 },
} satisfies Meta<typeof CountBadge>;

export default meta;

type Story = StoryObj<typeof meta>;

/** The badge alone, in the tab bar's placement. */
export const Count: Story = {};

/** The widths a count has to hold without changing the row's height: the bar
 *  below is the row, and every tab in it is the same height. */
export const Widths: Story = {
  render: () => (
    <TabBar
      label="Which roles"
      value="one"
      onChange={() => {}}
      idPrefix="counts"
      tabs={[1, 12, 148, 2048].map((n, index) => ({
        id: ["one", "twelve", "hundreds", "thousands"][index],
        label: ["One", "Twelve", "Hundreds", "Thousands"][index],
        badge: n,
      }))}
    />
  ),
};
