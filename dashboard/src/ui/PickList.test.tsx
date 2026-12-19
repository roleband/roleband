import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { beforeAll, describe, expect, it, vi } from "vitest";
import { PickList, pickListField } from "./PickList";

/* One record from many, the palette's way: the keyboard stays in the field,
 * the arrows move one highlighted row and stop at either end, Enter or a
 * click chooses, and a row is not a tab stop. */

beforeAll(() => {
  Element.prototype.scrollIntoView = vi.fn();
});

function Harness({ names, onPick }: { names: string[]; onPick: (name: string) => void }) {
  const [active, setActive] = useState(0);
  const list = { id: "names", items: names, keyOf: (name: string) => name, active, onActive: setActive, onPick };
  return (
    <>
      <input aria-label="Find" {...pickListField(list)} />
      <PickList {...list} label="Names">{(name) => name}</PickList>
      <button>After</button>
    </>
  );
}

describe("PickList", () => {
  it("moves the highlight with the arrows, stopping at the ends, and Enter chooses it", async () => {
    const user = userEvent.setup();
    const onPick = vi.fn();
    render(<Harness names={["Ada", "Ben", "Cy"]} onPick={onPick} />);
    const field = screen.getByRole("combobox", { name: "Find" });
    await user.click(field);

    await user.keyboard("{ArrowUp}");
    expect(screen.getByRole("option", { selected: true })).toHaveTextContent("Ada");
    await user.keyboard("{ArrowDown}{ArrowDown}{ArrowDown}{ArrowDown}");
    const cy = screen.getByRole("option", { selected: true });
    expect(cy).toHaveTextContent("Cy");
    expect(field).toHaveAttribute("aria-activedescendant", cy.id);
    expect(field).toHaveFocus();
    await user.keyboard("{Enter}");

    expect(onPick).toHaveBeenCalledExactlyOnceWith("Cy");
  });

  it("the field names the list only while the list is drawn", () => {
    const { rerender } = render(<Harness names={["Ada"]} onPick={vi.fn()} />);
    const field = screen.getByRole("combobox", { name: "Find" });
    expect(field).toHaveAttribute("aria-controls", "names");
    expect(field).toHaveAttribute("aria-expanded", "true");

    rerender(<Harness names={[]} onPick={vi.fn()} />);
    expect(document.getElementById("names")).toBeNull();
    expect(field).not.toHaveAttribute("aria-controls");
    expect(field).toHaveAttribute("aria-expanded", "false");
  });

  it("brings the highlighted row into view when the rows change under it, not only when it moves", () => {
    const reveal = vi.mocked(Element.prototype.scrollIntoView);
    const { rerender } = render(<Harness names={["Ada", "Ben", "Cy"]} onPick={vi.fn()} />);
    reveal.mockClear();

    // New results that keep Ada first: the highlight stays on Ada, wherever
    // a scroll left the list.
    rerender(<Harness names={["Ada", "Cy"]} onPick={vi.fn()} />);
    expect(reveal).toHaveBeenCalledTimes(1);
    expect(reveal.mock.contexts[0]).toHaveTextContent("Ada");

    reveal.mockClear();
    rerender(<Harness names={["Ada", "Cy"]} onPick={vi.fn()} />);
    expect(reveal).not.toHaveBeenCalled();
  });

  it("with no rows, Enter in the field chooses nothing and submits nothing", async () => {
    const user = userEvent.setup();
    const onPick = vi.fn();
    const submitted = vi.fn((event: Event) => event.preventDefault());
    render(<form onSubmit={(event) => submitted(event.nativeEvent)}><Harness names={[]} onPick={onPick} /></form>);

    await user.type(screen.getByRole("combobox", { name: "Find" }), "zz{Enter}");

    expect(onPick).not.toHaveBeenCalled();
    expect(submitted).not.toHaveBeenCalled();
  });

  it("a click chooses, and Tab leaves the list rather than walking its rows", async () => {
    const user = userEvent.setup();
    const onPick = vi.fn();
    render(<Harness names={["Ada", "Ben"]} onPick={onPick} />);

    await user.click(screen.getByRole("option", { name: "Ben" }));
    expect(onPick).toHaveBeenCalledExactlyOnceWith("Ben");
    await user.click(screen.getByRole("combobox", { name: "Find" }));
    await user.tab();
    expect(screen.getByRole("button", { name: "After" })).toHaveFocus();
  });

  it("a row takes the highlight only when the pointer moves over it, not when it scrolls under a resting one", () => {
    render(<Harness names={["Ada", "Ben", "Cy"]} onPick={vi.fn()} />);
    const row = (name: string) => screen.getByRole("option", { name });

    fireEvent.mouseMove(row("Ben"), { clientX: 10, clientY: 40 });
    expect(screen.getByRole("option", { selected: true })).toHaveTextContent("Ada");
    fireEvent.mouseMove(row("Cy"), { clientX: 10, clientY: 40 });
    expect(screen.getByRole("option", { selected: true })).toHaveTextContent("Ada");
    fireEvent.mouseMove(row("Cy"), { clientX: 10, clientY: 60 });
    expect(screen.getByRole("option", { selected: true })).toHaveTextContent("Cy");
  });
});
