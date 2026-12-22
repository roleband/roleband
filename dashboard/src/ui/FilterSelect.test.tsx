import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import { msg } from "../test/msg";
import { FilterSelect, FilterSelectOption } from "./FilterSelect";

const OPTIONS: FilterSelectOption[] = [
  { value: "google", label: "Google", count: 12 },
  { value: "anthropic", label: "Anthropic", count: 7 },
  { value: "netflix", label: "Netflix", count: 3 },
];

function Controlled({
  multiple = true,
  searchable = false,
  initial = [] as string[],
  spy,
}: {
  multiple?: boolean;
  searchable?: boolean;
  initial?: string[];
  spy?: (next: string[]) => void;
}) {
  const [selected, setSelected] = useState<string[]>(initial);
  return (
    <FilterSelect
      label="Company"
      options={OPTIONS}
      selected={selected}
      onChange={(next) => {
        spy?.(next);
        setSelected(next);
      }}
      multiple={multiple}
      searchable={searchable}
    />
  );
}

describe("FilterSelect", () => {
  it("opens a popover listing options with counts", async () => {
    render(<Controlled />);
    const trigger = screen.getByRole("button", { name: "Filter by company" });
    expect(trigger).toHaveAttribute("aria-expanded", "false");

    await userEvent.click(trigger);
    expect(trigger).toHaveAttribute("aria-expanded", "true");
    const listbox = screen.getByRole("listbox", { name: "Company options" });
    expect(listbox).toHaveAttribute("aria-multiselectable", "true");
    expect(screen.getAllByRole("option")).toHaveLength(3);
    expect(screen.getByRole("option", { name: /Google\s*12/ })).toBeInTheDocument();
  });

  it("says how many are selected in its name, as its text shows", () => {
    render(<Controlled initial={["google", "netflix"]} />);
    expect(screen.getByRole("button", { name: msg("shared-filter-select-filter-by-count", { label: "company", count: 2 }) })).toHaveTextContent("Company · 2");
  });

  it("multi-select toggles values without closing and reflects count on the trigger", async () => {
    const spy = vi.fn();
    render(<Controlled spy={spy} />);
    const trigger = screen.getByRole("button", { name: "Filter by company" });
    await userEvent.click(trigger);

    await userEvent.click(screen.getByRole("option", { name: /Google/ }));
    expect(spy).toHaveBeenLastCalledWith(["google"]);
    // Stays open for further picks.
    expect(screen.getByRole("listbox")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("option", { name: /Netflix/ }));
    expect(spy).toHaveBeenLastCalledWith(["google", "netflix"]);
    expect(screen.getByRole("option", { name: /Google/ })).toHaveAttribute(
      "aria-selected",
      "true",
    );
    expect(trigger).toHaveTextContent("Company · 2");

    // Toggling a selected value removes it.
    await userEvent.click(screen.getByRole("option", { name: /Google/ }));
    expect(spy).toHaveBeenLastCalledWith(["netflix"]);
  });

  it("single select replaces the selection and closes the popover", async () => {
    const spy = vi.fn();
    render(<Controlled multiple={false} initial={["google"]} spy={spy} />);
    await userEvent.click(screen.getByRole("button", { name: msg("shared-filter-select-filter-by-count", { label: "company", count: 1 }) }));
    await userEvent.click(screen.getByRole("option", { name: /Anthropic/ }));
    expect(spy).toHaveBeenLastCalledWith(["anthropic"]);
    expect(screen.queryByRole("listbox")).not.toBeInTheDocument();
  });

  it("supports keyboard: arrows move the active option, Enter toggles it", async () => {
    const spy = vi.fn();
    render(<Controlled spy={spy} />);
    await userEvent.click(screen.getByRole("button", { name: "Filter by company" }));
    const listbox = screen.getByRole("listbox");

    fireEvent.keyDown(listbox, { key: "ArrowDown" });
    fireEvent.keyDown(listbox, { key: "ArrowDown" });
    expect(listbox).toHaveAttribute(
      "aria-activedescendant",
      screen.getByRole("option", { name: /Netflix/ }).id,
    );
    fireEvent.keyDown(listbox, { key: "ArrowUp" });
    fireEvent.keyDown(listbox, { key: "Enter" });
    expect(spy).toHaveBeenLastCalledWith(["anthropic"]);
  });

  it("takes the keyboard where focus lands: the list itself, with no option a tab stop", async () => {
    const spy = vi.fn();
    render(<Controlled spy={spy} />);
    await userEvent.click(screen.getByRole("button", { name: "Filter by company" }));
    const listbox = screen.getByRole("listbox");
    expect(listbox).toHaveFocus();
    expect(screen.getAllByRole("option").every((option) => option.tabIndex === -1)).toBe(true);

    await userEvent.keyboard("{ArrowDown}{ArrowDown}");
    expect(listbox).toHaveAttribute("aria-activedescendant", screen.getByRole("option", { name: /Netflix/ }).id);
    await userEvent.keyboard("{Enter}");
    expect(spy).toHaveBeenLastCalledWith(["netflix"]);
  });

  it("with a search box, the box is a combobox naming the active option while the person types", async () => {
    render(<Controlled searchable />);
    await userEvent.click(screen.getByRole("button", { name: "Filter by company" }));
    const combobox = screen.getByRole("combobox");
    const listbox = screen.getByRole("listbox");
    expect(combobox).toHaveFocus();
    expect(combobox).toHaveAttribute("aria-controls", listbox.id);

    await userEvent.keyboard("{ArrowDown}");
    expect(combobox).toHaveAttribute("aria-activedescendant", screen.getByRole("option", { name: /Anthropic/ }).id);
    expect(listbox).not.toHaveAttribute("aria-activedescendant");
    await userEvent.keyboard("net");
    expect(combobox).toHaveAttribute("aria-activedescendant", screen.getByRole("option", { name: /Netflix/ }).id);
  });

  it("search narrows options and shows empty text when nothing matches", async () => {
    render(<Controlled searchable />);
    await userEvent.click(screen.getByRole("button", { name: "Filter by company" }));
    const search = screen.getByRole("combobox", { name: "Search company" });
    await userEvent.type(search, "net");
    expect(screen.getAllByRole("option")).toHaveLength(1);
    expect(screen.getByRole("option", { name: /Netflix/ })).toBeInTheDocument();

    await userEvent.clear(search);
    await userEvent.type(search, "zzz");
    expect(screen.queryAllByRole("option")).toHaveLength(0);
    expect(screen.getByRole("status")).toHaveTextContent(msg("shared-filter-rail-no-options-match"));
  });

  it("draws no list when nothing matches, and its search names none until something does", async () => {
    render(<Controlled searchable />);
    await userEvent.click(screen.getByRole("button", { name: msg("shared-filter-select-filter-by", { label: "company" }) }));
    const search = screen.getByRole("combobox");
    await userEvent.type(search, "zzz");
    // A listbox with no option in it is an accessibility fault.
    expect(screen.queryByRole("listbox")).not.toBeInTheDocument();
    expect(search).toHaveAttribute("aria-expanded", "false");
    expect(search).not.toHaveAttribute("aria-controls");
    expect(search).not.toHaveAttribute("aria-activedescendant");

    await userEvent.clear(search);
    expect(search).toHaveFocus();
    expect(search).toHaveAttribute("aria-expanded", "true");
    expect(search).toHaveAttribute("aria-controls", screen.getByRole("listbox").id);
    expect(search).toHaveAttribute("aria-activedescendant", screen.getByRole("option", { name: /Google/ }).id);
  });

  it("with no options at all, opens on the empty line and keeps the keyboard in the panel", async () => {
    render(<FilterSelect label="Company" options={[]} selected={[]} onChange={() => {}} emptyText="No companies yet." />);
    await userEvent.click(screen.getByRole("button", { name: msg("shared-filter-select-filter-by", { label: "company" }) }));
    expect(screen.getByRole("status")).toHaveTextContent("No companies yet.");
    expect(screen.queryByRole("listbox")).not.toBeInTheDocument();
    expect(screen.getByRole("dialog", { name: msg("shared-filter-select-filter", { label: "Company" }) })).toHaveFocus();
    await userEvent.keyboard("{Escape}");
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
  });

  describe.each([
    { kind: "with a search", searchable: true },
    { kind: "without a search", searchable: false },
  ])("$kind, gives focus back to its button", ({ searchable }) => {
    const openByKeyboard = async () => {
      const trigger = screen.getByRole("button", { name: msg("shared-filter-select-filter-by", { label: "company" }) });
      await userEvent.tab();
      expect(trigger).toHaveFocus();
      await userEvent.keyboard("{Enter}");
      expect(screen.getByRole(searchable ? "combobox" : "listbox")).toHaveFocus();
      return trigger;
    };

    it("on Escape", async () => {
      render(<Controlled searchable={searchable} />);
      const trigger = await openByKeyboard();
      await userEvent.keyboard("{Escape}");
      expect(screen.queryByRole("listbox")).not.toBeInTheDocument();
      expect(trigger).toHaveFocus();
    });

    it("on choosing the one option it takes", async () => {
      const spy = vi.fn();
      render(<Controlled multiple={false} searchable={searchable} spy={spy} />);
      const trigger = await openByKeyboard();
      await userEvent.keyboard("{ArrowDown}{Enter}");
      expect(spy).toHaveBeenLastCalledWith(["anthropic"]);
      expect(screen.queryByRole("listbox")).not.toBeInTheDocument();
      expect(trigger).toHaveFocus();
    });
  });

  it("moves the keyboard to a list whose options arrive while it is open", async () => {
    const picker = (options: FilterSelectOption[]) => (
      <FilterSelect label="Company" options={options} selected={[]} onChange={() => {}} />
    );
    const { rerender } = render(picker([]));
    await userEvent.click(screen.getByRole("button", { name: msg("shared-filter-select-filter-by", { label: "company" }) }));
    rerender(picker(OPTIONS));
    expect(screen.getByRole("listbox")).toHaveFocus();
  });

  it("keeps the keyboard in the panel when its search comes or goes while it is open", async () => {
    const picker = (searchable: boolean) => (
      <FilterSelect label="Company" options={OPTIONS} selected={[]} onChange={() => {}} searchable={searchable} />
    );
    const { rerender } = render(picker(true));
    await userEvent.click(screen.getByRole("button", { name: msg("shared-filter-select-filter-by", { label: "company" }) }));
    rerender(picker(false));
    expect(screen.getByRole("listbox")).toHaveFocus();
    rerender(picker(true));
    expect(screen.getByRole("combobox")).toHaveFocus();
  });

  it("highlights the option under the pointer's first move, and not one that scrolls under a resting pointer", () => {
    render(<Controlled />);
    const trigger = screen.getByRole("button", { name: msg("shared-filter-select-filter-by", { label: "company" }) });
    fireEvent.click(trigger, { detail: 1, clientX: 10, clientY: 10 });
    const listbox = screen.getByRole("listbox");
    const option = (name: RegExp) => screen.getByRole("option", { name });

    fireEvent.mouseMove(option(/Anthropic/), { clientX: 12, clientY: 80 });
    expect(listbox).toHaveAttribute("aria-activedescendant", option(/Anthropic/).id);

    // The same place, now over another option: the list moved, not the pointer.
    fireEvent.mouseEnter(option(/Google/), { clientX: 12, clientY: 80 });
    fireEvent.mouseMove(option(/Google/), { clientX: 12, clientY: 80 });
    expect(listbox).toHaveAttribute("aria-activedescendant", option(/Anthropic/).id);
  });

  it("Clear empties the selection", async () => {
    const spy = vi.fn();
    render(<Controlled initial={["google", "netflix"]} spy={spy} />);
    await userEvent.click(screen.getByRole("button", { name: msg("shared-filter-select-filter-by-count", { label: "company", count: 2 }) }));
    await userEvent.click(screen.getByRole("button", { name: "Clear" }));
    expect(spy).toHaveBeenLastCalledWith([]);
  });

  it("renderOption customizes rows", async () => {
    render(
      <FilterSelect
        label="Level"
        options={OPTIONS}
        selected={[]}
        onChange={() => {}}
        renderOption={(o, isSelected) => (
          <em>
            {o.label}
            {isSelected ? " (on)" : ""}
          </em>
        )}
      />,
    );
    await userEvent.click(screen.getByRole("button", { name: "Filter by level" }));
    expect(screen.getByRole("option", { name: "Google" }).querySelector("em")).not.toBeNull();
  });
});
