import { beforeEach, describe, expect, it } from "vitest";
import { readViewChoices } from "../../hooks/viewChoicesRead";
import { fakeViewChoiceServer } from "../../test/viewChoicesServer";
import { readHiddenColumns, writeHiddenColumns } from "./columnView";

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
    writeHiddenColumns(["closed", "saved"]);
    expect(readHiddenColumns()).toEqual(["saved", "closed"]);
    await settle();
    expect(server.saved()).toEqual({ "pipeline.board-hidden": ["saved", "closed"] });
  });

  it("drop names the board does not have, and never hide every column", async () => {
    fakeViewChoiceServer({ "pipeline.board-hidden": ["decided", "networking", "nonsense"] });
    await readViewChoices();
    expect(readHiddenColumns()).toEqual(["decided"]);
    writeHiddenColumns(["saved", "researching", "applied", "interviewing", "offer", "decided", "closed"]);
    expect(readHiddenColumns()).toEqual([]);
  });

  it("start with Considering shown and Decided and Closed hidden, until the person chooses", () => {
    expect(readHiddenColumns()).toEqual(["decided", "closed"]);
    writeHiddenColumns([]);
    expect(readHiddenColumns()).toEqual([]);
    writeHiddenColumns(["decided"]);
    expect(readHiddenColumns()).toEqual(["decided"]);
    // Hiding Considering is still the person's to choose.
    writeHiddenColumns(["saved"]);
    expect(readHiddenColumns()).toEqual(["saved"]);
  });

  it("are not saved over the person's own while those cannot be read", async () => {
    server = fakeViewChoiceServer({ "pipeline.board-hidden": ["offer"] });
    server.read.mockRejectedValue(new Error("offline"));
    readHiddenColumns();
    await settle();
    writeHiddenColumns(["saved", "decided", "closed"]);
    await settle();
    expect(readHiddenColumns(), "hidden on this page").toEqual(["saved", "decided", "closed"]);
    expect(server.saved()).toEqual({ "pipeline.board-hidden": ["offer"] });
  });

  it("hide the starting columns when what was saved is not a list of columns", async () => {
    fakeViewChoiceServer({ "pipeline.board-hidden": { closed: true } });
    await readViewChoices();
    expect(readHiddenColumns()).toEqual(["decided", "closed"]);
  });
});
