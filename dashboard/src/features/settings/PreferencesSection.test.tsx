import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { STAGE_LABEL } from "../../copy/vocabulary";
import { msg } from "../../test/msg";
import { fakeViewChoiceServer } from "../../test/viewChoicesServer";
import { setReducedMotion } from "../../test/reducedMotion";
import { PreferencesSection } from "./PreferencesSection";

describe("Settings › Preferences", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("offers what the light's own menu offers, and saves the choice", async () => {
    const server = fakeViewChoiceServer({});
    render(<PreferencesSection />);
    const group = screen.getByRole("group", { name: msg("settings-top-bar-light-label") });
    const button = (name: string) => within(group).getByRole("button", { name });
    expect(button(msg("light-plays"))).toHaveAttribute("aria-pressed", "true");
    await userEvent.click(button(msg("light-corner")));
    expect(button(msg("light-corner"))).toHaveAttribute("aria-pressed", "true");
    await waitFor(() => expect(server.saved()).toEqual({ "top-bar.light": "corner" }));
  });

  it("says why he keeps to his corner on a computer that asks for less motion", () => {
    setReducedMotion(true);
    fakeViewChoiceServer({});
    render(<PreferencesSection />);
    expect(screen.getByText(msg("settings-top-bar-light-reduced"))).toBeInTheDocument();
  });

  it("holds language and region, and none of the side bar's switches", () => {
    fakeViewChoiceServer({});
    render(<PreferencesSection />);
    expect(screen.getByRole("heading", { level: 2, name: msg("settings-language-title") })).toBeInTheDocument();
    // The side bar's switches are the Features page's.
    for (const place of [msg("shell-nav-insights"), msg("shell-nav-companies"), msg("shell-nav-duplicates")]) {
      expect(screen.queryByRole("checkbox", { name: place })).toBeNull();
    }
  });

  it("gives each role the Tailor your CV step until the person turns it off, and saves the choice the engine reads", async () => {
    const server = fakeViewChoiceServer({});
    render(<PreferencesSection />);
    expect(screen.getByRole("heading", { level: 2, name: msg("settings-pipeline-title") })).toBeInTheDocument();
    expect(screen.getByText(msg("settings-tailor-step-description", { researching: STAGE_LABEL.researching, networking: STAGE_LABEL.networking }))).toBeInTheDocument();
    expect(screen.queryByRole("alert")).toBeNull();
    const step = screen.getByRole("checkbox", { name: msg("settings-tailor-step-label") });
    expect(step).toBeChecked();
    await userEvent.click(step);
    expect(step).not.toBeChecked();
    await waitFor(() => expect(server.saved()).toEqual({ "pipeline.tailor-cv-step": false }));
  });

  it("says a choice it could not save, since the engine still reads the one before", async () => {
    const server = fakeViewChoiceServer({});
    server.save.mockRejectedValue(new TypeError("Failed to fetch"));
    render(<PreferencesSection />);
    await userEvent.click(screen.getByRole("checkbox", { name: msg("settings-tailor-step-label") }));
    expect(await screen.findByRole("alert")).toHaveTextContent(msg("settings-save-failed"));
    expect(server.saved()).toEqual({});
  });

  it("shows the step switched off when the person turned it off before", async () => {
    fakeViewChoiceServer({ "pipeline.tailor-cv-step": false });
    render(<PreferencesSection />);
    await waitFor(() => expect(screen.getByRole("checkbox", { name: msg("settings-tailor-step-label") })).not.toBeChecked());
  });
});
