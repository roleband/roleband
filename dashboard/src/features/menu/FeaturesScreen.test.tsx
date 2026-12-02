import { act, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, useLocation } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { api } from "../../api";
import { msg } from "../../test/msg";
import { fakeViewChoiceServer } from "../../test/viewChoicesServer";
import { forgetViewChoices } from "../../hooks/viewChoices";
import { useArranging } from "../../hooks/menuArrange";
import { useChosenTheme } from "../../hooks/theme";
import { ToastProvider } from "../../ui/Toast";
import { FeaturesScreen } from "./FeaturesScreen";

function Where() {
  const arranging = useArranging();
  return (
    <>
      <output data-testid="where">{useLocation().pathname}</output>
      <output data-testid="arranging">{String(arranging)}</output>
      <output data-testid="theme">{useChosenTheme()}</output>
    </>
  );
}

const page = (path = "/features") =>
  render(
    <ToastProvider>
      <MemoryRouter initialEntries={[path]}>
        <FeaturesScreen />
        <Where />
      </MemoryRouter>
    </ToastProvider>,
  );

const inMenu = (name: string) => screen.getByRole("checkbox", { name: msg("features-in-menu", { name }) });

describe("the Features page", () => {
  it("lists every place in four groups, each with what it gives and a way to open it", () => {
    fakeViewChoiceServer({});
    page();
    expect(screen.getByRole("heading", { level: 1, name: msg("shell-nav-features") })).toBeInTheDocument();
    const groups = screen.getAllByRole("region").map((region) => ({
      name: region.getAttribute("aria-labelledby") && within(region).getByRole("heading", { level: 2 }).textContent,
      rows: within(region).getAllByRole("heading", { level: 3 }).map((row) => row.textContent),
    }));
    expect(groups).toEqual([
      { name: msg("features-section-work"), rows: ["Radar", "Top picks", "Pipeline"] },
      { name: msg("features-section-research"), rows: ["Insights", "Companies"] },
      { name: msg("features-section-upkeep"), rows: ["Duplicates", "Notifications"] },
      { name: msg("features-section-you"), rows: ["Profile", "Settings", msg("shell-nav-theme")] },
    ]);
    expect(screen.getByText(msg("features-about-top-picks"))).toBeInTheDocument();
    expect(screen.getAllByRole("link", { name: /^Open / })).toHaveLength(9);
    // The light and dark row picks the theme in place of opening a page.
    expect(screen.queryByRole("link", { name: msg("features-open-place", { name: msg("shell-nav-theme") }) })).toBeNull();
    expect(screen.getByRole("group", { name: msg("features-theme") })).toBeInTheDocument();
  });

  it("shows a new install's menu: the daily work and the foot on, research and upkeep off", () => {
    fakeViewChoiceServer({});
    page();
    for (const name of ["Radar", "Top picks", "Pipeline", "Profile", "Settings", msg("shell-nav-theme")]) {
      expect(inMenu(name), name).toBeChecked();
    }
    for (const name of ["Insights", "Companies", "Duplicates", "Notifications"]) {
      expect(inMenu(name), name).not.toBeChecked();
    }
  });

  it("shows the person's saved answers for Insights, Companies and Duplicates", async () => {
    fakeViewChoiceServer({ "sidebar.insights": true, "sidebar.companies": false, "sidebar.duplicates": true });
    page();
    await vi.waitFor(() => expect(inMenu("Duplicates")).toBeChecked());
    expect(inMenu("Insights")).toBeChecked();
    expect(inMenu("Companies")).not.toBeChecked();
  });

  it("saves each switch as the person's choice, and finds it again after a reload", async () => {
    const server = fakeViewChoiceServer({});
    const user = userEvent.setup();
    const { unmount } = page();
    await user.click(inMenu("Radar"));
    await user.click(inMenu("Notifications"));
    await vi.waitFor(() => expect(server.saved()).toEqual({ "sidebar.radar": false, "sidebar.notifications": true }));

    unmount();
    forgetViewChoices();
    page();
    await vi.waitFor(() => expect(inMenu("Notifications")).toBeChecked());
    expect(inMenu("Radar")).not.toBeChecked();
  });

  it("opens a place that is off the menu from its row", async () => {
    fakeViewChoiceServer({ "sidebar.duplicates": false });
    const user = userEvent.setup();
    page();
    await user.click(screen.getByRole("link", { name: msg("features-open-place", { name: "Duplicates" }) }));
    expect(screen.getByTestId("where")).toHaveTextContent("/review");
  });

  it("switches the theme from the light and dark row", async () => {
    fakeViewChoiceServer({});
    const user = userEvent.setup();
    page();
    const theme = within(screen.getByRole("group", { name: msg("features-theme") }));
    await user.click(theme.getByRole("button", { name: msg("features-theme-light") }));
    expect(screen.getByTestId("theme")).toHaveTextContent("light");
    expect(theme.getByRole("button", { name: msg("features-theme-light") })).toHaveAttribute("aria-pressed", "true");
    await user.click(theme.getByRole("button", { name: msg("features-theme-dark") }));
    expect(screen.getByTestId("theme")).toHaveTextContent("dark");
  });

  it("opens and closes the side bar's arrange mode, and closes it when the page is left", async () => {
    fakeViewChoiceServer({});
    const user = userEvent.setup();
    const { unmount } = page();
    expect(screen.getByText(msg("features-intro", { platform: "other" }))).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: msg("features-arrange") }));
    expect(screen.getByTestId("arranging")).toHaveTextContent("true");
    expect(screen.getByText(msg("features-arrange-intro"))).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: msg("features-arrange-done") }));
    expect(screen.getByTestId("arranging")).toHaveTextContent("false");

    await user.click(screen.getByRole("button", { name: msg("features-arrange") }));
    unmount();
    render(<MemoryRouter><Where /></MemoryRouter>);
    expect(screen.getByTestId("arranging")).toHaveTextContent("false");
  });

  it("puts back the default menu, set and order, and offers to undo it", async () => {
    const mine = {
      "sidebar.radar": false,
      "sidebar.duplicates": true,
      "sidebar.insights": true,
      "sidebar.order": { top: ["settings", "radar"], foot: ["theme"] },
    };
    const server = fakeViewChoiceServer(mine);
    const user = userEvent.setup();
    page();
    await vi.waitFor(() => expect(inMenu("Duplicates")).toBeChecked());
    await user.click(screen.getByRole("button", { name: msg("features-restore") }));
    await vi.waitFor(() => expect(inMenu("Radar")).toBeChecked());
    expect(inMenu("Duplicates")).not.toBeChecked();
    expect(inMenu("Insights")).not.toBeChecked();
    await vi.waitFor(() => expect(server.saved()["sidebar.order"]).toEqual({
      top: ["radar", "top-picks", "pipeline", "insights", "companies", "duplicates", "notifications"],
      foot: ["profile", "settings", "theme"],
    }));
    expect(await screen.findByText(msg("features-restored"))).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: msg("common-undo") }));
    await vi.waitFor(() => expect(server.saved()).toMatchObject(mine));
    expect(inMenu("Duplicates")).toBeChecked();
  });

  it("offers the way back when only part of the default menu was saved", async () => {
    const mine = { "sidebar.radar": false, "sidebar.duplicates": true };
    const server = fakeViewChoiceServer(mine);
    const user = userEvent.setup();
    page();
    await vi.waitFor(() => expect(inMenu("Duplicates")).toBeChecked());
    const keep = server.save.getMockImplementation()!;
    server.save.mockImplementation(async (name, value) => {
      if (name === "sidebar.order") throw new Error("down");
      return keep(name, value);
    });
    await user.click(screen.getByRole("button", { name: msg("features-restore") }));
    expect(await screen.findByRole("alert")).toHaveTextContent(msg("features-save-failed"));
    await vi.waitFor(() => expect(server.saved()).toMatchObject({ "sidebar.radar": true, "sidebar.duplicates": false }));

    await user.click(await screen.findByRole("button", { name: msg("common-undo") }));
    await vi.waitFor(() => expect(server.saved()).toMatchObject(mine));
    expect(inMenu("Duplicates")).toBeChecked();
    expect(inMenu("Radar")).not.toBeChecked();
  });

  it("says a failed save, and keeps the choice for this visit", async () => {
    fakeViewChoiceServer({});
    vi.spyOn(api, "saveViewChoice").mockRejectedValue(new Error("down"));
    const user = userEvent.setup();
    page();
    await user.click(inMenu("Duplicates"));
    expect(await screen.findByRole("alert")).toHaveTextContent(msg("features-save-failed"));
    expect(inMenu("Duplicates")).toBeChecked();
  });

  it("marks no place New while none is new", () => {
    fakeViewChoiceServer({});
    page();
    expect(screen.queryByText(msg("features-new"))).toBeNull();
  });

  it("can turn every place off, and each still opens from its row", async () => {
    const server = fakeViewChoiceServer({});
    const user = userEvent.setup();
    page();
    for (const box of screen.getAllByRole("checkbox")) if ((box as HTMLInputElement).checked) await user.click(box);
    expect(screen.getAllByRole("checkbox").filter((box) => (box as HTMLInputElement).checked)).toEqual([]);
    await vi.waitFor(() => expect(server.saved()["sidebar.theme"]).toBe(false));
    await act(() => user.click(screen.getByRole("link", { name: msg("features-open-place", { name: "Radar" }) })));
    expect(screen.getByTestId("where")).toHaveTextContent(/^\/$/);
  });
});
