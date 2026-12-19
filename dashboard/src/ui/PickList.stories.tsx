import { useState } from "react";
import type { Meta, StoryObj } from "@storybook/react-vite";
import { PickList, pickListField } from "./PickList";
import { SearchField } from "./SearchField";

/* One record from many: type to narrow, the arrows move the highlight, Enter
 * or a click chooses. The keyboard never leaves the field. */

const COMPANIES = ["Algolia", "Anthropic", "Artsy", "Ashby", "Bain & Company", "Betterup", "Google", "Lilt", "Microsoft", "Odysseyml"];

const meta = {
  title: "Primitives/PickList",
  component: PickList,
  tags: ["autodocs"],
  args: { id: "story-picklist", label: "Companies", items: COMPANIES, keyOf: (item: unknown) => String(item), active: 0, onActive: () => {}, onPick: () => {}, children: (item: unknown) => String(item) },
  decorators: [(Story) => <div style={{ maxWidth: "420px" }}><Story /></div>],
} satisfies Meta<typeof PickList<unknown>>;

export default meta;

type Story = StoryObj<typeof meta>;

function Live() {
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  const [chosen, setChosen] = useState<string | null>(null);
  const items = COMPANIES.filter((name) => name.toLowerCase().includes(query.toLowerCase()));
  const list = { id: "story-picklist", items, keyOf: (name: string) => name, active: Math.min(active, Math.max(items.length - 1, 0)), onActive: setActive, onPick: setChosen };
  return (
    <div style={{ display: "grid", gap: "var(--app-space-2)" }}>
      <SearchField label="Find a company" placeholder="Search companies" value={query} onChange={(next) => { setQuery(next); setActive(0); }} {...pickListField(list)} />
      <PickList {...list} label="Companies">{(name) => name}</PickList>
      <p style={{ margin: 0, color: "var(--app-text-muted)" }}>{chosen ? `Chosen: ${chosen}` : "Nothing chosen yet"}</p>
    </div>
  );
}

/** Type, arrow and press Enter: the highlighted row is what Enter chooses. */
export const Working: Story = { render: () => <Live /> };

interface Role {
  title: string;
  company: string;
  stage: string;
}

const ROLES: Role[] = [
  { title: "Staff Product Manager, Payments", company: "Stripe", stage: "Applied" },
  { title: "Agentic AI Software Engineering Manager, POps Engineering AI Foundation and Platform Reliability, Search and Recommendations", company: "Google", stage: "Researching" },
  { title: "Director, Engineering, AI Search", company: "Algolia", stage: "Interviewing" },
  { title: "PrincipalProductManagerForwardDeploymentAndCustomerEngineeringWithoutASingleSpace", company: "Betterup", stage: "Offer" },
  { title: "Head of Partnerships, Northern Europe", company: "Anthropic", stage: "Applied" },
  { title: "Product Lead", company: "Beam Up", stage: "Interviewing" },
  { title: "Engineering Manager, Guest and Host", company: "Airbnb", stage: "Researching" },
  { title: "VP, Engineering", company: "Odysseyml", stage: "Considering" },
  { title: "Sales Manager, Gallery Partnerships", company: "Artsy", stage: "Applied" },
  { title: "Director of Delivery, Applied AI", company: "Lilt", stage: "Considering" },
  { title: "Engineering Manager, EU", company: "Ashby", stage: "Applied" },
  { title: "Director, Product Management (Enterprise)", company: "Auctane", stage: "Interviewing" },
  { title: "Principal Product Manager, Commerce AI Platform", company: "Microsoft", stage: "Considering" },
  { title: "Project Manager", company: "ABM UK", stage: "Considering" },
];

const clip = { overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" } as const;

/** A role as quick capture shows it: the title, and under it the company and
 *  the stage, each line ending in an ellipsis inside the row. */
function RoleRow({ role }: { role: Role }) {
  return (
    <span style={{ display: "grid", minWidth: 0, gap: "2px" }}>
      <span style={{ ...clip, color: "var(--app-text)" }}>{role.title}</span>
      <span style={{ ...clip, fontSize: "var(--app-type-meta)" }}>{role.company} · {role.stage}</span>
    </span>
  );
}

/** Roles in a box shorter than the list, as the window's body holds them:
 *  the box scrolls, and the highlight is kept in view as the arrows move it. */
function Roles({ query: start = "", active: first = 0 }: { query?: string; active?: number }) {
  const [query, setQuery] = useState(start);
  const [active, setActive] = useState(first);
  const items = ROLES.filter((role) => `${role.title} ${role.company}`.toLowerCase().includes(query.toLowerCase()));
  const list = { id: "story-roles", items, keyOf: (role: Role) => role.title, active: Math.min(active, Math.max(items.length - 1, 0)), onActive: setActive, onPick: () => {} };
  return (
    <div style={{ display: "grid", gap: "var(--app-space-2)" }}>
      <SearchField label="Find a role" placeholder="Search company or title…" value={query} onChange={(next) => { setQuery(next); setActive(0); }} {...pickListField(list)} />
      <div style={{ height: "300px", overflowY: "auto" }}>
        {items.length > 0
          ? <PickList {...list} label="Matching roles">{(role) => <RoleRow role={role} />}</PickList>
          : <p style={{ margin: 0, color: "var(--app-text-muted)" }}>No role matches that.</p>}
      </div>
    </div>
  );
}

/** Two lines a row, and titles far longer than the list, one with no space
 *  to break at: each ends in an ellipsis inside its row, and nothing scrolls
 *  sideways. */
export const LongTitles: Story = { render: () => <Roles active={1} /> };

/** More rows than the box holds: arrow down past the bottom and the
 *  highlight scrolls into view. */
export const MoreThanFit: Story = { render: () => <Roles /> };

/** The highlight on the last row, scrolled into view on arrival. */
export const LastHighlighted: Story = { render: () => <Roles active={ROLES.length - 1} /> };

/** Nothing matches what was typed: the list gives way to a line that says so,
 *  and Enter chooses nothing. */
export const NoMatches: Story = { render: () => <Roles query="zzzz" /> };
