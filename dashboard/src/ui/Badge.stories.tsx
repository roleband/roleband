import { useLayoutEffect, useRef, useState } from "react";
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

/** The padding on each side, read from the rendered badge, so the numbers
 *  here are always the stylesheet's. Each badge stands at its own size, then
 *  four times larger, where the dashed box is its content: the space between
 *  that box and the badge's edge is the padding, equal on the left and the
 *  right, and the words sit centred both ways. */
function Measured({ children, ...props }: Parameters<typeof Badge>[0]) {
  const [padding, setPadding] = useState("");
  const ref = useRef<HTMLSpanElement>(null);
  useLayoutEffect(() => {
    const badge = ref.current?.querySelector(".ui-badge");
    if (!badge) return;
    const style = getComputedStyle(badge);
    setPadding(`top ${style.paddingTop} · right ${style.paddingRight} · bottom ${style.paddingBottom} · left ${style.paddingLeft}`);
  }, [props.size, props.shape]);
  return (
    <span ref={ref} style={{ display: "grid", gridTemplateColumns: "14ch max-content", alignItems: "center", gap: "var(--app-space-3)" }}>
      <code style={{ fontSize: "var(--app-type-meta)", color: "var(--app-text-muted)" }}>
        {props.shape === "tag" ? "tag" : `pill ${props.size ?? "md"}`}
      </code>
      <span style={{ display: "flex", alignItems: "center", gap: "var(--app-space-4)" }}>
        <Badge {...props}>{children}</Badge>
        <span style={{ zoom: 4 }}>
          <Badge {...props}>
            <span style={{ outline: "0.25px dashed var(--app-action)" }}>{children}</span>
          </Badge>
        </span>
        <code style={{ fontSize: "var(--app-type-meta)", color: "var(--app-text-faint)" }}>{padding}</code>
      </span>
    </span>
  );
}

export const Anatomy: Story = {
  args: { children: "Posting closed", tone: "danger", variant: "tint" },
  render: (args) => (
    <div style={{ display: "grid", gap: "var(--app-space-3)" }}>
      <Measured {...args} shape="pill" size="md" />
      <Measured {...args} shape="pill" size="sm" />
      <Measured {...args} shape="tag" />
    </div>
  ),
};

/** A badge keeps its own width wherever it is placed: in a column that
 *  stretches its children, in a grid cell, beside a long line. Each box
 *  below is one of those layouts, and the badge in each is the same width. */
export const AnyLayout: Story = {
  args: { children: "Posting closed", tone: "danger", variant: "tint", size: "sm" },
  render: (args) => {
    const box = { width: 240, padding: "var(--app-space-3)", border: "1px dashed var(--app-border-strong)", borderRadius: "var(--app-radius-md)" };
    return (
      <div style={{ display: "flex", flexWrap: "wrap", gap: "var(--app-space-4)", alignItems: "flex-start" }}>
        <div style={{ ...box, display: "flex", flexDirection: "column", gap: "var(--app-space-2)" }}>
          <code style={{ fontSize: "var(--app-type-meta)" }}>flex column</code>
          <Badge {...args} />
        </div>
        <div style={{ ...box, display: "grid", gap: "var(--app-space-2)" }}>
          <code style={{ fontSize: "var(--app-type-meta)" }}>grid</code>
          <Badge {...args} />
        </div>
        <div style={{ ...box }}>
          <code style={{ display: "block", fontSize: "var(--app-type-meta)" }}>block</code>
          <Badge {...args} />
        </div>
      </div>
    );
  },
};

/** A dashed edge marks a value shown but not confirmed. */
export const Unconfirmed: Story = {
  args: { dashed: true, variant: "outline", children: "Pay inferred" },
};
