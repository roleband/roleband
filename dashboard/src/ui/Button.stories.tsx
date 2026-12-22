import type { Meta, StoryObj } from "@storybook/react-vite";
import { Button, type ButtonSize, type ButtonVariant } from "./Button";
import { Icon } from "./Icon";

/* The workbench entry for THE app button. `Button.test.tsx` holds its
 * behaviour; these stories hold the states a reader has to look at to judge:
 * every variant beside its siblings, the size scale, the modifiers a variant
 * takes, and the states a screen-local class is most likely to forget. */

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

/** The modifiers, each a class on the variant it refines and beside that
 *  variant at rest. `strong` states a toolbar's action; `bar` is a control its
 *  place already marks, and `bare` drops its fill too; `square` is an icon with
 *  the ghost's edge; `quiet` is an aside beside content; `tick` finishes
 *  something, and shows its check under the pointer; `tile` is a full-width
 *  opener with a line under its name. */
export const Modifiers: Story = {
  render: () => (
    <div style={{ display: "grid", gap: "var(--app-space-4)", maxWidth: "560px" }}>
      <div style={row}>
        <Button size="sm">ghost</Button>
        <Button size="sm" className="ui-btn-strong">strong</Button>
        <Button size="sm" className="ui-btn-bar">bar</Button>
        <Button size="sm" className="ui-btn-bar ui-btn-bare">bar, bare</Button>
        <Button size="sm" className="ui-btn-square" aria-label="square" title="square"><Icon name="gear" size={14} /></Button>
      </div>
      <div style={row}>
        <Button variant="link">link</Button>
        <Button variant="link" className="ui-btn-quiet">quiet</Button>
      </div>
      <div style={row}>
        <Button variant="icon" size="sm" aria-label="icon" title="icon"><Icon name="check" size={14} /></Button>
        <Button variant="icon" size="sm" className="ui-btn-tick" aria-label="tick" title="tick"><Icon name="check" size={12} /></Button>
      </div>
      <Button size="lg" className="ui-btn-strong ui-btn-tile">
        <Icon name="sliders" size={20} />
        <span className="ui-btn-tile-copy">
          <span className="ui-btn-tile-title">tile</span>
          <span className="ui-btn-tile-description">A line that says what it opens.</span>
        </span>
        <Icon name="chevronDown" />
      </Button>
    </div>
  ),
};

/** Currently on, spelled by the ARIA state and never by a class: a mode that
 *  is pressed, a menu that is open, the current one of a set. `data-chosen` is
 *  the same paint for a menu button that stands for a choice already made, such
 *  as a saved role's star, which has no pressed state to carry. */
export const On: Story = {
  render: () => (
    <div style={{ display: "grid", gap: "var(--app-space-4)" }}>
      <div style={row}>
        <Button size="sm" aria-pressed>ghost, pressed</Button>
        <Button size="sm" className="ui-btn-strong" aria-current="true">strong, current</Button>
        <Button size="sm" className="ui-btn-bar" aria-pressed>bar, pressed</Button>
        <Button size="sm" className="ui-btn-bar ui-btn-bare" aria-pressed>bar, bare, pressed</Button>
      </div>
      <div style={row}>
        <Button variant="icon" size="sm" aria-pressed aria-label="icon, pressed" title="icon, pressed"><Icon name="star" size={14} filled /></Button>
        <Button variant="icon" size="sm" aria-expanded aria-label="icon, open" title="icon, open"><Icon name="more" size={16} /></Button>
        <Button variant="icon" size="sm" data-chosen="" aria-label="icon, chosen" title="icon, chosen"><Icon name="star" size={14} filled /></Button>
        <Button variant="icon" size="sm" className="ui-btn-tick" aria-pressed aria-label="tick, pressed" title="tick, pressed"><Icon name="check" size={12} /></Button>
      </div>
    </div>
  ),
};

/** `ui-btn-inplace` on a ghost: a value changed in place among facts read
 *  beside it. It reads as their words, like the plain text before it, until
 *  it is pointed at, focused or open, which show the ghost's own frame. */
export const InPlace: Story = {
  render: () => (
    <div style={row}>
      <span>3 days</span>
      <Button variant="ghost" size="sm" className="ui-btn-inplace" aria-expanded={false}>Interviewing</Button>
      <Button variant="ghost" size="sm" className="ui-btn-inplace" aria-expanded>Medium</Button>
    </div>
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
