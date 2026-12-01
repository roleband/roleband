import { expect } from "@playwright/test";
import { msg } from "../../../src/test/msg";
import { installBoardRoutes } from "../../../tests/ux/boardHarness";
import { routeLiveScan } from "../../../tests/ux/syncProgressFixtures";
import type { MoveProofState } from "./state";

/* A running scan's row opened onto its progress details
   (`features/notifications/sync-progress/`): the phase name, the bar and the
   four stat tiles with their names. */
export const notifications: MoveProofState[] = [
  {
    name: "notifications-sync-progress",
    path: "/notifications",
    routes: async (page) => {
      await installBoardRoutes(page);
      await routeLiveScan(page);
    },
    ready: async (page) => {
      await page.getByRole("button", { name: msg("notifications-notification-row-show-details", { choice: "no" }) }).click();
      const details = page.getByRole("region", { name: msg("notifications-notification-row-details-for", { title: "Scan started" }) });
      await expect(details.getByText(msg("notifications-sync-progress-panel-roles-found"), { exact: true })).toBeVisible();
      await page.waitForTimeout(1000);
    },
  },
];
