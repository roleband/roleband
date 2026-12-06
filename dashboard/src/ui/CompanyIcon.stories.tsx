import type { Meta, StoryObj } from "@storybook/react-vite";
import { CompanyIcon } from "./CompanyIcon";

/* A company's mark when Simple Icons has one, and its monogram when it does
 * not. The monogram is the case worth looking at: it is what most tracked
 * companies get. */

const WITH_MARK = ["apple", "google", "stripe", "figma", "anthropic"];
const WITHOUT_MARK = ["Acme Robotics", "Northwind", "Üstra Werke", "Яндекс", "日立"];

const meta = {
  title: "Primitives/CompanyIcon",
  component: CompanyIcon,
  tags: ["autodocs"],
  args: { slug: "stripe", display: "Stripe", size: 20 },
} satisfies Meta<typeof CompanyIcon>;

export default meta;

type Story = StoryObj<typeof meta>;

export const One: Story = {};

/** Brand colour is reserved for meaning, so a dense grid leaves it off. */
export const Marks: Story = {
  render: (args) => (
    <div style={{ display: "flex", gap: "var(--app-space-3)", alignItems: "center", color: "var(--app-text)" }}>
      {WITH_MARK.map((slug) => <CompanyIcon key={slug} {...args} slug={slug} display={slug} />)}
    </div>
  ),
};

/** The same marks in their own colours: a selected or hero row. */
export const Branded: Story = {
  render: (args) => (
    <div style={{ display: "flex", gap: "var(--app-space-3)", alignItems: "center", color: "var(--app-text)" }}>
      {WITH_MARK.map((slug) => <CompanyIcon key={slug} {...args} slug={slug} display={slug} brand />)}
    </div>
  ),
};

/** No mark: the monogram, which has to stay legible at every size and for a
 *  name that does not start with a Latin letter. */
export const Monograms: Story = {
  render: (args) => (
    <div style={{ display: "flex", gap: "var(--app-space-3)", alignItems: "center", color: "var(--app-text)" }}>
      {WITHOUT_MARK.map((display) => (
        <CompanyIcon key={display} {...args} slug={display.toLowerCase().replace(/\s+/g, "-")} display={display} />
      ))}
      <CompanyIcon {...args} slug="unknown-co" display="Unknown Co" size={32} />
      <CompanyIcon {...args} slug="unknown-co" display="Unknown Co" size={14} />
    </div>
  ),
};
