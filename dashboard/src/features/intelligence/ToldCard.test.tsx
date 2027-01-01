import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { api, type ToldEverything, type ToldItem } from "../../api";
import { ApiError } from "../../api/transport";
import { date } from "../../copy/format";
import { companyName } from "../../format";
import { useAsyncResource } from "../../hooks/useAsyncResource";
import { toldItemFixture } from "../../test/fixtures";
import { msg } from "../../test/msg";
import { ToastProvider } from "../../ui";
import { ToldCard } from "./ToldCard";

vi.mock("../../api", () => ({
  api: {
    told: vi.fn(),
    correctTold: vi.fn(),
    changeTold: vi.fn(),
    deleteTold: vi.fn(),
    deleteEverythingTold: vi.fn(),
  },
}));

const mocked = vi.mocked(api);

const TEAM = "I managed 12 engineers in two teams at my last job.";
const REMOTE = "I can't relocate before next summer.";
const gone = () => new ApiError("no such entry", 404, "told-not-found");

/** The card as the tab draws it: over its own read of the list. */
function Tab() {
  const told = useAsyncResource((signal) => api.told(signal), []);
  return <ToldCard told={told} />;
}

/** The engine holding `items`, newest first: a correction stands on top under
 *  a new id in the person's name, with the old words behind it. */
function engine(items: ToldItem[]) {
  let held = items;
  const all = (): ToldEverything => ({ items: held });
  const find = (id: number) => {
    const found = held.find((one) => one.id === id);
    if (!found) throw gone();
    return found;
  };
  mocked.told.mockImplementation(async () => all());
  mocked.correctTold.mockImplementation(async (id, words) => {
    const old = find(id);
    const corrected: ToldItem = {
      ...old,
      id: Math.max(...held.map((one) => one.id)) + 100,
      words,
      made_by: "person",
      host: null,
      told_at: "2026-12-30T12:00:00Z",
      told_at_exact: true,
      hidden: false,
      earlier: [{ words: old.words, told_at: old.told_at }, ...old.earlier],
    };
    held = [corrected, ...held.filter((one) => one.id !== id)];
    return all();
  });
  mocked.changeTold.mockImplementation(async (id, change) => {
    const old = find(id);
    const next = { ...old, pinned: change.pinned ?? old.pinned, hidden: change.hidden ?? old.hidden };
    held = held.map((one) => (one.id === id ? next : one));
    return all();
  });
  mocked.deleteTold.mockImplementation(async (id) => {
    find(id);
    held = held.filter((one) => one.id !== id);
    return all();
  });
  mocked.deleteEverythingTold.mockImplementation(async () => {
    const deleted = held.length;
    held = [];
    return { deleted };
  });
  return {
    /** Another window or an assistant takes an entry away meanwhile. */
    lose: (id: number) => { held = held.filter((one) => one.id !== id); },
  };
}

function mount() {
  return render(
    <MemoryRouter>
      <ToastProvider>
        <Tab />
      </ToastProvider>
    </MemoryRouter>,
  );
}

const cardName = () => msg("ai-told-card-title");
async function card() {
  mount();
  return screen.findByRole("region", { name: cardName() });
}

/** The row that holds these words as they stand now. */
const row = (words: string) => screen.getByText(words).closest<HTMLElement>("[data-told]")!;
const inRow = (words: string, name: string) => within(row(words)).getByRole("button", { name });
const notInRow = (words: string, name: string) =>
  expect(within(row(words)).queryByRole("button", { name })).not.toBeInTheDocument();
const correct = () => msg("ai-told-card-correct");
const field = () => screen.getByRole("textbox", { name: msg("ai-told-card-field") });
const save = () => screen.getByRole("button", { name: msg("ai-aim-line-save") });
const cancel = () => msg("ai-aim-line-cancel");

beforeEach(() => vi.resetAllMocks());

describe("ToldCard: what it shows", () => {
  it("draws nothing while nothing is kept", async () => {
    engine([]);
    mount();
    await waitFor(() => expect(mocked.told).toHaveBeenCalled());
    await act(async () => {});
    expect(screen.queryByRole("region", { name: cardName() })).not.toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("names a failed read and lists everything on Try again", async () => {
    engine([toldItemFixture()]);
    mocked.told.mockRejectedValueOnce(new Error("offline"));
    mount();
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(msg("ai-told-card-load-failed"));
    await userEvent.click(within(alert).getByRole("button", { name: msg("common-try-again") }));
    expect(await screen.findByText(TEAM)).toBeInTheDocument();
  });

  it("says when it was said, which assistant kept it and the role it came up on, a link while its posting is there", async () => {
    const said = toldItemFixture();
    engine([said]);
    await card();
    expect(within(row(TEAM)).getByText(date(said.told_at))).toBeInTheDocument();
    expect(row(TEAM)).toHaveTextContent(msg("ai-told-card-by", { by: "claude-code" }));
    expect(row(TEAM)).toHaveTextContent(
      msg("ai-told-card-role", { title: "Engineering Manager, Payments", company: companyName("stripe") }),
    );
    expect(within(row(TEAM)).getByRole("link", { name: "Engineering Manager, Payments" }))
      .toHaveAttribute("href", "/company/stripe/job/41");
  });

  it("claims no day for what was kept without one: only the latest it can be", async () => {
    const said = toldItemFixture({ told_at_exact: false });
    engine([said]);
    await card();
    expect(within(row(TEAM)).getByText(msg("ai-told-card-or-earlier", { date: date(said.told_at) }))).toBeInTheDocument();
    expect(within(row(TEAM)).queryByText(date(said.told_at))).not.toBeInTheDocument();
  });

  it("names the role without a link once its posting is gone, and no role where none came up", async () => {
    engine([
      toldItemFixture({ role: { job_id: null, title: "Staff Engineer", company: "stripe" } }),
      toldItemFixture({ id: 2, words: REMOTE, role: null, made_by: "person", host: null }),
    ]);
    await card();
    expect(row(TEAM)).toHaveTextContent(msg("ai-told-card-role", { title: "Staff Engineer", company: companyName("stripe") }));
    expect(within(row(TEAM)).queryByRole("link")).not.toBeInTheDocument();
    expect(row(REMOTE)).toHaveTextContent(msg("ai-told-card-by", { by: "person" }));
    expect(within(row(REMOTE)).getAllByRole("listitem")).toHaveLength(2);
  });

  it("does not guess which assistant kept a line whose keeper is unknown", async () => {
    engine([toldItemFixture({ host: null })]);
    await card();
    expect(row(TEAM)).toHaveTextContent(msg("ai-told-card-by", { by: "other" }));
  });

  it("shows the first five of a long list, and all of it on request", async () => {
    const items = Array.from({ length: 7 }, (_, i) => toldItemFixture({ id: i + 1, words: `Thing ${i + 1}` }));
    engine(items);
    await card();
    expect(screen.getByText("Thing 5")).toBeInTheDocument();
    expect(screen.queryByText("Thing 6")).not.toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: msg("ai-told-card-show-all", { count: 7 }) }));
    expect(screen.getByText("Thing 7")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: msg("ai-told-card-show-fewer") }));
    expect(screen.queryByText("Thing 6")).not.toBeInTheDocument();
  });

  it("offers no Show all for a list that is whole", async () => {
    engine(Array.from({ length: 5 }, (_, i) => toldItemFixture({ id: i + 1, words: `Thing ${i + 1}` })));
    await card();
    expect(screen.queryByRole("button", { name: msg("ai-told-card-show-all", { count: 5 }) })).not.toBeInTheDocument();
  });
});

describe("ToldCard: pin and give back", () => {
  it("pins for every role and unpins, and the button keeps the keyboard", async () => {
    engine([toldItemFixture()]);
    await card();
    await userEvent.click(inRow(TEAM, msg("ai-told-card-pin")));
    const unpin = await within(row(TEAM)).findByRole("button", { name: msg("ai-told-card-unpin") });
    expect(mocked.changeTold).toHaveBeenLastCalledWith(1, { pinned: true });
    expect(within(row(TEAM)).getByText(msg("ai-told-card-pinned"))).toBeInTheDocument();
    expect(unpin).toHaveFocus();

    await userEvent.keyboard("{Enter}");
    await within(row(TEAM)).findByRole("button", { name: msg("ai-told-card-pin") });
    expect(mocked.changeTold).toHaveBeenLastCalledWith(1, { pinned: false });
    expect(within(row(TEAM)).queryByText(msg("ai-told-card-pinned"))).not.toBeInTheDocument();
  });

  it("marks what an assistant was asked to forget, and Restore gives it back", async () => {
    engine([toldItemFixture({ hidden: true }), toldItemFixture({ id: 2, words: REMOTE })]);
    await card();
    expect(row(TEAM)).toHaveTextContent(msg("ai-told-card-forgotten"));
    expect(row(REMOTE)).not.toHaveTextContent(msg("ai-told-card-forgotten"));
    // A pin or a correction means something only to an assistant that reads it.
    notInRow(TEAM, msg("ai-told-card-pin"));
    notInRow(TEAM, correct());

    await userEvent.click(inRow(TEAM, msg("ai-told-card-restore")));

    await waitFor(() => expect(row(TEAM)).not.toHaveTextContent(msg("ai-told-card-forgotten")));
    expect(mocked.changeTold).toHaveBeenCalledExactlyOnceWith(1, { hidden: false });
    expect(inRow(TEAM, correct())).toBeInTheDocument();
    // Restore is gone from the row, so the row takes the keyboard.
    expect(row(TEAM)).toHaveFocus();
  });

  it("says a change that did not go through and leaves the entry as it was", async () => {
    engine([toldItemFixture()]);
    mocked.changeTold.mockRejectedValue(new Error("refused"));
    const region = await card();
    await userEvent.click(inRow(TEAM, msg("ai-told-card-pin")));
    expect(await within(region).findByRole("alert")).toHaveTextContent(msg("ai-told-card-save-failed"));
    expect(inRow(TEAM, msg("ai-told-card-pin"))).toBeInTheDocument();
  });

  it("drops an entry that is gone from the list, and says so", async () => {
    const kept = engine([toldItemFixture(), toldItemFixture({ id: 2, words: REMOTE })]);
    const region = await card();
    kept.lose(1);
    await userEvent.click(inRow(TEAM, msg("ai-told-card-pin")));
    expect(await within(region).findByRole("alert")).toHaveTextContent(msg("error-told-not-found"));
    await waitFor(() => expect(screen.queryByText(TEAM)).not.toBeInTheDocument());
    expect(screen.getByText(REMOTE)).toBeInTheDocument();
  });

  it("sends changes one at a time, so an answer never lands over a later one", async () => {
    engine([toldItemFixture(), toldItemFixture({ id: 2, words: REMOTE })]);
    const answerAs = mocked.changeTold.getMockImplementation()!;
    let release!: () => void;
    const held = new Promise<void>((resolve) => { release = resolve; });
    mocked.changeTold.mockImplementationOnce(async (id, change) => {
      await held;
      return answerAs(id, change);
    });
    await card();
    await userEvent.click(inRow(TEAM, msg("ai-told-card-pin")));
    await userEvent.click(inRow(REMOTE, msg("ai-told-card-pin")));
    expect(mocked.changeTold).toHaveBeenCalledOnce();

    await act(async () => release());

    await waitFor(() => expect(inRow(REMOTE, msg("ai-told-card-unpin"))).toBeInTheDocument());
    expect(inRow(TEAM, msg("ai-told-card-unpin"))).toBeInTheDocument();
    expect(mocked.changeTold).toHaveBeenCalledTimes(2);
  });
});

describe("ToldCard: a list that could not be read again", () => {
  /** An entry went meanwhile, and the read that follows fails. */
  async function behind() {
    const kept = engine([toldItemFixture(), toldItemFixture({ id: 2, words: REMOTE })]);
    const region = await card();
    kept.lose(1);
    mocked.told.mockRejectedValueOnce(new Error("offline"));
    await userEvent.click(inRow(TEAM, msg("ai-told-card-pin")));
    expect(await within(region).findByRole("status")).toHaveTextContent(msg("shared-refresh-failed"));
    expect(screen.getByText(TEAM)).toBeInTheDocument();
    return region;
  }

  it("says so beside the list it keeps, and Try again reads it", async () => {
    const region = await behind();
    await userEvent.click(within(region).getByRole("button", { name: msg("common-try-again") }));
    await waitFor(() => expect(screen.queryByText(TEAM)).not.toBeInTheDocument());
    expect(screen.getByText(REMOTE)).toBeInTheDocument();
    expect(within(region).queryByRole("status")).not.toBeInTheDocument();
  });

  it("says it no more once a change answered with the whole list", async () => {
    const region = await behind();
    await userEvent.click(inRow(REMOTE, msg("ai-told-card-pin")));
    await waitFor(() => expect(screen.queryByText(TEAM)).not.toBeInTheDocument());
    await waitFor(() => expect(within(region).queryByRole("status")).not.toBeInTheDocument());
  });
});

describe("ToldCard: correct", () => {
  const NEW = "I managed 14 engineers in two teams.";

  async function retype(words: string) {
    await userEvent.click(inRow(TEAM, correct()));
    expect(field()).toHaveFocus();
    expect(field()).toHaveValue(TEAM);
    await userEvent.clear(field());
    if (words) await userEvent.type(field(), words);
  }

  it("shows the new words in the person's name, with the old ones behind a disclosure", async () => {
    engine([toldItemFixture({ id: 2, words: REMOTE }), toldItemFixture()]);
    await card();
    await retype(`  ${NEW} `);
    await userEvent.click(save());

    await screen.findByText(NEW);
    expect(mocked.correctTold).toHaveBeenCalledExactlyOnceWith(1, NEW);
    expect(screen.queryByRole("textbox")).not.toBeInTheDocument();
    expect(row(NEW)).toHaveTextContent(msg("ai-told-card-by", { by: "person" }));
    // It moved to the top of the list, and the keyboard with it.
    expect(row(NEW)).toHaveFocus();

    const earlier = inRow(NEW, msg("ai-told-card-earlier", { count: 1 }));
    expect(earlier).toHaveAttribute("aria-expanded", "false");
    expect(screen.getByText(TEAM)).not.toBeVisible();
    await userEvent.click(earlier);
    expect(earlier).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByText(TEAM)).toBeVisible();
  });

  it.each([
    ["Cancel", () => userEvent.click(screen.getByRole("button", { name: cancel() }))],
    ["Escape", () => userEvent.keyboard("{Escape}")],
  ])("%s leaves the words as they were and sends nothing", async (_, leave) => {
    engine([toldItemFixture()]);
    await card();
    await retype(NEW);
    await leave();
    expect(screen.queryByRole("textbox")).not.toBeInTheDocument();
    expect(screen.getByText(TEAM)).toBeInTheDocument();
    expect(inRow(TEAM, correct())).toHaveFocus();
    expect(mocked.correctTold).not.toHaveBeenCalled();
  });

  it("sends nothing when the words did not change, and cannot save none", async () => {
    engine([toldItemFixture()]);
    await card();
    await userEvent.click(inRow(TEAM, correct()));
    await userEvent.click(save());
    expect(screen.queryByRole("textbox")).not.toBeInTheDocument();

    await retype("");
    expect(save()).toBeDisabled();
    expect(mocked.correctTold).not.toHaveBeenCalled();
  });

  it("marks words past the most it holds instead of cutting them, and takes exactly that many", async () => {
    engine([toldItemFixture()]);
    await card();
    await userEvent.click(inRow(TEAM, correct()));
    await userEvent.clear(field());
    await userEvent.click(field());
    await userEvent.paste("a".repeat(601));
    expect(field()).toHaveAttribute("aria-invalid", "true");
    expect(field()).toHaveValue("a".repeat(601));
    expect(field()).toHaveAccessibleDescription(msg("ai-told-card-too-long", { max: 600 }));
    expect(save()).toBeDisabled();

    await userEvent.keyboard("{Backspace}");
    expect(field()).not.toHaveAttribute("aria-invalid");
    await userEvent.click(save());
    await waitFor(() => expect(mocked.correctTold).toHaveBeenCalledExactlyOnceWith(1, "a".repeat(600)));
  });

  it("keeps what was typed when the save fails", async () => {
    engine([toldItemFixture()]);
    mocked.correctTold.mockRejectedValue(new Error("refused"));
    await card();
    await retype(NEW);
    await userEvent.click(save());
    expect(await screen.findByRole("alert")).toHaveTextContent(msg("ai-told-card-save-failed"));
    expect(field()).toHaveValue(NEW);
    expect(save()).toBeEnabled();
  });

  it("keeps what was typed when the entry is gone, and reads the list again once the form is left", async () => {
    const kept = engine([toldItemFixture(), toldItemFixture({ id: 2, words: REMOTE })]);
    await card();
    await retype(NEW);
    kept.lose(1);
    await userEvent.click(save());
    expect(await screen.findByRole("alert")).toHaveTextContent(msg("error-told-not-found"));
    expect(field()).toHaveValue(NEW);
    expect(mocked.told).toHaveBeenCalledOnce();

    await userEvent.click(screen.getByRole("button", { name: cancel() }));
    await waitFor(() => expect(screen.queryByText(TEAM)).not.toBeInTheDocument());
    expect(screen.getByText(REMOTE)).toBeInTheDocument();
  });
});

describe("ToldCard: correct, in a list that changes meanwhile", () => {
  const NEW = "I managed 14 engineers in two teams.";
  const things = (count: number) => Array.from({ length: count }, (_, i) => toldItemFixture({ id: i + 1, words: `Thing ${i + 1}` }));

  async function typeInto(words: string) {
    await userEvent.click(inRow(words, correct()));
    await userEvent.clear(field());
    await userEvent.type(field(), NEW);
  }

  it("shows the whole list when the words join an entry past the first five, and goes to it", async () => {
    engine(things(7));
    mocked.correctTold.mockResolvedValue({
      items: things(7).slice(1).map((one) => (one.id === 7 ? { ...one, earlier: [{ words: "Thing 1", told_at: one.told_at }] } : one)),
    });
    await card();
    await userEvent.click(inRow("Thing 1", correct()));
    await userEvent.clear(field());
    await userEvent.type(field(), "Thing 7");
    await userEvent.click(save());
    await waitFor(() => expect(row("Thing 7")).toHaveFocus());
    expect(screen.getByRole("button", { name: msg("ai-told-card-show-fewer") })).toHaveAttribute("aria-expanded", "true");
  });

  it("keeps what is being typed when another change answers without the entry", async () => {
    const kept = engine([toldItemFixture(), toldItemFixture({ id: 2, words: REMOTE })]);
    await card();
    await typeInto(TEAM);
    kept.lose(1);
    await userEvent.click(inRow(REMOTE, msg("ai-told-card-pin")));
    await within(row(REMOTE)).findByRole("button", { name: msg("ai-told-card-unpin") });
    expect(field()).toHaveValue(NEW);

    await userEvent.click(save());
    expect(await screen.findByRole("alert")).toHaveTextContent(msg("error-told-not-found"));
    expect(field()).toHaveValue(NEW);

    await userEvent.click(screen.getByRole("button", { name: cancel() }));
    await waitFor(() => expect(screen.queryByRole("textbox")).not.toBeInTheDocument());
    expect(screen.queryByText(TEAM)).not.toBeInTheDocument();
    expect(row(REMOTE)).toHaveFocus();
  });

  it("keeps what is being typed when the list comes back empty", async () => {
    const kept = engine([toldItemFixture(), toldItemFixture({ id: 2, words: REMOTE })]);
    const region = await card();
    await typeInto(TEAM);
    kept.lose(1);
    kept.lose(2);
    await userEvent.click(save());
    expect(await screen.findByRole("alert")).toHaveTextContent(msg("error-told-not-found"));
    await userEvent.click(inRow(REMOTE, msg("ai-told-card-pin")));
    await waitFor(() => expect(screen.queryByText(REMOTE)).not.toBeInTheDocument());
    expect(field()).toHaveValue(NEW);

    await userEvent.click(screen.getByRole("button", { name: cancel() }));
    await waitFor(() => expect(region).not.toBeInTheDocument());
  });

  it("closes the form when the person deletes everything", async () => {
    engine([toldItemFixture(), toldItemFixture({ id: 2, words: REMOTE })]);
    const region = await card();
    await typeInto(TEAM);
    const all = msg("ai-told-card-delete-all");
    await userEvent.click(within(region).getByRole("button", { name: all }));
    await userEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: all }));
    await waitFor(() => expect(region).not.toBeInTheDocument());
  });

  it("keeps what is being typed when the list is made short again", async () => {
    engine(things(7));
    await card();
    await userEvent.click(screen.getByRole("button", { name: msg("ai-told-card-show-all", { count: 7 }) }));
    await typeInto("Thing 7");
    await userEvent.click(screen.getByRole("button", { name: msg("ai-told-card-show-fewer") }));
    expect(screen.queryByText("Thing 6")).not.toBeInTheDocument();
    expect(field()).toHaveValue(NEW);
  });
});

describe("ToldCard: delete", () => {
  const ask = () => screen.getByRole("dialog", { name: msg("ai-told-card-delete-title") });
  const askAll = () => screen.getByRole("dialog", { name: msg("ai-told-card-delete-all-title") });
  const press = (dialog: HTMLElement, name: string) => userEvent.click(within(dialog).getByRole("button", { name }));
  const two = () => engine([toldItemFixture(), toldItemFixture({ id: 2, words: REMOTE })]);

  it("asks first, with the words, and Cancel sends nothing", async () => {
    two();
    await card();
    await userEvent.click(inRow(TEAM, msg("ai-told-card-delete")));
    expect(ask()).toHaveTextContent(TEAM);
    expect(ask()).toHaveTextContent(msg("ai-told-card-delete-note", { earlier: "no" }));

    await press(ask(), cancel());

    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(mocked.deleteTold).not.toHaveBeenCalled();
    expect(row(TEAM)).toBeInTheDocument();
  });

  it("deletes that one alone on the answer, and the next entry takes the keyboard", async () => {
    two();
    await card();
    await userEvent.click(inRow(TEAM, msg("ai-told-card-delete")));
    await press(ask(), msg("ai-told-card-delete"));
    await waitFor(() => expect(screen.queryByText(TEAM)).not.toBeInTheDocument());
    expect(mocked.deleteTold).toHaveBeenCalledExactlyOnceWith(1);
    expect(mocked.deleteEverythingTold).not.toHaveBeenCalled();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(row(REMOTE)).toHaveFocus();
  });

  it("says that earlier wordings go with it", async () => {
    engine([toldItemFixture({ earlier: [{ words: "I managed ten people.", told_at: "2026-12-01T12:00:00Z" }] })]);
    await card();
    await userEvent.click(inRow(TEAM, msg("ai-told-card-delete")));
    expect(ask()).toHaveTextContent(msg("ai-told-card-delete-note", { earlier: "yes" }));
  });

  it("keeps the entry and the question when it fails", async () => {
    two();
    mocked.deleteTold.mockRejectedValue(new Error("refused"));
    const region = await card();
    await userEvent.click(inRow(TEAM, msg("ai-told-card-delete")));
    await press(ask(), msg("ai-told-card-delete"));
    expect(await within(ask()).findByRole("alert")).toHaveTextContent(msg("ai-told-card-delete-failed"));
    expect(within(region).getByText(TEAM)).toBeInTheDocument();
  });

  it("closes the question over an entry that is gone already, and shows what is left", async () => {
    const kept = two();
    const region = await card();
    await userEvent.click(inRow(TEAM, msg("ai-told-card-delete")));
    kept.lose(1);
    await press(ask(), msg("ai-told-card-delete"));
    expect(await within(region).findByRole("alert")).toHaveTextContent(msg("error-told-not-found"));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    await waitFor(() => expect(screen.queryByText(TEAM)).not.toBeInTheDocument());
    expect(row(REMOTE)).toBeInTheDocument();
  });

  it("takes the last entry and the card away together, and says so", async () => {
    engine([toldItemFixture()]);
    const region = await card();
    // One entry has its own Delete; Delete all would say the same thing twice.
    expect(within(region).queryByRole("button", { name: msg("ai-told-card-delete-all") })).not.toBeInTheDocument();
    await userEvent.click(inRow(TEAM, msg("ai-told-card-delete")));
    await press(ask(), msg("ai-told-card-delete"));
    await waitFor(() => expect(region).not.toBeInTheDocument());
    expect(screen.getByText(msg("ai-told-card-deleted"))).toBeInTheDocument();
  });

  it("deletes everything only after its own question", async () => {
    two();
    const region = await card();
    const all = msg("ai-told-card-delete-all");
    await userEvent.click(within(region).getByRole("button", { name: all }));
    expect(askAll()).toHaveTextContent(msg("ai-told-card-delete-all-note"));
    await press(askAll(), cancel());
    expect(mocked.deleteEverythingTold).not.toHaveBeenCalled();
    expect(row(TEAM)).toBeInTheDocument();

    await userEvent.click(within(region).getByRole("button", { name: all }));
    await press(askAll(), all);
    await waitFor(() => expect(region).not.toBeInTheDocument());
    expect(mocked.deleteEverythingTold).toHaveBeenCalledOnce();
    expect(mocked.deleteTold).not.toHaveBeenCalled();
    expect(screen.getByText(msg("ai-told-card-deleted"))).toBeInTheDocument();
  });
});
