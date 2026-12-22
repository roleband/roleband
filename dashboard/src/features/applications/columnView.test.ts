import { beforeEach, describe, expect, it } from "vitest";
import { readViewChoices } from "../../hooks/viewChoicesRead";
import { fakeViewChoiceServer } from "../../test/viewChoicesServer";
import { hideColumn, readHiddenColumns, showAllColumns } from "./columnView";

/* Hidden columns are one of the person's view choices, saved with their
 * settings: kept in board order, never all of them, and until chosen, or when
 * what was saved no longer fits, the board shows Considering and hides Decided
 * and Closed. */

let server: ReturnType<typeof fakeViewChoiceServer>;

beforeEach(async () => {
  server = fakeViewChoiceServer();
  await readViewChoices();
});

const settle = () => new Promise((done) => setTimeout(done, 0));

describe("hidden columns", () => {
  it("come back in board order, saved with the person's settings", async () => {
    hideColumn("decided", false);
    hideColumn("saved", true);
    expect(readHiddenColumns()).toEqual(["saved", "closed"]);
    await settle();
    expect(server.saved()).toEqual({ "pipeline.board-hidden": ["saved", "closed"] });
  });

  it("drop names the board does not have, and never hide every column", async () => {
    fakeViewChoiceServer({ "pipeline.board-hidden": ["decided", "networking", "nonsense"] });
    await readViewChoices();
    expect(readHiddenColumns()).toEqual(["decided"]);
    for (const id of ["saved", "researching", "applied", "interviewing", "offer"] as const) hideColumn(id, true);
    const six = ["saved", "researching", "applied", "interviewing", "offer", "decided"];
    expect(readHiddenColumns()).toEqual(six);
    hideColumn("closed", true);
    expect(readHiddenColumns(), "the last one shown stays").toEqual(six);
  });

  it("start with Considering shown and Decided and Closed hidden, until the person chooses", () => {
    expect(readHiddenColumns()).toEqual(["decided", "closed"]);
    showAllColumns();
    expect(readHiddenColumns()).toEqual([]);
    hideColumn("decided", true);
    expect(readHiddenColumns()).toEqual(["decided"]);
    // Hiding Considering is still the person's to choose.
    hideColumn("saved", true);
    expect(readHiddenColumns()).toEqual(["saved", "decided"]);
  });

  it("are not saved over the person's own while those cannot be read", async () => {
    server = fakeViewChoiceServer({ "pipeline.board-hidden": ["offer"] });
    server.read.mockRejectedValue(new Error("offline"));
    readHiddenColumns();
    await settle();
    hideColumn("saved", true);
    await settle();
    expect(readHiddenColumns(), "hidden on this page").toEqual(["saved", "decided", "closed"]);
    expect(server.saved()).toEqual({ "pipeline.board-hidden": ["offer"] });
  });

  it("are changed from what the person saved when that is read late", async () => {
    const all = ["researching", "applied", "interviewing", "offer", "decided", "closed"];
    server = fakeViewChoiceServer({ "pipeline.board-hidden": all });
    hideColumn("saved", true);
    await settle();
    expect(readHiddenColumns(), "Considering is the last one shown there").toEqual(all);

    server = fakeViewChoiceServer({ "pipeline.board-hidden": ["offer"] });
    showAllColumns();
    await settle();
    expect(readHiddenColumns()).toEqual([]);
    expect(server.saved()).toEqual({ "pipeline.board-hidden": [] });
  });

  it("hide the starting columns when what was saved is not a list of columns", async () => {
    fakeViewChoiceServer({ "pipeline.board-hidden": { closed: true } });
    await readViewChoices();
    expect(readHiddenColumns()).toEqual(["decided", "closed"]);
  });
});
