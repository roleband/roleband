import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { Pager, pageSlots } from "./Pager";
import { msg } from "../test/msg";

const pages = () => screen.getByRole("navigation", { name: msg("shared-pager-label") });
/** The row as a reader sees it: each number or gap, the current page in brackets. */
const row = () => within(pages()).getAllByRole("listitem", { hidden: true }).map((item) =>
  item.querySelector("[aria-current=page]") ? `[${item.textContent}]` : item.textContent);

describe("Pager", () => {
  it.each([0, 1, 20])("is not there when %s results fit on one page", (total) => {
    render(<Pager total={total} pageSize={20} offset={0} onOffsetChange={vi.fn()} />);
    expect(screen.queryByRole("navigation")).toBeNull();
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("names every page, marks the current one, and offers no Previous or Next", async () => {
    const change = vi.fn();
    render(<Pager total={41} pageSize={20} offset={0} onOffsetChange={change} />);
    expect(row()).toEqual(["[1]", "2", "3"]);
    const current = within(pages()).getByText("1");
    expect(current).toHaveAttribute("aria-current", "page");
    // The current page is a mark, not a control.
    expect(current.closest("button")).toBeNull();
    expect(within(pages()).getAllByRole("button").map((b) => b.getAttribute("aria-label")))
      .toEqual([msg("shared-pager-page", { page: 2 }), msg("shared-pager-page", { page: 3 })]);
    expect(screen.queryByRole("button", { name: /previous|next/i })).toBeNull();
    expect(change).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: msg("shared-pager-page", { page: 3 }) }));
    expect(change).toHaveBeenLastCalledWith(40);
  });

  it("moves the mark with the offset, and steps back to the first page", async () => {
    const change = vi.fn();
    const { rerender } = render(<Pager total={41} pageSize={20} offset={20} onOffsetChange={change} />);
    expect(row()).toEqual(["1", "[2]", "3"]);
    await userEvent.click(screen.getByRole("button", { name: msg("shared-pager-page", { page: 1 }) }));
    expect(change).toHaveBeenLastCalledWith(0);
    rerender(<Pager total={41} pageSize={20} offset={40} onOffsetChange={change} />);
    expect(row()).toEqual(["1", "2", "[3]"]);
  });

  it("uses the supplied page size", async () => {
    const change = vi.fn();
    render(<Pager total={14} pageSize={7} offset={7} onOffsetChange={change} />);
    expect(row()).toEqual(["1", "[2]"]);
    await userEvent.click(screen.getByRole("button", { name: msg("shared-pager-page", { page: 1 }) }));
    expect(change).toHaveBeenCalledWith(0);
  });

  it("marks the last page when the offset runs past it after the count shrank", () => {
    render(<Pager total={41} pageSize={20} offset={100} onOffsetChange={vi.fn()} />);
    expect(row()).toEqual(["1", "2", "[3]"]);
  });

  it.each([
    [1, ["[1]", "2", "3", "4", "5", "…", "24"]],
    [4, ["1", "2", "3", "[4]", "5", "…", "24"]],
    [5, ["1", "…", "4", "[5]", "6", "…", "24"]],
    [8, ["1", "…", "7", "[8]", "9", "…", "24"]],
    [20, ["1", "…", "19", "[20]", "21", "…", "24"]],
    [21, ["1", "…", "20", "[21]", "22", "23", "24"]],
    [24, ["1", "…", "20", "21", "22", "23", "[24]"]],
  ])("past seven pages, page %s of 24 reads %j", (page, expected) => {
    render(<Pager total={24 * 50} pageSize={50} offset={(page - 1) * 50} onOffsetChange={vi.fn()} />);
    expect(row()).toEqual(expected);
  });

  it("keeps seven places with the first, the last and both neighbours, on any page of any length", () => {
    for (let total = 2; total <= 40; total += 1) {
      for (let page = 1; page <= total; page += 1) {
        const slots = pageSlots(page, total);
        const numbers = slots.filter((slot): slot is number => slot != null);
        expect(slots.length, `${page} of ${total}`).toBe(Math.min(total, 7));
        expect(numbers[0]).toBe(1);
        expect(numbers[numbers.length - 1]).toBe(total);
        expect(numbers).toEqual([...numbers].sort((a, b) => a - b));
        for (const near of [page - 1, page, page + 1]) {
          if (near >= 1 && near <= total) expect(numbers, `${page} of ${total} shows ${near}`).toContain(near);
        }
        // A gap stands only for pages it hides, never for one page alone.
        slots.forEach((slot, i) => {
          if (slot == null) expect((slots[i + 1] as number) - (slots[i - 1] as number), `${page} of ${total}`).toBeGreaterThan(2);
        });
      }
    }
  });
});
