import type { Meta, StoryObj } from "@storybook/react-vite";
import { Card, CardMessage, CardRow } from "./Card";
import { Badge } from "./Badge";
import { Button } from "./Button";
import { Switch } from "./Switch";

/* The block a settings or detail screen is built from: a titled region with
 * rows inside it. The inset contract changes at 640px, so look at this one at
 * the Card inset viewport too. */

const meta = {
  title: "Primitives/Card",
  component: Card,
  tags: ["autodocs"],
  args: { title: "Scanning", children: null },
  decorators: [(Story) => <div style={{ maxWidth: "640px" }}><Story /></div>],
} satisfies Meta<typeof Card>;

export default meta;

type Story = StoryObj<typeof meta>;

export const Plain: Story = {
  args: { children: <p style={{ color: "var(--app-text-muted)" }}>What the card holds.</p> },
};

/** The head's three slots: the title, a meta cluster at its end, and one line
 *  of standing copy under it. */
export const FullHead: Story = {
  args: {
    title: "Scanning",
    meta: <Badge tone="success" variant="soft">Running</Badge>,
    intro: "When RoleBand looks for new postings, and how widely.",
    children: <p style={{ color: "var(--app-text-muted)" }}>Body.</p>,
  },
};

/** Rows are the card's content grammar: a title, a description, a data line,
 *  and one control at the end. */
export const Rows: Story = {
  args: {
    title: "Scanning",
    children: (
      <>
        <CardRow
          title="Daily scan"
          description="Checks every company you follow once a day."
          facts="Last run 06:12"
          toggle={(slot) => <Switch {...slot} checked onChange={() => {}} label="Daily scan" />}
        />
        <CardRow
          title="Full scan"
          description="Reads each company's whole careers page and can close roles that are gone."
          facts="Last run 3 days ago"
          toggle={(slot) => <Switch {...slot} checked={false} onChange={() => {}} label="Full scan" />}
        />
        <CardRow
          title="Scan now"
          description="Runs the daily scan straight away."
          trailing={<Button variant="ghost" size="sm">Run</Button>}
        />
      </>
    ),
  },
};

/** The two washes a row can carry, beside a plain one for comparison. */
export const RowTones: Story = {
  args: {
    title: "Tones",
    children: (
      <>
        <CardRow title="Plain" description="No wash." />
        <CardRow title="Action" description="The selection wash: gold in the dark theme, blue in the light one." tone="action" />
        <CardRow title="Info" description="A live-activity wash." tone="info" />
      </>
    ),
  },
};

/** A message inside a card says what went wrong where it went wrong. */
export const Messages: Story = {
  args: {
    title: "Sync",
    children: (
      <>
        <CardMessage tone="danger" role="alert">Couldn&apos;t reach the board. Nothing was changed.</CardMessage>
        <CardMessage tone="info" role="status">Two companies answered slowly and were left for the next run.</CardMessage>
        <CardMessage tone="positive" role="status">Every company answered.</CardMessage>
      </>
    ),
  },
};

/** A title with nowhere to wrap, which must not push the meta cluster out of
 *  the head. */
export const LongTitle: Story = {
  args: {
    title: "Scanning, matching and the rest of what happens overnight",
    meta: <Badge tone="info" variant="soft">12</Badge>,
    children: <p style={{ color: "var(--app-text-muted)" }}>Body.</p>,
  },
};
