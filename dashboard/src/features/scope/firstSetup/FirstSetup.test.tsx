import { act, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import type { AgentAccessState, FirstSetupState, ScopeCatalog } from "../../../api";
import { ASSISTANT_SETUP_PATH, DOORS_PATH } from "../../../routing/setupMode";
import { agentAccessFixture, agentAppFixture, firstSetupStateFixture, scopeCatalogFixture } from "../../../test/fixtures";
import { msg } from "../../../test/msg";
import { ToastProvider } from "../../../ui";
import { keepSetupStash, readSetupStash, forgetSetupStash } from "../setupStash";
import { AssistantSetup, SETUP_POLL_MS, SetupDoors } from "./FirstSetup";
import { ROLE_QUESTIONS } from "../walk/walkModel";
import { ANSWERS, FIELD_DOTS, linePosition, thinnedDots, type Answer } from "./setupView";

const firstSetupState = vi.fn<() => Promise<FirstSetupState>>();
const agentAccess = vi.fn<() => Promise<AgentAccessState>>();
const setAgentAccess = vi.fn<(access: { enabled: boolean; allow_writes?: boolean }) => Promise<AgentAccessState>>();
const patchAgentAccess = vi.fn<(choices: { groups?: Record<string, string> }) => Promise<AgentAccessState>>();
const scopeCatalog = vi.fn<(cities?: readonly string[]) => Promise<ScopeCatalog>>();
vi.mock("../../../api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../../../api")>()),
  api: {
    firstSetupState: () => firstSetupState(),
    agentAccess: () => agentAccess(),
    setAgentAccess: (access: { enabled: boolean; allow_writes?: boolean }) => setAgentAccess(access),
    patchAgentAccess: (choices: { groups?: Record<string, string> }) => patchAgentAccess(choices),
    scopeCatalog: (cities?: readonly string[]) => scopeCatalog(cities),
    companyDirectoryStatus: () => Promise.resolve({ size: 12_480, following: false }),
  },
}));

/** Access on with writes, and Claude Code connected unless said otherwise. */
function access(overrides: Partial<AgentAccessState> = {}, connected = true): AgentAccessState {
  return {
    ...agentAccessFixture,
    enabled: true,
    allow_writes: true,
    apps: [
      agentAppFixture("claude-code", connected ? "connected" : null),
      agentAppFixture("codex"),
      agentAppFixture("other"),
    ],
    ...overrides,
  };
}

const catalog = scopeCatalogFixture({
  categories: [{ slug: "engineering", groups: [{ slug: "engineering_management" }, { slug: "software_engineering" }] }] as never,
  domains: [{ slug: "fintech" }, { slug: "health" }] as never,
});

/** Where the router is, and the history state it carries. */
function Where() {
  const location = useLocation();
  return <output data-testid="where" data-state={JSON.stringify(location.state ?? null)}>{location.pathname + location.search}</output>;
}

function renderAt(path: string) {
  return render(
    <ToastProvider>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path={DOORS_PATH} element={<SetupDoors />} />
          <Route path={ASSISTANT_SETUP_PATH} element={<AssistantSetup />} />
          <Route path="*" element={<Where />} />
        </Routes>
      </MemoryRouter>
    </ToastProvider>,
  );
}

const where = () => screen.getByTestId("where");
const settle = () => act(async () => {});
const DECIDING: Answer[] = ["track", "level", "places"];

beforeEach(() => {
  forgetSetupStash();
  firstSetupState.mockReset().mockResolvedValue(firstSetupStateFixture());
  agentAccess.mockReset().mockResolvedValue(access());
  setAgentAccess.mockReset().mockImplementation((choice) => Promise.resolve(access({ enabled: choice.enabled, allow_writes: choice.allow_writes ?? false })));
  patchAgentAccess.mockReset().mockResolvedValue(access());
  scopeCatalog.mockReset().mockResolvedValue(catalog);
});

describe("the two doors", () => {
  const door = (name: string) => screen.getByRole("button", { name });

  it("offers both ways at equal weight, each with its line and its time", async () => {
    renderAt(DOORS_PATH);
    await settle();
    expect(screen.getByRole("heading", { level: 2, name: msg("profile-setup-title") })).toBeVisible();
    expect(screen.getByText(msg("profile-setup-doors-line"))).toBeVisible();
    const assistant = door(msg("profile-setup-door-assistant"));
    const hand = door(msg("profile-setup-door-hand"));
    expect(assistant).toHaveAccessibleDescription(`${msg("profile-setup-door-assistant-line")} ${msg("profile-setup-door-assistant-time")}`);
    expect(hand).toHaveAccessibleDescription(`${msg("profile-setup-door-hand-line")} ${msg("profile-setup-door-hand-time")}`);
    // The assistant comes first.
    const order = screen.getAllByRole("button").filter((button) => button.classList.contains("setup-door-go"));
    expect(order).toEqual([assistant, hand]);
    // Nothing on the page asks for a CV.
    expect(document.body.textContent).not.toMatch(/\bCV\b/);
  });

  it("keeps the assistant door open and says what it needs when no assistant is found", async () => {
    firstSetupState.mockResolvedValue(firstSetupStateFixture([], { found: [] }));
    renderAt(DOORS_PATH);
    await settle();
    const assistant = door(msg("profile-setup-door-assistant"));
    expect(assistant).toHaveAccessibleDescription(`${msg("profile-setup-door-assistant-line")} ${msg("profile-setup-door-assistant-needs")}`);
    expect(assistant.closest(".setup-door")).toHaveClass("is-off");
    expect(assistant).toBeEnabled();
    await userEvent.click(assistant);
    await settle();
    expect(await screen.findByRole("heading", { level: 2, name: msg("profile-setup-assistant-headline") })).toBeVisible();
  });

  it("says on both doors what an assistant saved once setup is under way", async () => {
    firstSetupState.mockResolvedValue(firstSetupStateFixture(DECIDING, { minutes: 30, host: "codex" }));
    renderAt(DOORS_PATH);
    await settle();
    expect(door(msg("profile-setup-door-assistant"))).toHaveAccessibleDescription(
      `${msg("profile-setup-door-assistant-saved", { host: "codex", count: 3, n: "3" })} ${msg("profile-setup-door-assistant-progress", { saved: "3", total: "7" })}`,
    );
    expect(door(msg("profile-setup-door-hand"))).toHaveAccessibleDescription(
      `${msg("profile-setup-door-hand-saved", { count: 3, n: "3" })} ${msg("profile-setup-door-hand-left", { count: 4, n: "4" })}`,
    );
  });

  it("lets assistant apps connect and make the setup's changes when the assistant door is chosen", async () => {
    agentAccess.mockResolvedValue({ ...agentAccessFixture });
    renderAt(DOORS_PATH);
    await settle();
    await userEvent.click(door(msg("profile-setup-door-assistant")));
    await settle();
    expect(setAgentAccess).toHaveBeenCalledWith({ enabled: true, allow_writes: true });
    expect(await screen.findByRole("heading", { level: 2, name: msg("profile-setup-assistant-headline") })).toBeVisible();
  });

  it("changes no access that already lets setup save", async () => {
    renderAt(DOORS_PATH);
    await settle();
    await userEvent.click(door(msg("profile-setup-door-assistant")));
    await settle();
    expect(setAgentAccess).not.toHaveBeenCalled();
    expect(patchAgentAccess).not.toHaveBeenCalled();
    expect(await screen.findByRole("heading", { level: 2, name: msg("profile-setup-assistant-headline") })).toBeVisible();
  });

  it("still opens the assistant screen when access cannot be read, where its switch waits", async () => {
    agentAccess.mockRejectedValue(new Error("offline"));
    renderAt(DOORS_PATH);
    await settle();
    await userEvent.click(door(msg("profile-setup-door-assistant")));
    await settle();
    expect(await screen.findByRole("heading", { level: 2, name: msg("profile-setup-assistant-headline") })).toBeVisible();
  });

  it("opens the walk by hand on its first step, the stash untouched, when nothing is saved", async () => {
    renderAt(DOORS_PATH);
    await settle();
    await userEvent.click(door(msg("profile-setup-door-hand")));
    await settle();
    expect(where()).toHaveTextContent("/profile/direction?setup=1");
    expect(JSON.parse(where().dataset.state!)).toBeNull();
    expect(scopeCatalog).not.toHaveBeenCalled();
    expect(readSetupStash()).toEqual({});
  });

  it("carries the walk on from the assistant's answers, on the first step they leave open", async () => {
    firstSetupState.mockResolvedValue(firstSetupStateFixture(DECIDING, {
      draft: {
        track: ["management"],
        level: { now: "director_plus", aim: "vp_plus" },
        places: { include: ["city_2643743"], exclude: [] },
      },
    }));
    renderAt(DOORS_PATH);
    await settle();
    await userEvent.click(door(msg("profile-setup-door-hand")));
    await settle();
    expect(scopeCatalog).toHaveBeenCalledWith(["city_2643743"]);
    expect(where()).toHaveTextContent("/profile/direction?setup=1");
    expect(JSON.parse(where().dataset.state!)).toEqual({ setupStep: "roles" });
    const draft = readSetupStash().draft!;
    expect([...draft.tracks]).toEqual(["management"]);
    expect([...draft.locations]).toEqual(["city_2643743"]);
    expect(draft.targetStage).toBe("vp_plus");
    // The companies are not answered: nothing named is carried, and nothing chosen.
    expect(readSetupStash().named).toBeUndefined();
    expect(readSetupStash().companies).toBeUndefined();
  });

  it("carries the companies named to the assistant into the walk, all but the ones followed already", async () => {
    firstSetupState.mockResolvedValue(firstSetupStateFixture([...DECIDING, "companies"], {
      draft: {
        track: ["management"],
        level: { now: "director_plus", aim: "vp_plus" },
        places: { include: ["uk"], exclude: [] },
        company_set: "listed",
        named: [
          { slug: "stripe", name: "Stripe", walled: false, directed: false, followed: true },
          { slug: "monzo", name: "Monzo", walled: false, directed: false, followed: false },
          { slug: "google-deepmind", name: "Google DeepMind", walled: true, directed: false, followed: false },
        ],
      },
    }));
    renderAt(DOORS_PATH);
    await settle();
    await userEvent.click(door(msg("profile-setup-door-hand")));
    await settle();
    expect(readSetupStash().companies).toBe("listed");
    expect(readSetupStash().named).toEqual([
      { slug: "monzo", name: "Monzo", walled: false, directed: false },
      { slug: "google-deepmind", name: "Google DeepMind", walled: true, directed: false },
    ]);
  });

  const ASSISTANT_SAID = firstSetupStateFixture(DECIDING, {
    draft: {
      track: ["technical"],
      level: { now: "senior", aim: "staff" },
      places: { include: ["uk"], exclude: [] },
    },
  });

  it("goes nowhere after Back, though the assistant door was chosen just before", async () => {
    let answer: (value: AgentAccessState) => void = () => {};
    agentAccess.mockReturnValue(new Promise((resolve) => { answer = resolve; }));
    renderAt(DOORS_PATH);
    await settle();
    await userEvent.click(door(msg("profile-setup-door-assistant")));
    await userEvent.click(screen.getByRole("button", { name: msg("profile-welcome-wizard-back") }));
    expect(where()).toHaveTextContent("/welcome");
    await act(async () => answer(access()));
    expect(where()).toHaveTextContent("/welcome");
  });

  it("waits for the assistant's answers before opening the walk by hand", async () => {
    let answer: (value: FirstSetupState) => void = () => {};
    firstSetupState.mockReturnValue(new Promise((resolve) => { answer = resolve; }));
    renderAt(DOORS_PATH);
    await userEvent.click(door(msg("profile-setup-door-hand")));
    expect(screen.queryByTestId("where")).toBeNull();
    await act(async () => answer(ASSISTANT_SAID));
    await settle();
    expect(JSON.parse(where().dataset.state!)).toEqual({ setupStep: "roles" });
    expect([...readSetupStash().draft!.tracks]).toEqual(["technical"]);
  });

  it("stays on the doors with Try again when the answers cannot be read, and carries them on once they are", async () => {
    // The read on arrival fails, and so does the one By hand asks again.
    firstSetupState.mockRejectedValueOnce(new Error("offline")).mockRejectedValueOnce(new Error("offline"))
      .mockResolvedValue(ASSISTANT_SAID);
    renderAt(DOORS_PATH);
    await settle();
    await userEvent.click(door(msg("profile-setup-door-hand")));
    await settle();
    expect(screen.getByRole("alert")).toHaveTextContent(msg("profile-setup-doors-read-failed"));
    expect(screen.queryByTestId("where")).toBeNull();

    await userEvent.click(screen.getByRole("button", { name: msg("common-try-again") }));
    await settle();
    expect(JSON.parse(where().dataset.state!)).toEqual({ setupStep: "roles" });
    expect([...readSetupStash().draft!.locations]).toEqual(["uk"]);
  });

  it("stays on the doors with Try again when the places cannot be read for the walk", async () => {
    firstSetupState.mockResolvedValue(ASSISTANT_SAID);
    scopeCatalog.mockRejectedValueOnce(new Error("offline"));
    renderAt(DOORS_PATH);
    await settle();
    await userEvent.click(door(msg("profile-setup-door-hand")));
    await settle();
    expect(screen.getByRole("alert")).toHaveTextContent(msg("profile-setup-doors-read-failed"));
    expect(readSetupStash()).toEqual({});

    await userEvent.click(screen.getByRole("button", { name: msg("common-try-again") }));
    await settle();
    expect(JSON.parse(where().dataset.state!)).toEqual({ setupStep: "roles" });
    expect([...readSetupStash().draft!.tracks]).toEqual(["technical"]);
  });

  it("keeps the answers changed by hand when By hand is chosen again, and fills only what they left open", async () => {
    firstSetupState.mockResolvedValue(ASSISTANT_SAID);
    renderAt(DOORS_PATH);
    await settle();
    await userEvent.click(door(msg("profile-setup-door-hand")));
    await settle();
    // In the walk the person changes the kind of work and clears the places.
    const walked = readSetupStash().draft!;
    keepSetupStash({ draft: { ...walked, tracks: new Set(["management"]), answers: new Map([["management", "any"]]), locations: new Set() } });

    renderAt(DOORS_PATH);
    await settle();
    const hands = screen.getAllByRole("button", { name: msg("profile-setup-door-hand") });
    await userEvent.click(hands[hands.length - 1]);
    await settle();
    const kept = readSetupStash().draft!;
    expect([...kept.tracks]).toEqual(["management"]);
    expect([...kept.locations]).toEqual(["uk"]);
    expect(kept.targetStage).toBe("staff");
  });

  it("keeps every world when the person chose it by hand over the assistant's one", async () => {
    const said = firstSetupStateFixture([...DECIDING, "world"], {
      draft: { ...ASSISTANT_SAID.draft, world: { include: ["fintech"], exclude: [] } },
    });
    const byHandAgain = async () => {
      renderAt(DOORS_PATH);
      await settle();
      const hands = screen.getAllByRole("button", { name: msg("profile-setup-door-hand") });
      await userEvent.click(hands[hands.length - 1]);
      await settle();
      return [...readSetupStash().draft!.domains];
    };
    firstSetupState.mockResolvedValue(said);
    expect(await byHandAgain()).toEqual(["fintech"]);
    const every = catalog.domains.map((domain) => domain.slug);
    const walked = readSetupStash().draft!;

    // Every world, never touched in the walk, is the blank answer: the assistant's fills it.
    forgetSetupStash();
    keepSetupStash({ draft: { ...walked, domains: new Set(every) } });
    expect(await byHandAgain()).toEqual(["fintech"]);

    // Every world the person chose in the walk is their answer, and stays.
    forgetSetupStash();
    keepSetupStash({ draft: { ...walked, domains: new Set(every) }, worldGiven: true });
    expect(await byHandAgain()).toEqual(every);
  });

  it("keeps any discipline, no pay floor and the companies chosen by hand over the assistant's", async () => {
    firstSetupState.mockResolvedValue(firstSetupStateFixture([...DECIDING, "discipline", "pay_floor", "companies"], {
      draft: {
        ...ASSISTANT_SAID.draft,
        discipline: ["software_engineering"],
        pay_floor: { amount: 140_000, currency: "GBP" },
        company_set: "everything",
      },
    }));
    const byHandAgain = async () => {
      renderAt(DOORS_PATH);
      await settle();
      const hands = screen.getAllByRole("button", { name: msg("profile-setup-door-hand") });
      await userEvent.click(hands[hands.length - 1]);
      await settle();
      return readSetupStash();
    };
    const said = await byHandAgain();
    expect(said.draft!.answers!.get("technical")).not.toBe("any");
    expect(said.floor).toEqual({ amount: 140_000, currency: "GBP" });
    expect(said.companies).toBe("everything");

    keepSetupStash({ draft: { ...said.draft!, answers: new Map([["technical", "any"]]) }, floor: null, companies: "curated" });
    const kept = await byHandAgain();
    expect(kept.draft!.answers!.get("technical")).toBe("any");
    expect(kept.floor).toBeNull();
    expect(kept.companies).toBe("curated");
  });

  it("goes back to the sharing question, or leaves setup for later", async () => {
    renderAt(DOORS_PATH);
    await settle();
    await userEvent.click(screen.getByRole("button", { name: msg("profile-welcome-wizard-back") }));
    expect(where()).toHaveTextContent("/welcome");
    expect(JSON.parse(where().dataset.state!)).toEqual({ sharing: "review" });
  });

  it("leaves setup for later from the doors", async () => {
    renderAt(DOORS_PATH);
    await settle();
    await userEvent.click(screen.getByRole("button", { name: msg("profile-setup-later") }));
    expect(where().textContent).toBe("/");
  });
});

describe("setup in the assistant", () => {
  const copyField = (text: string) => screen.queryByRole("button", { name: msg("shared-copy-text", { text }) });
  const status = () => screen.getAllByRole("status")[0];
  const progressLine = () => screen.getByRole("img", { name: msg("picks-onboard-progress") });
  const at = () => Number(progressLine().style.getPropertyValue("--onboard-at"));
  const levels = () => within(screen.getByRole("list", { name: msg("profile-setup-radar-card") })).getAllByRole("listitem");
  const dots = () => [...document.querySelectorAll(".invite-dots > i")];
  const calling = (saved: Answer[], minutes: number, draft: Partial<FirstSetupState["draft"]> = {}) =>
    firstSetupState.mockResolvedValue(firstSetupStateFixture(saved, { minutes, draft }));

  it("gives the sentence that connects the assistant and starts setup, and the radar still empty", async () => {
    agentAccess.mockResolvedValue(access({}, false));
    renderAt(ASSISTANT_SETUP_PATH);
    await settle();
    expect(screen.getByRole("heading", { level: 2, name: msg("profile-setup-assistant-headline") })).toBeVisible();
    expect(screen.getByText(msg("profile-setup-assistant-line"))).toBeVisible();
    expect(screen.getByRole("list", { name: msg("shared-onboard-steps") })).toHaveTextContent(
      `1${msg("picks-onboard-step-say")}2${msg("profile-setup-assistant-step-scan")}`,
    );
    expect(copyField(msg("profile-setup-assistant-sentence", { command: agentAccessFixture.connect_self }))).toBeVisible();
    // Both assistants' marks lead the sentence inside its field.
    expect(copyField(msg("profile-setup-assistant-sentence", { command: agentAccessFixture.connect_self }))!.querySelectorAll(".ui-copy-field-lead .ui-company-icon")).toHaveLength(2);
    expect(copyField(msg("profile-setup-assistant-sentence", { command: agentAccessFixture.connect_self }))).toHaveAccessibleDescription(msg("picks-onboard-works-with"));
    expect(screen.getByText(msg("picks-onboard-waiting"))).toHaveAttribute("role", "status");
    expect(screen.getByRole("button", { name: msg("picks-onboard-terminal") })).toBeVisible();
    expect(screen.getByText(msg("profile-setup-assistant-footnote"))).toBeVisible();
    // Every company within reach, and an empty funnel with its five names.
    expect(screen.getByText("12,000+")).toBeVisible();
    expect(levels().map((level) => level.textContent)).toEqual([
      msg("profile-summary-step-role"), msg("profile-persona-rail-level"), msg("profile-summary-step-where"),
      msg("profile-summary-step-which-roles"), msg("profile-summary-step-interests"),
    ]);
    expect(levels().filter((level) => level.classList.contains("is-set"))).toEqual([]);
    expect(dots()).toHaveLength(FIELD_DOTS);
    expect(dots().filter((dot) => dot.className !== "")).toEqual([]);
    expect(document.body.textContent).not.toMatch(/\bCV\b/);
  });

  it("asks a connected assistant only for the short sentence, with nothing left to run", async () => {
    renderAt(ASSISTANT_SETUP_PATH);
    await settle();
    expect(copyField(msg("profile-setup-assistant-sentence-connected"))).toBeVisible();
    expect(copyField(msg("profile-setup-assistant-sentence", { command: agentAccessFixture.connect_self }))).toBeNull();
    expect(screen.queryByRole("button", { name: msg("picks-onboard-terminal") })).toBeNull();
  });

  it("puts the switch first while assistant apps may not connect, and turns them on with writes", async () => {
    agentAccess.mockResolvedValue({ ...agentAccessFixture });
    renderAt(ASSISTANT_SETUP_PATH);
    await settle();
    expect(screen.getByText(msg("profile-setup-assistant-access"))).toBeVisible();
    await userEvent.click(screen.getByRole("checkbox", { name: msg("ai-assistants-card-allow-assistant-apps-to-connect") }));
    await settle();
    expect(setAgentAccess).toHaveBeenCalledWith({ enabled: true, allow_writes: true });
    expect(screen.queryByText(msg("profile-setup-assistant-access"))).toBeNull();
    // The switch stays, on, so it can be turned off again here.
    expect(screen.getByRole("checkbox", { name: msg("ai-assistants-card-allow-assistant-apps-to-connect") })).toBeChecked();
  });

  it("says the assistant is starting once it calls, and takes the sentence away", async () => {
    calling([], 0);
    renderAt(ASSISTANT_SETUP_PATH);
    await settle();
    expect(status()).toHaveTextContent(
      msg("picks-onboard-starting", { lead: msg("picks-onboard-starting-lead", { host: "Claude Code" }) }),
    );
    expect(at()).toBe(0);
    expect(copyField(msg("profile-setup-assistant-sentence-connected"))).toBeNull();
    expect(document.querySelector(".invite-arrow")).toHaveClass("is-moving");
  });

  it("fills the levels saved, thins the field and moves the mark one seventh per answer", async () => {
    calling(DECIDING, 1, { track: ["management"], level: { now: "director_plus", aim: "director_plus" }, places: { include: [], exclude: [] } });
    renderAt(ASSISTANT_SETUP_PATH);
    await settle();
    expect(status()).toHaveTextContent(
      msg("picks-onboard-knowing", { lead: msg("picks-onboard-knowing-lead", { host: "Claude Code" }) }),
    );
    expect(at()).toBeCloseTo(linePosition(3));
    expect(levels().map((level) => level.classList.contains("is-set"))).toEqual([true, true, true, false, false]);
    expect(dots().filter((dot) => dot.classList.contains("is-out"))).toHaveLength(thinnedDots(3, FIELD_DOTS));
    expect(dots().some((dot) => dot.classList.contains("is-gold"))).toBe(false);
    expect(document.querySelector(".setup-radar")).not.toHaveClass("is-lit");
  });

  it("moves the mark for the pay floor without filling a level", async () => {
    calling([...DECIDING, "pay_floor"], 1);
    renderAt(ASSISTANT_SETUP_PATH);
    await settle();
    expect(at()).toBeCloseTo(linePosition(4));
    expect(levels().filter((level) => level.classList.contains("is-set"))).toHaveLength(3);
    expect(document.body.textContent).not.toContain(msg("profile-setup-companies-tab"));
  });

  it("shows a saved level's value over it on focus, and a level not saved has none", async () => {
    calling(["track"], 1, { track: ["management"] });
    renderAt(ASSISTANT_SETUP_PATH);
    await settle();
    const track = within(levels()[0]).getByRole("button", { name: msg("profile-summary-step-role") });
    const said = msg("profile-walk-model-leading-a-team-2");
    expect(track).toHaveAccessibleDescription(said.charAt(0).toUpperCase() + said.slice(1));
    expect(within(levels()[1]).queryByRole("button")).toBeNull();
    // Pressed, it stays shown until the focus leaves.
    await userEvent.click(track);
    expect(levels()[0]).toHaveClass("is-shown");
    await userEvent.tab();
    expect(levels()[0]).not.toHaveClass("is-shown");
  });

  it("names a discipline the assistant saved, even one family of a row the walk ticks whole", async () => {
    const discipline = () => within(levels()[3]).getByRole("button").getAttribute("aria-describedby")!;
    const said = () => document.getElementById(discipline())!.textContent;
    // One family of management's Engineers row: the radar keeps only it.
    calling(["track", "discipline"], 1, { track: ["management"], discipline: ["engineering_management"] });
    const { unmount } = renderAt(ASSISTANT_SETUP_PATH);
    await settle();
    expect(said()).toBe(msg("vocab-role-engineering-management"));
    unmount();
    // Every family of the row is the row, in the walk's own words.
    const engineers = ["engineering_management", "software_engineering", "infrastructure_sre", "security_engineering", "hardware_engineering", "data_engineering"];
    calling(["track", "discipline"], 1, { track: ["management"], discipline: engineers });
    const again = renderAt(ASSISTANT_SETUP_PATH);
    await settle();
    expect(said()).toBe(ROLE_QUESTIONS.management.rows[0].label);
    again.unmount();
    // No discipline named: every role of the kind.
    calling(["track", "discipline"], 1, { track: ["management"], discipline: [] });
    renderAt(ASSISTANT_SETUP_PATH);
    await settle();
    expect(said()).toBe(msg("profile-summary-step-any-role-that-fits"));
  });

  it("keeps the footnote only until the conversation is under way, as Top picks does", async () => {
    const footnote = () => screen.queryByText(msg("profile-setup-assistant-footnote"));
    const cases: [string, () => void, boolean][] = [
      ["first", () => {}, true],
      ["starting", () => calling([], 0), true],
      ["knowing", () => calling(DECIDING, 1), false],
      ["ready", () => calling([...ANSWERS], 0), false],
      ["quiet", () => calling(DECIDING, 11), false],
    ];
    for (const [state, arrange, shown] of cases) {
      arrange();
      const { unmount } = renderAt(ASSISTANT_SETUP_PATH);
      await settle();
      expect([state, footnote() !== null]).toEqual([state, shown]);
      unmount();
    }
    // Quiet, the sentence that carries on stands alone under the line.
    calling(DECIDING, 11);
    renderAt(ASSISTANT_SETUP_PATH);
    await settle();
    expect(copyField(msg("profile-setup-assistant-sentence-connected"))).not.toBeNull();
    expect(footnote()).toBeNull();
  });

  it("is ready with every answer saved: the card lit, the rest of the field gold", async () => {
    calling([...ANSWERS], 0);
    renderAt(ASSISTANT_SETUP_PATH);
    await settle();
    expect(status()).toHaveTextContent(
      msg("profile-setup-assistant-ready", { lead: msg("profile-setup-assistant-ready-lead") }),
    );
    expect(at()).toBeLessThan(1);
    expect(document.querySelector(".setup-radar")).toHaveClass("is-lit");
    expect(dots().every((dot) => dot.classList.contains("is-out") || dot.classList.contains("is-gold"))).toBe(true);
    expect(dots().filter((dot) => dot.classList.contains("is-gold")).length).toBeGreaterThan(0);
  });

  it("waits in the chat after ten quiet minutes, the arrow still, and gives the sentence that carries on", async () => {
    calling(DECIDING, 11);
    renderAt(ASSISTANT_SETUP_PATH);
    await settle();
    expect(status()).toHaveTextContent(msg("picks-onboard-quiet"));
    expect(screen.getByText(msg("picks-onboard-carry-on", { host: "claude-code" }))).toBeVisible();
    const field = copyField(msg("profile-setup-assistant-sentence-connected"))!;
    expect(field).toBeVisible();
    // The assistant it carries on in leads the sentence, inside the field.
    const marks = field.querySelectorAll(".ui-copy-field-lead .ui-company-icon");
    expect(marks).toHaveLength(1);
    expect(marks[0].querySelector("path")).not.toHaveAttribute("fill-rule", "evenodd");
    expect(field).toHaveAccessibleDescription(msg("picks-onboard-in-host", { host: "Claude Code" }));
    expect(document.querySelector(".invite-arrow")).not.toHaveClass("is-moving");
    expect(document.querySelector(".onboard-progress")).toHaveClass("is-quiet");
  });

  it("hands over to the Board once the person says yes in the chat", async () => {
    vi.useFakeTimers();
    try {
      calling(DECIDING, 0);
      renderAt(ASSISTANT_SETUP_PATH);
      await settle();
      expect(screen.queryByTestId("where")).toBeNull();
      // The yes lands between two reads; the next one opens the Board.
      firstSetupState.mockResolvedValue(firstSetupStateFixture([...ANSWERS], { minutes: 0, state: "finished" }));
      await act(async () => { vi.advanceTimersByTime(SETUP_POLL_MS); });
      await settle();
      expect(where().textContent).toBe("/");
    } finally {
      vi.useRealTimers();
    }
  });

  it("goes back to the two doors", async () => {
    renderAt(ASSISTANT_SETUP_PATH);
    await settle();
    await userEvent.click(screen.getByRole("button", { name: msg("profile-welcome-wizard-back") }));
    expect(await screen.findByRole("heading", { level: 2, name: msg("profile-setup-title") })).toBeVisible();
  });
});
