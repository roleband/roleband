import { useState } from "react";
import type { Meta, StoryObj } from "@storybook/react-vite";
import { TabBar } from "./TabBar";
import { Badge } from "./Badge";

const TABS = [
  { id: "open", label: "Open" },
  { id: "applied", label: "Applied", badge: <Badge tone="info" variant="soft" size="sm">7</Badge> },
  { id: "closed", label: "Closed" },
  { id: "archive", label: "Archive", disabled: true, title: "Nothing archived yet" },
] as const;

const meta = {
  title: "Primitives/TabBar",
  component: TabBar,
  tags: ["autodocs"],
  args: { label: "Which roles", value: "open", tabs: TABS, idPrefix: "demo", onChange: () => {} },
} satisfies Meta<typeof TabBar>;

export default meta;

type Story = StoryObj<typeof meta>;

function Live({ look, band }: { look?: "pills" | "words"; band?: "bar" | "row" }) {
  const [value, setValue] = useState<string>("open");
  return <TabBar label="Which roles" value={value} onChange={setValue} tabs={TABS} idPrefix="demo" look={look} band={band} />;
}

/** Roving tabindex: the tabs take focus, the bar does not. */
export const Pills: Story = { render: () => <Live /> };

/** `words` is the bar that shares its row with something else. */
export const Words: Story = { render: () => <Live look="words" /> };

export const WordsInARow: Story = { render: () => <Live look="words" band="row" /> };

/** A group start sets a run of tabs apart with a thin rule. */
export const Grouped: Story = {
  args: {
    value: "who",
    tabs: [
      { id: "who", label: "Who you are" },
      { id: "what", label: "What you want" },
      { id: "pay", label: "Pay", groupStart: true },
      { id: "places", label: "Places" },
      { id: "summary", label: "Summary", groupStart: true },
    ],
  },
};
