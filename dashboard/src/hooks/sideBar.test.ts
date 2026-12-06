import { act, renderHook, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { MENU, type MenuEntry } from "../navigation";
import {
  arrangement,
  defaultArrangement,
  listed,
  listedMenu,
  markNewOpened,
  moveEntry,
  newTagged,
  newUnseen,
  nothingListed,
  useSideBarExpanded,
} from "./sideBar";
import { fakeViewChoiceServer } from "../test/viewChoicesServer";
import { viewChoicesRead } from "./viewChoices";

const entry = (id: string) => MENU.find((one) => one.id === id)!;
const ids = (entries: MenuEntry[]) => entries.map((one) => one.id);

describe("which entries the side bar lists", () => {
  it("lists a new install's menu: the daily work and the foot, no research or upkeep", () => {
    const menu = listedMenu({});
    expect(ids(menu.top)).toEqual(["radar", "top-picks", "pipeline"]);
    expect(ids(menu.foot)).toEqual(["profile", "settings", "theme"]);
  });

  it("follows an entry's default until the person answers, then the answer", () => {
    expect(listed(entry("duplicates"), {})).toBe(false);
    expect(listed(entry("duplicates"), { "sidebar.duplicates": true })).toBe(true);
    expect(listed(entry("insights"), {})).toBe(false);
    expect(listed(entry("companies"), {})).toBe(false);
    expect(listed(entry("insights"), { "sidebar.insights": true })).toBe(true);
    expect(listed(entry("radar"), { "sidebar.radar": false })).toBe(false);
  });

  it("keeps the answers saved before the menu was the person's to arrange", () => {
    const menu = listedMenu({ "sidebar.insights": true, "sidebar.companies": true, "sidebar.duplicates": true });
    expect(ids(menu.top)).toEqual(["radar", "top-picks", "pipeline", "insights", "companies", "duplicates"]);
  });

  it("keeps the default when what is stored is not true or false", () => {
    expect(listed(entry("duplicates"), { "sidebar.duplicates": "yes" })).toBe(false);
    expect(listed(entry("theme"), { "sidebar.theme": null })).toBe(true);
  });

  it("lists nothing but Features only once every entry is off", () => {
    const off = Object.fromEntries(MENU.map((one) => [`sidebar.${one.id}`, false]));
    expect(nothingListed(off)).toBe(true);
    expect(listedMenu(off)).toEqual({ top: [], foot: [] });
    expect(nothingListed({ ...off, "sidebar.theme": true })).toBe(false);
    expect(nothingListed({})).toBe(false);
  });

  it("has no switch for Features: it is not an entry of the catalog", () => {
    expect(MENU.map((one) => one.id)).not.toContain("features");
    expect(MENU.some((one) => one.path === "/features")).toBe(false);
  });
});

describe("the order of the side bar", () => {
  it("is the catalog's in each group until the person moves an entry", () => {
    expect(arrangement({})).toEqual(defaultArrangement());
    expect(defaultArrangement().foot).toEqual(["profile", "settings", "theme"]);
  });

  it("draws a saved order, entries crossing groups included", () => {
    const order = {
      top: ["insights", "radar", "settings", "top-picks", "pipeline", "companies", "duplicates", "notifications"],
      foot: ["theme", "profile"],
    };
    const menu = listedMenu({ "sidebar.order": order, "sidebar.insights": true, "sidebar.companies": true });
    expect(ids(menu.top)).toEqual(["insights", "radar", "settings", "top-picks", "pipeline", "companies"]);
    expect(ids(menu.foot)).toEqual(["theme", "profile"]);
  });

  it("drops an id it does not know, keeps one named twice in its first place, and adds what the order leaves out to its own group", () => {
    const order = { top: ["radar", "features", "settings", "radar"], foot: ["settings", "profile"] };
    const result = arrangement({ "sidebar.order": order });
    expect(result.top).toEqual(["radar", "settings", "top-picks", "pipeline", "insights", "companies", "duplicates", "notifications"]);
    expect(result.foot).toEqual(["profile", "theme"]);
  });

  it("puts an entry a later version adds at the end of its own group", () => {
    const later: MenuEntry = { id: "later", path: "/later", group: "top", shown: true, section: "work" };
    const saved = { "sidebar.order": { top: ["companies", "radar"], foot: ["theme"] } };
    expect(arrangement(saved, [...MENU, later]).top.slice(-1)[0]).toBe("later");
  });

  it("moves an entry within a group, to a group's end, and across groups", () => {
    const start = defaultArrangement();
    expect(moveEntry(start, "insights", "top", "radar").top.slice(0, 2)).toEqual(["insights", "radar"]);
    expect(moveEntry(start, "radar", "top", null).top.slice(-1)[0]).toBe("radar");
    const crossed = moveEntry(start, "settings", "top", "radar");
    expect(crossed.top[0]).toBe("settings");
    expect(crossed.foot).toEqual(["profile", "theme"]);
    // Every entry stands in exactly one place after any move.
    expect([...crossed.top, ...crossed.foot].sort()).toEqual(MENU.map((one) => one.id).sort());
  });
});

describe("the New mark", () => {
  const catalog: MenuEntry[] = [
    ...MENU,
    { id: "fixture", path: "/fixture", group: "top", shown: true, section: "work", isNew: true },
  ];

  it("marks nothing while no entry declares itself new", () => {
    expect(newTagged({})).toEqual(new Set());
    expect(newUnseen({})).toBe(false);
  });

  it("tags a new entry until it is opened, and lights the dot until the Features page is seen", () => {
    expect(newTagged({}, catalog)).toEqual(new Set(["fixture"]));
    expect(newUnseen({}, catalog)).toBe(true);
    expect(newUnseen({ "sidebar.new-seen": ["fixture"] }, catalog)).toBe(false);
    expect(newTagged({ "sidebar.new-seen": ["fixture"] }, catalog)).toEqual(new Set(["fixture"]));
    expect(newTagged({ "sidebar.new-opened": ["fixture"] }, catalog)).toEqual(new Set());
    expect(newUnseen({ "sidebar.new-opened": ["fixture"] }, catalog)).toBe(false);
  });

  it("adds an entry the person met to the saved list, and saves nothing before that list is read", async () => {
    const two: MenuEntry[] = [...catalog, { id: "second", path: "/second", group: "top", shown: true, section: "work", isNew: true }];
    const server = fakeViewChoiceServer({ "sidebar.new-opened": ["fixture"] });
    // Nothing is read yet: a list saved now would hold this entry alone.
    markNewOpened("second", two);
    expect(viewChoicesRead()).toBe(false);
    expect(server.save).not.toHaveBeenCalled();

    await waitFor(() => expect(viewChoicesRead()).toBe(true));
    markNewOpened("second", two);
    await waitFor(() => expect(server.saved()["sidebar.new-opened"]).toEqual(["fixture", "second"]));
    // Met already: nothing more to save.
    markNewOpened("fixture", two);
    expect(server.save).toHaveBeenCalledTimes(1);
  });
});

describe("whether the side bar shows its labels", () => {
  it("starts collapsed, and opens and closes as the person leaves it, saved with the account", async () => {
    const server = fakeViewChoiceServer();
    const { result } = renderHook(() => useSideBarExpanded());
    await waitFor(() => expect(server.read).toHaveBeenCalled());
    expect(result.current[0]).toBe(false);

    act(() => result.current[1]());
    expect(result.current[0]).toBe(true);
    await waitFor(() => expect(server.saved()["sidebar.expanded"]).toBe(true));

    act(() => result.current[1]());
    expect(result.current[0]).toBe(false);
    await waitFor(() => expect(server.saved()["sidebar.expanded"]).toBe(false));
  });

  it("opens expanded on the next visit, in any browser, when the person left it so", async () => {
    fakeViewChoiceServer({ "sidebar.expanded": true });
    const { result } = renderHook(() => useSideBarExpanded());
    await waitFor(() => expect(result.current[0]).toBe(true));
  });

  it("stays collapsed when what is stored is not true or false", async () => {
    const server = fakeViewChoiceServer({ "sidebar.expanded": "yes" });
    const { result } = renderHook(() => useSideBarExpanded());
    await waitFor(() => expect(server.read).toHaveBeenCalled());
    expect(result.current[0]).toBe(false);
  });
});
