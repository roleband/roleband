import { render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { msg } from "../../test/msg";
import { Deck } from "./Deck";

const catalog = {
  locales: [{ code: "es", name: "Spanish" }],
  changed: [],
  messages: [
    {
      id: "companies-data-curated-follow-failed",
      kind: "message",
      file: "src/copy/messages/companies.json",
      line: 12,
      source: "Couldn't follow the company.",
      selectors: null,
      rules: [],
      parameters: [],
      terms: [],
      meta: {},
      uses: [],
      locales: {
        es: {
          status: "current",
          editorial: "reviewed",
          origin: "human",
          source: null,
          variants: [{ args: {}, english: "Couldn't follow the company.", text: "Error al seguir la empresa." }],
        },
      },
      diagnostics: [],
    },
  ],
};

const answer = (body: unknown, ok = true) =>
  ({ ok, status: ok ? 200 : 500, json: async () => body }) as Response;

describe("copy review deck", () => {
  const fetchMock = vi.fn();
  beforeEach(() => {
    vi.stubGlobal("fetch", fetchMock);
    vi.stubGlobal("__COPY_SOURCE_ROOT__", "/repo/dashboard");
  });
  afterEach(() => {
    fetchMock.mockReset();
    vi.unstubAllGlobals();
  });

  it("says the catalog could not be built when the dev server answers an error", async () => {
    fetchMock.mockResolvedValue(answer({}, false));
    render(<Deck />);
    expect(await screen.findByRole("alert")).toHaveTextContent(msg("review-error"));
    expect(screen.queryByRole("heading", { name: msg("review-title") })).not.toBeInTheDocument();
  });

  it("says so when the request itself fails, and shows the messages once a fresh deck loads", async () => {
    fetchMock.mockRejectedValueOnce(new TypeError("network down"));
    const first = render(<Deck />);
    expect(await screen.findByRole("alert")).toHaveTextContent(msg("review-error"));
    first.unmount();

    fetchMock.mockResolvedValueOnce(answer(catalog));
    render(<Deck />);
    expect(await screen.findByRole("heading", { name: "companies-data-curated-follow-failed" })).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(screen.getByRole("searchbox", { name: msg("review-search") })).toBeEnabled();
    expect(fetchMock).toHaveBeenCalledWith("/__copy-review/data");
  });

  it("keeps the controls disabled and the deck busy until the catalog arrives", async () => {
    let arrive!: (response: Response) => void;
    fetchMock.mockReturnValue(new Promise<Response>((resolve) => { arrive = resolve; }));
    render(<Deck />);
    expect(screen.getByRole("searchbox", { name: msg("review-search") })).toBeDisabled();
    expect(screen.getByRole("main")).toHaveAttribute("aria-busy", "true");

    arrive(answer(catalog));
    await waitFor(() => expect(screen.getByRole("searchbox", { name: msg("review-search") })).toBeEnabled());
    expect(screen.getByRole("main")).toHaveAttribute("aria-busy", "false");
  });
});
