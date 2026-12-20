import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { StrictMode, useState } from "react";
import { MemoryRouter, useLocation, useNavigationType } from "react-router-dom";
import { beforeAll, describe, expect, it, vi } from "vitest";
import { activate } from "../copy/activate";
import { msg } from "../test/msg";
import { Overlay } from "../ui/Overlay";
import { ToastProvider } from "../ui/Toast";
import { CommandPalette } from "./CommandPalette";

const mocks = vi.hoisted(() => ({
  setSearch: vi.fn(),
  clearCompare: vi.fn(),
  setCompare: vi.fn(),
  openCompare: vi.fn(),
  compareIds: new Set<number>(),
}));

vi.mock("../context/MissionState", () => ({
  useMissionActions: () => ({ setSearch: mocks.setSearch }),
}));
vi.mock("../context/JobWorkspace", () => ({
  useJobWorkspace: () => ({ compareIds: mocks.compareIds }),
  useJobActions: () => ({
    clearCompare: mocks.clearCompare,
    setCompare: mocks.setCompare,
    openCompare: mocks.openCompare,
  }),
}));

function Location() {
  const { pathname, search, state } = useLocation();
  const action = useNavigationType();
  return (
    <>
      <div data-testid="action">{action}</div>
      <div data-testid="pathname">{pathname}</div>
      <div data-testid="search">{search}</div>
      <div data-testid="state">{JSON.stringify(state)}</div>
    </>
  );
}

function renderPalette({ compareIds = [] as number[], at = "/" as string | { pathname: string; search?: string; state?: unknown } } = {}) {
  mocks.setSearch.mockClear();
  mocks.clearCompare.mockClear();
  mocks.setCompare.mockClear();
  mocks.compareIds = new Set(compareIds);
  const onClose = vi.fn();
  const onShowShortcuts = vi.fn();
  const onCapture = vi.fn();
  const tree = (open: boolean) => (
    <MemoryRouter initialEntries={[at]}>
      <ToastProvider>
        <CommandPalette
          open={open}
          onClose={onClose}
          theme="dark"
          onToggleTheme={vi.fn()}
          onShowShortcuts={onShowShortcuts}
          onCapture={onCapture}
        />
      </ToastProvider>
      <Location />
    </MemoryRouter>
  );
  const { rerender } = render(tree(true));
  return {
    onClose,
    onShowShortcuts,
    onCapture,
    input: () => screen.getByLabelText("Command query"),
    type: (value: string) => fireEvent.change(screen.getByLabelText("Command query"), { target: { value } }),
    pathname: () => screen.getByTestId("pathname").textContent,
    search: () => screen.getByTestId("search").textContent,
    state: () => JSON.parse(screen.getByTestId("state").textContent || "null"),
    action: () => screen.getByTestId("action").textContent,
    selected: () => screen.getByRole("option", { selected: true }).textContent,
    reopen: () => {
      rerender(tree(false));
      rerender(tree(true));
    },
  };
}

// jsdom implements no layout, so the list's keep-the-row-visible effect has no
// scrollIntoView to call.
beforeAll(() => {
  Element.prototype.scrollIntoView = vi.fn();
});

// Keys are handled on the window (the palette is modal, not focus-dependent).
const press = (key: string) => fireEvent.keyDown(window, { key });
/** An Insights tab's command, as the palette names it. */
const INSIGHTS_TABS = {
  overview: msg("shell-tab-insights-overview"),
  hiring: msg("shell-tab-insights-hiring"),
  pace: msg("shell-tab-insights-pace"),
};
const insights = (tab: keyof typeof INSIGHTS_TABS) =>
  msg("shell-palette-subtab", { section: msg("shell-nav-insights"), tab: INSIGHTS_TABS[tab] });

describe("CommandPalette", () => {
  it("leads with the Capture group, highlighted on its first act, before any place to go", () => {
    renderPalette({ at: "/statistics/overview" });

    const options = screen.getAllByRole("option").map((option) => option.textContent);
    expect(options.slice(0, 3)).toEqual([
      msg("shell-palette-capture-step"), msg("shell-palette-capture-comment"), msg("shell-palette-capture-save"),
    ]);
    expect(screen.getByRole("option", { selected: true })).toHaveTextContent(msg("shell-palette-capture-step"));
    const captions = [...document.querySelectorAll(".palette-section")].map((caption) => caption.textContent);
    expect(captions[0]).toBe(msg("shell-palette-capture"));
    expect(captions[1]).toBe(msg("shell-palette-navigate"));
  });

  it("typing a command's name and Enter runs the command, never a role search", () => {
    const p = renderPalette({ at: "/pipeline/board" });

    p.type("comm");
    expect(p.selected()).toBe(msg("shell-palette-capture-comment"));
    expect(screen.getAllByRole("option")[1]).toHaveTextContent(msg("shell-palette-search", { query: "comm" }));
    press("Enter");

    expect(p.onCapture).toHaveBeenCalledExactlyOnceWith("comment");
    expect(p.onClose).toHaveBeenCalledTimes(1);
    expect(p.pathname()).toBe("/pipeline/board");
    expect(p.search()).toBe("");
    expect(mocks.setSearch).not.toHaveBeenCalled();
  });

  it("the Enter that ends an input method's composition runs nothing, as WebKit sends it too", () => {
    const p = renderPalette({ at: "/statistics/overview" });

    p.type("comm");
    fireEvent.keyDown(window, { key: "Enter", isComposing: true });
    // WebKit's form of the same Enter: not composing by its flag, key code 229.
    fireEvent.keyDown(window, { key: "Enter", keyCode: 229 });
    expect(p.onCapture).not.toHaveBeenCalled();
    expect(p.onClose).not.toHaveBeenCalled();

    press("Enter");
    expect(p.onCapture).toHaveBeenCalledExactlyOnceWith("comment");
  });

  it("a whole command name typed out runs that command on Enter", () => {
    const p = renderPalette({ at: "/statistics/overview" });

    p.type(msg("shell-palette-capture-step"));
    press("Enter");

    expect(p.onCapture).toHaveBeenCalledExactlyOnceWith("step");
    expect(p.pathname()).toBe("/statistics/overview");
  });

  it("text that names no command still searches first", () => {
    const p = renderPalette();

    p.type("stripe");
    expect(p.selected()).toBe(msg("shell-palette-search", { query: "stripe" }));
    press("Enter");

    expect(mocks.setSearch).toHaveBeenCalledWith("stripe");
    expect(p.onCapture).not.toHaveBeenCalled();
  });

  it("a match inside a word does not outrank the search: only the start of a word names a command", () => {
    const p = renderPalette();

    p.type("ace");
    const options = screen.getAllByRole("option").map((option) => option.textContent);
    expect(options[0]).toBe(msg("shell-palette-search", { query: "ace" }));
    expect(options).toContain(insights("pace"));
  });

  it("in a language written without spaces, a word inside the name still names the command", async () => {
    await activate("zh-Hans");
    try {
      const p = renderPalette();
      const type = (value: string) => fireEvent.change(screen.getByRole("combobox"), { target: { value } });
      // 添加评论 is two words, 添加 and 评论; 加评 starts neither.
      type("评论");
      expect(p.selected()).toBe("添加评论");
      type("加评");
      expect(screen.getAllByRole("option")[0]).not.toHaveTextContent("添加评论");
    } finally {
      await activate("en");
    }
  });

  it("returns focus to the opener across repeated development ref mounts", () => {
    function Harness() {
      const [open, setOpen] = useState(false);
      return <>
        <button onClick={() => setOpen(true)}>Open commands</button>
        <CommandPalette open={open} onClose={() => setOpen(false)} theme="dark" onToggleTheme={() => {}} />
      </>;
    }
    render(<StrictMode><MemoryRouter><ToastProvider><Harness /></ToastProvider></MemoryRouter></StrictMode>);
    const opener = screen.getByRole("button", { name: "Open commands" });
    for (let count = 0; count < 2; count++) {
      opener.focus();
      fireEvent.click(opener);
      expect(screen.getByRole("combobox", { name: "Command query" })).toHaveFocus();
      press("Escape");
      expect(opener).toHaveFocus();
    }
  });

  it("arrow-down then enter runs the highlighted destination", () => {
    const p = renderPalette();

    // "ace" names no command (it sits inside a word), so the role search
    // leads and the destination is the next row.
    p.type("ace");
    press("ArrowDown");
    press("Enter");

    expect(p.pathname()).toBe("/statistics/velocity");
    expect(mocks.setSearch).not.toHaveBeenCalled();
    expect(p.onClose).toHaveBeenCalledTimes(1);
  });

  it("opens Duplicates and Notifications, which a new side bar does not list, and the Features page", () => {
    for (const [query, path] of [["Duplicates", "/review"], ["Notifications", "/notifications"], ["Features", "/features"]]) {
      const p = renderPalette();
      p.type(query);
      press("Enter");
      expect(p.pathname()).toBe(path);
      cleanup();
    }
  });

  // A keystroke whose state commit lands AFTER the arrow key must not move the
  // selection: an INDEX into a re-derived list would snap back to 0, and Enter
  // would run the search command -- navigating to "/" instead of the row the
  // user can see highlighted.
  it("keeps the highlighted command when a keystroke commits after the arrow key", () => {
    const p = renderPalette();

    p.type("ac");
    press("ArrowDown");
    expect(p.selected()).toContain("Insights: Pace");

    // The last character's commit arrives late, re-deriving the list under the
    // existing selection: "ace" still names no command, so the search stays
    // first and the highlight stays where it was.
    p.type("ace");
    expect(p.selected()).toContain("Insights: Pace");

    press("Enter");
    expect(p.pathname()).toBe("/statistics/velocity");
    expect(mocks.setSearch).not.toHaveBeenCalled();
  });

  it("keeps arrowing from the visible highlight after a late commit", () => {
    const p = renderPalette();

    p.type("Insight");
    press("ArrowDown");
    expect(p.selected()).toBe(insights("overview"));

    p.type("Insights");
    press("ArrowDown");
    expect(p.selected()).toBe(insights("hiring"));
    press("ArrowUp");
    expect(p.selected()).toBe(insights("overview"));

    press("Enter");
    expect(p.pathname()).toBe("/statistics/overview");
  });

  it("falls back to the first result when the newest query drops the selection", () => {
    const p = renderPalette();

    p.type("ac");
    press("ArrowDown");
    expect(p.selected()).toContain("Insights: Pace");

    // A query that stops matching the selected command: the highlight moves
    // to the top result, and Enter still runs what is highlighted.
    p.type("Overlap");
    expect(p.selected()).toContain("Search roles for");

    press("Enter");
    expect(mocks.setSearch).toHaveBeenCalledWith("Overlap");
    expect(p.pathname()).toBe("/");
  });

  it("free text searches the screen the reader is on: in the Pipeline, its own search, never Radar's", () => {
    const board = renderPalette({ at: "/pipeline/board" });
    board.type("stripe & co");
    press("Enter");
    expect(board.pathname()).toBe("/pipeline/board");
    expect(new URLSearchParams(board.search() ?? "").get("q")).toBe("stripe & co");
    expect(mocks.setSearch).not.toHaveBeenCalled();
  });

  it("on Up next the search stays on Up next, which has its own search box", () => {
    const upNext = renderPalette({ at: "/pipeline/up-next" });
    upNext.type("stripe");
    press("Enter");
    expect(upNext.pathname()).toBe("/pipeline/up-next");
    expect(upNext.search()).toBe("?q=stripe");
    expect(mocks.setSearch).not.toHaveBeenCalled();
  });

  it("a search that stays on its tab keeps the tab's other filters and the other tabs' notes", () => {
    const left = { pipelineTabsLeft: { board: "only=overdue" } };
    const upNext = renderPalette({ at: { pathname: "/pipeline/up-next", search: "?only=due_week&show=highlight&q=old", state: left } });
    upNext.type("stripe");
    press("Enter");
    const params = new URLSearchParams(upNext.search() ?? "");
    expect(upNext.pathname()).toBe("/pipeline/up-next");
    expect([params.get("q"), params.get("only"), params.get("show")]).toEqual(["stripe", "due_week", "highlight"]);
    expect(upNext.state()).toEqual(left);
    expect(upNext.action(), "a filter change is not a destination").toBe("REPLACE");
  });

  it("a search that leaves an application's page for the List takes none of the page's address", () => {
    const page = renderPalette({ at: { pathname: "/pipeline/202", search: "?from=board", state: { pipelineTabsLeft: { board: "q=x" } } } });
    page.type("stripe");
    press("Enter");
    expect(page.pathname()).toBe("/pipeline/list");
    expect(page.search()).toBe("?q=stripe");
    expect(page.state()).toBeNull();
    expect(page.action(), "leaving the page is a step Back undoes").toBe("PUSH");
  });

  it("from an application's page the search opens the Pipeline's List", () => {
    const page = renderPalette({ at: "/pipeline/202" });
    page.type("stripe");
    press("Enter");
    expect(page.pathname()).toBe("/pipeline/list");
    expect(page.search()).toBe("?q=stripe");
    expect(mocks.setSearch).not.toHaveBeenCalled();
  });

  it("reopening resets the query and the selection", () => {
    const p = renderPalette();

    p.type("ace");
    press("ArrowDown");
    expect(p.selected()).toContain("Insights: Pace");

    p.reopen();
    expect(p.input()).toHaveValue("");
    expect(p.selected()).toBe(msg("shell-palette-capture-step"));
  });

  /* Arrowing scrolls the list under a pointer that rests on it. The browser
     reports each row arriving under it as the pointer entering that row, at
     the same coordinates: only a pointer that actually moved may take the
     highlight, or Enter runs the row under the mouse instead of the one the
     keyboard reached. */
  it("a row scrolled under a resting pointer does not take the highlight", () => {
    const p = renderPalette();
    const row = (name: string) => screen.getByRole("option", { name });

    // Opened under a resting pointer: the first report only places it.
    fireEvent.mouseEnter(row("Pipeline"));
    fireEvent.mouseMove(row("Pipeline"), { clientX: 300, clientY: 200 });
    expect(p.selected()).toBe(msg("shell-palette-capture-step"));

    // A real move takes the highlight.
    fireEvent.mouseMove(row("Profile"), { clientX: 300, clientY: 240 });
    expect(p.selected()).toBe("Profile");

    press("ArrowDown");
    press("ArrowDown");
    expect(p.selected()).toBe("Profile: Your experience");

    // The list scrolls; another row arrives under the still pointer.
    fireEvent.mouseEnter(row("Insights"));
    fireEvent.mouseMove(row("Insights"), { clientX: 300, clientY: 240 });
    expect(p.selected()).toBe("Profile: Your experience");

    press("Enter");
    expect(p.pathname()).toBe("/profile/experience");
  });

  /* The palette opens over a cover, whose own Escape steps back. The press is
     the palette's alone: both listen at the window, and one press must not
     close the palette AND step the screen under it back. */
  it("takes Escape from the cover it was opened over, and leaves the next press to the cover", () => {
    const stepBack = vi.fn();
    const onClose = vi.fn();
    const tree = (open: boolean) => (
      <MemoryRouter initialEntries={["/compare"]}>
        <ToastProvider>
          <Overlay isOpen onClose={stepBack} label="Comparison" layer="cover" scrim={false} closeOnScrim={false}>
            <button>Back</button>
          </Overlay>
          <CommandPalette open={open} onClose={onClose} theme="dark" onToggleTheme={vi.fn()} />
        </ToastProvider>
      </MemoryRouter>
    );
    const { rerender } = render(tree(false));
    rerender(tree(true)); // opened over the cover, as Cmd-K does

    press("Escape");
    expect(onClose).toHaveBeenCalledTimes(1);
    expect(stepBack).not.toHaveBeenCalled();

    rerender(tree(false)); // the shell closes it on that call
    press("Escape");
    expect(stepBack).toHaveBeenCalledTimes(1);
  });

  /* This command runs the comparison's own Clear, which captures the set and
     offers Undo, never the bare clear. Undo must restore
     the set that was CLEARED — captured at the moment of clearing — not
     whatever the selection holds when the toast is pressed. */
  it("clears the comparison with a way back, and Undo restores exactly what it cleared", () => {
    const p = renderPalette({ compareIds: [701, 702] });

    p.type("clear");
    expect(p.selected()).toContain("Clear compare selection (2)");
    press("Enter");

    expect(mocks.clearCompare).toHaveBeenCalledTimes(1);
    expect(screen.getByText("Cleared 2 roles from compare")).toBeInTheDocument();
    mocks.compareIds = new Set([999]); // the selection moves on before Undo
    fireEvent.click(screen.getByRole("button", { name: "Undo" }));
    expect(mocks.setCompare).toHaveBeenCalledWith([701, 702]);
  });

  it("says one cleared role in the singular", () => {
    const p = renderPalette({ compareIds: [701] });
    p.type("clear");
    press("Enter");
    // The count picks the plural form: never "1 roles".
    expect(screen.getByText("Cleared 1 role from compare")).toBeInTheDocument();
  });

  it("offers the keyboard shortcuts by name, and hands the sheet to the shell", () => {
    const p = renderPalette();

    p.type("keyboard");
    expect(p.selected()).toContain("Keyboard shortcuts");
    press("Enter");

    expect(p.onShowShortcuts).toHaveBeenCalledTimes(1);
    expect(p.onClose).toHaveBeenCalledTimes(1);
  });
});
