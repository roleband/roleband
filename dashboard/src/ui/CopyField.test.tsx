import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { msg } from "../test/msg";
import { COPIED_MS, CopyField } from "./CopyField";

const SENTENCE = "Run `roleband connect --apply`, then set up my top picks.";
const writeText = vi.fn<(text: string) => Promise<void>>();

beforeEach(() => {
  writeText.mockReset().mockResolvedValue(undefined);
  Object.defineProperty(navigator, "clipboard", { configurable: true, value: { writeText } });
  vi.useFakeTimers();
});

afterEach(() => {
  vi.useRealTimers();
  window.getSelection()?.removeAllRanges();
});

const field = () => screen.getByRole("button", { name: msg("shared-copy-text", { text: SENTENCE }) });

async function press() {
  fireEvent.click(field());
  // The copy settles on a microtask after the press.
  await act(async () => {});
}

describe("CopyField", () => {
  it("is one control named by the text it copies, showing the whole text", () => {
    render(<CopyField text={SENTENCE} />);
    expect(field()).toHaveTextContent(SENTENCE);
    expect(screen.queryByText(msg("shared-copied"))).toBeNull();
  });

  it("leads with the mark of the app the text goes into, inside the one button, named still by its text", async () => {
    render(<CopyField text={SENTENCE} lead={<i data-testid="mark">C</i>} leadLabel="In Codex" />);
    const mark = screen.getByTestId("mark");
    expect(field()).toContainElement(mark);
    // The mark is for the eye; the description says it in words.
    expect(mark.closest(".ui-copy-field-lead")).toHaveAttribute("aria-hidden", "true");
    expect(field()).toHaveAccessibleDescription("In Codex");
    // It comes before the text, and a press copies the text alone.
    const text = field().querySelector("code")!;
    expect(mark.compareDocumentPosition(text) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(text).toHaveTextContent(SENTENCE);
    await press();
    expect(writeText).toHaveBeenCalledExactlyOnceWith(SENTENCE);
  });

  it("without a mark, nothing comes before the text and nothing describes the field", () => {
    const { container } = render(<CopyField text={SENTENCE} leadLabel="In Codex" />);
    expect(container.querySelector(".ui-copy-field-lead")).toBeNull();
    expect(field()).not.toHaveAttribute("aria-describedby");
    expect(screen.queryByText("In Codex")).toBeNull();
  });

  it("copies exactly its text on a press and says so for two seconds, then rests", async () => {
    render(<CopyField text={SENTENCE} />);
    await press();
    expect(writeText).toHaveBeenCalledExactlyOnceWith(SENTENCE);
    expect(field()).toHaveClass("is-copied");
    expect(screen.getByRole("status")).toHaveTextContent(msg("shared-copied"));

    act(() => vi.advanceTimersByTime(COPIED_MS - 1));
    expect(field()).toHaveClass("is-copied");
    act(() => vi.advanceTimersByTime(1));
    expect(field()).not.toHaveClass("is-copied");
    expect(screen.getByRole("status")).toHaveTextContent("");
  });

  it("starts the two seconds again on a second press within them", async () => {
    render(<CopyField text={SENTENCE} />);
    await press();
    act(() => vi.advanceTimersByTime(COPIED_MS - 500));
    await press();
    act(() => vi.advanceTimersByTime(COPIED_MS - 1));
    expect(field()).toHaveClass("is-copied");
    act(() => vi.advanceTimersByTime(1));
    expect(field()).not.toHaveClass("is-copied");
  });

  it("when the browser refuses the clipboard, selects the text and says to copy it, never that it was copied", async () => {
    writeText.mockRejectedValue(new DOMException("denied", "NotAllowedError"));
    render(<CopyField text={SENTENCE} />);
    await press();
    expect(screen.getByRole("alert")).toHaveTextContent(msg("shared-copy-failed"));
    expect(window.getSelection()?.toString()).toBe(SENTENCE);
    expect(field()).not.toHaveClass("is-copied");
    expect(screen.getByRole("status")).toHaveTextContent("");
  });

  it("treats a browser with no clipboard at all as a refusal", async () => {
    Object.defineProperty(navigator, "clipboard", { configurable: true, value: undefined });
    render(<CopyField text={SENTENCE} />);
    await press();
    expect(screen.getByRole("alert")).toHaveTextContent(msg("shared-copy-failed"));
  });

  it("clears the refusal once a later press copies", async () => {
    writeText.mockRejectedValueOnce(new DOMException("denied", "NotAllowedError"));
    render(<CopyField text={SENTENCE} />);
    await press();
    await press();
    expect(screen.queryByRole("alert")).toBeNull();
    expect(field()).toHaveClass("is-copied");
  });
  it("shows no feedback for a new text: Copied and the refusal belong to the text pressed", async () => {
    const COMMAND = "roleband connect codex --apply";
    const named = (text: string) => screen.getByRole("button", { name: msg("shared-copy-text", { text }) });
    const { rerender } = render(<CopyField text={SENTENCE} />);
    await press();
    rerender(<CopyField text={COMMAND} />);
    expect(named(COMMAND)).not.toHaveClass("is-copied");
    expect(screen.getByRole("status")).toHaveTextContent("");

    writeText.mockRejectedValueOnce(new DOMException("denied", "NotAllowedError"));
    fireEvent.click(named(COMMAND));
    await act(async () => {});
    expect(screen.getByRole("alert")).toBeInTheDocument();
    rerender(<CopyField text={SENTENCE} />);
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("ignores a clipboard answer that arrives after the text changed", async () => {
    const COMMAND = "roleband connect codex --apply";
    let settle: () => void = () => {};
    writeText.mockReturnValueOnce(new Promise<void>((resolve) => { settle = resolve; }));
    const { rerender } = render(<CopyField text={SENTENCE} />);
    await press();
    expect(writeText).toHaveBeenCalledExactlyOnceWith(SENTENCE);
    rerender(<CopyField text={COMMAND} />);
    await act(async () => settle());
    const now = screen.getByRole("button", { name: msg("shared-copy-text", { text: COMMAND }) });
    expect(now).not.toHaveClass("is-copied");
    expect(screen.getByRole("status")).toHaveTextContent("");

    // Back on the first text, the late answer is still not shown as its own.
    rerender(<CopyField text={SENTENCE} />);
    expect(field()).not.toHaveClass("is-copied");
  });
});
