import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, it, vi } from "vitest";
import { api } from "../../api";
import { usageStateFixture } from "../../test/fixtures";
import { msg } from "../../test/msg";
import { UsageConsentDialog } from "./UsageConsentDialog";

/* The question an existing install is asked once. It opens leaning neither
   way: the keyboard is on the question, no answer wears a ring, Enter
   records nothing, and the first Tab reaches the answer that shares nothing.
   Escape is "No thanks", recorded. */

vi.mock("../../api", () => ({
  api: { saveUsageConsent: vi.fn() },
}));

const ALL = ["usage", "crashes", "questions"] as const;

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(api.saveUsageConsent).mockResolvedValue(usageStateFixture("declined"));
});

function ask(groups: readonly (typeof ALL)[number][] = ALL) {
  const onAnswered = vi.fn();
  render(<UsageConsentDialog state={usageStateFixture("undecided")} groups={[...groups]} onAnswered={onAnswered} />);
  const dialog = screen.getByRole("dialog", { name: msg("privacy-consent-title") });
  return { onAnswered, dialog, question: within(dialog).getByRole("region", { name: msg("privacy-consent-title") }) };
}

it("opens with the keyboard on the question, on neither answer", () => {
  const { dialog, question } = ask();
  expect(question).toHaveFocus();
  const buttons = within(dialog).getAllByRole("button");
  expect(buttons.map((button) => button.textContent)).toEqual(
    expect.arrayContaining([msg("privacy-no-thanks"), msg("privacy-happy-to-help")]),
  );
  expect(buttons).not.toContain(document.activeElement);
});

it("Enter on a question that just opened records nothing and keeps it open", async () => {
  const { dialog, onAnswered } = ask();
  await userEvent.keyboard("{Enter}");
  await userEvent.keyboard(" ");
  expect(api.saveUsageConsent).not.toHaveBeenCalled();
  expect(onAnswered).not.toHaveBeenCalled();
  expect(dialog).toBeInTheDocument();
});

it("the first Tab reaches No thanks, past the way to choose", async () => {
  ask();
  await userEvent.tab();
  expect(screen.getByRole("button", { name: msg("privacy-no-thanks") })).toHaveFocus();
  // Back from there is the way to choose: it is skipped, not taken out of the ring.
  await userEvent.tab({ shift: true });
  expect(screen.getByRole("button", { name: msg("privacy-choose") })).toHaveFocus();
  expect(api.saveUsageConsent).not.toHaveBeenCalled();
});

it("Escape declines every kind asked, recorded like No thanks", async () => {
  const { onAnswered } = ask(["usage", "questions"]);
  await userEvent.keyboard("{Escape}");
  await waitFor(() => expect(onAnswered).toHaveBeenCalled());
  expect(api.saveUsageConsent).toHaveBeenCalledTimes(1);
  expect(vi.mocked(api.saveUsageConsent).mock.calls[0][0].answers).toEqual({ usage: false, questions: false });
  expect(screen.queryByRole("dialog")).toBeNull();
});
