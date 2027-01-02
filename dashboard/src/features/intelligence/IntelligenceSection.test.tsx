import { act, cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type {
  AgentAccessState,
  IntelligenceStatus,
  IntelligenceTestResult,
  LocalServerControlResult,
  MatchingStopResult,
} from "../../api";
import { api } from "../../api";
import { ApiError } from "../../api/transport";
import { activate } from "../../copy/activate";
import { msg } from "../../test/msg";
import {
  agentAccessFixture,
  agentAppFixture,
  cloudModelProfileFixture,
  cloudModelTestResultFixture,
  intelligenceFitFixture,
  localModelProfileFixture,
  localModelTestResultFixture,
  localServerStatusFixture,
  picksScopeFixture,
  picksStateFixture,
  toldItemFixture,
} from "../../test/fixtures";
import { IntelligenceTab } from "./IntelligenceSection";

vi.mock("../../api", () => ({
  DEFAULT_FILTERS: { sort: "relevance", limit: 25, offset: 0 },
  CLI_GUIDE_URL: "https://github.com/roleband/roleband/blob/main/docs/cli.md",
  api: {
    intelligence: vi.fn(),
    intelligenceFit: vi.fn(),
    intelligenceFitBand: vi.fn(),
    saveIntentStatement: vi.fn(),
    jobs: vi.fn(),
    stats: vi.fn(),
    agentAccess: vi.fn(),
    setAgentAccess: vi.fn(),
    patchAgentAccess: vi.fn(),
    patchAppAccess: vi.fn(),
    allowAppCredential: vi.fn(),
    revokeAppCredential: vi.fn(),
    setMatchingTier: vi.fn(),
    stopMatchingSwitch: vi.fn(),
    resumeMatchingSwitch: vi.fn(),
    setIntelligenceEnabled: vi.fn(),
    setAiEgressEnabled: vi.fn(),
    testIntelligence: vi.fn(),
    localLLMProfiles: vi.fn(),
    addLocalLLMProfile: vi.fn(),
    updateLocalLLMProfile: vi.fn(),
    deleteLocalLLMProfile: vi.fn(),
    selectLocalLLMProfile: vi.fn(),
    testLocalLLMProfile: vi.fn(),
    localServerStatus: vi.fn(),
    setLocalLLMEnabled: vi.fn(),
    controlLocalServer: vi.fn(),
    cloudLLMProfiles: vi.fn(),
    testCloudLLMProfile: vi.fn(),
    addCloudLLMProfile: vi.fn(),
    updateCloudLLMProfile: vi.fn(),
    deleteCloudLLMProfile: vi.fn(),
    picksState: vi.fn(),
    picksScope: vi.fn(),
    removePicksSetup: vi.fn(),
    told: vi.fn(),
    changeTold: vi.fn(),
  },
}));

const mocked = vi.mocked(api);

const fit = intelligenceFitFixture;

const status = {
  matching: {
    status: "ready",
    tier: "fp32",
    model_id: "lightonai/DenseOn",
    downloaded_bytes: 600153516,
    total_bytes: 600153516,
    chosen_by: "auto",
    detected_ram_bytes: 48 * 1024 ** 3,
    ram_threshold_bytes: 16 * 1024 ** 3,
    tiers: [
      { tier: "fp32", total_bytes: 600153516, recommended: true, installed: true, switch_seconds: null },
      { tier: "int8", total_bytes: 153490318, recommended: false, installed: true, switch_seconds: null },
    ],
    reembedding: false,
    corpus_embedded: 4548,
    corpus_total: 4548,
    stale_count: 0,
    other_tier_count: 0,
    job_phase: "none",
    estimate_seconds: null,
  },
  enabled: true,
  provider: "apple_fm",
  availability: { state: "available", ok: true, detail: null },
  model_id: "apple-fm-on-device",
  prompt_version: "v5",
  routing: { egress_enabled: false, tiers: [] },
} satisfies IntelligenceStatus;

/** What a stop answers: what it ended, then the state it went back to. */
const stoppedBack: MatchingStopResult = { stopped: true, outcome: "stopped", ...status };

function primeHappyPath() {
  mocked.intelligence.mockResolvedValue(status);
  mocked.intelligenceFit.mockResolvedValue(fit);
  mocked.intelligenceFitBand.mockResolvedValue({ band: "weak", items: [] } as never);
  mocked.jobs.mockResolvedValue({
    total: 1410,
    ranked_by: "intent",
    items: [
      { id: 1, company: "anthropic", title: "Manager of Applied AI Architecture", locations: ["San Francisco, CA"], level_band: "principal" },
      { id: 2, company: "anthropic", title: "Engineering Manager, Research Data Platform", locations: ["San Francisco, CA"], level_band: "staff" },
    ],
  } as never);
  mocked.stats.mockResolvedValue({ open_total: 1410, saved_total: 2 } as never);
  mocked.agentAccess.mockResolvedValue(agentAccessFixture);
  mocked.localLLMProfiles.mockResolvedValue({
    enabled: false,
    active_profile_id: "p1",
    profiles: [{ ...localModelProfileFixture, id: "p1", name: "Qwen3.5 (9B-4bit)", model: "Qwen3.5-9B-MLX-4bit" }],
  });
  mocked.localServerStatus.mockResolvedValue({
    ...localServerStatusFixture,
    enabled: false,
    profile_id: "p1",
    model: "Qwen3.5-9B-MLX-4bit",
    state: "server_unreachable",
    reachable: false,
  });
  mocked.cloudLLMProfiles.mockResolvedValue({ profiles: [] });
  mocked.picksState.mockResolvedValue(picksStateFixture());
  mocked.picksScope.mockResolvedValue(picksScopeFixture());
  mocked.told.mockResolvedValue({ items: [] });
}

function mount() {
  return render(
    <MemoryRouter>
      <IntelligenceTab />
    </MemoryRouter>,
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  primeHappyPath();
});

describe("errors", () => {
  it("each card says its own failed read as an alert inside that card", async () => {
    mocked.intelligenceFit.mockRejectedValue(new Error("engine restarting"));
    mocked.agentAccess.mockRejectedValue(new Error("engine restarting"));
    mocked.localLLMProfiles.mockRejectedValue(new Error("engine restarting"));
    mount();

    for (const name of ["Fit ranking", msg("ai-assistants-card-assistant-apps-2"), "Extended capabilities"]) {
      const card = await screen.findByRole("region", { name });
      const alert = await within(card).findByRole("alert");
      expect(alert).toHaveTextContent(msg("error-generic"));
      // The shared card message in its danger tone, not a screen-local box.
      expect(alert).toHaveClass("settings-message", "is-danger");
      expect(alert).not.toHaveClass("intel-error");
    }
    expect(screen.getAllByRole("alert")).toHaveLength(3);
  });

  it("a failed read of the AI state is said once, on the page, outside the cards", async () => {
    mocked.intelligence.mockRejectedValue(new Error("engine restarting"));
    mount();

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(msg("error-generic"));
    expect(alert).toHaveClass("settings-message", "is-danger");
    expect(alert.parentElement).toBe(
      screen.getByRole("region", { name: msg("ai-intelligence-section-intelligence") }),
    );
    expect(screen.getAllByRole("alert")).toHaveLength(1);
  });
});

describe("ranking card", () => {
  it("puts the selected roles on top of a rising field, with the model as one line", async () => {
    mount();

    // The instrument states its base and the user's own words.
    expect(await screen.findByText(/1,410 open roles, ranked by how well they fit/)).toBeInTheDocument();
    expect(screen.getByText("leadership in AI/frontier tech")).toBeInTheDocument();

    // The field is described for assistive tech with the band counts.
    expect(await screen.findByRole("group", { name: /Strong 62.*Weak 492/ })).toBeInTheDocument();

    // The selected roles are a ranked list linking to the roles themselves.
    expect(await screen.findByText("Preview")).toBeInTheDocument();
    expect(screen.getByText(/your best fits/)).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "Manager of Applied AI Architecture" }),
    ).toHaveAttribute("href", expect.stringMatching(/^\/company\/[^/]+\/job\/1$/));

    // The model is one line, named for a person — never the quantization.
    expect(screen.getByText("Big model")).toBeInTheDocument();
    expect(screen.queryByText(/Exact|Compact|fp32|int8/)).toBeNull();
    expect(screen.getByRole("button", { name: "Switch to the small model" })).toBeEnabled();
    // The status word is what is RUNNING, not how it was picked...
    expect(screen.getByText(/· Current/)).toBeInTheDocument();
    // ...and auto-chosen means no "Choose automatically" escape hatch, which is
    // the only signal distinguishing a pinned tier from an automatic one.
    expect(screen.queryByRole("button", { name: "Choose automatically" })).toBeNull();
  });

  it("each band of the field is a control: clicking previews that band's roles, clicking again goes back", async () => {
    mocked.intelligenceFitBand.mockResolvedValue({
      band: "weak",
      items: [
        { id: 9, company: "meta", title: "Regional Retail Ops Lead", locations: ["Austin, TX"], level_band: "senior" },
      ],
    } as never);
    mount();

    // The bands announce themselves as pressable, with their counts.
    const weak = await screen.findByRole("button", { name: "Weak: 492 roles" });
    expect(weak).toHaveAttribute("aria-pressed", "false");

    await userEvent.click(weak);
    expect(mocked.intelligenceFitBand).toHaveBeenCalledWith("weak", 3);
    expect(weak).toHaveAttribute("aria-pressed", "true");

    // The preview swaps to the band's own sample and names the pool it drew from.
    expect(await screen.findByText(/the strongest of Weak · 492 roles/)).toBeInTheDocument();
    // The role's own address: a short /job/:id would redirect and remount the role.
    expect(screen.getByRole("link", { name: "Regional Retail Ops Lead" })).toHaveAttribute(
      "href",
      "/company/meta/job/9",
    );
    expect(screen.queryByRole("link", { name: "Manager of Applied AI Architecture" })).toBeNull();
    // "+491 more": the band's count minus the one shown, not the board total.
    expect(screen.getByText(/\+491 more/)).toBeInTheDocument();

    // Clicking the selected band again returns to the best matches.
    await userEvent.click(weak);
    expect(await screen.findByText(/your best fits/)).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "Manager of Applied AI Architecture" }),
    ).toBeInTheDocument();
  });

  it("a failed read of the best fits is said with Try again, never shown as an empty list", async () => {
    mocked.jobs.mockRejectedValueOnce(new ApiError("unavailable", 503));
    mount();
    expect(await screen.findByText("Couldn't load your best fits")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Manager of Applied AI Architecture" })).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: /Try again/ }));
    expect(await screen.findByRole("link", { name: "Manager of Applied AI Architecture" })).toBeInTheDocument();
  });

  it("a failed band sample is said, and reselecting the band reads it again", async () => {
    mocked.intelligenceFitBand.mockRejectedValueOnce(new ApiError("unavailable", 503));
    mount();
    const weak = await screen.findByRole("button", { name: "Weak: 492 roles" });
    await userEvent.click(weak);
    expect(await screen.findByText("Couldn't load the roles in this grade")).toBeInTheDocument();
    expect(
      screen.queryByText(msg("ai-intelligence-section-nothing-lands-in-right-now", { value: "Weak" }), { exact: false }),
    ).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: /Try again/ }));
    await waitFor(() => expect(mocked.intelligenceFitBand).toHaveBeenCalledTimes(2));
    expect(screen.queryByText("Couldn't load the roles in this grade")).toBeNull();
  });

  describe("the aim sentence", () => {
    it("is edited on the ranking card, saves alone, and re-ranks the card", async () => {
      const next = "Staff infrastructure leadership";
      mocked.saveIntentStatement.mockResolvedValue({ intent_statement: next });
      mount();
      const card = await screen.findByRole("region", { name: "Fit ranking" });
      expect(within(card).getByText(/ranked by how well they fit/)).toBeInTheDocument();
      // The sentence is edited here, with no hand-off to another screen.
      expect(within(card).queryByRole("link", { name: /Direction/ })).toBeNull();

      await userEvent.click(within(card).getByRole("button", { name: "Edit your aim" }));
      const input = within(card).getByLabelText("Your aim, in one sentence");
      expect(input).toHaveValue(fit.intent_statement);
      expect(input).toHaveFocus();
      expect(within(card).getByText(/It never hides a role/)).toBeInTheDocument();
      // Nothing to save until the text changes.
      expect(within(card).getByRole("button", { name: "Save" })).toBeDisabled();

      mocked.intelligenceFit.mockResolvedValue({ ...fit, intent_statement: next });
      await userEvent.clear(input);
      await userEvent.type(input, `  ${next} `);
      await userEvent.click(within(card).getByRole("button", { name: "Save" }));

      expect(mocked.saveIntentStatement).toHaveBeenCalledWith(next);
      expect(await within(card).findByText(next)).toBeInTheDocument();
      // A new sentence re-ranks every role: the field and preview are re-read.
      expect(mocked.intelligenceFit).toHaveBeenCalledTimes(2);
      expect(mocked.jobs).toHaveBeenCalledTimes(2);
      expect(within(card).queryByLabelText("Your aim, in one sentence")).toBeNull();
      expect(within(card).getByRole("button", { name: "Edit your aim" })).toHaveFocus();
    });

    it("a failed save keeps the editor open with the text, and asks to try again", async () => {
      mocked.saveIntentStatement.mockRejectedValue(
        new ApiError("embedding model is not ready", 502, "model-unreachable"),
      );
      mount();
      const card = await screen.findByRole("region", { name: "Fit ranking" });
      await userEvent.click(await within(card).findByRole("button", { name: "Edit your aim" }));
      const input = within(card).getByLabelText("Your aim, in one sentence");
      await userEvent.type(input, " and platforms");
      await userEvent.click(within(card).getByRole("button", { name: "Save" }));

      // One line that says what failed and what to do; never the API's English,
      // and no server reason appended to it.
      const alert = await within(card).findByRole("alert");
      expect(alert).toHaveTextContent(msg("ai-aim-line-couldn-t-save-your-aim"));
      expect(alert).not.toHaveTextContent(msg("error-model-unreachable"));
      expect(alert).not.toHaveTextContent("embedding model is not ready");
      expect(input).toHaveValue(`${fit.intent_statement} and platforms`);
      expect(mocked.intelligenceFit).toHaveBeenCalledTimes(1);
    });

    it("Escape and Cancel leave without saving", async () => {
      mount();
      const card = await screen.findByRole("region", { name: "Fit ranking" });
      await userEvent.click(await within(card).findByRole("button", { name: "Edit your aim" }));
      await userEvent.type(within(card).getByLabelText("Your aim, in one sentence"), " edited{Escape}");
      expect(within(card).queryByLabelText("Your aim, in one sentence")).toBeNull();

      await userEvent.click(within(card).getByRole("button", { name: "Edit your aim" }));
      await userEvent.type(within(card).getByLabelText("Your aim, in one sentence"), " edited");
      await userEvent.click(within(card).getByRole("button", { name: "Cancel" }));
      expect(within(card).getByText(fit.intent_statement!)).toBeInTheDocument();
      expect(mocked.saveIntentStatement).not.toHaveBeenCalled();
    });

    it("with no sentence and no feedback, the card offers to add one", async () => {
      mocked.intelligenceFit.mockResolvedValue({
        ...fit, ranked: false, intent_statement: null, bins: [], bands: [],
      });
      mount();
      const card = await screen.findByRole("region", { name: "Fit ranking" });
      expect(await within(card).findByText("1,410 open roles, sorted by date")).toBeInTheDocument();
      await userEvent.click(within(card).getByRole("button", { name: "Add your aim" }));
      expect(within(card).getByLabelText("Your aim, in one sentence")).toHaveValue("");
    });

    it("counts one open role in the singular, ranked or by date", async () => {
      mocked.intelligenceFit.mockResolvedValue({ ...fit, total: 1, ranked: false, intent_statement: null, bins: [], bands: [] });
      mount();
      const card = await screen.findByRole("region", { name: "Fit ranking" });
      expect(await within(card).findByText(msg("ai-aim-line-open-roles-sorted-by-date-2", { total: 1 }))).toBeInTheDocument();
      expect(within(card).getByText(/^1 open role, sorted by date$/)).toBeInTheDocument();
    });
  });

  it("an empty band says so instead of showing someone else's roles", async () => {
    mocked.intelligenceFitBand.mockResolvedValue({ band: "strong", items: [] } as never);
    mount();

    await userEvent.click(await screen.findByRole("button", { name: "Strong: 62 roles" }));
    expect(
      await screen.findByText(msg("ai-intelligence-section-nothing-lands-in-right-now", { value: "Strong" }), { exact: false }),
    ).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Manager of Applied AI Architecture" })).toBeNull();
  });

  it("never switches on one click: the confirm states the trade, the cost and the way back", async () => {
    mocked.intelligenceFit.mockResolvedValue(fit);
    mount();

    await userEvent.click(
      await screen.findByRole("button", { name: "Switch to the small model" }),
    );
    const dialog = await screen.findByRole("dialog", { name: "Ranking model switch" });

    // The dialog's accessible name is a heading the user can actually see —
    // assistive tech and the screen must not be told two different things.
    expect(
      within(dialog).getByRole("heading", { name: "Ranking model switch" }),
    ).toBeInTheDocument();

    // The routing slip states the direction; the hero states the exact cost.
    expect(within(dialog).getByText("Big model")).toBeInTheDocument();
    expect(within(dialog).getByText("Small model")).toBeInTheDocument();
    expect(within(dialog).getByText("4,548 roles")).toBeInTheDocument();

    // The recommendation reads in two tiers. The lead is the decision, and its
    // two thoughts — the verdict, then the one reason to switch anyway — are
    // separate lines, never one wrapped sentence.
    expect(within(dialog).getByText("The big model produces better results.")).toBeInTheDocument();
    expect(
      within(dialog).getByText("Switch only if you want to free RAM."),
    ).toBeInTheDocument();
    // ...and the evidence sits under it as a comparison of two real readings,
    // each figure labelled, so the gap between them is visible rather than
    // buried in a sentence.
    // Each figure is asserted through ITS OWN label, so swapping the two
    // numbers — the one mistake that would invert the recommendation — fails
    // here rather than reading as a pair of correct-looking figures.
    const builtFor = within(dialog).getByText("Small model is built for").closest("div");
    expect(builtFor).toHaveTextContent("16 GB");
    const yourComputer = within(dialog).getByText(msg("ai-matching-model-your-computer-has")).closest("div");
    expect(yourComputer).toHaveTextContent("48 GB");
    expect(within(dialog).queryByText(/disk|storage/i)).toBeNull();
    // We never talk down our own product.
    expect(within(dialog).queryByText(/worse|inferior|slower ranking/i)).toBeNull();

    // The three guarantees the user must be able to learn before committing.
    expect(within(dialog).getByText(/Keep the computer awake/)).toBeInTheDocument();
    expect(within(dialog).getByText(/Keep working while it runs/)).toBeInTheDocument();
    expect(within(dialog).getByText(/Stop anytime, restart anytime. Nothing is lost/)).toBeInTheDocument();

    // Nothing has happened yet.
    expect(mocked.setMatchingTier).not.toHaveBeenCalled();
    await userEvent.click(within(dialog).getByRole("button", { name: "Start the switch" }));
    expect(mocked.setMatchingTier).toHaveBeenCalledWith("int8");
  });

  it("shows no duration when this computer has never been measured", async () => {
    mount();
    await userEvent.click(
      await screen.findByRole("button", { name: "Switch to the small model" }),
    );
    const dialog = await screen.findByRole("dialog");
    // estimate_seconds is null in the fixture: we may not invent a figure, so
    // the exact role count becomes the hero instead.
    expect(within(dialog).queryByText(/minutes|min\b|hr\b/)).toBeNull();
    expect(within(dialog).getByText("4,548 roles")).toBeInTheDocument();
  });

  it("a switch in progress shows progress, a measured time left, and one way out", async () => {
    mocked.intelligence.mockResolvedValue({
      ...status,
      matching: {
        ...status.matching,
        tier: "int8",
        chosen_by: "user",
        reembedding: true,
        job_phase: "converting",
        corpus_embedded: 1212,
        corpus_total: 4548,
        stale_count: 3336,
        estimate_seconds: 780,
      },
    });
    mount();

    expect(await screen.findByText("Switching to the small model")).toBeInTheDocument();
    expect(screen.getByRole("progressbar", { name: "Switching progress" })).toBeInTheDocument();
    expect(screen.getByText(/1,212 of 4,548 roles updated · about 13 min left/)).toBeInTheDocument();

    // Stop means stop AND go back — there is deliberately no bare stop, since
    // that would leave the nightly pass to finish the cancelled switch.
    const stop = screen.getByRole("button", { name: "Stop and go back to the big model" });
    mocked.stopMatchingSwitch.mockResolvedValue(stoppedBack);
    await userEvent.click(stop);
    expect(mocked.stopMatchingSwitch).toHaveBeenCalled();
  });

  it("does not let an older poll overwrite a completed stop response", async () => {
    const converting = {
      ...status,
      matching: {
        ...status.matching,
        tier: "int8" as const,
        chosen_by: "user" as const,
        reembedding: true,
        job_phase: "converting" as const,
        corpus_embedded: 3200,
        stale_count: 1348,
      },
    };
    let resolvePoll!: (value: IntelligenceStatus) => void;
    const stalePoll = new Promise<IntelligenceStatus>((resolve) => {
      resolvePoll = resolve;
    });
    mocked.intelligence
      .mockResolvedValueOnce(converting)
      .mockImplementationOnce(() => stalePoll);
    mocked.stopMatchingSwitch.mockResolvedValue(stoppedBack);

    // Only the screen's status poll (every 4 s) is held for the test to fire by
    // hand. Every other interval runs for real: Testing Library's own `findBy`
    // and `waitFor` poll on an interval too, and capturing theirs instead would
    // hand the test a checker that never fetches.
    const STATUS_POLL_MS = 4000;
    const HELD = -1;
    const realSetInterval = window.setInterval.bind(window);
    const realClearInterval = window.clearInterval.bind(window);
    let poll: (() => void) | undefined;
    const interval = vi.spyOn(window, "setInterval").mockImplementation(((handler: () => void, ms?: number) => {
      if (ms !== STATUS_POLL_MS) return realSetInterval(handler, ms);
      poll = handler;
      return HELD;
    }) as typeof window.setInterval);
    const clearInterval = vi.spyOn(window, "clearInterval").mockImplementation((id) => {
      if (id !== HELD) realClearInterval(id);
    });
    try {
      mount();
      const stop = await screen.findByRole("button", {
        name: "Stop and go back to the big model",
      });
      // The poll starts in an effect after the render that shows the button,
      // so it may not exist yet when the button is found.
      await waitFor(() => expect(poll).toBeDefined());

      // This GET began before the stop mutation and returns after it. Its
      // converting payload is older than the POST response and must be ignored.
      poll!();
      expect(mocked.intelligence).toHaveBeenCalledTimes(2);
      await userEvent.click(stop);
      expect(await screen.findByText("Big model")).toBeInTheDocument();

      await act(async () => resolvePoll(converting));

      expect(screen.getByText("Big model")).toBeInTheDocument();
      expect(screen.queryByText("Switching to the small model")).toBeNull();
    } finally {
      interval.mockRestore();
      clearInterval.mockRestore();
    }
  });

  it("clears the request-busy state when a switch fails", async () => {
    mocked.setMatchingTier.mockRejectedValueOnce(new ApiError("switch could not start", 409, "switch-not-started"));
    mount();
    const card = await screen.findByRole("region", { name: "Fit ranking" });

    await userEvent.click(await screen.findByRole("button", { name: "Switch to the small model" }));
    await userEvent.click(
      within(screen.getByRole("dialog")).getByRole("button", { name: "Start the switch" }),
    );

    expect(await screen.findByRole("alert")).toHaveTextContent(msg("error-switch-not-started"));
    expect(card).not.toHaveClass("is-busy");
  });

  it("a switch that stopped halfway says so instead of looking finished", async () => {
    mocked.intelligence.mockResolvedValue({
      ...status,
      matching: {
        ...status.matching,
        tier: "int8",
        chosen_by: "user",
        reembedding: false,
        job_phase: "none",
        corpus_total: 4548,
        stale_count: 2698,
        other_tier_count: 2698,
        estimate_seconds: 660,
      },
    });
    mount();

    expect(await screen.findByText("The switch to the small model is paused.")).toBeInTheDocument();
    expect(screen.getByText(/The rest finishes tonight on its own/)).toBeInTheDocument();
    expect(screen.getByText("1,850 of 4,548 roles updated")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Finish now, about 11 min/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Go back to the big model" })).toBeInTheDocument();
  });

  it("roles a first scan has not ranked yet are counted, not shown as a paused switch", async () => {
    mocked.intelligence.mockResolvedValue({
      ...status,
      matching: {
        ...status.matching,
        tier: "fp32",
        chosen_by: "auto",
        reembedding: false,
        job_phase: "none",
        corpus_embedded: 800,
        corpus_total: 2600,
        stale_count: 1800,
        other_tier_count: 0,
      },
    });
    mount();

    expect(await screen.findByText("800 roles ranked")).toBeInTheDocument();
    expect(screen.queryByText(/is paused/)).toBeNull();
    expect(screen.queryByRole("button", { name: /Finish now/ })).toBeNull();
    expect(screen.queryByRole("button", { name: "Go back to the small model" })).toBeNull();
  });

  it("a failed download is the one warning state, and offers the way back", async () => {
    mocked.intelligence.mockResolvedValue({
      ...status,
      matching: { ...status.matching, status: "missing", tier: "int8", chosen_by: "user" },
    });
    mount();

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("The small model couldn't be downloaded.");
    expect(alert).toHaveTextContent("Check your internet connection and try again.");
    expect(screen.getByRole("button", { name: "Use the big model" })).toBeInTheDocument();
  });

  it("can stop and go back while the model is still arriving", async () => {
    mocked.intelligence.mockResolvedValue({
      ...status,
      matching: {
        ...status.matching,
        tier: "int8",
        chosen_by: "user",
        status: "downloading",
        job_phase: "downloading",
        downloaded_bytes: 380 * 1024 ** 2,
        total_bytes: 572 * 1024 ** 2,
      },
    });
    mocked.stopMatchingSwitch.mockResolvedValue(stoppedBack);
    mount();

    expect(await screen.findByText(/downloading, 380 of 572 MB/)).toBeInTheDocument();
    expect(screen.queryByText(/newest first/)).toBeNull();
    expect(screen.queryByRole("button", { name: /Switch to/ })).toBeNull();
    await userEvent.click(
      screen.getByRole("button", { name: "Stop and go back to the big model" }),
    );
    expect(mocked.stopMatchingSwitch).toHaveBeenCalledOnce();
    expect(await screen.findByText("Big model")).toBeInTheDocument();
  });

  it("a user-pinned tier offers the way back to automatic", async () => {
    mocked.intelligence.mockResolvedValue({
      ...status,
      matching: { ...status.matching, chosen_by: "user" },
    });
    mocked.setMatchingTier.mockResolvedValue(status);
    mount();

    await userEvent.click(await screen.findByRole("button", { name: "Choose automatically" }));
    expect(mocked.setMatchingTier).toHaveBeenCalledWith(null);
  });
});

describe("assistants card", () => {
  const card = () => screen.findByRole("region", { name: msg("ai-assistants-card-assistant-apps-2") });
  /** A Customize radio's name: its row and its column. */
  const cell = (row: string, column: string) => msg("ai-access-dialog-cell", { row, column });
  const offerShared = () => cell(msg("ai-access-dialog-offer"), msg("ai-access-dialog-any-model"));
  const offerKept = () => cell(msg("ai-access-dialog-offer"), msg("ai-access-dialog-not-shared"));
  const appNames = () => [
    msg("ai-assistants-card-app-claude-code"),
    msg("ai-assistants-card-app-codex-app"),
    msg("ai-assistants-card-app-other-app"),
  ];

  it("keeps setup unreachable until the one switch is on, which allows changes too", async () => {
    mocked.setAgentAccess.mockResolvedValue({ ...agentAccessFixture, enabled: true, allow_writes: true });
    mount();

    const region = await card();
    // Three tiles: the two hosts `roleband connect` sets up plus the open
    // door, so the card may not imply only two products can connect.
    const connect = within(region).getAllByRole("button", { name: msg("ai-assistants-card-connect") });
    expect(connect).toHaveLength(3);
    expect(within(region).getByText(msg("ai-assistants-card-app-other-app"))).toBeInTheDocument();
    for (const button of connect) expect(button).toBeDisabled();
    // One switch, not two: changes are not a second consent.
    expect(within(region).getAllByRole("checkbox")).toHaveLength(1);
    expect(within(region).getByText(msg("ai-assistants-card-what-apps-do"))).toBeInTheDocument();
    // Nothing held back: the last line names nothing, since the note under the
    // switch already says what apps get.
    const held = () => region.querySelector(".intel-access-held");
    expect(held()).toBeEmptyDOMElement();
    // No gear while apps may not connect: nothing they get can be set yet.
    const gears = () => region.querySelectorAll(".intel-gear");
    expect(within(region).queryByRole("button", { name: msg("ai-access-dialog-title") })).toBeNull();
    for (const name of appNames()) {
      expect(within(region).queryByRole("button", { name: msg("ai-access-dialog-app-title", { app: name }) })).toBeNull();
    }

    await userEvent.click(within(region).getByLabelText(msg("ai-assistants-card-allow-assistant-apps-to-connect")));
    // The save names both switches and leaves the choices out, so the engine
    // keeps whatever the person held back in Customize.
    expect(mocked.setAgentAccess).toHaveBeenCalledWith({ enabled: true, allow_writes: true });
    await waitFor(() => {
      expect(within(region).getAllByRole("button", { name: msg("ai-assistants-card-connect") })[0]).toBeEnabled();
    });
    // Once on with nothing held back, the last line still says nothing.
    expect(held()).toBeEmptyDOMElement();
    // On: a gear for all apps beside the switch, and one on every app's card.
    expect(within(region).getByRole("button", { name: msg("ai-access-dialog-title") })).toBeEnabled();
    for (const name of appNames()) {
      const card = within(region).getByText(name).closest(".intel-tile") as HTMLElement;
      expect(within(card).getByRole("button", { name: msg("ai-access-dialog-app-title", { app: name }) })).toBeEnabled();
    }
    expect(gears()).toHaveLength(4);
    expect(within(region).queryByText(msg("ai-assistants-card-what-apps-do"))).toBeNull();
    expect(within(region).getByText(msg("ai-assistants-card-up-to-the-app"))).toBeInTheDocument();
  });

  it("ends on the way to Activity, and its last line holds no other control", async () => {
    mocked.agentAccess.mockResolvedValue({
      ...agentAccessFixture,
      enabled: true,
      apps: [agentAppFixture("claude-code", "connected", null), agentAppFixture("codex"), agentAppFixture("other")],
    });
    mount();
    const region = await card();
    const activity = within(region).getByRole("link", { name: msg("ai-assistants-card-activity") });
    expect(activity).toHaveAttribute("href", "/settings/intelligence/activity");
    const foot = activity.parentElement!;
    expect(foot.lastElementChild).toBe(activity);
    // What apps get is set from the gears, not from the last line.
    expect(within(foot).queryByRole("button")).toBeNull();
    // One way there on the tab, connected apps included.
    expect(screen.getAllByRole("link", { name: msg("ai-assistants-card-activity") })).toHaveLength(1);
  });

  it("names only what the person held back", async () => {
    mocked.agentAccess.mockResolvedValue({
      ...agentAccessFixture,
      enabled: true,
      allow_writes: true,
      categories: { ...agentAccessFixture.categories, offer: "not_shared", candidate: "local_only" },
      groups: { ...agentAccessFixture.groups, controlling_collection: "off" },
    });
    mount();

    const region = await card();
    const held = region.querySelector(".intel-access-held") as HTMLElement;
    await waitFor(() => expect(held.children).toHaveLength(1));
    // One line, led by whom it holds back from.
    const line = held.children[0] as HTMLElement;
    expect(line.querySelector("b")).toHaveTextContent(msg("ai-assistants-card-all-apps"));
    expect(line).toHaveTextContent(msg("ai-assistants-card-not-shared", { list: msg("ai-access-dialog-offer") }));
    expect(line).toHaveTextContent(msg("ai-assistants-card-local-only", { list: msg("ai-access-dialog-profile") }));
    expect(line).toHaveTextContent(
      msg("ai-assistants-card-changes-off", { list: msg("ai-access-dialog-controlling-collection") }),
    );
    // What was left open is not listed.
    for (const open of [msg("ai-access-dialog-postings"), msg("ai-access-dialog-tracking-progress")]) {
      expect(held).not.toHaveTextContent(open);
    }
  });

  it("says read only when every kind of change is off, instead of listing them all", async () => {
    mocked.agentAccess.mockResolvedValue({
      ...agentAccessFixture,
      enabled: true,
      groups: { tracking_progress: "off", keeping_findings: "off", tuning_radar: "off", controlling_collection: "off" },
    });
    mount();

    const region = await card();
    const held = region.querySelector(".intel-access-held") as HTMLElement;
    await waitFor(() => expect(held).toHaveTextContent(msg("ai-assistants-card-read-only")));
    expect(held).not.toHaveTextContent(msg("ai-access-dialog-tuning-the-radar"));
  });

  it("stores each choice for all apps at once, without resending unrelated choices", async () => {
    // The engine merges individual choices into the current settings.
    let stored: AgentAccessState = { ...agentAccessFixture, enabled: true, allow_writes: true };
    mocked.agentAccess.mockResolvedValue(stored);
    mocked.patchAgentAccess.mockImplementation(async ({ categories, groups }) => (stored = {
      ...stored,
      categories: { ...stored.categories, ...categories },
      groups: { ...stored.groups, ...groups },
    }));
    mount();

    const region = await card();
    await userEvent.click(await within(region).findByRole("button", { name: msg("ai-access-dialog-title") }));
    const dialog = screen.getByRole("dialog", { name: msg("ai-access-dialog-title") });
    // Every category and every group is a row, each choice a radio under a
    // heading said once: 5 by 3 and 4 by 2.
    expect(within(dialog).getAllByRole("radio")).toHaveLength(23);
    expect(within(dialog).getAllByRole("columnheader", { name: msg("ai-access-dialog-not-shared") })).toHaveLength(1);
    expect(within(dialog).getByRole("radio", { name: offerShared() })).toBeChecked();
    expect(within(dialog).getByText(msg("ai-access-dialog-all-apps-note"))).toBeInTheDocument();
    // Nothing is held back yet, so there is nothing to share again, and no Save.
    expect(within(dialog).queryByRole("button", { name: msg("ai-access-dialog-share-everything") })).toBeNull();
    expect(within(dialog).queryByRole("button", { name: /Save/ })).toBeNull();

    await userEvent.click(within(dialog).getByRole("radio", { name: offerKept() }));
    expect(mocked.patchAgentAccess).toHaveBeenLastCalledWith({
      categories: { offer: "not_shared" },
    });
    await waitFor(() => expect(within(dialog).getByRole("radio", { name: offerKept() })).toBeChecked());

    await userEvent.click(
      within(dialog).getByRole("radio", {
        name: cell(msg("ai-access-dialog-tuning-the-radar"), msg("ai-access-dialog-off")),
      }),
    );
    expect(mocked.patchAgentAccess).toHaveBeenLastCalledWith({
      groups: { tuning_radar: "off" },
    });
    // The group save left the data grid as the person set it.
    await waitFor(() =>
      expect(
        within(dialog).getByRole("radio", {
          name: cell(msg("ai-access-dialog-tuning-the-radar"), msg("ai-access-dialog-off")),
        }),
      ).toBeChecked(),
    );
    expect(within(dialog).getByRole("radio", { name: offerKept() })).toBeChecked();

    await userEvent.click(await within(dialog).findByRole("button", { name: msg("ai-access-dialog-share-everything") }));
    expect(mocked.patchAgentAccess).toHaveBeenLastCalledWith({
      categories: agentAccessFixture.categories,
      groups: agentAccessFixture.groups,
    });

    await userEvent.click(within(dialog).getByRole("button", { name: msg("ai-assistants-card-done") }));
    expect(screen.queryByRole("dialog", { name: msg("ai-access-dialog-title") })).toBeNull();
  });

  it("keeps the stored groups when a data choice is made while changes are off", async () => {
    // Connected but read-only, set outside the card: the engine reports every
    // group off whatever is stored, so the dialog shows them off.
    const readOnly = {
      ...agentAccessFixture,
      enabled: true,
      allow_writes: false,
      groups: { tracking_progress: "off", keeping_findings: "off", tuning_radar: "off", controlling_collection: "off" },
    } as const;
    mocked.agentAccess.mockResolvedValue(readOnly);
    mocked.patchAgentAccess.mockImplementation(async ({ categories, groups }) => ({
      ...readOnly,
      categories: { ...readOnly.categories, ...categories },
      groups: { ...readOnly.groups, ...groups },
    }));
    mount();

    const region = await card();
    await userEvent.click(await within(region).findByRole("button", { name: msg("ai-access-dialog-title") }));
    const dialog = screen.getByRole("dialog", { name: msg("ai-access-dialog-title") });

    await userEvent.click(within(dialog).getByRole("radio", { name: offerKept() }));
    // Neither the groups shown off nor a change to the switches is saved.
    expect(mocked.patchAgentAccess).toHaveBeenLastCalledWith({
      categories: { offer: "not_shared" },
    });

    // Turning on a group sends only the group the person picked.
    await userEvent.click(
      within(dialog).getByRole("radio", {
        name: cell(msg("ai-access-dialog-tracking-progress"), msg("ai-access-dialog-on")),
      }),
    );
    expect(mocked.patchAgentAccess).toHaveBeenLastCalledWith({
      groups: { tracking_progress: "on" },
    });
  });

  it("keeps the choice on screen and says why when a save fails", async () => {
    mocked.agentAccess.mockResolvedValue({ ...agentAccessFixture, enabled: true, allow_writes: true });
    mocked.patchAgentAccess.mockRejectedValue(new Error("boom"));
    mount();

    const region = await card();
    await userEvent.click(await within(region).findByRole("button", { name: msg("ai-access-dialog-title") }));
    const dialog = screen.getByRole("dialog", { name: msg("ai-access-dialog-title") });
    await userEvent.click(within(dialog).getByRole("radio", { name: offerKept() }));

    const alert = await within(dialog).findByRole("alert");
    // A dialog says its error as the dialog strip, not as the card's tinted box.
    expect(alert).toHaveClass("ledger-form-error");
    expect(alert).not.toHaveClass("settings-message");
    expect(alert).not.toHaveClass("intel-error");
    // The stored choice did not change, so the dialog still shows it.
    expect(within(dialog).getByRole("radio", { name: offerShared() })).toBeChecked();
  });

  it("hands each host the connect command the engine serves for it", async () => {
    mocked.agentAccess.mockResolvedValue({
      ...agentAccessFixture,
      enabled: true,
      connect: [
        { host: "claude-code", command: "roleband connect claude-code --apply --from-engine" },
        { host: "codex", command: "roleband connect codex --apply --from-engine" },
      ],
    });
    mount();
    const card = await screen.findByRole("region", { name: msg("ai-assistants-card-assistant-apps-2") });
    const [claude, codex, other] = within(card).getAllByRole("button", { name: msg("ai-assistants-card-connect") });
    await waitFor(() => expect(claude).toBeEnabled());

    await userEvent.click(claude);
    let dialog = screen.getByRole("dialog", { name: msg("ai-assistants-card-connect-claude-code") });
    // The engine's string, not one the card spells itself, and never another host's.
    expect(within(dialog).getByText("roleband connect claude-code --apply --from-engine")).toBeInTheDocument();
    expect(within(dialog).queryByText(/connect codex/)).toBeNull();
    expect(within(dialog).queryByText(/mcpServers|codex mcp add/)).toBeNull();
    await userEvent.click(within(dialog).getByRole("button", { name: msg("ai-assistants-card-done") }));

    await userEvent.click(codex);
    dialog = screen.getByRole("dialog", { name: msg("ai-assistants-card-connect-the-codex-app") });
    expect(within(dialog).getByText("roleband connect codex --apply --from-engine")).toBeInTheDocument();
    expect(within(dialog).queryByText(/connect claude-code/)).toBeNull();
    await userEvent.click(within(dialog).getByRole("button", { name: msg("ai-assistants-card-done") }));

    await userEvent.click(other);
    dialog = screen.getByRole("dialog", { name: msg("ai-assistants-card-connect-another-app") });
    expect(within(dialog).getByText("roleband capabilities")).toBeInTheDocument();
    expect(within(dialog).getByText(msg("ai-assistants-card-let-the-app-run-commands"), { exact: false })).toBeInTheDocument();
    expect(within(dialog).queryByText(/roleband connect/)).toBeNull();
  });

  it("links each app's Connect dialog to the guide to the command, in a new tab", async () => {
    const guide = (await vi.importActual<typeof import("../../api")>("../../api")).CLI_GUIDE_URL;
    expect(guide).toBe("https://github.com/roleband/roleband/blob/main/docs/cli.md");
    mocked.agentAccess.mockResolvedValue({
      ...agentAccessFixture,
      enabled: true,
      connect: [
        { host: "claude-code", command: "roleband connect claude-code --apply" },
        { host: "codex", command: "roleband connect codex --apply" },
      ],
    });
    mount();
    const card = await screen.findByRole("region", { name: msg("ai-assistants-card-assistant-apps-2") });
    const buttons = within(card).getAllByRole("button", { name: msg("ai-assistants-card-connect") });
    await waitFor(() => expect(buttons[0]).toBeEnabled());
    const names = [msg("ai-assistants-card-connect-claude-code"), msg("ai-assistants-card-connect-the-codex-app"),
      msg("ai-assistants-card-connect-another-app")];
    for (const [index, name] of names.entries()) {
      await userEvent.click(buttons[index]);
      const dialog = screen.getByRole("dialog", { name });
      const link = within(dialog).getByRole("link", { name: msg("ai-assistants-card-command-guide") });
      expect(link).toHaveAttribute("href", guide);
      expect(link).toHaveAttribute("target", "_blank");
      await userEvent.click(within(dialog).getByRole("button", { name: msg("ai-assistants-card-done") }));
    }
    // The card itself keeps its one way out, to Activity.
    expect(within(card).queryByRole("link", { name: msg("ai-assistants-card-command-guide") })).toBeNull();
  });

  describe("each app's tile", () => {
    const MINUTE = 60_000;
    // Half a minute into the bucket, so a slow render still reads "5m ago".
    const ago = (minutes: number) => new Date(Date.now() - (minutes + 0.5) * MINUTE).toISOString();
    type Apps = typeof agentAccessFixture.apps;
    const withApps = (apps: Apps) => mocked.agentAccess.mockResolvedValue({ ...agentAccessFixture, enabled: true, apps });
    /** A tile, found by the app name a reader sees on it. */
    const tile = async (name: string) =>
      (await within(await card()).findByText(name)).closest(".intel-tile") as HTMLElement;
    /** A tile's Connected button, worn once its app is connected or has called. */
    const checked = (element: HTMLElement) => within(element).queryByRole("button", { name: msg("ai-assistants-card-connected") });
    const gearOf = (element: HTMLElement, name: string) =>
      within(element).queryByRole("button", { name: msg("ai-access-dialog-app-title", { app: name }) });

    it("wears each app's own mark: Claude's from the icon set, the Codex app's drawn alike, and a glyph for any other app", async () => {
      mount();
      const claude = await tile(msg("ai-assistants-card-app-claude-code"));
      const codex = await tile(msg("ai-assistants-card-app-codex-app"));
      const other = await tile(msg("ai-assistants-card-app-other-app"));
      expect(claude.querySelector(".intel-tile-mark .ui-company-icon svg path")).not.toBeNull();
      expect(codex.querySelector(".intel-tile-mark .ui-company-icon svg path")).toHaveAttribute("fill-rule", "evenodd");
      expect(codex.querySelector(".intel-tile-mark img")).toBeNull();
      for (const app of [claude, codex, other]) expect(app.querySelector("[data-letter]")).toBeNull();
      expect(other.querySelector(".intel-tile-mark img, .intel-tile-mark .ui-company-icon")).toBeNull();
    });

    it("shows a connected app's last call, and Connected in place of Connect", async () => {
      withApps([
        agentAppFixture("claude-code", "connected", ago(5)),
        agentAppFixture("codex", "connected", null),
        agentAppFixture("other", null, null),
      ]);
      mount();

      const claude = await tile(msg("ai-assistants-card-app-claude-code"));
      // The stronger fact replaces "connected"; the two never stack.
      expect(claude).toHaveTextContent(
        msg("ai-assistants-card-app-state", { state: "used", service: msg("ai-assistants-card-anthropic"), age: "5m ago" }),
      );
      expect(claude).not.toHaveTextContent(/· connected/);
      expect(checked(claude)).toBeEnabled();
      expect(checked(claude)).toHaveAttribute("title", msg("ai-assistants-card-reconnect"));
      expect(within(claude).queryByRole("button", { name: msg("ai-assistants-card-connect") })).toBeNull();
      // No check left on the mark: the button says it, once.
      expect(within(claude).queryByRole("img", { name: msg("ai-assistants-card-connected") })).toBeNull();

      const codex = await tile(msg("ai-assistants-card-app-codex-app"));
      expect(codex).toHaveTextContent(
        msg("ai-assistants-card-app-state", { state: "connected", service: msg("ai-assistants-card-openai"), age: "" }),
      );
      expect(checked(codex)).not.toBeNull();

      // The control: an app with nothing to show keeps Connect and wears no check.
      const other = await tile(msg("ai-assistants-card-app-other-app"));
      expect(other).toHaveTextContent(msg("ai-assistants-card-any-app-that-can-run-commands"));
      expect(checked(other)).toBeNull();
      expect(within(other).getByRole("button", { name: msg("ai-assistants-card-connect") })).toBeEnabled();
      // Every app, connected or not, has its gear beside the button.
      for (const [box, name] of [
        [claude, msg("ai-assistants-card-app-claude-code")],
        [codex, msg("ai-assistants-card-app-codex-app")],
        [other, msg("ai-assistants-card-app-other-app")],
      ] as const) {
        expect(gearOf(box, name)).toBeEnabled();
        expect(within(box).queryByRole("link")).toBeNull();
      }
    });

    it("reopens a connected app's command from Connected, and its gear sets only what it gets", async () => {
      withApps([
        agentAppFixture("claude-code", "connected", null),
        agentAppFixture("codex", null, null),
        agentAppFixture("other", null, null),
      ]);
      mount();
      const claude = await tile(msg("ai-assistants-card-app-claude-code"));
      const connected = checked(claude)!;
      await waitFor(() => expect(connected).toBeEnabled());
      await userEvent.click(connected);
      let dialog = screen.getByRole("dialog", { name: msg("ai-assistants-card-connect-claude-code") });
      expect(within(dialog).getByText("~/.local/bin/roleband connect claude-code --apply")).toBeInTheDocument();
      expect(within(dialog).queryByRole("radio")).toBeNull();
      await userEvent.click(within(dialog).getByRole("button", { name: msg("ai-assistants-card-done") }));

      // The gear is the other button: what the app gets, and no command.
      const title = msg("ai-access-dialog-app-title", { app: msg("ai-assistants-card-app-claude-code") });
      await userEvent.click(gearOf(await tile(msg("ai-assistants-card-app-claude-code")), msg("ai-assistants-card-app-claude-code"))!);
      dialog = screen.getByRole("dialog", { name: title });
      expect(within(dialog).queryByText(/roleband connect/)).toBeNull();
      expect(within(dialog).getAllByRole("radio").length).toBeGreaterThan(0);
    });

    it("offers Allow while an app's new credential waits, and Allow lets it in", async () => {
      const waiting = { state: "pending" as const, since: ago(1), waiting: true };
      withApps([
        agentAppFixture("claude-code", "connected", ago(5), waiting),
        agentAppFixture("codex", "connected", null),
        agentAppFixture("other", null, null),
      ]);
      mocked.allowAppCredential.mockResolvedValue({
        ...agentAccessFixture,
        enabled: true,
        apps: [
          agentAppFixture("claude-code", "connected", ago(5)),
          agentAppFixture("codex", "connected", null),
          agentAppFixture("other", null, null),
        ],
      });
      mount();

      const claude = await tile(msg("ai-assistants-card-app-claude-code"));
      // The waiting credential outranks the last call: the app's calls are refused until the person says yes.
      expect(claude).toHaveTextContent(
        msg("ai-assistants-card-credential-state", { state: "pending", service: msg("ai-assistants-card-anthropic") }),
      );
      expect(checked(claude)).toBeNull();
      const allow = within(claude).getByRole("button", { name: msg("ai-assistants-card-allow") });
      await waitFor(() => expect(allow).toBeEnabled());
      await userEvent.click(allow);

      expect(mocked.allowAppCredential).toHaveBeenCalledWith("claude-code");
      // No command dialog: allowing is the whole step.
      expect(screen.queryByRole("dialog")).toBeNull();
      await waitFor(() => expect(checked(claude)).not.toBeNull());
      expect(within(claude).queryByRole("button", { name: msg("ai-assistants-card-allow") })).toBeNull();
      // The control: an app with no waiting credential is never offered Allow.
      const codex = await tile(msg("ai-assistants-card-app-codex-app"));
      expect(within(codex).queryByRole("button", { name: msg("ai-assistants-card-allow") })).toBeNull();
      expect(mocked.allowAppCredential).toHaveBeenCalledTimes(1);
    });

    it("says why Allow was refused and shows the app's access as it is now", async () => {
      const waiting = { state: "pending" as const, since: ago(1), waiting: true };
      const before = [
        agentAppFixture("claude-code", "connected", null, waiting),
        agentAppFixture("codex", null, null),
        agentAppFixture("other", null, null),
      ];
      withApps(before);
      mount();
      const claude = await tile(msg("ai-assistants-card-app-claude-code"));
      const allow = within(claude).getByRole("button", { name: msg("ai-assistants-card-allow") });
      await waitFor(() => expect(allow).toBeEnabled());

      // Revoked in another window meanwhile: the engine has nothing waiting to allow.
      const revoked = { state: "revoked" as const, since: ago(0), waiting: false };
      withApps([agentAppFixture("claude-code", "connected", null, revoked), before[1], before[2]]);
      mocked.allowAppCredential.mockRejectedValue(
        new ApiError("no credential of claude-code waits to be allowed", 404, "credential-not-found"),
      );
      await userEvent.click(allow);

      expect(await within(await card()).findByRole("alert")).toHaveTextContent(msg("error-credential-not-found"));
      await waitFor(() =>
        expect(claude).toHaveTextContent(
          msg("ai-assistants-card-credential-state", { state: "revoked", service: msg("ai-assistants-card-anthropic") }),
        ),
      );
      expect(within(claude).queryByRole("button", { name: msg("ai-assistants-card-allow") })).toBeNull();
    });

    it("lets the person refuse a credential that waits, from the app's gear, without allowing it first", async () => {
      withApps([
        agentAppFixture("claude-code", "connected", null, { state: "pending", since: ago(1), waiting: true }),
        agentAppFixture("codex", null, null),
        agentAppFixture("other", null, null),
      ]);
      mocked.revokeAppCredential.mockResolvedValue({
        ...agentAccessFixture,
        enabled: true,
        apps: [
          agentAppFixture("claude-code", "connected", null, { state: "revoked", since: ago(0), waiting: false }),
          agentAppFixture("codex", null, null),
          agentAppFixture("other", null, null),
        ],
      });
      mount();
      const name = msg("ai-assistants-card-app-claude-code");
      await userEvent.click(gearOf(await tile(name), name)!);
      const dialog = screen.getByRole("dialog", { name: msg("ai-access-dialog-app-title", { app: name }) });
      await userEvent.click(within(dialog).getByRole("button", { name: msg("ai-access-dialog-revoke") }));
      expect(mocked.revokeAppCredential).toHaveBeenCalledWith("claude-code");
      expect(mocked.allowAppCredential).not.toHaveBeenCalled();
    });

    it("says a revoked app is revoked and offers its command again, not Connected", async () => {
      const revoked = { state: "revoked" as const, since: ago(2), waiting: false };
      withApps([
        agentAppFixture("claude-code", "connected", ago(5), revoked),
        agentAppFixture("codex", null, null),
        agentAppFixture("other", null, null),
      ]);
      mount();

      const claude = await tile(msg("ai-assistants-card-app-claude-code"));
      expect(claude).toHaveTextContent(
        msg("ai-assistants-card-credential-state", { state: "revoked", service: msg("ai-assistants-card-anthropic") }),
      );
      expect(checked(claude)).toBeNull();
      const connect = within(claude).getByRole("button", { name: msg("ai-assistants-card-connect") });
      await waitFor(() => expect(connect).toBeEnabled());
      await userEvent.click(connect);
      expect(screen.getByRole("dialog", { name: msg("ai-assistants-card-connect-claude-code") })).toBeInTheDocument();
    });

    it("revokes an app from its own gear, and only an app with a working credential", async () => {
      withApps([
        agentAppFixture("claude-code", "connected", null),
        agentAppFixture("codex", null, null),
        agentAppFixture("other", null, null),
      ]);
      mocked.revokeAppCredential.mockResolvedValue({
        ...agentAccessFixture,
        enabled: true,
        apps: [
          agentAppFixture("claude-code", "connected", null, { state: "revoked", since: ago(0), waiting: false }),
          agentAppFixture("codex", null, null),
          agentAppFixture("other", null, null),
        ],
      });
      mount();

      const open = async (name: string) => {
        await userEvent.click(gearOf(await tile(name), name)!);
        return screen.getByRole("dialog", { name: msg("ai-access-dialog-app-title", { app: name }) });
      };
      const revoke = (dialog: HTMLElement) => within(dialog).queryByRole("button", { name: msg("ai-access-dialog-revoke") });

      // The controls: an app with no credential, and the open door, have nothing to revoke.
      for (const name of [msg("ai-assistants-card-app-codex-app"), msg("ai-assistants-card-app-other-app")]) {
        const dialog = await open(name);
        expect(revoke(dialog)).toBeNull();
        await userEvent.click(within(dialog).getByRole("button", { name: msg("ai-assistants-card-done") }));
      }

      const dialog = await open(msg("ai-assistants-card-app-claude-code"));
      expect(within(dialog).getByText(msg("ai-access-dialog-revoke-note"))).toBeInTheDocument();
      await userEvent.click(revoke(dialog)!);
      expect(mocked.revokeAppCredential).toHaveBeenCalledWith("claude-code");
      // Revoked, the dialog no longer offers it, and the tile says so.
      await waitFor(() => expect(revoke(dialog)).toBeNull());
      await userEvent.click(within(dialog).getByRole("button", { name: msg("ai-assistants-card-done") }));
      expect(await tile(msg("ai-assistants-card-app-claude-code"))).toHaveTextContent(
        msg("ai-assistants-card-credential-state", { state: "revoked", service: msg("ai-assistants-card-anthropic") }),
      );
      expect(mocked.revokeAppCredential).toHaveBeenCalledTimes(1);
    });

    it("keeps an app's last call but offers Connect again once its skill is gone", async () => {
      withApps([
        agentAppFixture("claude-code", null, ago(5)),
        agentAppFixture("codex", null, null),
        agentAppFixture("other", null, null),
      ]);
      mount();
      const claude = await tile(msg("ai-assistants-card-app-claude-code"));
      expect(claude).toHaveTextContent(
        msg("ai-assistants-card-app-state", { state: "used", service: msg("ai-assistants-card-anthropic"), age: "5m ago" }),
      );
      expect(checked(claude)).toBeNull();
      expect(within(claude).getByRole("button", { name: msg("ai-assistants-card-connect") })).toBeInTheDocument();
    });

    it("names Codex's read-only mode and offers no button that cannot fix it", async () => {
      withApps([
        agentAppFixture("claude-code", null, null),
        agentAppFixture("codex", "read_only", ago(5)),
        agentAppFixture("other", null, null),
      ]);
      mount();
      const codex = await tile(msg("ai-assistants-card-app-codex-app"));
      // The block outranks the last call: the call was made before the mode changed.
      expect(codex).toHaveTextContent(
        msg("ai-assistants-card-app-state", { state: "read-only", service: msg("ai-assistants-card-openai"), age: "" }),
      );
      expect(checked(codex)).toBeNull();
      expect(within(codex).queryByRole("button", { name: msg("ai-assistants-card-connect") })).toBeNull();
      expect(within(codex).queryByRole("button", { name: msg("ai-assistants-card-update") })).toBeNull();
      // Only the gear is left, in the gears' column: the button's place is kept.
      expect(within(codex).getAllByRole("button")).toEqual([gearOf(codex, msg("ai-assistants-card-app-codex-app"))]);
      expect(codex.querySelector(".intel-connect-slot")).not.toBeNull();
    });

    it("drops a read that a save started after, so the switch keeps what was saved", async () => {
      const apps = [
        agentAppFixture("claude-code", null, null),
        agentAppFixture("codex", null, null),
        agentAppFixture("other", null, null),
      ] satisfies Apps;
      withApps(apps);
      mount();
      const region = await card();
      const allow = within(region).getByLabelText(msg("ai-assistants-card-allow-assistant-apps-to-connect"));
      await waitFor(() => expect(allow).toBeChecked());

      // The read the dialog's close starts answers late, with access still on.
      let answer: (value: typeof agentAccessFixture) => void = () => undefined;
      mocked.agentAccess.mockReturnValueOnce(new Promise((resolve) => (answer = resolve)));
      mocked.setAgentAccess.mockResolvedValue({ ...agentAccessFixture, enabled: false, allow_writes: false, apps });
      await userEvent.click(within(region).getAllByRole("button", { name: msg("ai-assistants-card-connect") })[0]);
      await userEvent.click(screen.getByRole("button", { name: msg("ai-assistants-card-done") }));
      await userEvent.click(allow);
      await waitFor(() => expect(allow).not.toBeChecked());

      await act(async () => answer({ ...agentAccessFixture, enabled: true, apps }));
      expect(allow).not.toBeChecked();
    });

    it("drops a read a later read overtook, so the tile keeps the newer answer", async () => {
      const apps = (connection: "connected" | null) => [
        agentAppFixture("claude-code", connection, null),
        agentAppFixture("codex", null, null),
        agentAppFixture("other", null, null),
      ] satisfies Apps;
      withApps(apps(null));
      mount();
      const region = await card();
      await waitFor(() =>
        expect(within(region).getAllByRole("button", { name: msg("ai-assistants-card-connect") })[0]).toBeEnabled(),
      );

      // Two closes start two reads; the second answers first, after the command ran.
      let first: (value: typeof agentAccessFixture) => void = () => undefined;
      mocked.agentAccess
        .mockReturnValueOnce(new Promise((resolve) => (first = resolve)))
        .mockResolvedValueOnce({ ...agentAccessFixture, apps: apps("connected") });
      for (let i = 0; i < 2; i++) {
        await userEvent.click(
          within(await tile(msg("ai-assistants-card-app-claude-code"))).getByRole("button", {
            name: msg("ai-assistants-card-connect"),
          }),
        );
        await userEvent.click(screen.getByRole("button", { name: msg("ai-assistants-card-done") }));
        if (!i) await waitFor(() => expect(mocked.agentAccess).toHaveBeenCalledTimes(2));
      }
      const connected = msg("ai-assistants-card-app-state", {
        state: "connected", service: msg("ai-assistants-card-anthropic"), age: "",
      });
      await waitFor(async () => expect(await tile(msg("ai-assistants-card-app-claude-code"))).toHaveTextContent(connected));

      await act(async () => first({ ...agentAccessFixture, apps: apps(null) }));
      expect(await tile(msg("ai-assistants-card-app-claude-code"))).toHaveTextContent(connected);
    });

    it("ages a call a save brings back from the time of that save", async () => {
      vi.useFakeTimers({ toFake: ["Date"] });
      try {
        const start = new Date("2026-11-19T10:00:00Z").getTime();
        vi.setSystemTime(start);
        const apps = (last_call_at: string | null) => [
          agentAppFixture("claude-code", "connected", last_call_at),
          agentAppFixture("codex", null, null),
          agentAppFixture("other", null, null),
        ] satisfies Apps;
        withApps(apps(null));
        mount();
        const region = await card();
        const allow = within(region).getByLabelText(msg("ai-assistants-card-allow-assistant-apps-to-connect"));
        await waitFor(() => expect(allow).toBeChecked());

        // An hour on, the app called 20 minutes ago, and a save returns that call.
        vi.setSystemTime(start + 60 * 60_000);
        mocked.setAgentAccess.mockResolvedValue({
          ...agentAccessFixture, enabled: false, allow_writes: false,
          apps: apps(new Date(start + 40 * 60_000).toISOString()),
        });
        await userEvent.click(allow);
        await waitFor(async () =>
          expect(await tile(msg("ai-assistants-card-app-claude-code"))).toHaveTextContent(
            msg("ai-assistants-card-app-state", { state: "used", service: msg("ai-assistants-card-anthropic"), age: "20m ago" }),
          ),
        );
      } finally {
        vi.useRealTimers();
      }
    });

    it("reads the apps again when the connect dialog closes, and keeps the tiles if that read fails", async () => {
      const none = agentAppFixture("claude-code", null, null);
      withApps([none, agentAppFixture("codex", null, null), agentAppFixture("other", null, null)]);
      mount();
      const connect = within(await tile(msg("ai-assistants-card-app-claude-code"))).getByRole("button", {
        name: msg("ai-assistants-card-connect"),
      });
      await waitFor(() => expect(connect).toBeEnabled());

      // The read after a close fails: the tile still offers Connect.
      mocked.agentAccess.mockRejectedValueOnce(new Error("engine restarting"));
      await userEvent.click(connect);
      await userEvent.click(screen.getByRole("button", { name: msg("ai-assistants-card-done") }));
      await waitFor(() => expect(mocked.agentAccess).toHaveBeenCalledTimes(2));
      expect(checked(await tile(msg("ai-assistants-card-app-claude-code")))).toBeNull();
      expect(screen.queryByRole("alert")).toBeNull();

      // The person ran the command while the dialog was open; Done shows it connected.
      withApps([
        { ...none, connection: "connected" },
        agentAppFixture("codex", null, null),
        agentAppFixture("other", null, null),
      ]);
      await userEvent.click(connect);
      await userEvent.click(screen.getByRole("button", { name: msg("ai-assistants-card-done") }));
      await waitFor(async () => expect(checked(await tile(msg("ai-assistants-card-app-claude-code")))).not.toBeNull());
    });

    it("names the one step an app needs, and the other apps once any has called", async () => {
      withApps([
        agentAppFixture("claude-code", "outdated", ago(5)),
        agentAppFixture("codex", "rule_missing", ago(5)),
        agentAppFixture("other", null, ago(180)),
      ]);
      mount();

      // An older skill still works, but the step is what the button offers: Update.
      const claude = await tile(msg("ai-assistants-card-app-claude-code"));
      expect(claude).toHaveTextContent(
        msg("ai-assistants-card-app-state", { state: "outdated", service: msg("ai-assistants-card-anthropic"), age: "" }),
      );
      expect(checked(claude)).toBeNull();
      expect(within(claude).getByRole("button", { name: msg("ai-assistants-card-update") })).toBeInTheDocument();

      // A removed rule is what the person can act on, so it wins over a recent call.
      const codex = await tile(msg("ai-assistants-card-app-codex-app"));
      expect(codex).toHaveTextContent(
        msg("ai-assistants-card-app-state", { state: "rule-missing", service: msg("ai-assistants-card-openai"), age: "" }),
      );
      expect(checked(codex)).toBeNull();
      await userEvent.click(within(codex).getByRole("button", { name: msg("ai-assistants-card-connect") }));
      expect(screen.getByRole("dialog", { name: msg("ai-assistants-card-connect-the-codex-app") })).toBeInTheDocument();
      await userEvent.click(screen.getByRole("button", { name: msg("ai-assistants-card-done") }));

      const other = await tile(msg("ai-assistants-card-app-other-app"));
      expect(other).toHaveTextContent(msg("ai-assistants-card-other-used", { age: "3h ago" }));
      expect(checked(other)).not.toBeNull();
    });

    it("keeps a connected app's buttons out of reach while apps may not connect, and Activity open", async () => {
      mocked.agentAccess.mockResolvedValue({
        ...agentAccessFixture,
        apps: [
          agentAppFixture("claude-code", "connected", ago(5)),
          agentAppFixture("codex", null, null),
          agentAppFixture("other", null, null),
        ],
      });
      mount();
      const claude = await tile(msg("ai-assistants-card-app-claude-code"));
      expect(checked(claude)).toBeDisabled();
      expect(checked(claude)).toHaveAttribute("title", msg("ai-assistants-card-allow-assistant-apps-to-connect-2"));
      // No gear while off, its place kept so turning the switch on moves nothing.
      expect(gearOf(claude, msg("ai-assistants-card-app-claude-code"))).toBeNull();
      expect(claude.querySelector(".intel-gear-slot")).not.toBeNull();
      // What an app already did stays readable after the switch goes off.
      expect(within(await card()).getByRole("link", { name: msg("ai-assistants-card-activity") })).toHaveAttribute(
        "href", "/settings/intelligence/activity",
      );
    });
  });

  describe("what one app gets", () => {
    const codexName = () => msg("ai-assistants-card-app-codex-app");
    const title = () => msg("ai-access-dialog-app-title", { app: codexName() });
    const cell = (row: string, column: string) => msg("ai-access-dialog-cell", { row, column });
    const offer = (column: "shared" | "not-shared") =>
      cell(msg("ai-access-dialog-offer"), column === "shared" ? msg("ai-access-dialog-shared") : msg("ai-access-dialog-not-shared"));
    const codexOwn = (own: Partial<Pick<AgentAccessState["apps"][number], "categories" | "groups">>) => {
      const codex = agentAppFixture("codex");
      return {
        ...codex,
        categories: { ...codex.categories, ...own.categories },
        groups: { ...codex.groups, ...own.groups },
      };
    };
    const access = (over: Partial<AgentAccessState> = {}, own: Parameters<typeof codexOwn>[0] = {}): AgentAccessState => ({
      ...agentAccessFixture,
      enabled: true,
      allow_writes: true,
      apps: [agentAppFixture("claude-code"), codexOwn(own), agentAppFixture("other")],
      ...over,
    });
    const openCodex = async () => {
      const region = await screen.findByRole("region", { name: msg("ai-assistants-card-assistant-apps-2") });
      await userEvent.click(await within(region).findByRole("button", { name: title() }));
      return screen.getByRole("dialog", { name: title() });
    };

    it("offers shared or not shared and on or off, with no switch of its own, and saves each pick for that app only", async () => {
      let stored = access();
      mocked.agentAccess.mockResolvedValue(stored);
      mocked.patchAppAccess.mockImplementation(async (_app, { categories, groups }) => {
        const codex = stored.apps[1];
        stored = access({}, { categories: { ...codex.categories, ...categories }, groups: { ...codex.groups, ...groups } });
        return stored;
      });
      mount();
      const dialog = await openCodex();

      // 5 kinds of data by 2, and 4 kinds of change by 2; none locked.
      expect(within(dialog).getAllByRole("radio")).toHaveLength(18);
      expect(within(dialog).queryByRole("checkbox")).toBeNull();
      expect(within(dialog).queryByRole("columnheader", { name: msg("ai-access-dialog-any-model") })).toBeNull();
      expect(within(dialog).queryByRole("columnheader", { name: msg("ai-access-dialog-local-only") })).toBeNull();
      expect(within(dialog).queryByText(msg("ai-access-dialog-held-for-all"))).toBeNull();
      // Nothing narrowed yet: nothing to match.
      expect(within(dialog).queryByRole("button", { name: msg("ai-access-dialog-match-all-apps") })).toBeNull();

      await userEvent.click(within(dialog).getByRole("radio", { name: offer("not-shared") }));
      expect(mocked.patchAppAccess).toHaveBeenLastCalledWith("codex", { categories: { offer: "not_shared" } });
      expect(mocked.patchAgentAccess).not.toHaveBeenCalled();
      await waitFor(() => expect(within(dialog).getByRole("radio", { name: offer("not-shared") })).toBeChecked());

      await userEvent.click(within(dialog).getByRole("button", { name: msg("ai-access-dialog-match-all-apps") }));
      expect(mocked.patchAppAccess).toHaveBeenLastCalledWith("codex", {
        categories: { public_posting: "shared", market_statistic: "shared", private_pursuit: "shared", offer: "shared", candidate: "shared" },
        groups: agentAccessFixture.groups,
      });
      await waitFor(() => expect(within(dialog).getByRole("radio", { name: offer("shared") })).toBeChecked());
    });

    it("says that what the person wrote and told an assistant is part of it, beside the choice that shares it", async () => {
      mocked.agentAccess.mockResolvedValue(access());
      mount();
      const dialog = await openCodex();
      const choice = (row: string, column: string) => within(dialog).getByRole("radio", { name: cell(row, column) });

      expect(choice(msg("ai-access-dialog-progress-and-notes"), msg("ai-access-dialog-shared")))
        .toHaveAccessibleDescription(msg("ai-access-dialog-progress-and-notes-note"));
      expect(choice(msg("ai-access-dialog-profile"), msg("ai-access-dialog-shared")))
        .toHaveAccessibleDescription(msg("ai-access-dialog-profile-note"));
      expect(choice(msg("ai-access-dialog-keeping-findings"), msg("ai-access-dialog-on")))
        .toHaveAccessibleDescription(msg("ai-access-dialog-keeping-findings-note"));
      // Shown, not only described; and a row its name covers says nothing more.
      expect(within(dialog).getByText(msg("ai-access-dialog-progress-and-notes-note"))).toBeVisible();
      expect(choice(msg("ai-access-dialog-postings"), msg("ai-access-dialog-shared"))).not.toHaveAccessibleDescription();
    });

    it("says a failed save as the dialog strip and keeps the stored choice", async () => {
      mocked.agentAccess.mockResolvedValue(access());
      mocked.patchAppAccess.mockRejectedValue(new Error("boom"));
      mount();
      const dialog = await openCodex();

      await userEvent.click(within(dialog).getByRole("radio", { name: offer("not-shared") }));

      const alert = await within(dialog).findByRole("alert");
      expect(alert).toHaveClass("ledger-form-error");
      expect(alert).not.toHaveClass("intel-error");
      expect(within(dialog).getByRole("radio", { name: offer("shared") })).toBeChecked();
    });

    it("locks what all apps are kept from, and only that", async () => {
      mocked.agentAccess.mockResolvedValue(
        access({
          categories: { ...agentAccessFixture.categories, candidate: "local_only", offer: "not_shared" },
          groups: { ...agentAccessFixture.groups, tuning_radar: "off" },
        }),
      );
      mount();
      const dialog = await openCodex();

      for (const [name, kept] of [
        [msg("ai-access-dialog-profile"), msg("ai-access-dialog-not-shared")],
        [msg("ai-access-dialog-offer"), msg("ai-access-dialog-not-shared")],
        [msg("ai-access-dialog-tuning-the-radar"), msg("ai-access-dialog-off")],
      ]) {
        // The held choice shows, and cannot change; the choice that would open it is a lock.
        const taken = within(dialog).getByRole("radio", { name: cell(name, kept) });
        expect(taken).toBeChecked();
        expect(taken).toBeDisabled();
        expect(within(dialog).getByRole("img", { name: msg("ai-access-dialog-locked-cell", { row: name }) })).toBeInTheDocument();
      }
      expect(within(dialog).queryByRole("radio", { name: cell(msg("ai-access-dialog-profile"), msg("ai-access-dialog-shared")) })).toBeNull();
      expect(within(dialog).getAllByRole("img", { name: /./ }).filter((img) => img.classList.contains("intel-access-lock"))).toHaveLength(3);
      expect(within(dialog).getByText(msg("ai-access-dialog-held-for-all"))).toBeInTheDocument();
      // The control: a row all apps get stays the app's to choose.
      expect(within(dialog).getByRole("radio", { name: cell(msg("ai-access-dialog-postings"), msg("ai-access-dialog-shared")) })).toBeEnabled();
    });

    it("names on its own line only what the app holds back beyond all apps", async () => {
      mocked.agentAccess.mockResolvedValue(
        access(
          { categories: { ...agentAccessFixture.categories, candidate: "local_only" } },
          { categories: { offer: "not_shared", candidate: "not_shared" }, groups: { tracking_progress: "off" } },
        ),
      );
      mount();
      const region = await screen.findByRole("region", { name: msg("ai-assistants-card-assistant-apps-2") });
      const held = region.querySelector(".intel-access-held") as HTMLElement;
      await waitFor(() => expect(held.children).toHaveLength(2));
      const [all, codex] = Array.from(held.children) as HTMLElement[];
      expect(all.querySelector("b")).toHaveTextContent(msg("ai-assistants-card-all-apps"));
      expect(codex.querySelector("b")).toHaveTextContent(codexName());
      expect(codex).toHaveTextContent(msg("ai-assistants-card-not-shared", { list: msg("ai-access-dialog-offer") }));
      expect(codex).toHaveTextContent(msg("ai-assistants-card-changes-off", { list: msg("ai-access-dialog-tracking-progress") }));
      // Profile is the line for all apps' to say: the app's own line does not repeat it.
      expect(codex).not.toHaveTextContent(msg("ai-access-dialog-profile"));
      expect(all).toHaveTextContent(msg("ai-assistants-card-local-only", { list: msg("ai-access-dialog-profile") }));
    });

    it("says read only for an app whose own choices leave it no change", async () => {
      mocked.agentAccess.mockResolvedValue(
        access(
          { groups: { ...agentAccessFixture.groups, controlling_collection: "off" } },
          { groups: { tracking_progress: "off", keeping_findings: "off", tuning_radar: "off" } },
        ),
      );
      mount();
      const region = await screen.findByRole("region", { name: msg("ai-assistants-card-assistant-apps-2") });
      const held = region.querySelector(".intel-access-held") as HTMLElement;
      await waitFor(() => expect(held.children).toHaveLength(2));
      expect(held.children[1]).toHaveTextContent(msg("ai-assistants-card-read-only"));
      expect(held.children[1]).not.toHaveTextContent(msg("ai-access-dialog-tracking-progress"));
    });
  });
});

describe("what the person told their assistant", () => {
  const toldCard = () => screen.findByRole("region", { name: msg("ai-told-card-title") });

  it("is listed when Top picks was never set up, after Assistant apps", async () => {
    mocked.told.mockResolvedValue({ items: [toldItemFixture()] });
    mount();

    const card = await toldCard();
    expect(within(card).getByText("I managed 12 engineers in two teams at my last job.")).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: msg("shell-nav-top-picks") })).not.toBeInTheDocument();
    const assistants = screen.getByRole("region", { name: msg("ai-assistants-card-assistant-apps-2") });
    expect(assistants.compareDocumentPosition(card) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("leaves no card while nothing is kept", async () => {
    mount();
    await screen.findByRole("region", { name: "Extended capabilities" });
    await waitFor(() => expect(mocked.told).toHaveBeenCalled());
    expect(screen.queryByRole("region", { name: msg("ai-told-card-title") })).not.toBeInTheDocument();
  });

  it("goes from the tab once Remove deleted it with the CV, and not before", async () => {
    mocked.told.mockResolvedValue({ items: [toldItemFixture()] });
    mocked.picksState.mockResolvedValue(picksStateFixture({ state: "on", health: "healthy" }));
    mocked.removePicksSetup.mockResolvedValue({ briefs: 1, readings: 1, documents: 1, verdicts: 2, told: 1 });
    mount();
    const card = await toldCard();
    const picks = await screen.findByRole("region", { name: msg("shell-nav-top-picks") });
    const remove = msg("ai-top-picks-card-remove");
    await userEvent.click(within(picks).getByRole("button", { name: remove }));
    const dialog = screen.getByRole("dialog");
    await userEvent.click(within(dialog).getByRole("checkbox", { name: msg("ai-top-picks-card-remove-told") }));
    expect(card).toBeInTheDocument();

    await userEvent.click(within(dialog).getByRole("button", { name: remove }));

    await waitFor(() => expect(card).not.toBeInTheDocument());
    expect(mocked.removePicksSetup).toHaveBeenCalledExactlyOnceWith(true);
  });

  const withPicks = () => {
    mocked.picksState.mockResolvedValue(picksStateFixture({ state: "on", health: "healthy" }));
    mocked.removePicksSetup.mockResolvedValue({ briefs: 1, readings: 1, documents: 1, verdicts: 2, told: 1 });
  };
  const askToRemove = async () => {
    const picks = await screen.findByRole("region", { name: msg("shell-nav-top-picks") });
    await userEvent.click(within(picks).getByRole("button", { name: msg("ai-top-picks-card-remove") }));
    return screen.getByRole("dialog");
  };
  const tick = (dialog: HTMLElement) => within(dialog).getByRole("checkbox", { name: msg("ai-top-picks-card-remove-told") });
  const confirm = (dialog: HTMLElement) =>
    userEvent.click(within(dialog).getByRole("button", { name: msg("ai-top-picks-card-remove") }));

  it("does not come back with the answer to a pin that was on its way when Remove deleted it", async () => {
    const said = toldItemFixture();
    mocked.told.mockResolvedValue({ items: [said] });
    withPicks();
    let answer!: (all: { items: (typeof said)[] }) => void;
    mocked.changeTold.mockReturnValue(new Promise((resolve) => { answer = resolve; }));
    mount();
    const card = await toldCard();
    await userEvent.click(within(card).getByRole("button", { name: msg("ai-told-card-pin") }));
    const dialog = await askToRemove();
    await userEvent.click(tick(dialog));
    await confirm(dialog);
    await waitFor(() => expect(card).not.toBeInTheDocument());

    await act(async () => answer({ items: [{ ...said, pinned: true }] }));

    expect(screen.queryByText(said.words)).not.toBeInTheDocument();
  });

  it.each([
    ["is still being read", () => new Promise<never>(() => {})],
    ["could not be read", () => Promise.reject(new Error("offline"))],
  ])("is offered by Remove, and stays without its tick, while the list %s", async (_, read) => {
    mocked.told.mockImplementation(read);
    withPicks();
    mount();
    const dialog = await askToRemove();
    expect(tick(dialog)).not.toBeChecked();
    await confirm(dialog);
    expect(mocked.removePicksSetup).toHaveBeenCalledExactlyOnceWith(false);
  });

  it("is read again once Remove deleted it while its list could not be read", async () => {
    mocked.told.mockRejectedValueOnce(new Error("offline"));
    withPicks();
    mount();
    expect(await screen.findByText(msg("ai-told-card-load-failed"))).toBeInTheDocument();
    const dialog = await askToRemove();
    await userEvent.click(tick(dialog));
    await confirm(dialog);
    await waitFor(() => expect(screen.queryByText(msg("ai-told-card-load-failed"))).not.toBeInTheDocument());
    expect(mocked.told).toHaveBeenCalledTimes(2);
  });
});

describe("capabilities card", () => {
  it("labels each capability with where it runs and offers no dead Start button", async () => {
    mocked.localServerStatus.mockResolvedValue({
      ...localServerStatusFixture,
      enabled: false,
      installed: false,
      binary: null,
      managed: false,
      state: "server_unreachable",
      reachable: false,
    });
    mount();

    const card = await screen.findByRole("region", { name: "Extended capabilities" });
    expect(await within(card).findByText(/not installed/)).toBeInTheDocument();
    expect(within(card).queryByRole("button", { name: /Start|Stop/ })).toBeNull();
    // The cloud row is future-tense until a service exists — and it is the
    // only row wearing the cloud label.
    expect(within(card).getByText(msg("ai-capabilities-card-online-model-services"))).toBeInTheDocument();
    expect(within(card).getAllByText(msg("ai-origin-badge-cloud-connected", { choice: "no" }))).toHaveLength(1);
    // The gate is a standing permission: answerable BEFORE a service exists,
    // like the assistant card's connect gate, and it writes the same egress flag the
    // connected-service row toggles.
    const gate = within(card).getByLabelText(msg("ai-capabilities-card-send-postings-to-online-services"));
    expect(gate).toBeEnabled();
    expect(gate).not.toBeChecked();
    mocked.setAiEgressEnabled.mockResolvedValue({
      ...status,
      routing: { egress_enabled: true, tiers: [] },
    } as never);
    await userEvent.click(gate);
    const consent = screen.getByRole("dialog", { name: msg("ai-egress-title") });
    expect(within(consent).getByText(msg("ai-egress-empty"))).toBeInTheDocument();
    expect(mocked.setAiEgressEnabled).not.toHaveBeenCalled();
    await userEvent.click(within(consent).getByRole("button", { name: msg("ai-egress-allow") }));
    expect(mocked.setAiEgressEnabled).toHaveBeenCalledWith(true);
  });

  it("will not start a server for a capability that is switched off", async () => {
    mount();
    const card = await screen.findByRole("region", { name: "Extended capabilities" });

    // The fixture: capability off, managed server installed and stopped. Starting it would launch a server nothing is
    // allowed to use.
    expect(within(card).getByLabelText("Use your own model")).not.toBeChecked();
    expect(await within(card).findByRole("button", { name: /Start/ })).toBeDisabled();
    expect(mocked.controlLocalServer).not.toHaveBeenCalled();
  });

  it("still offers Stop for a server already running, whatever the switch says", async () => {
    mocked.localServerStatus.mockResolvedValue({ ...localServerStatusFixture, enabled: false });
    mount();
    const card = await screen.findByRole("region", { name: "Extended capabilities" });

    // Turning the row off must never strand a process the user cannot reach.
    expect(within(card).getByLabelText("Use your own model")).not.toBeChecked();
    expect(await within(card).findByRole("button", { name: /Stop/ })).toBeEnabled();
  });

  it("arms the cloud dialog's delete too — the two dialogs cannot disagree about it", async () => {
    mocked.cloudLLMProfiles.mockResolvedValue({ profiles: [cloudModelProfileFixture] });
    mocked.deleteCloudLLMProfile.mockResolvedValue({ profiles: [] });
    mount();

    const card = await screen.findByRole("region", { name: "Extended capabilities" });
    await userEvent.click(within(card).getByRole("button", { name: "Configure OpenAI API" }));
    const dialog = screen.getByRole("dialog", { name: "Configure OpenAI API" });

    await userEvent.click(within(dialog).getByRole("button", { name: "Delete" }));
    expect(mocked.deleteCloudLLMProfile).not.toHaveBeenCalled();

    await userEvent.click(
      within(dialog).getByRole("button", { name: msg("ai-cloud-dialog-delete", { choice: "yes", name: "OpenAI API" }) }),
    );
    expect(mocked.deleteCloudLLMProfile).toHaveBeenCalledWith("c1");
  });

  it("a new address saved with the key left blank is refused in words, and saves once its key is typed", async () => {
    mocked.cloudLLMProfiles.mockResolvedValue({ profiles: [cloudModelProfileFixture] });
    mocked.updateCloudLLMProfile.mockRejectedValueOnce(
      new ApiError("the saved key is for another address; send this address's key with the edit", 409, "key-saved-for-another-address"),
    );
    mocked.updateCloudLLMProfile.mockResolvedValueOnce({ ...cloudModelProfileFixture, base_url: "https://llm.example.net/v1" });
    mount();

    const card = await screen.findByRole("region", { name: "Extended capabilities" });
    await userEvent.click(within(card).getByRole("button", { name: "Configure OpenAI API" }));
    const dialog = screen.getByRole("dialog", { name: "Configure OpenAI API" });
    const address = within(dialog).getByLabelText(msg("ai-cloud-dialog-server-address-https"));
    await userEvent.clear(address);
    await userEvent.type(address, "https://llm.example.net/v1");
    const save = within(dialog).getByRole("button", { name: msg("ai-cloud-dialog-save", { choice: "no" }) });
    await userEvent.click(save);

    expect(mocked.updateCloudLLMProfile).toHaveBeenLastCalledWith(
      "c1", expect.objectContaining({ base_url: "https://llm.example.net/v1", api_key: null }),
    );
    const alert = await within(dialog).findByRole("alert");
    expect(alert).toHaveTextContent(msg("ai-cloud-dialog-could-not-save"));
    expect(alert).toHaveTextContent(msg("error-key-saved-for-another-address"));
    expect(alert).not.toHaveTextContent("send this address's key");
    // Nothing typed is lost: the address stays, and the key goes with the next save.
    expect(address).toHaveValue("https://llm.example.net/v1");

    await userEvent.type(within(dialog).getByLabelText(msg("ai-cloud-dialog-api-key")), "sk-for-the-new-address");
    await userEvent.click(save);
    expect(mocked.updateCloudLLMProfile).toHaveBeenLastCalledWith(
      "c1", expect.objectContaining({ base_url: "https://llm.example.net/v1", api_key: "sk-for-the-new-address" }),
    );
    await waitFor(() => expect(screen.queryByRole("dialog", { name: "Configure OpenAI API" })).not.toBeInTheDocument());
  });

  // One connected service, its own switch ON. Only the permission above it
  // varies, so the permission alone must decide whether the vendor is reached.
  const oneService = (enabled: boolean) => ({ profiles: [{ ...cloudModelProfileFixture, enabled }] });
  const withEgress = (on: boolean) => ({ ...status, routing: { egress_enabled: on, tiers: [] } });

  it("requires confirmation naming every saved destination before allowing AI providers to be contacted", async () => {
    mocked.cloudLLMProfiles.mockResolvedValue({ profiles: [
      { ...cloudModelProfileFixture, enabled: true },
      { ...cloudModelProfileFixture, id: "c2", name: "Research service", base_url: "https://models.example.org/api" },
    ] });
    mocked.setAiEgressEnabled.mockResolvedValue(withEgress(true));
    mount();

    await screen.findByLabelText(msg("ai-capabilities-card-use", { name: cloudModelProfileFixture.name }));
    const gate = screen.getByLabelText(msg("ai-capabilities-card-send-postings-to-online-services"));
    await userEvent.click(gate);
    const dialog = screen.getByRole("dialog", { name: msg("ai-egress-title") });
    expect(within(dialog).getByText(msg("ai-egress-detail"))).toBeInTheDocument();
    expect(within(dialog).getByText(cloudModelProfileFixture.name)).toBeInTheDocument();
    expect(within(dialog).getByText(cloudModelProfileFixture.base_url)).toBeInTheDocument();
    expect(within(dialog).getByText("Research service")).toBeInTheDocument();
    expect(within(dialog).getByText("https://models.example.org/api")).toBeInTheDocument();
    expect(gate).not.toBeChecked();
    expect(mocked.setAiEgressEnabled).not.toHaveBeenCalled();
    expect(mocked.testCloudLLMProfile).not.toHaveBeenCalled();

    await userEvent.click(within(dialog).getByRole("button", { name: msg("ai-egress-allow") }));
    expect(mocked.setAiEgressEnabled).toHaveBeenCalledExactlyOnceWith(true);
    await waitFor(() => expect(gate).toBeChecked());
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it.each(["cancel", "escape"])("%s leaves posting egress off without reaching a service", async (action) => {
    mocked.cloudLLMProfiles.mockResolvedValue(oneService(true));
    mount();
    await screen.findByLabelText(msg("ai-capabilities-card-use", { name: cloudModelProfileFixture.name }));
    const gate = screen.getByLabelText(msg("ai-capabilities-card-send-postings-to-online-services"));
    await userEvent.click(gate);
    const dialog = screen.getByRole("dialog", { name: msg("ai-egress-title") });
    if (action === "cancel") {
      await userEvent.click(within(dialog).getByRole("button", { name: msg("ai-aim-line-cancel") }));
    } else {
      await userEvent.keyboard("{Escape}");
    }
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(gate).not.toBeChecked();
    expect(mocked.setAiEgressEnabled).not.toHaveBeenCalled();
    expect(mocked.testCloudLLMProfile).not.toHaveBeenCalled();
  });

  it("turns posting egress off with one click", async () => {
    mocked.cloudLLMProfiles.mockResolvedValue(oneService(true));
    mocked.intelligence.mockResolvedValue(withEgress(true));
    mocked.setAiEgressEnabled.mockResolvedValue(withEgress(false));
    mount();
    await screen.findByLabelText(msg("ai-capabilities-card-use", { name: cloudModelProfileFixture.name }));
    const gate = screen.getByLabelText(msg("ai-capabilities-card-send-postings-to-online-services"));
    await waitFor(() => expect(gate).toBeChecked());
    await userEvent.click(gate);
    expect(mocked.setAiEgressEnabled).toHaveBeenCalledExactlyOnceWith(false);
    expect(screen.queryByRole("dialog")).toBeNull();
    await waitFor(() => expect(gate).not.toBeChecked());
  });

  it("keeps permission off until destinations load, including a failed read", async () => {
    let reject!: (reason: Error) => void;
    mocked.cloudLLMProfiles.mockReturnValue(new Promise((_, fail) => { reject = fail; }));
    mount();
    const gate = await screen.findByLabelText(msg("ai-capabilities-card-send-postings-to-online-services"));
    expect(gate).toBeDisabled();
    await act(async () => { reject(new Error("unavailable")); });
    expect(gate).toBeDisabled();
    await userEvent.click(gate);
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(mocked.setAiEgressEnabled).not.toHaveBeenCalled();
  });

  it("waits for the permission write and leaves a failed confirmation open for retry", async () => {
    let reject!: (reason: Error) => void;
    mocked.cloudLLMProfiles.mockResolvedValue(oneService(true));
    mocked.setAiEgressEnabled.mockReturnValueOnce(new Promise((_, fail) => { reject = fail; }));
    mount();
    await screen.findByLabelText(msg("ai-capabilities-card-use", { name: cloudModelProfileFixture.name }));
    const gate = screen.getByLabelText(msg("ai-capabilities-card-send-postings-to-online-services"));
    await userEvent.click(gate);
    const dialog = screen.getByRole("dialog", { name: msg("ai-egress-title") });
    const allow = within(dialog).getByRole("button", { name: msg("ai-egress-allow") });
    await userEvent.click(allow);
    expect(allow).toBeDisabled();
    expect(within(dialog).getByRole("button", { name: msg("ai-aim-line-cancel") })).toBeDisabled();
    await userEvent.keyboard("{Escape}");
    await userEvent.click(allow);
    expect(dialog).toBeInTheDocument();
    expect(gate).not.toBeChecked();
    expect(mocked.setAiEgressEnabled).toHaveBeenCalledExactlyOnceWith(true);

    await act(async () => { reject(new Error("unavailable")); });
    const egressAlert = within(dialog).getByRole("alert");
    expect(egressAlert).toHaveClass("ledger-form-error");
    expect(egressAlert).not.toHaveClass("settings-message");
    expect(gate).not.toBeChecked();
    mocked.setAiEgressEnabled.mockResolvedValue(withEgress(true));
    await userEvent.click(allow);
    await waitFor(() => expect(gate).toBeChecked());
    expect(mocked.setAiEgressEnabled.mock.calls).toEqual([[true], [true]]);
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("will not reach a vendor for a service the permission above it forbids", async () => {
    mocked.cloudLLMProfiles.mockResolvedValue(oneService(true));
    mocked.intelligence.mockResolvedValue(withEgress(false));
    mount();

    const card = await screen.findByRole("region", { name: "Extended capabilities" });
    // The service's own switch is on; the permission is not. The row says so
    // rather than reporting a service that cannot run as usable.
    expect(within(card).getByLabelText("Use OpenAI API")).toBeChecked();
    expect(within(card).getByText(msg("ai-capabilities-card-blocked-online-services-are-switched", { choice: "v3" }), { exact: false })).toBeInTheDocument();

    const test = within(card).getByRole("button", { name: "Test OpenAI API" });
    expect(test).toBeDisabled();
    expect(test).toHaveAttribute(
      "title",
      msg("ai-capabilities-card-allow-sending-postings-to-online", { choice: "no", name: "OpenAI API" }),
    );
    await userEvent.click(test);
    expect(mocked.testCloudLLMProfile).not.toHaveBeenCalled();
  });

  it("will not reach a vendor for a service switched off, permission or not", async () => {
    mocked.cloudLLMProfiles.mockResolvedValue(oneService(false));
    mocked.intelligence.mockResolvedValue(withEgress(true));
    mount();

    const card = await screen.findByRole("region", { name: "Extended capabilities" });
    expect(within(card).getByLabelText(msg("ai-capabilities-card-send-postings-to-online-services"))).toBeChecked();
    expect(within(card).getByLabelText("Use OpenAI API")).not.toBeChecked();

    const test = within(card).getByRole("button", { name: "Test OpenAI API" });
    expect(test).toBeDisabled();
    expect(test).toHaveAttribute("title", "Turn OpenAI API on to use it");
    await userEvent.click(test);
    expect(mocked.testCloudLLMProfile).not.toHaveBeenCalled();
  });

  it("tests a service only once both switches agree", async () => {
    mocked.cloudLLMProfiles.mockResolvedValue(oneService(true));
    mocked.intelligence.mockResolvedValue(withEgress(true));
    mocked.testCloudLLMProfile.mockResolvedValue(cloudModelTestResultFixture);
    mount();

    const card = await screen.findByRole("region", { name: "Extended capabilities" });
    const test = within(card).getByRole("button", { name: "Test OpenAI API" });
    expect(test).toBeEnabled();
    expect(test).not.toHaveAttribute("title");

    await userEvent.click(test);
    expect(mocked.testCloudLLMProfile).toHaveBeenCalledWith("c1");
    expect(await within(card).findByText(/connection ready · 240 ms/)).toBeInTheDocument();
  });

  it("keeps setup reachable while every switch is off — it is the only way back on", async () => {
    mocked.cloudLLMProfiles.mockResolvedValue(oneService(false));
    mocked.intelligence.mockResolvedValue(withEgress(false));
    mount();

    const card = await screen.findByRole("region", { name: "Extended capabilities" });
    // Nothing is on...
    expect(within(card).getByLabelText("Use your own model")).not.toBeChecked();
    expect(within(card).getByLabelText(msg("ai-capabilities-card-send-postings-to-online-services"))).not.toBeChecked();
    expect(within(card).getByLabelText("Use OpenAI API")).not.toBeChecked();
    // ...and every path to changing that is still open. Gating configuration
    // behind the switch it configures is a row that can never be turned on.
    expect(within(card).getByLabelText("Use your own model")).toBeEnabled();
    expect(within(card).getByRole("button", { name: "Configure your own model" })).toBeEnabled();
    expect(within(card).getByRole("button", { name: "Configure OpenAI API" })).toBeEnabled();
    expect(within(card).getByRole("button", { name: "Add" })).toBeEnabled();
  });

  it("a saved service appears beneath the permission switch", async () => {
    mocked.cloudLLMProfiles.mockResolvedValue({ profiles: [cloudModelProfileFixture] });
    mount();

    const card = await screen.findByRole("region", { name: "Extended capabilities" });
    expect(
      await within(card).findByLabelText(msg("ai-capabilities-card-send-postings-to-online-services")),
    ).not.toBeChecked();
    expect(within(card).getByLabelText("Use OpenAI API")).toBeInTheDocument();
  });

  it("loads the selected local profile into the draft before saving it", async () => {
    const first = { ...localModelProfileFixture, id: "p1", name: "Local Ornith", model: "ornith-model" };
    const second = { ...first, id: "p2", name: "Local Qwen", model: "qwen-model" };
    const firstState = { enabled: true, active_profile_id: "p1", profiles: [first, second] };
    const secondState = { ...firstState, active_profile_id: "p2" };
    mocked.localLLMProfiles.mockResolvedValue(firstState);
    mocked.selectLocalLLMProfile.mockResolvedValue(secondState);
    mocked.updateLocalLLMProfile.mockResolvedValue(second);
    mount();

    const card = await screen.findByRole("region", { name: "Extended capabilities" });
    await userEvent.click(within(card).getByRole("button", { name: "Configure your own model" }));
    const dialog = screen.getByRole("dialog", { name: "Configure your own model" });
    expect(within(dialog).getByLabelText("Name")).toHaveValue("Local Ornith");

    await userEvent.click(within(dialog).getByLabelText("Use Local Qwen"));
    await waitFor(() => expect(within(dialog).getByLabelText("Name")).toHaveValue("Local Qwen"));
    expect(within(dialog).getByLabelText("Model ID")).toHaveValue("qwen-model");
    await userEvent.click(within(dialog).getByRole("button", { name: "Save" }));

    expect(mocked.updateLocalLLMProfile).toHaveBeenCalledWith(
      "p2",
      expect.objectContaining({ name: "Local Qwen", model: "qwen-model" }),
    );
  });

  it("never deletes a saved connection on one click, and names it on the second", async () => {
    mocked.deleteLocalLLMProfile.mockResolvedValue({ enabled: false, active_profile_id: null, profiles: [] });
    mount();

    const card = await screen.findByRole("region", { name: "Extended capabilities" });
    await userEvent.click(within(card).getByRole("button", { name: "Configure your own model" }));
    const dialog = screen.getByRole("dialog", { name: "Configure your own model" });

    // First click arms only. A saved connection is not recoverable from the
    // row that lost it, and this button sits in the same strip as Save.
    await userEvent.click(within(dialog).getByRole("button", { name: "Delete" }));
    expect(mocked.deleteLocalLLMProfile).not.toHaveBeenCalled();

    // The armed button names the connection it is about to remove.
    const armed = within(dialog).getByRole("button", {
      name: msg("ai-cloud-dialog-delete", { choice: "yes", name: "Qwen3.5 (9B-4bit)" }),
    });
    await userEvent.click(armed);
    expect(mocked.deleteLocalLLMProfile).toHaveBeenCalledWith("p1");
  });

  it("blames the action that actually failed, not whichever one is spelled in the markup", async () => {
    mocked.testLocalLLMProfile.mockRejectedValue(
      new ApiError("Could not reach the local model: All connection attempts failed", 502, "model-unreachable"),
    );
    mount();

    const card = await screen.findByRole("region", { name: "Extended capabilities" });
    await userEvent.click(within(card).getByRole("button", { name: "Configure your own model" }));
    const dialog = screen.getByRole("dialog", { name: "Configure your own model" });

    await userEvent.click(within(dialog).getByRole("button", { name: "Test connection" }));

    // Save, delete and test all write one `error` slot. A failed probe must
    // not report "Could not save", a claim about an action nobody took.
    const alert = await within(dialog).findByRole("alert");
    expect(alert).toHaveTextContent(msg("ai-local-model-dialog-could-not-reach-the-model"));
    expect(alert).not.toHaveTextContent("Couldn't save");
    expect(alert).toHaveTextContent(msg("error-model-unreachable"));
    expect(alert).not.toHaveTextContent("All connection attempts failed");
  });

  it("tests the unsaved local-model draft shown in the dialog", async () => {
    mocked.testLocalLLMProfile.mockResolvedValue({ ...localModelTestResultFixture, profile_id: "p1" });
    mount();

    const card = await screen.findByRole("region", { name: "Extended capabilities" });
    await userEvent.click(within(card).getByRole("button", { name: "Configure your own model" }));
    const dialog = screen.getByRole("dialog", { name: "Configure your own model" });
    await userEvent.clear(within(dialog).getByLabelText("Model ID"));
    await userEvent.type(within(dialog).getByLabelText("Model ID"), "draft-model");
    await userEvent.click(within(dialog).getByRole("button", { name: "Test connection" }));

    expect(mocked.testLocalLLMProfile).toHaveBeenCalledWith(
      "p1",
      expect.objectContaining({ model: "draft-model" }),
    );
    expect(await within(dialog).findByText("Connection succeeded")).toBeInTheDocument();
  });

  it("does not show an enabled preference with no local profile as switched on", async () => {
    mocked.localLLMProfiles.mockResolvedValue({ enabled: true, active_profile_id: null, profiles: [] });
    mocked.localServerStatus.mockResolvedValue({
      ...localServerStatusFixture,
      installed: false, binary: null, managed: false, profile_id: null, provider: null, model: null,
      base_url: null, state: "not_configured", reachable: false, detail: "No local model connection is saved.",
    });
    mount();

    const card = await screen.findByRole("region", { name: "Extended capabilities" });
    expect(within(card).getByLabelText("Use your own model")).not.toBeChecked();
  });

  it("turning your own model on with nothing saved opens setup, and saving turns it on", async () => {
    const empty = { enabled: true, active_profile_id: null, profiles: [] };
    const saved = { ...empty, active_profile_id: "p1", profiles: [{ ...localModelProfileFixture, id: "p1" }] };
    mocked.localLLMProfiles.mockResolvedValue(empty);
    mount();

    const card = await screen.findByRole("region", { name: "Extended capabilities" });
    const own = within(card).getByLabelText("Use your own model");
    // Off like every other off switch, not greyed out as unavailable.
    expect(own).toBeEnabled();
    await userEvent.click(own);

    const dialog = screen.getByRole("dialog", { name: "Configure your own model" });
    // The preference already says "use it"; only a saved connection is missing.
    expect(mocked.setLocalLLMEnabled).not.toHaveBeenCalled();
    expect(own).not.toBeChecked();

    mocked.addLocalLLMProfile.mockResolvedValue(saved.profiles[0]);
    mocked.localLLMProfiles.mockResolvedValue(saved);
    await userEvent.click(within(dialog).getByRole("button", { name: "Save" }));
    expect(mocked.addLocalLLMProfile).toHaveBeenCalledOnce();
    await waitFor(() => expect(own).toBeChecked());
  });

  it("turning a saved model on switches it on and opens its setup", async () => {
    mocked.setLocalLLMEnabled.mockResolvedValue({
      enabled: true,
      active_profile_id: "p1",
      profiles: [{ ...localModelProfileFixture, id: "p1", name: "Qwen3.5 (9B-4bit)" }],
    });
    mount();

    const card = await screen.findByRole("region", { name: "Extended capabilities" });
    const own = within(card).getByLabelText("Use your own model");
    expect(own).not.toBeChecked();
    await userEvent.click(own);

    expect(mocked.setLocalLLMEnabled).toHaveBeenCalledExactlyOnceWith(true);
    expect(screen.getByRole("dialog", { name: "Configure your own model" })).toBeInTheDocument();
    await waitFor(() => expect(own).toBeChecked());
  });

  it("a connection saved while the switch's own save is still out stays on when that save answers", async () => {
    const off = { enabled: false, active_profile_id: null, profiles: [] };
    const saved = { enabled: true, active_profile_id: "p1", profiles: [{ ...localModelProfileFixture, id: "p1" }] };
    mocked.localLLMProfiles.mockResolvedValue(off);
    let answer!: (state: typeof off) => void;
    mocked.setLocalLLMEnabled.mockReturnValue(new Promise((resolve) => (answer = resolve)));
    mount();

    const card = await screen.findByRole("region", { name: "Extended capabilities" });
    const own = within(card).getByLabelText("Use your own model");
    await userEvent.click(own);
    expect(mocked.setLocalLLMEnabled).toHaveBeenCalledExactlyOnceWith(true);

    const dialog = screen.getByRole("dialog", { name: "Configure your own model" });
    mocked.addLocalLLMProfile.mockResolvedValue(saved.profiles[0]);
    mocked.localLLMProfiles.mockResolvedValue(saved);
    await userEvent.click(within(dialog).getByRole("button", { name: "Save" }));
    await waitFor(() => expect(own).toBeChecked());

    // The switch's save answers last, with the state from before the connection.
    await act(async () => answer({ ...off, enabled: true }));
    expect(own).toBeChecked();
  });

  it("turning your own model off opens nothing", async () => {
    const on = {
      enabled: true,
      active_profile_id: "p1",
      profiles: [{ ...localModelProfileFixture, id: "p1", name: "Qwen3.5 (9B-4bit)" }],
    };
    mocked.localLLMProfiles.mockResolvedValue(on);
    mocked.setLocalLLMEnabled.mockResolvedValue({ ...on, enabled: false });
    mount();

    const card = await screen.findByRole("region", { name: "Extended capabilities" });
    const own = within(card).getByLabelText("Use your own model");
    await waitFor(() => expect(own).toBeChecked());
    await userEvent.click(own);

    expect(mocked.setLocalLLMEnabled).toHaveBeenCalledExactlyOnceWith(false);
    expect(screen.queryByRole("dialog")).toBeNull();
    await waitFor(() => expect(own).not.toBeChecked());
  });

  describe("the Apple Intelligence row", () => {
    /** The row's line under its name, for a built-in model in `state`. */
    const appleLine = async (state: IntelligenceStatus["availability"]["state"]) => {
      mocked.intelligence.mockResolvedValue({ ...status, availability: { state, ok: false, detail: null } });
      mount();
      const card = await screen.findByRole("region", { name: msg("ai-capabilities-card-extended-capabilities-2") });
      const toggle = await within(card).findByLabelText(msg("ai-capabilities-card-enable-apple-intelligence"));
      return toggle.closest(".intel-cap")?.querySelector(".intel-cap-sub")?.textContent;
    };

    it.each([
      ["apple_intelligence_disabled", () => msg("ai-capabilities-card-apple-off-in-system-settings"), () => msg("ai-availability-apple-intelligence-disabled")],
      ["model_not_ready", () => msg("ai-capabilities-card-apple-downloading"), () => msg("ai-availability-model-not-ready")],
      ["sdk_absent", () => msg("ai-capabilities-card-apple-needs-macos"), () => msg("ai-availability-sdk-absent")],
      ["device_ineligible", () => msg("ai-capabilities-card-apple-not-supported"), () => msg("ai-availability-device-ineligible")],
    ] as const)("says %s as its short state word, not the availability sentence", async (state, word, sentence) => {
      const line = await appleLine(state);
      expect(line).toBe(msg("ai-capabilities-card-experimental-we-are-still-testing", { value: word() }));
      expect(line).not.toContain(sentence().replace(/\.$/, ""));
    });

    it("says only experimental while its own switch is off, which the switch already shows", async () => {
      const line = await appleLine("disabled_by_flag");
      expect(line).toBe(msg("ai-capabilities-card-apple-experimental"));
      expect(line).not.toContain(msg("ai-capabilities-card-apple-off-in-system-settings"));
      expect(line).not.toContain(msg("ai-availability-disabled-by-flag").replace(/\.$/, ""));
    });

    it("falls back to the availability sentence, without its last full stop, for a state with no short word", async () => {
      const sentence = msg("ai-availability-not-configured");
      expect(sentence).toMatch(/\.$/);
      const line = await appleLine("not_configured");
      expect(line).toBe(msg("ai-capabilities-card-experimental-we-are-still-testing", { value: sentence.slice(0, -1) }));
      expect(line).not.toMatch(/\.\s*·/);
    });

    it("drops a full-width full stop the same way", async () => {
      await activate("zh-Hans");
      try {
        const sentence = msg("ai-availability-not-configured");
        expect(sentence).toMatch(/。$/);
        const line = await appleLine("not_configured");
        expect(line).toBe(msg("ai-capabilities-card-experimental-we-are-still-testing", { value: sentence.slice(0, -1) }));
        expect(line).not.toMatch(/。\s*·/);
      } finally {
        await activate("en");
      }
    });
  });

  describe("starting your own model's server", () => {
    const stopped = {
      ...localServerStatusFixture,
      enabled: true,
      profile_id: "p1",
      state: "server_unreachable" as const,
      reachable: false,
    };
    const startAnswer = (over: Partial<LocalServerControlResult>): LocalServerControlResult => ({
      ...stopped, action: "start", action_ok: false, action_detail: "", action_timed_out: false, ...over,
    });

    beforeEach(() => {
      // Your own model is on with a saved connection, and its managed server is stopped: Start is live.
      mocked.localLLMProfiles.mockResolvedValue({
        enabled: true,
        active_profile_id: "p1",
        profiles: [{ ...localModelProfileFixture, id: "p1", name: "Qwen3.5 (9B-4bit)" }],
      });
      mocked.localServerStatus.mockResolvedValue(stopped);
      vi.useFakeTimers({ shouldAdvanceTime: true });
    });
    afterEach(() => {
      vi.useRealTimers();
    });

    const clickStart = async () => {
      const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
      mount();
      const card = await screen.findByRole("region", { name: msg("ai-capabilities-card-extended-capabilities-2") });
      const start = await within(card).findByRole("button", { name: msg("ai-capabilities-card-start", { choice: "v3" }) });
      await waitFor(() => expect(start).toBeEnabled());
      await user.click(start);
      expect(mocked.controlLocalServer).toHaveBeenCalledExactlyOnceWith("start");
      return card;
    };

    it("a start past its time limit says the server is still starting, and checks again after 30 seconds", async () => {
      mocked.controlLocalServer.mockResolvedValue(startAnswer({ action_timed_out: true }));
      const card = await clickStart();

      const alert = await within(card).findByRole("alert");
      expect(alert).toHaveTextContent(msg("ai-local-server-start-pending"));
      expect(alert).not.toHaveTextContent(msg("ai-local-server-action-failed", { action: "start" }));

      // The server came up meanwhile: the next probe says so.
      const probes = mocked.localServerStatus.mock.calls.length;
      mocked.localServerStatus.mockResolvedValue({ ...stopped, state: "available", reachable: true });
      // The clock also runs in real time (`shouldAdvanceTime`), so the early
      // check leaves a few seconds of headroom before the 30-second mark.
      await act(async () => { vi.advanceTimersByTime(25_000); });
      expect(mocked.localServerStatus).toHaveBeenCalledTimes(probes);
      await act(async () => { vi.advanceTimersByTime(5_000); });
      expect(mocked.localServerStatus).toHaveBeenCalledTimes(probes + 1);
      expect(
        await within(card).findByRole("button", { name: msg("ai-capabilities-card-start", { choice: "v2" }) }),
      ).toBeEnabled();
      // The row now says the server runs; the "still starting" line goes with the recheck.
      expect(within(card).queryByText(msg("ai-local-server-start-pending"))).toBeNull();
    });

    it("a slow start's second look is dropped when the card closes first", async () => {
      mocked.controlLocalServer.mockResolvedValue(startAnswer({ action_timed_out: true }));
      const card = await clickStart();
      await within(card).findByRole("alert");

      const probes = mocked.localServerStatus.mock.calls.length;
      cleanup();
      await act(async () => { vi.advanceTimersByTime(30_000); });
      expect(mocked.localServerStatus).toHaveBeenCalledTimes(probes);
    });

    it("a start that fails inside its time limit says it failed, and does not wait for it", async () => {
      mocked.controlLocalServer.mockResolvedValue(startAnswer({ action_ok: false, action_timed_out: false }));
      const card = await clickStart();

      const alert = await within(card).findByRole("alert");
      expect(alert).toHaveTextContent(msg("ai-local-server-action-failed", { action: "start" }));
      expect(alert).not.toHaveTextContent(msg("ai-local-server-start-pending"));

      const probes = mocked.localServerStatus.mock.calls.length;
      await act(async () => { vi.advanceTimersByTime(30_000); });
      expect(mocked.localServerStatus).toHaveBeenCalledTimes(probes);
    });
  });
});

describe("the AI screen in the reader's language", () => {
  afterEach(() => activate("en"));

  /* A built-in model's test that found a euro band: what the example states,
     what the model read, and the line from the posting it read it in. */
  const found = {
    ok: true,
    prefiltered: false,
    grounded: true,
    rejected_ungrounded: false,
    answered_by: "apple_fm",
    availability: status.availability,
    expected: { base_min: 150_000, base_max: 190_000, currency: "EUR" },
    extracted: {
      base_min: 150_000, base_max: 190_000, bonus_pct: null, confidence: "high", currency: "EUR", disclosed: true,
      pay_basis: "base", pay_period: "year", source_snippet: "150.000 € a 190.000 € al año",
    },
    input_tokens: null,
    latency_ms: 420,
    left_device: false,
    model_id: "apple-fm-on-device",
    origin: "on_device",
    output_tokens: null,
    prompt_version: "v5",
    raw: {},
    route_attempts: [],
    route_reason: null,
    truncated: false,
    used_sample: true,
  } satisfies IntelligenceTestResult;

  const capabilities = () => screen.findByRole("region", { name: msg("ai-capabilities-card-extended-capabilities-2") });

  it("counts the roles added today inside one sentence, whether one or many", async () => {
    mocked.intelligenceFit.mockResolvedValue({ ...fit, embedded_today: 1 });
    mount();
    const card = await screen.findByRole("region", { name: msg("ai-intelligence-section-fit-ranking-2") });
    await waitFor(() => expect(card).toHaveTextContent(msg("ai-intelligence-section-new-roles-added-today", { count: 1, n: "1" })));
    expect(card).not.toHaveTextContent("1 new roles");
  });

  it("says the built-in model is ready, and what its test found, in Spanish words and the posting's currency", async () => {
    await activate("es");
    mocked.testIntelligence.mockResolvedValue(found);
    mount();
    const card = await capabilities();
    await waitFor(() =>
      expect(card).toHaveTextContent(msg("ai-capabilities-card-experimental-we-are-still-testing", { value: msg("ai-capabilities-card-ready") })));
    expect(card).not.toHaveTextContent(/\bready\b/);

    await userEvent.click(within(card).getByRole("button", { name: msg("ai-capabilities-card-test-apple-intelligence") }));
    const result = await within(card).findByRole("status");
    expect(result).toHaveTextContent(msg("ai-capabilities-card-found-pay", { band: "", basis: "base", period: "year" }).trim());
    expect(result).not.toHaveTextContent(/· base · year/);
    expect(result).toHaveTextContent("€");
    expect(result).not.toHaveTextContent(/\$|EUR/);
  });

  it("names the model that could not be downloaded in the reader's words, even before one was chosen", async () => {
    await activate("es");
    // No model chosen yet: the server names no tier, so the line has none to name.
    const unpinned = {
      ...status.matching, status: "missing", tier: null, chosen_by: "auto", detected_ram_bytes: null, job_phase: "none", reembedding: false,
    } as IntelligenceStatus["matching"];
    mocked.intelligence.mockResolvedValue({ ...status, matching: unpinned });
    mount();
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(msg("ai-matching-model-could-not-be-downloaded"));
    expect(alert).not.toHaveTextContent(/\bmodel\b/);
  });

  it("counts no capabilities in the card's head: each row's switch shows its own state", async () => {
    mount();
    const card = await capabilities();
    await within(card).findByLabelText(msg("ai-capabilities-card-enable-apple-intelligence"));
    expect(card.querySelector(".intel-head .intel-aside")).toBeNull();
    expect(card.querySelector(".intel-head")?.textContent).not.toMatch(/\d+ of \d+ on/);
  });
});
