import { useState } from "react";
import type { Meta, StoryObj } from "@storybook/react-vite";
import { FilterSelect } from "./FilterSelect";
import { Icon } from "./Icon";

/* A button that opens a list to choose from. Each story arrives with its list
 * open: the button is pressed once the story has mounted. */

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
  play: ({ canvas, userEvent }) => userEvent.click(canvas.getByRole("button")),
} satisfies Meta<typeof FilterSelect>;

export default meta;

type Story = StoryObj<typeof meta>;

function Live({ multiple, searchable, initial = [] }: { multiple?: boolean; searchable?: boolean; initial?: string[] }) {
  const [selected, setSelected] = useState<string[]>(initial);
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

/** Several at once, with the facet counts. The button counts what is chosen,
 *  in its text and in its spoken name. */
export const Multiple: Story = { render: () => <Live initial={["northwind", "zebra"]} /> };

/** One at a time. */
export const Single: Story = { render: () => <Live multiple={false} /> };

/** With a search, where focus starts in the field and the arrows still walk
 *  the list. */
export const Searchable: Story = { render: () => <Live searchable /> };

/** Nothing to choose from: the empty line, not an empty panel. A search that
 *  matches nothing shows the same line in the list's place. */
export const NoOptions: Story = {
  args: { options: [], emptyText: "No companies to filter by yet." },
};
