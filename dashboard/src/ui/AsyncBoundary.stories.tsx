import type { Meta, StoryObj } from "@storybook/react-vite";
import { AsyncBoundary } from "./AsyncBoundary";
import { Card, CardRow } from "./Card";
import { RowSkeleton } from "./RowSkeleton";

/* The four answers a screen gives about data it asked for: still coming,
 * failed, arrived empty, arrived. A screen renders one component and this
 * decides which, so the states cannot be spelled differently on two screens.
 *
 * Every line is handed in whole from the catalog: the boundary never builds a
 * sentence out of a noun.
 */

type Role = { id: number; title: string };

const ROLES: Role[] = [
  { id: 1, title: "Staff Software Engineer, Payments" },
  { id: 2, title: "Senior Platform Engineer" },
  { id: 3, title: "Principal Engineer, Infrastructure" },
];

const resource = (over: Partial<{ data: Role[] | null; error: Error | null; loading: boolean; refreshError: Error | null }>) => ({
  data: null,
  error: null,
  loading: false,
  retry: () => {},
  ...over,
});

const list = (roles: Role[]) => (
  <Card title="Saved roles">
    {roles.map((role) => <CardRow key={role.id} title={role.title} />)}
  </Card>
);

const meta = {
  title: "Primitives/AsyncBoundary",
  component: AsyncBoundary,
  tags: ["autodocs"],
  args: {
    resource: resource({ data: ROLES }),
    loading: "Loading your saved roles…",
    failed: "Couldn't load your saved roles",
    children: list,
  },
  decorators: [(Story) => <div style={{ maxWidth: "560px" }}><Story /></div>],
} satisfies Meta<typeof AsyncBoundary<Role[]>>;

export default meta;

type Story = StoryObj<typeof meta>;

export const Ready: Story = {};

export const Loading: Story = { args: { resource: resource({ loading: true }) } };

/** A failure with the way out. */
export const Failed: Story = {
  args: { resource: resource({ error: new Error("Network request failed") }) },
};

/** Arrived, and empty: a different answer from "failed", and it needs its
 *  own words. */
export const Empty: Story = {
  args: {
    resource: resource({ data: [] }),
    isEmpty: (roles) => (roles as Role[]).length === 0,
    emptyTitle: "No saved roles yet",
  },
};

/** A background refresh failed while the rows on screen are still good: the
 *  screen keeps its rows and says so above them. Quiet, never silent. */
export const RefreshFailed: Story = {
  args: {
    resource: resource({ data: ROLES, refreshError: new Error("Timed out") }),
    refreshFailed: "Couldn't refresh your saved roles. Showing the last result.",
  },
};

/** A skeleton in place of the spinner line, for a list whose shape is known:
 *  `RowSkeleton` is the shape the boundary's slot is built for. */
export const WithSkeleton: Story = {
  args: {
    resource: resource({ loading: true }),
    skeleton: (
      <Card title="Saved roles">
        <RowSkeleton rows={3} cells={2} />
      </Card>
    ),
  },
};
