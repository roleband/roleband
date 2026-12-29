import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";
import { api } from "../../api";
import { usageStateFixture } from "../../test/fixtures";
import { msg } from "../../test/msg";
import { SHARING_REVIEW } from "./sharingReview";
import { Welcome } from "./Welcome";

/* The welcome asks the usage-sharing question in its own scene, leaning
   neither way, as the one-time dialog does: the keyboard lands on the
   question, Enter records nothing, and the first Tab reaches the answer whose
   Enter is safe. */

vi.mock("../../api", () => ({
  api: {
    usage: vi.fn(),
    saveUsageConsent: vi.fn(),
    companyDirectoryStatus: vi.fn(),
  },
}));
// The planet's map never arrives: the scene's words are what is tested.
vi.mock("./welcome/worldData", () => ({ loadWorld: () => new Promise(() => undefined) }));
vi.mock("./useScopeDraft", () => ({ primeScopeCatalog: vi.fn() }));

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(api.companyDirectoryStatus).mockReturnValue(new Promise(() => undefined));
});

function welcome(entry: string | { pathname: string; state: unknown } = "/welcome") {
  render(
    <MemoryRouter initialEntries={[entry]}>
      <Routes>
        <Route path="/welcome" element={<Welcome />} />
        <Route path="*" element={<p>setup</p>} />
      </Routes>
    </MemoryRouter>,
  );
}

const question = () => screen.findByRole("region", { name: msg("privacy-consent-title") });

it("asked from the intro, the question holds the keyboard, Enter records nothing, and the first Tab reaches No thanks", async () => {
  vi.mocked(api.usage).mockResolvedValue(usageStateFixture("undecided"));
  welcome();
  // Begun from the keyboard: the Enter that opened the question must not answer it.
  (await screen.findByRole("button", { name: msg("welcome-intro-begin") })).focus();
  await userEvent.keyboard("{Enter}");
  const asked = await question();
  expect(asked).toHaveFocus();
  expect(within(asked).getAllByRole("button")).not.toContain(document.activeElement);
  await userEvent.keyboard("{Enter}");
  expect(api.saveUsageConsent).not.toHaveBeenCalled();
  expect(screen.queryByText("setup")).toBeNull();
  await userEvent.tab();
  expect(screen.getByRole("button", { name: msg("privacy-no-thanks") })).toHaveFocus();
});

it("asked again after sharing, the given answer wears no ring on open, and the first Tab reaches it", async () => {
  vi.mocked(api.usage).mockResolvedValue(usageStateFixture("shared"));
  welcome({ pathname: "/welcome", state: SHARING_REVIEW });
  const asked = await question();
  const happy = within(asked).getByRole("button", { name: msg("privacy-happy-to-help") });
  expect(happy).toHaveAttribute("aria-current", "true");
  // Opened by the read's answer, not by a press: React runs the effect that
  // moves the focus in a task of its own, after the question is in the page.
  await waitFor(() => expect(asked).toHaveFocus());
  await userEvent.tab();
  expect(happy).toHaveFocus();
});
