import { useCallback, useState } from "react";
import type { Meta, StoryObj } from "@storybook/react-vite";
import { Icon } from "./Icon";
import { PickLayer, PickList, pickListField, pickMatches } from "./PickList";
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

interface Place {
  slug: string;
  name: string;
  where: string;
}

const PLACES: Place[] = [
  { slug: "san_francisco", name: "San Francisco", where: "California, United States" },
  { slug: "san_jose", name: "San Jose", where: "California, United States" },
  { slug: "san_diego", name: "San Diego", where: "California, United States" },
  { slug: "santiago", name: "Santiago", where: "Chile" },
  { slug: "sao_paulo", name: "São Paulo", where: "Brazil" },
  { slug: "santa_clara", name: "Santa Clara", where: "California, United States" },
  { slug: "san_mateo", name: "San Mateo", where: "California, United States" },
  { slug: "santander", name: "Santander", where: "Cantabria, Spain" },
  { slug: "long", name: "Llanfairpwllgwyngyllgogerychwyrndrobwllllantysiliogogogochwithoutasinglespace", where: "Isle of Anglesey, Wales, United Kingdom" },
  { slug: "busan", name: "Busan", where: "South Korea" },
];

const where = { marginLeft: "auto", color: "var(--app-text-faint)", fontSize: "var(--app-type-meta)", ...clip } as const;

/** A search whose matches open in a layer under the field, over what is below
 *  it, as Profile > Location and the Top picks window show places. A place
 *  already added stays in the list, said so on its right, and the arrows pass
 *  over it. */
function Layer({ added = [] as string[] }) {
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  const [shut, setShut] = useState(false);
  const [field, setField] = useState<HTMLElement | null>(null);
  const fieldRef = useCallback((input: HTMLInputElement | null) => setField(input?.parentElement ?? null), []);
  const [bases, setBases] = useState(added);
  const found = pickMatches(PLACES, query, (place) => place.name);
  const open = query.trim() !== "" && !shut;
  const list = {
    id: "story-layer",
    items: found,
    keyOf: (place: Place) => place.slug,
    active,
    onActive: setActive,
    onPick: (place: Place) => {
      setBases([...bases, place.slug]);
      setQuery("");
      setActive(0);
    },
    reasonOf: (place: Place) => (bases.includes(place.slug) ? <><Icon name="check" size={12} />Added</> : null),
    open,
    onOpen: () => setShut(false),
  };
  return (
    <div style={{ display: "grid", gap: "var(--app-space-2)" }}>
      <SearchField
        ref={fieldRef}
        label="Search places"
        placeholder="Search places"
        value={query}
        onChange={(next) => { setQuery(next); setActive(0); setShut(false); }}
        autoComplete="off"
        {...pickListField(list)}
      />
      <p style={{ margin: 0, color: "var(--app-text-muted)" }}>
        {bases.length ? `Bases: ${bases.map((slug) => PLACES.find((p) => p.slug === slug)?.name).join(", ")}` : "No bases yet"}
      </p>
      <PickLayer open={open} onClose={() => setShut(true)} field={field} label="Places">
        {found.length === 0
          ? <p className="ui-picklist-none" role="status">Nothing called that. Try a city or a country.</p>
          : (
            <PickList {...list} label="Places">
              {(place) => (
                <>
                  <span style={{ ...clip, color: "var(--app-text)" }}>{place.name}</span>
                  {!bases.includes(place.slug) && <>{" "}<span style={where}>{place.where}</span></>}
                </>
              )}
            </PickList>
          )}
      </PickLayer>
    </div>
  );
}

/** Types once the story has mounted, as a person does, which opens the layer. */
const types = (words: string): Story["play"] => ({ canvas, userEvent }) =>
  userEvent.type(canvas.getByRole("combobox"), words);

/** The layer open on more matches than six rows hold: it scrolls, with its
 *  scrollbar in sight, and the text below stays where it was. One name runs
 *  far past the row with no space to break at. */
export const InALayer: Story = { render: () => <Layer />, play: types("a") };

/** Places already added stay in the list, dimmed, with "Added" on their
 *  right: the first highlight lands on the first place that can be chosen. */
export const AlreadyAdded: Story = { render: () => <Layer added={["san_francisco", "san_jose"]} />, play: types("san") };

/** A no-match search in the layer: one plain line, no rows. */
export const LayerNoMatches: Story = {
  render: () => <Layer />,
  play: types("Llanfairpwllgwyngyllgogerychwyrndrobwllllantysiliogogogochzzz"),
};

interface Company {
  key: string;
  name: string;
  ticker: string | null;
  group: string | null;
}

const ALL = ["Airbnb", "Algolia", "Amazon", "Anthropic", "Databricks", "Google", "Meta", "Microsoft", "Netflix", "OpenAI", "Stripe",
  "TheCompanyWithAVeryLongNameAndNoSpaceAnywhereInItAtAll"];
const TICKERS: Record<string, string> = { Airbnb: "ABNB", Amazon: "AMZN", Google: "GOOGL", Meta: "META", Microsoft: "MSFT", Netflix: "NFLX" };
const ANOTHER: Company = { key: "another", name: "Another company", ticker: null, group: null };

/** Companies as the offer step lists them: with nothing typed, the ones with
 *  roles on the Radar first and then every one A to Z, each under its heading;
 *  typed, one flat list. "Another company" stays pinned under the list. */
function Companies({ query: start = "" }: { query?: string }) {
  const [query, setQuery] = useState(start);
  const [active, setActive] = useState(0);
  const row = (name: string, group: string | null, prefix = ""): Company =>
    ({ key: `${prefix}${name}`, name, ticker: TICKERS[name] ?? null, group });
  const items = query.trim()
    ? pickMatches(ALL, query, (name) => name).map((name) => row(name, null))
    : [...["Anthropic", "Google"].map((name) => row(name, "With roles on your Radar", "radar:")), ...ALL.map((name) => row(name, "All companies"))];
  const list = { id: "story-companies", items, pinned: ANOTHER, keyOf: (c: Company) => c.key, active, onActive: setActive, onPick: () => {} };
  return (
    <div style={{ display: "grid", gap: "var(--app-space-2)" }}>
      <SearchField label="Search companies" placeholder="Search companies" value={query} onChange={(next) => { setQuery(next); setActive(0); }} {...pickListField(list)} />
      <div style={{ height: "300px", display: "grid" }}>
        <PickList {...list} label="Companies" groupOf={(c) => c.group} empty="No company by that name.">
          {(c) => (
            <>
              <span style={{ ...clip, color: "var(--app-text)" }}>{c.name}</span>
              {c === ANOTHER
                ? <>{" "}<span style={where}>not on this list</span></>
                : c.ticker && <>{" "}<span style={where}>{c.ticker}</span></>}
            </>
          )}
        </PickList>
      </div>
    </div>
  );
}

/** Group headings over the rows, which the arrows never stop on, and a row
 *  pinned under the scrolling list as the arrows' last stop. */
export const GroupsAndPinned: Story = { render: () => <Companies /> };

/** Typed, one flat list; the pinned row stays. */
export const PinnedWhileTyping: Story = { render: () => <Companies query="a" /> };

/** Nothing matches: a line that says so, and the pinned row still under it. */
export const PinnedWithNoMatches: Story = { render: () => <Companies query="zzzz" /> };
