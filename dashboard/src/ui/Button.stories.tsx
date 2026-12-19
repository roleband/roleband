import type { Meta, StoryObj } from "@storybook/react-vite";
import { Button, type ButtonSize, type ButtonVariant } from "./Button";

/* The workbench entry for THE app button. `Button.test.tsx` holds its
 * behaviour; these stories hold the states a reader has to look at to judge:
 * every variant beside its siblings, the size scale, and the two states a
 * screen-local class is most likely to forget. */

const VARIANTS: ButtonVariant[] = ["primary", "ghost", "icon", "link", "danger"];
const SIZES: ButtonSize[] = ["sm", "md", "lg"];

/** The row every gallery story lays its subjects out in. Gaps come from the
 *  spacing scale: a story states no measurement of its own. */
const row = { display: "flex", alignItems: "center", gap: "var(--app-space-3)", flexWrap: "wrap" } as const;

/** The icon variant is icon-only and requires a label from its caller. */
const labelFor = (variant: ButtonVariant | undefined) => (variant === "icon" ? "Start sync" : undefined);

const meta = {
  title: "Primitives/Button",
  component: Button,
  tags: ["autodocs"],
  args: { children: "Start sync" },
  argTypes: {
    variant: { control: "select", options: VARIANTS },
    size: { control: "select", options: SIZES },
    disabled: { control: "boolean" },
  },
} satisfies Meta<typeof Button>;

export default meta;

type Story = StoryObj<typeof meta>;

/** One button with every prop on a control: the entry for trying a combination.
 *  `icon` fixes the button to a square and takes its name from `aria-label`, so
 *  choosing it swaps the text for a glyph instead of overflowing the square. */
export const Playground: Story = {
  render: ({ children, ...args }) => (
    <Button {...args} aria-label={labelFor(args.variant)}>
      {args.variant === "icon" ? "↻" : children}
    </Button>
  ),
};

/** Variants rank by intent, which is only legible side by side. */
export const Variants: Story = {
  render: (args) => (
    <div style={row}>
      {VARIANTS.map((variant) => (
        <Button key={variant} {...args} variant={variant} aria-label={labelFor(variant)}>
          {variant === "icon" ? "↻" : variant}
        </Button>
      ))}
    </div>
  ),
};

/** The control scale is 28 / 36 / 44; `link` takes no size, being text. */
export const Sizes: Story = {
  render: (args) => (
    <div style={row}>
      {SIZES.map((size) => (
        <Button key={size} {...args} variant="primary" size={size}>
          {size}
        </Button>
      ))}
    </div>
  ),
};

/** A disabled control still has to read as the same control. */
export const Disabled: Story = {
  render: (args) => (
    <div style={row}>
      {VARIANTS.map((variant) => (
        <Button key={variant} {...args} variant={variant} disabled aria-label={labelFor(variant)}>
          {variant === "icon" ? "↻" : variant}
        </Button>
      ))}
    </div>
  ),
};

/** `ui-btn-inplace` on a ghost: a value changed in place among facts read
 *  beside it. It reads as their words until it is pointed at, focused or
 *  open, which show the ghost's own frame. */
export const InPlace: Story = {
  render: () => (
    <dl style={{ display: "grid", gridTemplateColumns: "128px 1fr", alignItems: "center", gap: "var(--app-space-2)", margin: 0, color: "var(--app-text)" }}>
      <dt style={{ color: "var(--app-text-faint)" }}>Stage</dt>
      <dd style={{ margin: 0 }}><Button variant="ghost" size="sm" className="ui-btn-inplace" aria-expanded={false}>Interviewing</Button></dd>
      <dt style={{ color: "var(--app-text-faint)" }}>Open</dt>
      <dd style={{ margin: 0 }}><Button variant="ghost" size="sm" className="ui-btn-inplace" aria-expanded>Medium</Button></dd>
      <dt style={{ color: "var(--app-text-faint)" }}>In this stage</dt>
      <dd style={{ margin: 0 }}>3 days</dd>
    </dl>
  ),
};

/** A label longer than its box is what a translation hands the app: the button
 *  may wrap, but it may not push its neighbour off the row. */
export const LongLabel: Story = {
  args: { variant: "primary", children: "Synchronise every tracked company and refresh their postings" },
  render: (args) => (
    <div style={{ ...row, maxWidth: "320px" }}>
      <Button {...args} />
      <Button variant="ghost">Cancel</Button>
    </div>
  ),
};
