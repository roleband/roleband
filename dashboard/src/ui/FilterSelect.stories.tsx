import { useState } from "react";
import type { Meta, StoryObj } from "@storybook/react-vite";
import { FilterSelect } from "./FilterSelect";
import { Icon } from "./Icon";

const COMPANIES = [
  { value: "northwind", label: "Northwind", count: 42 },
  { value: "acme", label: "Acme Robotics", count: 18 },
  { value: "zebra", label: "Zebra Lane", count: 7 },
  { value: "ustra", label: "Üstra Werke", count: 3 },
  { value: "very-long", label: "A company whose registered name runs past the trigger", count: 1 },
];

const meta = {
  title: "Primitives/FilterSelect",
  component: FilterSelect,
  tags: ["autodocs"],
  args: { label: "Company", options: COMPANIES, selected: [], onChange: () => {} },
} satisfies Meta<typeof FilterSelect>;

export default meta;

type Story = StoryObj<typeof meta>;

function Live({ multiple, searchable }: { multiple?: boolean; searchable?: boolean }) {
  const [selected, setSelected] = useState<string[]>([]);
  return (
    <FilterSelect
      label="Company"
      options={COMPANIES}
      selected={selected}
      onChange={setSelected}
      multiple={multiple}
      searchable={searchable}
      icon={<Icon name="building" size={14} />}
    />
  );
}

/** Several at once, with the facet counts. */
export const Multiple: Story = { render: () => <Live /> };

/** One at a time. */
export const Single: Story = { render: () => <Live multiple={false} /> };

/** With a search, where focus starts in the field and the arrows still walk
 *  the list. */
export const Searchable: Story = { render: () => <Live searchable /> };

/** Nothing matches: the empty line, not an empty panel. */
export const NoOptions: Story = {
  args: { options: [], emptyText: "No companies to filter by yet." },
};
