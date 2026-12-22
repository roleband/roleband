import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import { ToastProvider } from "../../ui";
import { type HideableRole, useHideRole } from "./useHideRole";

/* The rules every list with a Hide gets from here, read off the real toasts:
 * a refusal is said and undone on screen, and a hidden role always leaves
 * something to press. The screens' own tests cover their writes and drawing. */

const WORDS = {
  back: { text: "Hidden", undo: "Undo" },
  failed: { hide: "Could not hide", restore: "Could not restore" },
};

function mount(role: Partial<HideableRole>) {
  const shown: boolean[] = [];
  const refused = vi.fn();
  const landed = vi.fn();
  let hide!: () => void;
  let restore!: () => void;
  function Screen() {
    const command = useHideRole("list");
    const full: HideableRole = {
      jobId: 1, hide: () => Promise.resolve(), restore: () => Promise.resolve(),
      show: (hidden) => shown.push(hidden), landed, refused, ...WORDS, ...role,
    };
    hide = () => command.hide(full);
    restore = () => command.restore(full);
    return null;
  }
  render(<ToastProvider><Screen /></ToastProvider>);
  return { shown, landed, refused, hide: () => act(async () => hide()), restore: () => act(async () => restore()) };
}

it("hides at once, and Undo in the toast brings the role back", async () => {
  const { shown, landed, refused, hide } = mount({});
  await hide();
  expect(shown).toEqual([true]);
  expect(screen.getByRole("status")).toHaveTextContent("Hidden");
  await userEvent.click(screen.getByRole("button", { name: "Undo" }));
  expect(shown).toEqual([true, false]);
  expect(landed.mock.calls, "each write refreshes what it made stale").toEqual([[true], [false]]);
  expect(refused).not.toHaveBeenCalled();
});

it("says a refused Hide, draws the role again and reads the screen again", async () => {
  const { shown, refused, hide } = mount({ hide: () => Promise.reject(new Error("offline")) });
  await hide();
  expect(shown).toEqual([true, false]);
  expect(screen.getByRole("alert")).toHaveTextContent("Could not hide");
  expect(screen.queryByRole("button", { name: "Undo" }), "nothing was hidden").toBeNull();
  expect(refused).toHaveBeenCalledTimes(1);
});

it("keeps Undo in reach until one lands", async () => {
  const restore = vi.fn().mockRejectedValueOnce(new Error("offline")).mockRejectedValueOnce(new Error("offline")).mockResolvedValue(undefined);
  const { shown, landed, refused, hide } = mount({ restore });
  await hide();
  for (let refusals = 1; refusals <= 2; refusals += 1) {
    await userEvent.click(screen.getByRole("button", { name: "Undo" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Could not restore");
    expect(shown[shown.length - 1], "still hidden").toBe(true);
    expect(refused, "each refusal reads the screen again").toHaveBeenCalledTimes(refusals);
    expect(landed).toHaveBeenCalledTimes(1);
  }
  await userEvent.click(screen.getByRole("button", { name: "Undo" }));
  expect(restore).toHaveBeenCalledTimes(3);
  expect(landed).toHaveBeenLastCalledWith(false);
  expect(shown[shown.length - 1]).toBe(false);
});

it("puts up the screen's own way back, and again when it was refused", async () => {
  const back = vi.fn();
  const { hide, restore } = mount({ back, restore: () => Promise.reject(new Error("offline")) });
  await hide();
  expect(back).toHaveBeenCalledTimes(1);
  expect(screen.queryByRole("status")).toBeNull();
  await restore();
  expect(back).toHaveBeenCalledTimes(2);
  expect(screen.getByRole("alert")).toHaveTextContent("Could not restore");
});

it("sends a role's writes in the order they were pressed, and lets the newest speak", async () => {
  const sent: string[] = [];
  let refuse!: (error: Error) => void;
  const { shown, landed, refused, hide, restore } = mount({
    hide: () => { sent.push("hide"); return Promise.resolve(); },
    restore: () => { sent.push("restore"); return new Promise((_, reject) => { refuse = reject; }); },
  });
  await restore();
  await hide();
  expect(sent, "Hide waits for the Restore still on its way").toEqual(["restore"]);

  await act(async () => refuse(new Error("offline")));
  expect(sent).toEqual(["restore", "hide"]);
  expect(shown, "the older refusal draws nothing over the newer press").toEqual([false, true]);
  expect(screen.queryByRole("alert")).toBeNull();
  expect(refused).not.toHaveBeenCalled();
  expect(landed.mock.calls).toEqual([[true]]);
});

it("says nothing for a write a newer one replaced", async () => {
  const landed = vi.fn();
  const { hide } = mount({ hide: () => Promise.resolve("superseded"), landed });
  await hide();
  expect(landed).not.toHaveBeenCalled();
  expect(screen.queryByRole("status")).toBeNull();
});
