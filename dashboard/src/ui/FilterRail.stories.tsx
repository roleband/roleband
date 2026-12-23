import { useState } from "react";
import type { Meta, StoryObj } from "@storybook/react-vite";
import { FacetGroup, FilterCheckRow, FilterDrawer, FilterGroup, FilterRegister, RAIL_QUERY, bySelection, type FacetEntry } from "./FilterRail";
import { Segmented } from "./Segmented";
import { Switch } from "./Switch";

/* The filter register down the side of a screen. Every group rests closed. The
 * app remembers which ones a person left open, per screen, through its API; the
 * workbench has none, so here a group is remembered until the page reloads.
 * Each story opens the group it is about once it has mounted.
 *
 * The rail itself appears at RAIL_QUERY and becomes a sheet below it; the
 * viewport presets in the toolbar cross that width.
 */

/* Past `FacetGroup`'s search threshold, so `Searchable` reaches the state it is
   named for; the short facets below stay short on purpose. */
const COMPANIES: FacetEntry[] = [
  { slug: "northwind", display: "Northwind", count: 42 },
  { slug: "acme", display: "Acme Robotics", count: 18 },
  { slug: "zebra", display: "Zebra Lane", count: 7 },
  { slug: "ustra", display: "Üstra Werke", count: 3 },
  { slug: "meridian", display: "Meridian Freight", count: 3 },
  { slug: "halcyon", display: "Halcyon Data", count: 2 },
  { slug: "pelagic", display: "Pelagic Systems", count: 2 },
  { slug: "tanden", display: "Tanden Mobility", count: 1 },
  { slug: "long", display: "A company whose registered name runs past the rail", count: 1 },
];

const PLACES: FacetEntry[] = [
  { slug: "eu", display: "Europe", count: 60 },
  { slug: "de", display: "Germany", count: 24, depth: 1 },
  { slug: "berlin", display: "Berlin", count: 11, depth: 2 },
  { slug: "es", display: "Spain", count: 9, depth: 1 },
  { slug: "us", display: "United States", count: 31 },
];

const meta = {
  title: "Primitives/FilterRail",
  component: FilterRegister,
  tags: ["autodocs"],
  args: { scope: "workbench", children: null },
  decorators: [(Story) => <div style={{ maxWidth: "280px" }}><Story /></div>],
} satisfies Meta<typeof FilterRegister>;

export default meta;

type Story = StoryObj<typeof meta>;

/** Opens the group a story is about. One already open, remembered from the
 *  last story, is left as it is: another press would close it. */
const opens = (title: string): Story["play"] => async ({ canvas, userEvent }) => {
  const head = canvas.getByRole("button", { name: new RegExp(`^${title}( ·|$)`) });
  if (head.getAttribute("aria-expanded") === "false") await userEvent.click(head);
};

function Register({ foldAfter, searchable }: { foldAfter?: number; searchable?: boolean }) {
  const [companies, setCompanies] = useState<string[]>([]);
  const [places, setPlaces] = useState<string[]>(["de"]);
  const [lens, setLens] = useState("all");
  const [remote, setRemote] = useState(false);
  return (
    <FilterRegister scope="workbench">
      <FilterGroup title="Which roles">
        <Segmented
          label="Which roles"
          value={lens}
          onChange={setLens}
          options={[{ value: "all", label: "All" }, { value: "new", label: "New" }]}
        />
        <Switch checked={remote} onChange={setRemote}>Remote only</Switch>
      </FilterGroup>
      <FacetGroup
        title="Company"
        ariaLabel="Filter by company"
        entries={[...COMPANIES].sort(bySelection(companies))}
        selected={companies}
        onChange={setCompanies}
        searchable={searchable}
        foldAfter={foldAfter}
      />
      <FacetGroup
        title="Place"
        ariaLabel="Filter by place"
        entries={PLACES}
        selected={places}
        onChange={setPlaces}
      />
    </FilterRegister>
  );
}

/** Groups a person can fold, facets with their counts, and a nested place
 *  taxonomy the register only indents. */
export const WholeRegister: Story = { render: () => <Register />, play: opens("Place") };

/** A long facet shows a few rows and offers the rest. */
export const Folded: Story = { render: () => <Register foldAfter={3} />, play: opens("Company") };

/** A facet long enough to need its own search. */
export const Searchable: Story = { render: () => <Register searchable />, play: opens("Company") };

/** A drawer holds filters a screen does not lead with. It rests closed and
 *  wears the count of what is on inside on its head. */
export const Drawer: Story = {
  render: () => (
    <FilterRegister scope="workbench-drawer">
      <FilterDrawer title="More" count={0}>
        <FacetGroup title="Company" ariaLabel="Filter by company" entries={COMPANIES} selected={[]} onChange={() => {}} />
      </FilterDrawer>
      <FilterDrawer title="Applied filters" count={2}>
        <FacetGroup title="Place" ariaLabel="Filter by place" entries={PLACES} selected={["de", "berlin"]} onChange={() => {}} />
      </FilterDrawer>
    </FilterRegister>
  ),
};

/** One value on its own, under the filter that leaves it out: the reader sees
 *  how many roles it has and can keep them. */
export const ValueKeptBesideAFilter: Story = {
  render: function Render() {
    const [kept, setKept] = useState(false);
    return (
      <FilterRegister scope="workbench-kept">
        <FilterGroup title="Base from">
          <FilterCheckRow label="Include unknown base" count={553} checked={kept} onChange={setKept} />
        </FilterGroup>
      </FilterRegister>
    );
  },
};

/** An empty facet says so rather than showing an empty box. */
export const NothingToFilterBy: Story = {
  render: () => (
    <FilterRegister scope="workbench-empty">
      <FacetGroup
        title="Company"
        ariaLabel="Filter by company"
        entries={[]}
        selected={[]}
        onChange={() => {}}
        emptyText="No companies to filter by yet."
      />
    </FilterRegister>
  ),
  play: opens("Company"),
};

/** The width the rail appears at, for whoever is reading this in a frame. */
export const Query: Story = {
  render: () => <p style={{ color: "var(--app-text-muted)", fontFamily: "var(--app-font-mono)" }}>{RAIL_QUERY}</p>,
};
