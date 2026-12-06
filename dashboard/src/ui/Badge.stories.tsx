import type { Meta, StoryObj } from "@storybook/react-vite";
import { Badge, type BadgeTone, type BadgeVariant } from "./Badge";

/* Badge is a matrix: tone says WHICH thing, variant says how loudly. The
 * combination a screen reaches for is a judgement about contrast, so the
 * workbench shows the whole grid rather than one example of it. */

const TONES: BadgeTone[] = ["neutral", "info", "success", "warning", "danger", "accent", "principal", "director"];
const VARIANTS: BadgeVariant[] = ["solid", "soft", "outline", "tint"];

const meta = {
  title: "Primitives/Badge",
  component: Badge,
  tags: ["autodocs"],
  args: { children: "Senior", tone: "neutral", variant: "soft" },
  argTypes: {
    tone: { control: "select", options: TONES },
    variant: { control: "select", options: VARIANTS },
    size: { control: "inline-radio", options: ["sm", "md"] },
    shape: { control: "inline-radio", options: ["pill", "tag"] },
    dashed: { control: "boolean" },
  },
} satisfies Meta<typeof Badge>;

export default meta;

type Story = StoryObj<typeof meta>;

export const Playground: Story = {};

/** Every tone against every variant. A pair that loses its edge against the
 *  canvas, in either theme, is visible here and nowhere else. */
export const Matrix: Story = {
  render: (args) => (
    <div style={{ display: "grid", gridTemplateColumns: `repeat(${VARIANTS.length}, max-content)`, gap: "var(--app-space-2)" }}>
      {TONES.flatMap((tone) =>
        VARIANTS.map((variant) => (
          <Badge key={`${tone}-${variant}`} {...args} tone={tone} variant={variant}>
            {tone}
          </Badge>
        )),
      )}
    </div>
  ),
};

/** A tag is the job row's read-only label, at the row's own type floor. */
export const Tags: Story = {
  render: (args) => (
    <div style={{ display: "flex", alignItems: "center", gap: "var(--app-space-2)", flexWrap: "wrap" }}>
      {TONES.map((tone) => (
        <Badge key={tone} {...args} shape="tag" tone={tone}>
          {tone}
        </Badge>
      ))}
    </div>
  ),
};

/** A dashed edge marks a value shown but not confirmed. */
export const Unconfirmed: Story = {
  args: { dashed: true, variant: "outline", children: "Pay inferred" },
};
