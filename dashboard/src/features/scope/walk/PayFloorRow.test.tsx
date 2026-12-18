import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it } from "vitest";
import { activate } from "../../../copy/activate";
import locales from "../../../copy/locales.json";
import { currencyForPlaces, fmtMoney } from "../../../money";
import { msg } from "../../../test/msg";
import { PayFloorRow, parseAmount } from "./PayFloorRow";

afterEach(() => activate("en"));

describe("a typed pay floor", () => {
  it("reads a yearly amount the ways people write one, in whole units", () => {
    for (const raw of ["250000", "250,000", "250 000", "250,000.00", "250k", "250K", " 250k ", "2,50,000"]) {
      expect(parseAmount(raw), raw).toBe(250_000);
    }
    expect(parseAmount("1.5m")).toBe(1_500_000);
    expect(parseAmount("187.5k")).toBe(187_500);
    // A yearly base in won or yen runs to tens of millions, up to the API's bound.
    expect(parseAmount("80,000,000")).toBe(80_000_000);
    expect(parseAmount("100000000")).toBe(100_000_000);
    expect(parseAmount("100m")).toBe(100_000_000);
  });

  it("refuses what is not an amount, or not one we can read for sure", () => {
    // A European thousands separator, a sign, a negative, zero, words, two
    // units, an amount over the API's bound, and a separator still being typed.
    for (const raw of ["250.000", "$250,000", "-250000", "0", "0k", "abc", "250kk", "2.5.0", "", "100000001", "250,", "250.", "250, ", ".5k"]) {
      expect(parseAmount(raw), raw).toBeNull();
    }
  });
});

describe("a pay floor typed as the reader's region writes numbers", () => {
  it("reads the dot as a thousands separator where the region groups with it", async () => {
    await activate("es", { region: "es-ES" });
    for (const raw of ["60.000", "60 000", "60.000,00", "60k"]) expect(parseAmount(raw), raw).toBe(60_000);
    expect(parseAmount("1,5m")).toBe(1_500_000);
    expect(parseAmount("187,5k")).toBe(187_500);
    expect(parseAmount("1.250.000")).toBe(1_250_000);
  });

  it("refuses there what reads as a few hundred, or as two things", async () => {
    await activate("es", { region: "es-ES" });
    // "250,000" is 250 here and 250,000 in English; a dot that does not
    // group three digits is no amount; a separator still being typed waits.
    for (const raw of ["250,000", "1.5m", "60.00", "60.000.0", "60.", "60,"]) expect(parseAmount(raw), raw).toBeNull();
  });

  it("keeps refusing 250.000 where the dot is the decimal mark, in Spanish too", async () => {
    for (const region of ["es-MX", "zh-CN", "en-IN"]) {
      await activate(region.startsWith("zh") ? "zh-Hans" : region.startsWith("es") ? "es" : "en", { region });
      expect(parseAmount("250.000"), region).toBeNull();
      expect(parseAmount("250,000"), region).toBe(250_000);
      expect(parseAmount("2,50,000"), region).toBe(250_000);
    }
  });
});

/* The row as first setup's Summary holds it: nothing is written, so no API. */
function renderHeld(floor: { amount: number; currency: string } | null = null, startCurrency = "USD") {
  return render(
    <PayFloorRow floor={floor} status="ready" onRetry={() => {}} onChange={() => {}} held startCurrency={startCurrency} />,
  );
}

async function openEditor(user: ReturnType<typeof userEvent.setup>, hasFloor = false) {
  await user.click(screen.getByRole("button", { name: msg("profile-pay-floor-row-add-a-pay-floor", { choice: hasFloor ? "yes" : "no" }) }));
}

const amountField = () => screen.getByLabelText(msg("profile-pay-floor-row-lowest-yearly-base-pay"));
const currencySelect = () => screen.getByLabelText(msg("profile-pay-floor-row-currency")) as HTMLSelectElement;
const currencyMenu = () => within(currencySelect()).getAllByRole("option").map((option) => (option as HTMLOptionElement).value);

describe("the pay floor row in Spain", () => {
  it("shows its example and sets 60.000 as sixty thousand", async () => {
    await activate("es", { region: "es-ES" });
    const user = userEvent.setup();
    renderHeld(null, "EUR");
    await openEditor(user);
    const howTo = msg("profile-pay-floor-row-enter-a-yearly-amount-like", { amount: 250_000 });
    expect(howTo).toContain("250.000");
    expect(amountField()).toHaveAccessibleDescription(howTo);

    await user.type(amountField(), "60.000");
    expect(amountField()).not.toHaveAttribute("aria-invalid");
    expect(amountField()).toHaveAccessibleDescription(
      msg("profile-pay-floor-row-set-your-pay-floor", { choice: "yes", amount: fmtMoney(60_000, "EUR") }),
    );
    expect(screen.getByRole("button", { name: msg("profile-pay-floor-row-set-floor") })).toBeEnabled();
  });

  it("refuses 250,000 there, as it refuses 250.000 in the US", async () => {
    await activate("es", { region: "es-ES" });
    const user = userEvent.setup();
    renderHeld(null, "EUR");
    await openEditor(user);
    await user.type(amountField(), "250,000");
    expect(amountField()).toHaveAttribute("aria-invalid", "true");
    expect(screen.getByRole("button", { name: msg("profile-pay-floor-row-set-floor") })).toBeDisabled();
  });

  it("writes the example as Mexico writes numbers in Spanish there", async () => {
    await activate("es", { region: "es-MX" });
    const user = userEvent.setup();
    renderHeld(null, "MXN");
    await openEditor(user);
    const howTo = msg("profile-pay-floor-row-enter-a-yearly-amount-like", { amount: 250_000 });
    expect(howTo).toContain("250,000");
    expect(amountField()).toHaveAccessibleDescription(howTo);
  });
});

describe("the currency a pay floor is set in", () => {
  /* Each region the app ships, the scope catalog's slug of its country, and
     the currency pay is written in there. */
  const SHIPPED: Record<string, [string, string]> = {
    "en-US": ["united_states", "USD"], "en-GB": ["uk", "GBP"], "en-CA": ["canada", "CAD"],
    "en-AU": ["australia", "AUD"], "en-IN": ["india", "INR"], "es-ES": ["spain", "EUR"],
    "es-MX": ["mexico", "MXN"], "es-AR": ["argentina", "ARS"], "es-CO": ["colombia", "COP"],
    "zh-CN": ["china", "CNY"], "zh-SG": ["singapore", "SGD"],
  };

  it("serves every region the app ships, in the menu and as the start", async () => {
    expect(Object.keys(SHIPPED).sort()).toEqual([...locales.regions].sort());
    const user = userEvent.setup();
    renderHeld();
    await openEditor(user);
    const menu = currencyMenu();
    for (const [region, [country, currency]] of Object.entries(SHIPPED)) {
      expect(menu, region).toContain(currency);
      expect(currencyForPlaces([country], [{ slug: country, parent: null }]), region).toBe(currency);
    }
  });

  it("offers won to a radar in Korea, and starts there in won", async () => {
    const places = [
      { slug: "east_asia", parent: null },
      { slug: "south_korea", parent: "east_asia" },
      { slug: "seoul", parent: "south_korea" },
      { slug: "china", parent: "east_asia" },
      { slug: "shanghai", parent: "china" },
    ];
    expect(currencyForPlaces(["seoul"], places)).toBe("KRW");
    expect(currencyForPlaces(["shanghai", "seoul"], places)).toBe("CNY");
    // A region is no country: it names no currency.
    expect(currencyForPlaces(["east_asia"], places)).toBe("USD");
    const user = userEvent.setup();
    renderHeld(null, currencyForPlaces(["seoul"], places));
    await openEditor(user);
    expect(currencySelect()).toHaveValue("KRW");
  });

  it("keeps a floor stored in a currency the menu lacks, listed once", async () => {
    const user = userEvent.setup();
    renderHeld({ amount: 500_000, currency: "SEK" });
    await openEditor(user, true);
    expect(currencySelect()).toHaveValue("SEK");
    expect(currencyMenu().filter((code) => code === "SEK")).toHaveLength(1);
    expect(currencyMenu()).toContain("KRW");
  });
});

describe("the currency a new pay floor starts in", () => {
  const locations = [
    { slug: "europe", parent: null },
    { slug: "uk", parent: "europe" },
    { slug: "london", parent: "uk" },
    { slug: "germany", parent: "europe" },
    { slug: "berlin", parent: "germany" },
    { slug: "sweden", parent: "europe" },
    { slug: "united_states", parent: "north_america" },
    { slug: "silicon_valley", parent: "united_states" },
    { slug: "north_america", parent: null },
  ];

  it("is the first chosen place's country's, found from a metro or a city", () => {
    expect(currencyForPlaces(["london"], locations)).toBe("GBP");
    expect(currencyForPlaces(["berlin"], locations)).toBe("EUR");
    expect(currencyForPlaces(["silicon_valley", "london"], locations)).toBe("USD");
    expect(currencyForPlaces(["london", "silicon_valley"], locations)).toBe("GBP");
  });

  it("passes over a place the menu has no currency for, and falls back to USD", () => {
    // Sweden pays in kronor, which the menu does not offer; a region is no country.
    expect(currencyForPlaces(["sweden", "berlin"], locations)).toBe("EUR");
    expect(currencyForPlaces(["sweden"], locations)).toBe("USD");
    expect(currencyForPlaces(["europe"], locations)).toBe("USD");
    expect(currencyForPlaces([], locations)).toBe("USD");
    // A place the catalog does not know (a search result) reads as nothing.
    expect(currencyForPlaces(["city_2673730"], locations)).toBe("USD");
  });
});
