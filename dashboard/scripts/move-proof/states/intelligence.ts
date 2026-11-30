import type { Page } from "@playwright/test";
import { expect } from "@playwright/test";
import { mockGet } from "../../../tests/ux/fixtures";
import { installSettingsRoutes, intelligence as status } from "../../../tests/ux/settingsHarness";
import type { MoveProofState } from "./state";

/* Settings › Intelligence, the ranking model (`features/intelligence/MatchingModel`).
   The model line has four renderings (settled, downloading, converting, not
   downloaded), each with its own copy of the line's label; the switch dialog
   holds the heading label. */
type Matching = typeof status.matching;
const withMatching = (matching: Partial<Matching>) => async (page: Page) => {
  await installSettingsRoutes(page);
  await mockGet(page, "/api/intelligence", (route) => route.fulfill({
    json: { ...status, matching: { ...status.matching, ...matching } },
  }));
};
const ranking = (page: Page) => page.getByRole("region", { name: "Fit ranking" });

export const intelligence: MoveProofState[] = [
  {
    name: "intelligence-model",
    path: "/settings/intelligence",
    routes: installSettingsRoutes,
    ready: async (page) => {
      await expect(ranking(page).getByRole("button", { name: "Switch to the small model" })).toBeVisible();
    },
  },
  {
    name: "intelligence-model-switch",
    path: "/settings/intelligence",
    routes: installSettingsRoutes,
    ready: async (page) => {
      await ranking(page).getByRole("button", { name: "Switch to the small model" }).click();
      const dialog = page.getByRole("dialog", { name: "Ranking model switch" });
      await expect(dialog.getByRole("heading", { name: "Ranking model switch" })).toBeVisible();
      await expect(dialog.getByRole("button", { name: "Start the switch" })).toBeVisible();
    },
  },
  {
    name: "intelligence-model-downloading",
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
    ready: async (page) => {
      await expect(ranking(page).getByRole("progressbar", { name: "Download progress" })).toBeVisible();
    },
  },
  {
    name: "intelligence-model-converting",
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
    ready: async (page) => {
      await expect(ranking(page).getByRole("progressbar", { name: "Switching progress" })).toBeVisible();
    },
  },
  {
    name: "intelligence-model-missing",
    path: "/settings/intelligence",
    routes: withMatching({ status: "missing" }),
    ready: async (page) => {
      await expect(ranking(page).getByRole("alert")).toBeVisible();
    },
  },
];
