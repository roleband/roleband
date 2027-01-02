import { act, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { AgentAccessState, PicksState, Stats } from "../../api";
import { ToastProvider } from "../../ui";
import { agentAccessFixture, picksSetupFixture, picksStateFixture } from "../../test/fixtures";
import { msg } from "../../test/msg";
import { ONBOARD_POLL_MS, TopPicksOnboarding } from "./TopPicksOnboarding";

const picksState = vi.fn<() => Promise<PicksState>>();
const agentAccess = vi.fn<() => Promise<AgentAccessState>>();
const setAgentAccess = vi.fn<(access: { enabled: boolean; allow_writes?: boolean }) => Promise<AgentAccessState>>();
const patchAgentAccess = vi.fn<(choices: { groups?: Record<string, string> }) => Promise<AgentAccessState>>();
vi.mock("../../api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../../api")>()),
  api: {
    picksState: () => picksState(),
    agentAccess: () => agentAccess(),
    setAgentAccess: (access: { enabled: boolean; allow_writes?: boolean }) => setAgentAccess(access),
    patchAgentAccess: (choices: { groups?: Record<string, string> }) => patchAgentAccess(choices),
  },
}));

let stats: Pick<Stats, "new_today"> | null = null;
vi.mock("../../context/MissionState", () => ({ useMissionStats: () => stats }));

const SENTENCE = msg("picks-onboard-sentence", { command: "~/.local/bin/roleband connect --apply" });
const SHORT = msg("picks-onboard-sentence-connected");
const copyField = (text: string) => screen.getByRole("button", { name: msg("shared-copy-text", { text }) });
const queryCopyField = (text: string) => screen.queryByRole("button", { name: msg("shared-copy-text", { text }) });
const allowSwitch = () => screen.getByRole("checkbox", { name: msg("ai-assistants-card-allow-assistant-apps-to-connect") });
const tuningSwitch = () => screen.getByRole("checkbox", { name: msg("ai-access-dialog-tuning-the-radar") });
/** The assistants whose marks lead a field, in order: the Codex app's mark is
 *  the even-odd one, its prompt cut out of the cloud. */
const marksIn = (field: HTMLElement) =>
  [...field.querySelectorAll(".ui-copy-field-lead .ui-company-icon")].map((mark) =>
    mark.querySelector("path")?.getAttribute("fill-rule") === "evenodd" ? "codex" : "claude-code");
const terminalIn = (field: HTMLElement) => field.querySelector(".ui-copy-field-lead svg.lucide-square-terminal");

/** Access on, and each named app in the state given. */
function access(apps: Partial<Record<"claude-code" | "codex" | "other", Partial<AgentAccessState["apps"][number]>>> = {}, enabled = true): AgentAccessState {
  return {
    ...agentAccessFixture,
    enabled,
    allow_writes: enabled,
    apps: agentAccessFixture.apps.map((app) => ({ ...app, ...apps[app.app] })),
  };
}

beforeEach(() => {
  stats = { new_today: 534 };
  picksState.mockReset().mockReturnValue(new Promise(() => {}));
  agentAccess.mockReset().mockResolvedValue(access());
  setAgentAccess.mockReset();
  patchAgentAccess.mockReset();
});

function renderOnboarding(picks: PicksState = picksStateFixture(), onPicksChange = vi.fn()) {
  const view = render(
    <ToastProvider>
      <TopPicksOnboarding picks={picks} onPicksChange={onPicksChange} />
    </ToastProvider>,
  );
  return { ...view, onPicksChange };
}

/** Lets the first poll's answers land. */
const settle = () => act(async () => {});

describe("TopPicksOnboarding before the conversation saves anything", () => {
  it("introduces Top picks and gives the one sentence to say, connecting and starting setup", async () => {
    renderOnboarding();
    await settle();
    expect(screen.getByRole("heading", { level: 2, name: msg("picks-onboard-headline") })).toBeVisible();
    expect(screen.getByText(msg("picks-onboard-line"))).toBeVisible();
    expect(copyField(SENTENCE)).toHaveTextContent("~/.local/bin/roleband connect --apply");
    expect(screen.getByText(msg("picks-onboard-waiting"))).toHaveAttribute("role", "status");
    expect(screen.getByText(msg("picks-onboard-footnote"))).toBeVisible();
    const steps = screen.getByRole("list", { name: msg("shared-onboard-steps") });
    const items = within(steps).getAllByRole("listitem");
    expect(items.map((item) => item.textContent)).toEqual([
      `1${msg("picks-onboard-step-say")}`, `2${msg("picks-onboard-step-arrive")}`,
    ]);
    expect(items[0]).toHaveAttribute("aria-current", "step");
    expect(items[1]).not.toHaveAttribute("aria-current");
  });

  it("names the apps it works with by their own marks inside the sentence's field, drawn alike, never a stand-in letter", async () => {
    renderOnboarding();
    await settle();
    const field = copyField(SENTENCE);
    // The marks are inside the field the person copies, before the sentence,
    // and the label over it carries none.
    expect(field).toHaveAccessibleDescription(msg("picks-onboard-works-with"));
    const lead = field.querySelector<HTMLElement>(".ui-copy-field-lead")!;
    expect(lead).toHaveAttribute("aria-hidden", "true");
    expect(lead.compareDocumentPosition(field.querySelector("code")!) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(screen.getByText(msg("picks-onboard-say")).parentElement!.querySelector(".ui-company-icon")).toBeNull();
    expect(marksIn(field)).toEqual(["claude-code", "codex"]);
    expect(terminalIn(field)).toBeNull();
    expect(lead.querySelector("[data-letter]")).toBeNull();
    // Claude's and the Codex app's: one-colour marks of one size, no picture
    // with colours of its own beside a mark that greys.
    const drawn = [...lead.querySelectorAll<HTMLElement>(".ui-company-icon")];
    expect(lead.querySelector("img")).toBeNull();
    expect(drawn.map((mark) => mark.querySelector("svg path")?.getAttribute("fill"))).toEqual(["currentColor", "currentColor"]);
    expect(drawn.map((mark) => mark.style.width)).toEqual(["16px", "16px"]);
    // Each takes its own brand colour under the pointer.
    expect(drawn[0].style.getPropertyValue("--brand-l")).not.toBe(drawn[1].style.getPropertyValue("--brand-l"));
  });

  it("never promises that nothing comes until new roles arrive", async () => {
    const { container } = renderOnboarding();
    await settle();
    expect(container.textContent).not.toMatch(/until new/i);
  });

  it("draws today's count of new roles over the field, and leaves both out when none is counted", async () => {
    const { unmount } = renderOnboarding();
    await settle();
    expect(screen.getByText("534")).toBeVisible();
    expect(screen.getByText(msg("picks-onboard-count", { count: 534 }))).toBeVisible();
    unmount();

    stats = { new_today: 0 };
    renderOnboarding();
    await settle();
    expect(screen.queryByText(msg("picks-onboard-count", { count: 0 }))).toBeNull();
    expect(screen.queryByText("0")).toBeNull();
  });

  it("shows an example pick's two reasons, each with its first fact set apart", async () => {
    renderOnboarding();
    await settle();
    const lead = screen.getByText(msg("picks-onboard-reason-work-lead"));
    expect(lead.tagName).toBe("B");
    expect(lead.closest("li")).toHaveTextContent(
      msg("picks-onboard-reason-work", { lead: msg("picks-onboard-reason-work-lead") }),
    );
    expect(screen.getByText(msg("picks-onboard-reason-more-lead")).closest("li")).toHaveTextContent(
      msg("picks-onboard-reason-more", { lead: msg("picks-onboard-reason-more-lead") }),
    );
  });

  it("asks a connected assistant only for setup, and keeps waiting on it to begin", async () => {
    agentAccess.mockResolvedValue(access({ "claude-code": { connection: "connected" } }));
    renderOnboarding();
    await settle();
    expect(copyField(SHORT)).toBeVisible();
    // Said in the assistant that is connected, so its mark alone leads it.
    expect(marksIn(copyField(SHORT))).toEqual(["claude-code"]);
    expect(copyField(SHORT)).toHaveAccessibleDescription(msg("picks-onboard-in-host", { host: "Claude Code" }));
    expect(queryCopyField(SENTENCE)).toBeNull();
    expect(screen.queryByRole("button", { name: msg("picks-onboard-terminal") })).toBeNull();
    // Setup has still said nothing, so the foot waits: a host's files say it
    // is installed, never that it is at work here.
    expect(screen.getByText(msg("picks-onboard-waiting"))).toHaveAttribute("role", "status");
  });

  it("leads the short sentence with every assistant that is connected, since it works in either", async () => {
    agentAccess.mockResolvedValue(access({ "claude-code": { connection: "connected" }, codex: { connection: "connected" } }));
    renderOnboarding();
    await settle();
    expect(marksIn(copyField(SHORT))).toEqual(["claude-code", "codex"]);
    expect(copyField(SHORT)).toHaveAccessibleDescription(msg("picks-onboard-works-with"));
  });

  it("takes the sentence from a host's files while assistant apps may not connect, and claims no connection", async () => {
    agentAccess.mockResolvedValue(access({ "claude-code": { connection: "connected" } }, false));
    renderOnboarding();
    await settle();
    expect(screen.getByRole("checkbox", { name: msg("ai-assistants-card-allow-assistant-apps-to-connect") })).not.toBeChecked();
    // The files are in order either way, so the command is not asked for again.
    expect(copyField(SHORT)).toBeVisible();
    expect(queryCopyField(SENTENCE)).toBeNull();
    expect(screen.queryByRole("button", { name: msg("picks-onboard-terminal") })).toBeNull();
    const live = screen.getByText(msg("picks-onboard-waiting"));
    expect(live).toBeVisible();
    expect(live).not.toHaveClass("is-connected");
  });

  it("keeps the whole sentence for an assistant whose connection needs the command again", async () => {
    agentAccess.mockResolvedValue(access({ "claude-code": { connection: "rule_missing" }, codex: { connection: "outdated" } }));
    renderOnboarding();
    await settle();
    expect(copyField(SENTENCE)).toBeVisible();
    expect(screen.getByText(msg("picks-onboard-waiting"))).toBeVisible();
  });

  it("offers the switch for assistant apps first while it is off, and turns it on as Settings does", async () => {
    agentAccess.mockResolvedValue(access({}, false));
    setAgentAccess.mockResolvedValue(access());
    renderOnboarding();
    await settle();
    const allow = allowSwitch();
    expect(allow).not.toBeChecked();
    expect(screen.getByText(msg("picks-onboard-access"))).toBeVisible();
    expect(copyField(SENTENCE)).toBeVisible();
    await userEvent.click(allow);
    expect(setAgentAccess).toHaveBeenCalledExactlyOnceWith({ enabled: true, allow_writes: true });
    // It stays where it was turned on, on, its name unchanged; what it lets
    // the assistant do is said only while it is off.
    expect(allowSwitch()).toBeChecked();
    expect(screen.queryByRole("checkbox", { name: msg("ai-access-dialog-tuning-the-radar") })).toBeNull();
    expect(screen.queryByText(msg("picks-onboard-access"))).toBeNull();
  });

  it("turns assistant apps off again from the same switch, as Settings does, and on once more", async () => {
    agentAccess.mockResolvedValue(access({}, false));
    setAgentAccess.mockResolvedValueOnce(access()).mockResolvedValueOnce(access({}, false)).mockResolvedValueOnce(access());
    renderOnboarding();
    await settle();
    await userEvent.click(allowSwitch());
    expect(allowSwitch()).toBeChecked();
    await userEvent.click(allowSwitch());
    expect(setAgentAccess).toHaveBeenLastCalledWith({ enabled: false, allow_writes: false });
    expect(allowSwitch()).not.toBeChecked();
    expect(screen.getByText(msg("picks-onboard-access"))).toBeVisible();
    await userEvent.click(allowSwitch());
    expect(setAgentAccess).toHaveBeenLastCalledWith({ enabled: true, allow_writes: true });
    expect(setAgentAccess).toHaveBeenCalledTimes(3);
    expect(allowSwitch()).toBeChecked();
    expect(patchAgentAccess).not.toHaveBeenCalled();
  });

  it("leaves the switch as it was when a save fails, and says why", async () => {
    agentAccess.mockResolvedValue(access({}, false));
    setAgentAccess.mockRejectedValue(new Error("engine away"));
    renderOnboarding();
    await settle();
    await userEvent.click(allowSwitch());
    expect(allowSwitch()).not.toBeChecked();
    expect(allowSwitch()).toBeEnabled();
    expect(await screen.findByText(msg("error-generic"))).toBeVisible();
  });

  it("follows a change made elsewhere while it is on screen, and stays", async () => {
    vi.useFakeTimers();
    try {
      agentAccess.mockResolvedValueOnce(access({}, false)).mockResolvedValueOnce(access()).mockResolvedValueOnce(access({}, false));
      renderOnboarding();
      await settle();
      expect(allowSwitch()).not.toBeChecked();
      await act(async () => {
        vi.advanceTimersByTime(ONBOARD_POLL_MS);
      });
      expect(allowSwitch()).toBeChecked();
      await act(async () => {
        vi.advanceTimersByTime(ONBOARD_POLL_MS);
      });
      expect(allowSwitch()).not.toBeChecked();
    } finally {
      vi.useRealTimers();
    }
  });

  it("turns on the radar's changes too when the switch finds them off", async () => {
    agentAccess.mockResolvedValue(access({}, false));
    setAgentAccess.mockResolvedValue({ ...access(), groups: { ...agentAccessFixture.groups, tuning_radar: "off" } });
    patchAgentAccess.mockResolvedValue(access());
    renderOnboarding();
    await settle();
    await userEvent.click(allowSwitch());
    expect(patchAgentAccess).toHaveBeenCalledExactlyOnceWith({ groups: { tuning_radar: "on" } });
    expect(allowSwitch()).toBeChecked();
  });

  for (const [what, refusing] of [
    ["makes no changes", { allow_writes: false }],
    ["may not tune the radar", { groups: { ...agentAccessFixture.groups, tuning_radar: "off" as const } }],
  ] as const) {
    it(`asks for the radar's changes alone when a connection ${what}, since setup saves through them`, async () => {
      agentAccess.mockResolvedValue({ ...access(), ...refusing });
      patchAgentAccess.mockResolvedValue(access());
      renderOnboarding();
      await settle();
      expect(screen.queryByRole("checkbox", { name: msg("ai-assistants-card-allow-assistant-apps-to-connect") })).toBeNull();
      const tuning = screen.getByRole("checkbox", { name: msg("ai-access-dialog-tuning-the-radar") });
      expect(tuning).not.toBeChecked();
      await userEvent.click(tuning);
      expect(patchAgentAccess).toHaveBeenCalledExactlyOnceWith({ groups: { tuning_radar: "on" } });
      expect(setAgentAccess).not.toHaveBeenCalled();
      expect(tuningSwitch()).toBeChecked();
      // Off again turns the radar's changes off and leaves the connection be.
      patchAgentAccess.mockResolvedValue({ ...access(), groups: { ...agentAccessFixture.groups, tuning_radar: "off" } });
      await userEvent.click(tuningSwitch());
      expect(patchAgentAccess).toHaveBeenLastCalledWith({ groups: { tuning_radar: "off" } });
      expect(setAgentAccess).not.toHaveBeenCalled();
      expect(tuningSwitch()).not.toBeChecked();
    });
  }

  it("keeps \"Tuning the radar\" after a reload, so turning it off leaves assistant apps connected", async () => {
    agentAccess.mockResolvedValue({ ...access(), groups: { ...agentAccessFixture.groups, tuning_radar: "off" } });
    patchAgentAccess.mockResolvedValue(access());
    const first = renderOnboarding();
    await settle();
    await userEvent.click(tuningSwitch());
    expect(tuningSwitch()).toBeChecked();
    first.unmount();
    // The reload finds everything allowed, which alone would name Settings' switch.
    agentAccess.mockResolvedValue(access());
    renderOnboarding();
    await settle();
    expect(tuningSwitch()).toBeChecked();
    expect(screen.queryByRole("checkbox", { name: msg("ai-assistants-card-allow-assistant-apps-to-connect") })).toBeNull();
    patchAgentAccess.mockResolvedValue({ ...access(), groups: { ...agentAccessFixture.groups, tuning_radar: "off" } });
    await userEvent.click(tuningSwitch());
    expect(patchAgentAccess).toHaveBeenLastCalledWith({ groups: { tuning_radar: "off" } });
    expect(setAgentAccess).not.toHaveBeenCalled();
    expect(tuningSwitch()).not.toBeChecked();
  });

  it("names Settings' switch after a reload once assistant apps may no longer connect, whatever it was shown as", async () => {
    agentAccess.mockResolvedValue({ ...access(), groups: { ...agentAccessFixture.groups, tuning_radar: "off" } });
    const first = renderOnboarding();
    await settle();
    expect(tuningSwitch()).not.toBeChecked();
    first.unmount();
    agentAccess.mockResolvedValue(access({}, false));
    renderOnboarding();
    await settle();
    expect(allowSwitch()).not.toBeChecked();
    expect(screen.queryByRole("checkbox", { name: msg("ai-access-dialog-tuning-the-radar") })).toBeNull();
  });

  it("shows no switch, and the command by its bare name, while access is unknown", async () => {
    agentAccess.mockRejectedValue(new Error("engine away"));
    renderOnboarding();
    await settle();
    expect(screen.queryByRole("checkbox")).toBeNull();
    expect(copyField(msg("picks-onboard-sentence", { command: "roleband connect --apply" }))).toBeVisible();
  });

  it("shows the switch on when the screen opens with assistant apps already allowed, as after a reload", async () => {
    setAgentAccess.mockResolvedValue(access({}, false));
    renderOnboarding();
    await settle();
    expect(allowSwitch()).toBeChecked();
    expect(screen.queryByRole("checkbox", { name: msg("ai-access-dialog-tuning-the-radar") })).toBeNull();
    expect(screen.queryByText(msg("picks-onboard-access"))).toBeNull();
    // And it turns them off from here, as Settings does.
    await userEvent.click(allowSwitch());
    expect(setAgentAccess).toHaveBeenCalledExactlyOnceWith({ enabled: false, allow_writes: false });
    expect(allowSwitch()).not.toBeChecked();
    expect(screen.getByText(msg("picks-onboard-access"))).toBeVisible();
  });

  it("offers Terminal as the fallback: the engine's command for the chosen assistant, then setup in it", async () => {
    agentAccess.mockResolvedValue({
      ...access(),
      connect: [
        { host: "claude-code", command: "~/.local/bin/roleband connect claude-code --apply" },
        { host: "codex", command: "~/.local/bin/roleband connect codex --apply" },
      ],
    });
    renderOnboarding();
    await settle();
    await userEvent.click(screen.getByRole("button", { name: msg("picks-onboard-terminal") }));
    expect(queryCopyField(SENTENCE)).toBeNull();
    expect(copyField("~/.local/bin/roleband connect claude-code --apply")).toBeVisible();
    expect(screen.getByText(msg("picks-onboard-in-host", { host: "Claude Code" }), { selector: ".invite-terminal-label" })).toBeVisible();
    expect(copyField(SHORT)).toBeVisible();
    // Each field carries the app it is pasted into: Terminal for the command,
    // the chosen assistant for the sentence.
    expect(terminalIn(copyField("~/.local/bin/roleband connect claude-code --apply"))).not.toBeNull();
    expect(marksIn(copyField("~/.local/bin/roleband connect claude-code --apply"))).toEqual([]);
    expect(marksIn(copyField(SHORT))).toEqual(["claude-code"]);
    expect(terminalIn(copyField(SHORT))).toBeNull();
    // A screen reader hears where each goes: the marks are for the eye.
    expect(copyField("~/.local/bin/roleband connect claude-code --apply")).toHaveAccessibleDescription(
      msg("picks-onboard-in-terminal-host", { host: "Claude Code" }),
    );
    expect(copyField(SHORT)).toHaveAccessibleDescription(msg("picks-onboard-in-host", { host: "Claude Code" }));

    await userEvent.selectOptions(screen.getByRole("combobox", { name: msg("picks-onboard-terminal-host") }), "codex");
    expect(copyField("~/.local/bin/roleband connect codex --apply")).toBeVisible();
    expect(screen.getByText(msg("picks-onboard-in-host", { host: "Codex" }), { selector: ".invite-terminal-label" })).toBeVisible();
    expect(terminalIn(copyField("~/.local/bin/roleband connect codex --apply"))).not.toBeNull();
    expect(marksIn(copyField(SHORT))).toEqual(["codex"]);
    expect(copyField("~/.local/bin/roleband connect codex --apply")).toHaveAccessibleDescription(
      msg("picks-onboard-in-terminal-host", { host: "Codex" }),
    );
    expect(copyField(SHORT)).toHaveAccessibleDescription(msg("picks-onboard-in-host", { host: "Codex" }));

    await userEvent.click(screen.getByRole("button", { name: msg("picks-onboard-back") }));
    expect(copyField(SENTENCE)).toBeVisible();
    expect(queryCopyField("~/.local/bin/roleband connect codex --apply")).toBeNull();
  });
});

describe("TopPicksOnboarding while setup goes on in the assistant", () => {
  const minutesAgo = (minutes: number) => new Date(Date.now() - minutes * 60_000).toISOString();
  /** Setup at `next`, begun, with Claude Code calling `minutes` ago. */
  const going = (next: PicksState["setup"]["next_step"] = "rules", reading: PicksState["reading"] = null) =>
    picksStateFixture({ setup: picksSetupFixture(next, { started: true }), reading });
  const calling = (minutes: number, app: "claude-code" | "codex" = "claude-code") =>
    agentAccess.mockResolvedValue(access({ [app]: { connection: "connected", last_call_at: minutesAgo(minutes) } }));
  // The first status on the page: the line under the steps, before any copy field's own.
  const status = () => screen.getAllByRole("status")[0];
  const progressLine = () => screen.getByRole("img", { name: msg("picks-onboard-progress") });
  const at = () => Number(progressLine().style.getPropertyValue("--onboard-at"));

  it("says the assistant is starting once it calls Top picks, and takes the sentence away", async () => {
    calling(0);
    renderOnboarding(picksStateFixture({ setup: picksSetupFixture("background", { started: false, lastCallAt: minutesAgo(0) }) }));
    await settle();
    expect(status()).toHaveTextContent(
      msg("picks-onboard-starting", { lead: msg("picks-onboard-starting-lead", { host: "Claude Code" }) }),
    );
    expect(within(status()).getByText(msg("picks-onboard-starting-lead", { host: "Claude Code" })).tagName).toBe("B");
    expect(at()).toBe(0);
    expect(queryCopyField(SENTENCE)).toBeNull();
    expect(queryCopyField(SHORT)).toBeNull();
    // The first screen's headline, line, picture and footnote stay.
    expect(screen.getByRole("heading", { level: 2, name: msg("picks-onboard-headline") })).toBeVisible();
    expect(screen.getByText(msg("picks-onboard-footnote"))).toBeVisible();
    expect(screen.getByText("534")).toBeVisible();
  });

  it("keeps the first screen when an assistant calls for something other than Top picks", async () => {
    calling(0);
    renderOnboarding(picksStateFixture({ setup: picksSetupFixture("background", { started: false }) }));
    await settle();
    expect(copyField(SHORT)).toBeVisible();
    expect(screen.queryByRole("img", { name: msg("picks-onboard-progress") })).toBeNull();
  });

  it("marks step 1 done and draws the way to step 2 as the progress line", async () => {
    calling(1);
    renderOnboarding(going("rules"));
    await settle();
    const steps = screen.getByRole("list", { name: msg("shared-onboard-steps") });
    const items = within(steps).getAllByRole("listitem");
    expect(items.map((item) => item.textContent)).toEqual([msg("picks-onboard-step-say"), `2${msg("picks-onboard-step-arrive")}`]);
    expect(items[0]).toHaveClass("is-done");
    expect(items[0].querySelector("svg")).not.toBeNull();
    expect(within(steps).getByRole("img", { name: msg("picks-onboard-progress") })).toBe(progressLine());
  });

  it("says the assistant is getting to know the person while it saves, the mark a share along", async () => {
    calling(9, "codex");
    renderOnboarding(going("rules"));
    await settle();
    expect(status()).toHaveTextContent(
      msg("picks-onboard-knowing", { lead: msg("picks-onboard-knowing-lead", { host: "Codex" }) }),
    );
    expect(at()).toBeCloseTo(0.25);
    expect(queryCopyField(SHORT)).toBeNull();
    expect(screen.getByText(msg("picks-onboard-footnote"))).toBeVisible();
  });

  it("counts the roles read in the run, lights the card and leaves the footnote out", async () => {
    calling(0);
    const { container } = renderOnboarding(going("trial", { read: 21, total: 50, picks: 0 }));
    await settle();
    expect(status()).toHaveTextContent(
      msg("picks-onboard-reading", { lead: msg("picks-onboard-reading-lead", { host: "Claude Code" }) }),
    );
    expect(screen.getByText("21")).toBeVisible();
    expect(screen.getByText(msg("picks-onboard-reading-count", { total: 50 }))).toBeVisible();
    expect(screen.queryByText("534")).toBeNull();
    expect(screen.queryByText(msg("picks-onboard-footnote"))).toBeNull();
    // The dots are read in order: those behind the one read now dim, the picks among them lit.
    const dots = [...container.querySelectorAll(".invite-dots > i")];
    const now = dots.findIndex((dot) => dot.classList.contains("is-now"));
    expect(now).toBe(Math.round((21 / 50) * dots.length));
    expect(dots.slice(0, now).every((dot) => dot.classList.contains("is-read") || dot.classList.contains("is-lit"))).toBe(true);
    expect(dots.slice(now + 1).every((dot) => dot.className === "")).toBe(true);
    expect(at()).toBeGreaterThan(0.75);
    expect(at()).toBeLessThan(1);
  });

  it("lights as many dots as the run has picks, and one found while the screen is open where the reading was", async () => {
    calling(0);
    const { container, rerender } = renderOnboarding(going("trial", { read: 20, total: 50, picks: 2 }));
    await settle();
    const dots = () => [...container.querySelectorAll(".invite-dots > i")];
    const lit = () => dots().flatMap((dot, i) => (dot.classList.contains("is-lit") ? [i] : []));
    const before = lit();
    expect(before).toHaveLength(2);
    rerender(
      <ToastProvider>
        <TopPicksOnboarding picks={going("trial", { read: 25, total: 50, picks: 3 })} onPicksChange={vi.fn()} />
      </ToastProvider>,
    );
    const now = dots().findIndex((dot) => dot.classList.contains("is-now"));
    expect(lit()).toEqual([...before, now - 1]);
  });

  it("keeps the picks' dots in their places when the chat goes quiet in a run and carries on", async () => {
    vi.useFakeTimers();
    try {
      calling(0);
      const { container, rerender } = renderOnboarding(going("trial", { read: 15, total: 30, picks: 2 }));
      await settle();
      const picks = going("trial", { read: 15, total: 30, picks: 3 });
      rerender(
        <ToastProvider>
          <TopPicksOnboarding picks={picks} onPicksChange={vi.fn()} />
        </ToastProvider>,
      );
      const lit = () => [...container.querySelectorAll(".invite-dots > i")].flatMap((dot, i) => (dot.classList.contains("is-lit") ? [i] : []));
      const before = lit();
      expect(before).toHaveLength(3);
      const turn = async (minutes: number) => {
        calling(minutes);
        await act(async () => {
          vi.advanceTimersByTime(ONBOARD_POLL_MS);
        });
      };
      await turn(11);
      expect(status()).toHaveTextContent(msg("picks-onboard-quiet"));
      await turn(0);
      expect(status()).toHaveTextContent(msg("picks-onboard-reading-lead", { host: "Claude Code" }));
      expect(lit()).toEqual(before);
    } finally {
      vi.useRealTimers();
    }
  });

  it("says setup waits in the chat once it went quiet, and gives the sentence for that assistant alone", async () => {
    calling(11, "codex");
    renderOnboarding(going("rules"));
    await settle();
    expect(status()).toHaveTextContent(msg("picks-onboard-quiet"));
    expect(screen.getByText(msg("picks-onboard-carry-on", { host: "codex" }))).toBeVisible();
    expect(copyField(SHORT)).toBeVisible();
    expect(marksIn(copyField(SHORT))).toEqual(["codex"]);
    expect(copyField(SHORT)).toHaveAccessibleDescription(msg("picks-onboard-in-host", { host: "Codex" }));
    const label = screen.getByText(msg("picks-onboard-carry-on", { host: "codex" })).parentElement!;
    expect(label.querySelector(".ui-company-icon")).toBeNull();
    expect(screen.getByText(msg("picks-onboard-footnote"))).toBeVisible();
  });

  it("goes quiet on a later read once the chat has made no call for ten minutes", async () => {
    vi.useFakeTimers();
    try {
      calling(9.99);
      renderOnboarding(going("rules"));
      await settle();
      expect(status()).toHaveTextContent(msg("picks-onboard-knowing-lead", { host: "Claude Code" }));
      await act(async () => {
        vi.advanceTimersByTime(ONBOARD_POLL_MS);
      });
      expect(status()).toHaveTextContent(msg("picks-onboard-quiet"));
    } finally {
      vi.useRealTimers();
    }
  });

  it("never moves the mark back when a later answer names an earlier stage", async () => {
    calling(0);
    const { rerender } = renderOnboarding(going("budget"));
    await settle();
    const before = at();
    rerender(
      <ToastProvider>
        <TopPicksOnboarding picks={going("situation")} onPicksChange={vi.fn()} />
      </ToastProvider>,
    );
    expect(at()).toBe(before);
  });

  it("offers the switch for the setup's saves while they are refused, in every state", async () => {
    for (const minutes of [0, 30]) {
      agentAccess.mockResolvedValue({ ...access({ "claude-code": { last_call_at: minutesAgo(minutes) } }), allow_writes: false });
      patchAgentAccess.mockResolvedValue(access({ "claude-code": { last_call_at: minutesAgo(minutes) } }));
      const { unmount } = renderOnboarding(going("rules"));
      await settle();
      const tuning = screen.getByRole("checkbox", { name: msg("ai-access-dialog-tuning-the-radar") });
      await userEvent.click(tuning);
      expect(patchAgentAccess).toHaveBeenLastCalledWith({ groups: { tuning_radar: "on" } });
      expect(tuningSwitch()).toBeChecked();
      unmount();
    }
  });

  it("keeps the switch turned on in step 1 once the assistant starts setup", async () => {
    vi.useFakeTimers();
    try {
      agentAccess.mockResolvedValue(access({}, false));
      setAgentAccess.mockResolvedValue(access());
      const { rerender } = renderOnboarding();
      await settle();
      await act(async () => allowSwitch().click());
      expect(allowSwitch()).toBeChecked();
      agentAccess.mockResolvedValue(access({ "claude-code": { last_call_at: minutesAgo(0) } }));
      rerender(
        <ToastProvider>
          <TopPicksOnboarding picks={going("rules")} onPicksChange={vi.fn()} />
        </ToastProvider>,
      );
      await act(async () => {
        vi.advanceTimersByTime(ONBOARD_POLL_MS);
      });
      expect(screen.queryByRole("button", { name: msg("shared-copy-text", { text: SENTENCE }) })).toBeNull();
      expect(allowSwitch()).toBeChecked();
    } finally {
      vi.useRealTimers();
    }
  });

  it("shows the switch on while setup runs with its saves allowed", async () => {
    calling(0);
    renderOnboarding(going("rules"));
    await settle();
    expect(allowSwitch()).toBeChecked();
  });
});

describe("TopPicksOnboarding's reads", () => {
  it("reads the state again while on screen and hands each answer to the screen", async () => {
    vi.useFakeTimers();
    try {
      const saved = picksStateFixture({ setup: picksSetupFixture("situation") });
      picksState.mockResolvedValueOnce(picksStateFixture()).mockResolvedValueOnce(saved);
      const { onPicksChange } = renderOnboarding();
      await settle();
      expect(picksState).toHaveBeenCalledTimes(1);
      await act(async () => {
        vi.advanceTimersByTime(ONBOARD_POLL_MS);
      });
      expect(picksState).toHaveBeenCalledTimes(2);
      expect(onPicksChange).toHaveBeenLastCalledWith(saved);
    } finally {
      vi.useRealTimers();
    }
  });

  it("keeps answers from reads slower than the interval", async () => {
    vi.useFakeTimers();
    try {
      const answers: ((state: PicksState) => void)[] = [];
      picksState.mockImplementation(() => new Promise((resolve) => { answers.push(resolve); }));
      const { onPicksChange } = renderOnboarding();
      await act(async () => {
        vi.advanceTimersByTime(ONBOARD_POLL_MS);
      });
      expect(answers).toHaveLength(2);
      // The first read answers while the second is still out: nothing newer has answered.
      const first = picksStateFixture({ setup: picksSetupFixture("situation") });
      await act(async () => answers[0](first));
      expect(onPicksChange).toHaveBeenCalledExactlyOnceWith(first);
      const second = picksStateFixture({ setup: picksSetupFixture("bar") });
      await act(async () => answers[1](second));
      expect(onPicksChange).toHaveBeenLastCalledWith(second);
      expect(onPicksChange).toHaveBeenCalledTimes(2);
    } finally {
      vi.useRealTimers();
    }
  });

  it("keeps a saved switch when a read that left before the save answers after it", async () => {
    vi.useFakeTimers();
    try {
      const off = access({}, false);
      let answerLate: (state: AgentAccessState) => void = () => {};
      agentAccess
        .mockResolvedValueOnce(off)
        .mockReturnValueOnce(new Promise((resolve) => { answerLate = resolve; }));
      setAgentAccess.mockResolvedValue(access());
      renderOnboarding();
      await settle();
      const allow = screen.getByRole("checkbox", { name: msg("ai-assistants-card-allow-assistant-apps-to-connect") });
      // The next read leaves while access is still off.
      await act(async () => {
        vi.advanceTimersByTime(ONBOARD_POLL_MS);
      });
      await act(async () => allow.click());
      expect(allowSwitch()).toBeChecked();
      await act(async () => answerLate(off));
      expect(allowSwitch()).toBeChecked();
    } finally {
      vi.useRealTimers();
    }
  });

  it("drops an answer that a later read overtook", async () => {
    vi.useFakeTimers();
    try {
      let answerFirst: (state: PicksState) => void = () => {};
      const stale = picksStateFixture();
      const fresh = picksStateFixture({ state: "on" });
      picksState
        .mockReturnValueOnce(new Promise((resolve) => { answerFirst = resolve; }))
        .mockResolvedValueOnce(fresh);
      const { onPicksChange } = renderOnboarding();
      await act(async () => {
        vi.advanceTimersByTime(ONBOARD_POLL_MS);
      });
      expect(onPicksChange).toHaveBeenCalledExactlyOnceWith(fresh);
      await act(async () => answerFirst(stale));
      expect(onPicksChange).toHaveBeenCalledExactlyOnceWith(fresh);
    } finally {
      vi.useRealTimers();
    }
  });
});
