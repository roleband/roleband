import { act, fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { beforeAll, describe, expect, it, vi } from "vitest";
import { msg } from "../test/msg";
import { Dialog } from "./Dialog";
import { PickLayer, PickList, pickListField, pickMatches } from "./PickList";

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

  it("the Enter that ends an input method's composition chooses nothing, in WebKit's form too", async () => {
    const user = userEvent.setup();
    const onPick = vi.fn();
    render(<Harness names={["Ada", "Ben"]} onPick={onPick} />);
    const field = screen.getByRole("combobox", { name: "Find" });
    await user.click(field);
    await user.keyboard("{ArrowDown}");

    fireEvent.keyDown(field, { key: "Enter", isComposing: true });
    fireEvent.keyDown(field, { key: "Enter", keyCode: 229 });
    expect(onPick).not.toHaveBeenCalled();
    fireEvent.keyDown(field, { key: "Enter" });
    expect(onPick).toHaveBeenCalledOnce();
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
    act(() => screen.getByRole("combobox", { name: "Find" }).focus());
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

  it("never scrolls the page while the keyboard is not in its field", () => {
    const reveal = vi.mocked(Element.prototype.scrollIntoView);
    reveal.mockClear();
    const { rerender } = render(<Harness names={["Ada", "Ben", "Cy"]} onPick={vi.fn()} />);
    rerender(<Harness names={["Ben", "Cy"]} onPick={vi.fn()} />);
    expect(reveal).not.toHaveBeenCalled();
  });

  it("scrolls its own rows to the highlight, down and up, while the keyboard is not in its field", () => {
    // jsdom lays nothing out: a 100px box over 40px rows, moved by its scroll.
    const rect = (top: number, height: number) => new DOMRect(0, top, 200, height);
    const spy = vi.spyOn(Element.prototype, "getBoundingClientRect").mockImplementation(function (this: Element) {
      const box = this.closest(".ui-picklist-rows");
      if (!box || box === this) return rect(300, 100);
      const at = [...box.querySelectorAll('[role="option"]')].indexOf(this);
      return rect(300 + at * 40 - box.scrollTop, 40);
    });
    try {
      const names = ["Ada", "Ben", "Cy", "Di", "Eve"];
      const list = { id: "names", items: names, keyOf: (name: string) => name, onActive: vi.fn(), onPick: vi.fn(), label: "Names" };
      const { rerender } = render(<PickList {...list} active={4}>{(name) => name}</PickList>);
      const rows = screen.getByRole("listbox").querySelector(".ui-picklist-rows")!;
      expect(rows.scrollTop).toBe(100);
      // Already whole in the box: it stays.
      rerender(<PickList {...list} active={3}>{(name) => name}</PickList>);
      expect(rows.scrollTop).toBe(100);
      rerender(<PickList {...list} active={1}>{(name) => name}</PickList>);
      expect(rows.scrollTop).toBe(40);
    } finally {
      spy.mockRestore();
    }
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

  it("passes over a row that cannot be chosen, and neither Enter nor a click chooses it", async () => {
    const user = userEvent.setup();
    const onPick = vi.fn();
    render(<Rich names={["Ada", "Ben", "Cy"]} added={["Ada", "Cy"]} onPick={onPick} />);
    const field = screen.getByRole("combobox", { name: "Find" });
    await user.click(field);

    // The row's name is what it shows, the reason a word of its own.
    const ada = screen.getByRole("option", { name: "Ada Added" });
    expect(ada).toHaveAttribute("aria-disabled", "true");
    expect(ada).not.toHaveAttribute("aria-label");
    // The first highlight lands on the first row that can be chosen.
    expect(screen.getByRole("option", { selected: true })).toHaveTextContent("Ben");
    await user.keyboard("{ArrowUp}");
    expect(screen.getByRole("option", { selected: true })).toHaveTextContent("Ben");
    await user.keyboard("{ArrowDown}");
    expect(screen.getByRole("option", { selected: true })).toHaveTextContent("Ben");

    await user.click(ada);
    await user.click(screen.getByRole("option", { name: "Cy Added" }));
    expect(onPick).not.toHaveBeenCalled();
    await user.keyboard("{Enter}");
    expect(onPick).toHaveBeenCalledExactlyOnceWith("Ben");
  });

  it("with every row taken, Enter chooses nothing", async () => {
    const user = userEvent.setup();
    const onPick = vi.fn();
    render(<Rich names={["Ada", "Ben"]} added={["Ada", "Ben"]} onPick={onPick} />);
    const field = screen.getByRole("combobox", { name: "Find" });

    await user.type(field, "{ArrowDown}{Enter}");

    expect(field).not.toHaveAttribute("aria-activedescendant");
    expect(screen.queryByRole("option", { selected: true })).toBeNull();
    expect(onPick).not.toHaveBeenCalled();
  });

  it("puts rows under their group's heading, which the arrows never stop on", async () => {
    const user = userEvent.setup();
    render(<Rich names={["Ada", "Ben", "Cy"]} groups={{ Ada: "Near", Ben: "Far", Cy: "Far" }} onPick={vi.fn()} />);
    await user.click(screen.getByRole("combobox", { name: "Find" }));

    const near = screen.getByRole("group", { name: "Near" });
    const far = screen.getByRole("group", { name: "Far" });
    expect(within(near).getAllByRole("option").map((o) => o.textContent)).toEqual(["Ada"]);
    expect(within(far).getAllByRole("option").map((o) => o.textContent)).toEqual(["Ben", "Cy"]);
    await user.keyboard("{ArrowDown}");
    expect(screen.getByRole("option", { selected: true })).toHaveTextContent("Ben");
    expect(screen.getAllByRole("option")).toHaveLength(3);
  });

  it("keeps the pinned row under the list as the last stop, and draws it with the empty line when nothing matches", async () => {
    const user = userEvent.setup();
    const onPick = vi.fn();
    const { rerender } = render(<Rich names={["Ada", "Ben"]} pinned="Someone else" onPick={onPick} />);
    const field = screen.getByRole("combobox", { name: "Find" });
    await user.click(field);

    await user.keyboard("{ArrowDown}{ArrowDown}{ArrowDown}{ArrowDown}");
    expect(screen.getByRole("option", { selected: true })).toHaveTextContent("Someone else");
    expect(screen.getAllByRole("option").slice(-1)[0]).toHaveTextContent("Someone else");

    rerender(<Rich names={[]} pinned="Someone else" onPick={onPick} />);
    expect(screen.getByText("No one by that name.")).toBeInTheDocument();
    expect(screen.getAllByRole("option").map((o) => o.textContent)).toEqual(["Someone else"]);
    expect(field).toHaveAttribute("aria-expanded", "true");
    await user.keyboard("{Enter}");
    expect(onPick).toHaveBeenCalledExactlyOnceWith("Someone else");
  });

  it("in a layer, the first Escape closes the layer and leaves the window around it open", async () => {
    const user = userEvent.setup();
    const closed = vi.fn();
    render(<Layered names={["Ada", "Ben"]} onWindowClose={closed} />);
    const field = screen.getByRole("combobox", { name: "Find" });
    await user.type(field, "a");
    expect(screen.getByRole("listbox", { name: "Names" })).toBeInTheDocument();

    await user.keyboard("{Escape}");
    expect(screen.queryByRole("listbox")).toBeNull();
    expect(field).toHaveAttribute("aria-expanded", "false");
    expect(closed).not.toHaveBeenCalled();
    expect(field).toHaveFocus();
    expect(field).toHaveValue("a");

    // With the layer closed, Enter chooses nothing; the arrows open it again.
    await user.keyboard("{Enter}");
    expect(screen.queryByText("Chose Ada")).toBeNull();
    await user.keyboard("{ArrowDown}");
    expect(screen.getByRole("listbox", { name: "Names" })).toBeInTheDocument();

    await user.keyboard("{Escape}{Escape}");
    expect(closed).toHaveBeenCalledTimes(1);
  });

  it("in a layer, a press outside the field and the list closes it, and a press on a row chooses", async () => {
    const user = userEvent.setup();
    render(<Layered names={["Ada", "Bea"]} onWindowClose={vi.fn()} />);
    const field = screen.getByRole("combobox", { name: "Find" });
    await user.type(field, "a");

    await user.click(screen.getByRole("option", { name: "Bea" }));
    expect(screen.getByText("Chose Bea")).toBeInTheDocument();
    await user.type(field, "a");
    expect(screen.getByRole("listbox", { name: "Names" })).toBeInTheDocument();
    await user.click(screen.getByText("Elsewhere"));
    expect(screen.queryByRole("listbox")).toBeNull();
  });

  it("in a layer inside a window, a press outside the window closes the layer and leaves the window open, as Escape does", async () => {
    const user = userEvent.setup();
    const closed = vi.fn();
    render(<Layered names={["Ada", "Bea"]} onWindowClose={closed} />);
    const field = screen.getByRole("combobox", { name: "Find" });
    await user.type(field, "a");
    const scrim = screen.getByRole("button", { name: msg("ui-close-label", { label: "Window" }) });

    await user.click(scrim);
    expect(screen.queryByRole("listbox")).toBeNull();
    expect(closed).not.toHaveBeenCalled();
    // With the layer shut, the same press closes the window.
    await user.click(scrim);
    expect(closed).toHaveBeenCalledTimes(1);
  });

  it("in a layer inside a window, a press on another control in the window closes the layer and still acts", async () => {
    const user = userEvent.setup();
    const acted = vi.fn();
    render(<Layered names={["Ada", "Bea"]} onWindowClose={vi.fn()} onAct={acted} />);
    await user.type(screen.getByRole("combobox", { name: "Find" }), "a");

    await user.click(screen.getByRole("button", { name: "Act" }));
    expect(screen.queryByRole("listbox")).toBeNull();
    expect(acted).toHaveBeenCalledTimes(1);
  });
});

describe("pickMatches", () => {
  const name = (s: string) => s;

  it("puts names that begin with the words before names that hold them, each in its own order", () => {
    expect(pickMatches(["United States", "Seattle", "Austin", "Sweden", "Oslo"], "s", name))
      .toEqual(["Seattle", "Sweden", "United States", "Austin", "Oslo"]);
  });

  it("matches without regard to case or the spaces around the words, and nothing typed matches nothing", () => {
    expect(pickMatches(["Sweden", "swiss"], "  SW ", name)).toEqual(["Sweden", "swiss"]);
    expect(pickMatches(["Sweden"], "   ", name)).toEqual([]);
    expect(pickMatches(["Sweden"], "Swedenland", name)).toEqual([]);
  });
});

/** A list with every kind of row: some taken, some under group headings, one
 *  pinned under the rest. */
function Rich({ names, added = [], groups, pinned, onPick }: {
  names: string[];
  added?: string[];
  groups?: Record<string, string>;
  pinned?: string;
  onPick: (name: string) => void;
}) {
  const [active, setActive] = useState(0);
  const list = {
    id: "rich",
    items: names,
    keyOf: (name: string) => name,
    active,
    onActive: setActive,
    onPick,
    pinned,
    reasonOf: (name: string) => (added.includes(name) ? "Added" : null),
  };
  return (
    <>
      <input aria-label="Find" {...pickListField(list)} />
      <PickList
        {...list}
        label="Names"
        groupOf={groups && ((name) => groups[name] ?? null)}
        empty="No one by that name."
      >
        {(name) => name}
      </PickList>
    </>
  );
}

/** A search in a window whose matches open in a layer under the field. */
function Layered({ names, onWindowClose, onAct }: { names: string[]; onWindowClose: () => void; onAct?: () => void }) {
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  const [shut, setShut] = useState(false);
  const [chose, setChose] = useState<string | null>(null);
  const [field, setField] = useState<HTMLElement | null>(null);
  const found = pickMatches(names, query, (name) => name);
  const open = query !== "" && !shut;
  const list = {
    id: "layered",
    items: found,
    keyOf: (name: string) => name,
    active,
    onActive: setActive,
    onPick: (name: string) => {
      setChose(name);
      setQuery("");
    },
    open,
    onOpen: () => setShut(false),
  };
  return (
    <Dialog isOpen onClose={onWindowClose} label="Window">
      <span ref={setField}>
        <input
          aria-label="Find"
          value={query}
          onChange={(event) => {
            setQuery(event.target.value);
            setShut(false);
          }}
          {...pickListField(list)}
        />
      </span>
      <p>Elsewhere</p>
      <button type="button" onClick={onAct}>Act</button>
      {chose && <p>Chose {chose}</p>}
      <PickLayer open={open} onClose={() => setShut(true)} field={field} label="Names">
        <PickList {...list} label="Names">{(name) => name}</PickList>
      </PickLayer>
    </Dialog>
  );
}
