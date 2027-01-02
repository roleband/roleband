import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { Dialog, DialogBody, DialogFoot, DialogHead } from "./Dialog";
import { Sheet } from "./Sheet";

describe("Dialog", () => {
  it("renders a centered modal dialog that closes on Escape and scrim", async () => {
    const onClose = vi.fn();
    render(
      <Dialog isOpen onClose={onClose} label="confirm delete" width={420}>
        <p>Are you sure?</p>
      </Dialog>,
    );
    const dialog = screen.getByRole("dialog", { name: "confirm delete" });
    expect(dialog).toHaveAttribute("aria-modal", "true");
    expect(dialog).toHaveClass("ui-dialog");
    expect(dialog).toHaveStyle({ width: "420px" });
    expect(screen.getByText("Are you sure?")).toBeInTheDocument();

    fireEvent.keyDown(window, { key: "Escape" });
    expect(onClose).toHaveBeenCalledTimes(1);
    await userEvent.click(screen.getByRole("button", { name: "Close confirm delete" }));
    expect(onClose).toHaveBeenCalledTimes(2);
  });

  it("keeps must-answer dialogs open on scrim interaction when closeOnScrim is false", () => {
    const onClose = vi.fn();
    render(
      <Dialog isOpen onClose={onClose} label="required choice" closeOnScrim={false}>
        <button>Choose</button>
      </Dialog>,
    );
    expect(screen.queryByRole("button", { name: "Close required choice" })).not.toBeInTheDocument();
    expect(onClose).not.toHaveBeenCalled();
  });
});

describe("Dialog on whole pixels", () => {
  afterEach(() => vi.restoreAllMocks());

  /** Gives every box a drawn place, as a browser's layout would: `left` and
   *  `top` move it, as they move a positioned element. */
  function placeAt(left: number, top: number) {
    vi.spyOn(HTMLElement.prototype, "offsetWidth", "get").mockReturnValue(420);
    vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(function (this: HTMLElement) {
      const x = left + (parseFloat(this.style.left) || 0);
      const y = top + (parseFloat(this.style.top) || 0);
      return { left: x, top: y, x, y, width: 420, height: 300.5, right: x + 420, bottom: y + 300.5, toJSON: () => ({}) } as DOMRect;
    });
  }

  it("shifts a window the browser centred between pixels onto them, and keeps its width", () => {
    placeAt(590.5, 210.75);
    render(
      <Dialog isOpen onClose={vi.fn()} label="centred" width={420}>
        <p>Body</p>
      </Dialog>,
    );
    const dialog = screen.getByRole("dialog", { name: "centred" });
    expect(dialog.style.left).toBe("0.5px");
    expect(dialog.style.top).toBe("0.25px");
    expect(dialog).toHaveStyle({ width: "420px" });
  });

  it("leaves a window that stands on whole pixels as it is", () => {
    placeAt(590, 210);
    render(
      <Dialog isOpen onClose={vi.fn()} label="whole" size="small">
        <DialogBody><p>Body</p></DialogBody>
      </Dialog>,
    );
    expect(screen.getByRole("dialog", { name: "whole" }).getAttribute("style")).toBeNull();
  });
});

describe("Dialog on the window standard", () => {
  it.each([["small", "ui-dialog-small"], ["medium", "ui-dialog-medium"], ["large", "ui-dialog-large"]] as const)(
    "draws the %s width by name, never by a width of its own",
    (size, className) => {
      render(
        <Dialog isOpen onClose={vi.fn()} label="sized" size={size} width={517}>
          <DialogHead><h2>Title</h2></DialogHead>
          <DialogBody><p>Body</p></DialogBody>
          <DialogFoot><button>Cancel</button></DialogFoot>
        </Dialog>,
      );
      const dialog = screen.getByRole("dialog", { name: "sized" });
      expect(dialog).toHaveClass("ui-dialog", "ui-dialog-standard", className);
      expect(dialog.style.width).toBe("");
      expect(dialog.parentElement).toHaveClass("ui-dialog-wrap-standard");
      const parts = [...dialog.querySelectorAll(".ui-dialog-head, .ui-dialog-body, .ui-dialog-foot")].map((part) => part.className);
      expect(parts).toEqual(["ui-dialog-head", "ui-dialog-body", "ui-dialog-foot"]);
    },
  );

  describe("a body that scrolls", () => {
    // jsdom lays nothing out: a body "scrolls" here when its content is
    // taller than its box.
    const sized = (scroll: number, client: number) => {
      vi.spyOn(HTMLElement.prototype, "scrollHeight", "get").mockReturnValue(scroll);
      vi.spyOn(HTMLElement.prototype, "clientHeight", "get").mockReturnValue(client);
    };
    afterEach(() => vi.restoreAllMocks());
    const win = (body: ReactNode) => (
      <Dialog isOpen onClose={vi.fn()} label="reader" size="medium">
        <DialogHead><h2>Title</h2></DialogHead>
        <DialogBody>{body}</DialogBody>
        <DialogFoot><button>Done</button></DialogFoot>
      </Dialog>
    );

    it("with only words in it, is a Tab stop, so the keys can scroll it", async () => {
      sized(2000, 400);
      const user = userEvent.setup();
      render(win(<p>Long terms</p>));
      const body = document.querySelector(".ui-dialog-body") as HTMLElement;
      expect(body).toHaveAttribute("tabindex", "0");
      await user.click(screen.getByRole("button", { name: "Done" }));
      await user.tab({ shift: true });
      expect(body).toHaveFocus();
    });

    it("with a control in it, stays out of the Tab order", () => {
      sized(2000, 400);
      render(win(<><p>Long terms</p><input aria-label="Name" /></>));
      expect(document.querySelector(".ui-dialog-body")).not.toHaveAttribute("tabindex");
    });

    it("that fits, stays out of the Tab order", () => {
      sized(300, 400);
      render(win(<p>Short terms</p>));
      expect(document.querySelector(".ui-dialog-body")).not.toHaveAttribute("tabindex");
    });
  });

  it("a window not on the standard keeps its own width and its centred place", () => {
    render(<Dialog isOpen onClose={vi.fn()} label="plain" width={480}><p>Body</p></Dialog>);
    const dialog = screen.getByRole("dialog", { name: "plain" });
    expect(dialog).not.toHaveClass("ui-dialog-standard");
    expect(dialog).toHaveStyle({ width: "480px" });
    expect(dialog.parentElement).not.toHaveClass("ui-dialog-wrap-standard");
  });
});

describe("Sheet", () => {
  it("renders a modal edge-docked sheet with the requested side", () => {
    const onClose = vi.fn();
    render(
      <Sheet isOpen onClose={onClose} label="job drawer" side="bottom">
        <p>Drawer content</p>
      </Sheet>,
    );
    const sheet = screen.getByRole("dialog", { name: "job drawer" });
    expect(sheet).toHaveAttribute("aria-modal", "true");
    expect(sheet).toHaveClass("ui-sheet", "ui-sheet-bottom");
    expect(document.body.style.overflow).toBe("hidden");
  });

  it("docks right by default and closes on Escape", () => {
    const onClose = vi.fn();
    render(
      <Sheet isOpen onClose={onClose} label="job drawer">
        <p>Drawer content</p>
      </Sheet>,
    );
    expect(screen.getByRole("dialog", { name: "job drawer" })).toHaveClass("ui-sheet-right");
    fireEvent.keyDown(window, { key: "Escape" });
    expect(onClose).toHaveBeenCalledTimes(1);
  });
});
