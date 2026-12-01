import type { Page } from "@playwright/test";
import { expect } from "@playwright/test";
import { agentAccessFixture } from "../../../src/test/fixtures";
import { msg } from "../../../src/test/msg";
import { mockApi, mockGet } from "../../../tests/ux/fixtures";
import { installSettingsRoutes, intelligence as status } from "../../../tests/ux/settingsHarness";
import { healthyState } from "../../../tests/ux/topPicksHarness";
import type { MoveProofState } from "./state";

/* Settings › Intelligence with its errors on screen: one on the page, one on
   each card, one in each of the model line's renderings, and the two inside
   dialogs (the assistant access dialog and the consent to AI providers). */
type Matching = typeof status.matching;
const fail = { status: 500, json: { detail: "boom" } };

const withMatching = (matching: Partial<Matching>) => async (page: Page) => {
  await installSettingsRoutes(page);
  await mockGet(page, "/api/intelligence", (route) => route.fulfill({
    json: { ...status, matching: { ...status.matching, ...matching } },
  }));
  await mockApi(page, "PUT", "/api/intelligence/matching/tier", (route) => route.fulfill(fail));
  await mockApi(page, "POST", "/api/intelligence/matching/stop", (route) => route.fulfill(fail));
};

const region = (page: Page, name: string) => page.getByRole("region", { name });
const ranking = (page: Page) => region(page, "Fit ranking");
const assistants = (page: Page) => region(page, msg("ai-assistants-card-assistant-apps-2"));

/** Clicks `name` on the ranking card and waits for the card's error. */
const failOnRanking = (name: string) => async (page: Page) => {
  await ranking(page).getByRole("button", { name }).click();
  await expect(ranking(page).getByRole("alert")).toBeVisible();
};

export const intelligenceErrors: MoveProofState[] = [
  {
    name: "intelligence-errors-cards",
    path: "/settings/intelligence",
    routes: async (page) => {
      await installSettingsRoutes(page);
      await mockGet(page, "/api/intelligence/fit", (route) => route.fulfill(fail));
      await mockGet(page, "/api/intelligence/agents", (route) => route.fulfill(fail));
      await mockGet(page, "/api/intelligence/local-models", (route) => route.fulfill(fail));
      await mockGet(page, "/api/picks/state", (route) => route.fulfill({ json: healthyState() }));
      await mockApi(page, "PUT", "/api/picks/mode", (route) => route.fulfill(fail));
    },
    ready: async (page) => {
      const picks = region(page, msg("shell-nav-top-picks"));
      await picks.getByRole("checkbox", { name: msg("ai-top-picks-card-check") }).click();
      await expect(picks.getByRole("alert")).toBeVisible();
      await expect(ranking(page).getByRole("alert")).toBeVisible();
      await expect(assistants(page).getByRole("alert")).toBeVisible();
      await expect(region(page, "Extended capabilities").getByRole("alert")).toBeVisible();
    },
  },
  {
    name: "intelligence-errors-page",
    path: "/settings/intelligence",
    routes: async (page) => {
      await installSettingsRoutes(page);
      await mockGet(page, "/api/intelligence", (route) => route.fulfill(fail));
    },
    ready: async (page) => {
      await expect(page.getByRole("alert")).toBeVisible();
    },
  },
  {
    name: "intelligence-errors-model",
    path: "/settings/intelligence",
    routes: withMatching({ chosen_by: "user" }),
    ready: failOnRanking("Choose automatically"),
  },
  {
    name: "intelligence-errors-model-downloading",
    path: "/settings/intelligence",
    routes: withMatching({
      tier: "int8",
      chosen_by: "user",
      status: "downloading",
      reembedding: true,
      job_phase: "downloading",
      downloaded_bytes: 96 * 1024 ** 2,
      total_bytes: 146 * 1024 ** 2,
      corpus_embedded: 0,
      stale_count: 4114,
    }),
    ready: failOnRanking("Stop and go back to the big model"),
  },
  {
    name: "intelligence-errors-model-converting",
    path: "/settings/intelligence",
    routes: withMatching({
      tier: "int8",
      chosen_by: "user",
      reembedding: true,
      job_phase: "converting",
      corpus_embedded: 1212,
      stale_count: 2902,
      estimate_seconds: 780,
    }),
    ready: failOnRanking("Stop and go back to the big model"),
  },
  {
    name: "intelligence-errors-model-missing",
    path: "/settings/intelligence",
    routes: withMatching({ status: "missing", tier: "int8", chosen_by: "user" }),
    ready: async (page) => {
      await ranking(page).getByRole("button", { name: "Use the big model" }).click();
      await expect(ranking(page).getByRole("alert")).toHaveCount(2);
    },
  },
  {
    name: "intelligence-errors-access-dialog",
    path: "/settings/intelligence",
    routes: async (page) => {
      await installSettingsRoutes(page);
      await mockGet(page, "/api/intelligence/agents", (route) =>
        route.fulfill({ json: { ...agentAccessFixture, enabled: true, allow_writes: true } }));
      await mockApi(page, "PATCH", "/api/intelligence/agents", (route) => route.fulfill(fail));
    },
    ready: async (page) => {
      await assistants(page).getByRole("button", { name: msg("ai-access-dialog-title") }).click();
      const dialog = page.getByRole("dialog", { name: msg("ai-access-dialog-title") });
      const cell = msg("ai-access-dialog-cell", {
        row: msg("ai-access-dialog-offer"),
        column: msg("ai-access-dialog-not-shared"),
      });
      await dialog.getByRole("radio", { name: cell }).click();
      await expect(dialog.getByRole("alert")).toBeVisible();
    },
  },
  {
    name: "intelligence-errors-egress-dialog",
    path: "/settings/intelligence",
    routes: async (page) => {
      await installSettingsRoutes(page);
      await mockApi(page, "PUT", "/api/intelligence/egress", (route) => route.fulfill(fail));
    },
    ready: async (page) => {
      await region(page, "Extended capabilities")
        .getByLabel(msg("ai-capabilities-card-send-postings-to-online-services")).click();
      const dialog = page.getByRole("dialog", { name: msg("ai-egress-title") });
      await dialog.getByRole("button", { name: msg("ai-egress-allow") }).click();
      await expect(dialog.getByRole("alert")).toBeVisible();
    },
  },
];
