import { act, render, screen } from "@testing-library/react";
import { useRef, useState } from "react";
import { MemoryRouter, useNavigate } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { LANDINGS, landingPath, useLanding, type Landing } from "./landing";

const scroll = vi.fn();
beforeEach(() => {
  scroll.mockClear();
  Element.prototype.scrollIntoView = scroll;
});
afterEach(() => {
  delete (Element.prototype as Partial<Element>).scrollIntoView;
});

let rerenderPlace: () => void = () => {};
let go: (to: string) => void = () => {};

function Place({ landing, ready = true, withAction = true }: { landing: Landing; ready?: boolean; withAction?: boolean }) {
  const section = useRef<HTMLElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const [, setTick] = useState(0);
  rerenderPlace = () => setTick((n) => n + 1);
  go = useNavigate();
  useLanding(landing, section, () => (withAction ? button.current : null), ready);
  return (
    <section ref={section}>
      <h2>Stock prices</h2>
      <button ref={button}>Add your key</button>
    </section>
  );
}

const at = (url: string, place: React.ReactNode) => render(<MemoryRouter initialEntries={[url]}>{place}</MemoryRouter>);

describe("useLanding", () => {
  it("scrolls the section to the top and focuses the control the link names", () => {
    at(landingPath("/settings/plugins", LANDINGS.stockPrices), <Place landing={LANDINGS.stockPrices} />);
    expect(screen.getByRole("button", { name: "Add your key" })).toHaveFocus();
    expect(scroll).toHaveBeenCalledTimes(1);
    expect(scroll).toHaveBeenCalledWith(expect.objectContaining({ block: "start" }));
  });

  it("does nothing when the address names no place, or another one", () => {
    at("/settings/plugins", <Place landing={LANDINGS.stockPrices} />);
    expect(document.body).toHaveFocus();
    expect(scroll).not.toHaveBeenCalled();
    act(() => go(landingPath("/settings/plugins", LANDINGS.assistantApps)));
    expect(document.body).toHaveFocus();
    expect(scroll).not.toHaveBeenCalled();
  });

  it("waits until the section is ready, then lands", () => {
    const { rerender } = at(landingPath("/x", LANDINGS.stockPrices), <Place landing={LANDINGS.stockPrices} ready={false} />);
    expect(scroll).not.toHaveBeenCalled();
    rerender(<MemoryRouter initialEntries={[landingPath("/x", LANDINGS.stockPrices)]}><Place landing={LANDINGS.stockPrices} ready /></MemoryRouter>);
    expect(scroll).toHaveBeenCalledTimes(1);
    expect(screen.getByRole("button", { name: "Add your key" })).toHaveFocus();
  });

  it("lands once per arrival: a re-render after the person moved on pulls nothing back", () => {
    at(landingPath("/x", LANDINGS.stockPrices), <Place landing={LANDINGS.stockPrices} />);
    screen.getByRole("button", { name: "Add your key" }).blur();
    act(() => rerenderPlace());
    expect(scroll).toHaveBeenCalledTimes(1);
    expect(document.body).toHaveFocus();
    // A new arrival at the same place lands again.
    act(() => go(landingPath("/x", LANDINGS.stockPrices)));
    expect(scroll).toHaveBeenCalledTimes(2);
  });

  it("focuses the section's heading when there is no single control to land on", () => {
    at(landingPath("/x", LANDINGS.addCompanies), <Place landing={LANDINGS.addCompanies} withAction={false} />);
    const heading = screen.getByRole("heading", { name: "Stock prices" });
    expect(heading).toHaveFocus();
    expect(heading).toHaveAttribute("tabindex", "-1");
  });
});
