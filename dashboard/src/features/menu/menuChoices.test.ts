import { waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { MENU, type MenuEntry } from "../../navigation";
import { defaultArrangement, markNewOpened } from "../../hooks/sideBar";
import { setViewChoice, viewChoicesNow } from "../../hooks/viewChoices";
import { fakeViewChoiceServer } from "../../test/viewChoicesServer";
import { markNewSeen, restoreDefaultMenu } from "./menuChoices";

describe("putting back the default menu", () => {
  it("sets every switch and the order to a new install's, and undoes to what the person had", async () => {
    const mine = {
      "sidebar.radar": false,
      "sidebar.duplicates": true,
      "sidebar.order": { top: ["settings", "radar"], foot: ["theme"] },
    };
    const server = fakeViewChoiceServer(mine);
    await setViewChoice("sidebar.expanded", true);
    await waitFor(() => expect(viewChoicesNow()["sidebar.radar"]).toBe(false));

    const { saved, undo } = await restoreDefaultMenu();
    expect(saved).toBe(true);
    expect(server.saved()["sidebar.radar"]).toBe(true);
    expect(server.saved()["sidebar.duplicates"]).toBe(false);
    expect(server.saved()["sidebar.order"]).toEqual(defaultArrangement());
    // How the side bar opens is not part of the menu.
    expect(server.saved()["sidebar.expanded"]).toBe(true);

    expect(await undo()).toBe(true);
    expect(server.saved()).toMatchObject(mine);
  });
});

describe("the New mark the Features page clears", () => {
  const catalog: MenuEntry[] = [
    ...MENU,
    { id: "fixture", path: "/fixture", group: "top", shown: true, section: "work", isNew: true },
  ];

  it("saves what the person met, and only for an entry that is new", async () => {
    const server = fakeViewChoiceServer({ "sidebar.new-opened": [] });
    await waitFor(() => expect(viewChoicesNow()["sidebar.new-opened"]).toEqual([]));
    markNewOpened("radar", catalog);
    markNewSeen(catalog);
    await waitFor(() => expect(server.saved()["sidebar.new-seen"]).toEqual(["fixture"]));
    expect(server.saved()["sidebar.new-opened"]).toEqual([]);
    markNewOpened("fixture", catalog);
    await waitFor(() => expect(server.saved()["sidebar.new-opened"]).toEqual(["fixture"]));
  });

  it("keeps what was seen before and drops what is not an entry's name", async () => {
    const server = fakeViewChoiceServer({ "sidebar.new-seen": ["earlier", 7] });
    await waitFor(() => expect(viewChoicesNow()["sidebar.new-seen"]).toEqual(["earlier", 7]));
    markNewSeen(catalog);
    await waitFor(() => expect(server.saved()["sidebar.new-seen"]).toEqual(["earlier", "fixture"]));
  });

  it("saves nothing once every new entry has been seen", async () => {
    const server = fakeViewChoiceServer({ "sidebar.new-seen": ["fixture"] });
    await waitFor(() => expect(viewChoicesNow()["sidebar.new-seen"]).toEqual(["fixture"]));
    markNewSeen(catalog);
    expect(server.save).not.toHaveBeenCalled();
  });
});
