import type { Page } from "@playwright/test";
import { expect } from "@playwright/test";
import { mockGet } from "../../../tests/ux/fixtures";
import { installSettingsRoutes, syncSchedule } from "../../../tests/ux/settingsHarness";
import type { MoveProofState } from "./state";

/* Settings › Schedule (`features/settings/ScheduleSection`). Under the plan
   the dial's hub and the plan's settings show; with the plan off, the
   scheduler's policy strip. Each opens the sheet that holds the ledgers. */
const timerSchedule = { ...syncSchedule, plan: { ...syncSchedule.plan, enabled: false } };
const scheduleRegion = (page: Page) => page.getByRole("region", { name: "Schedule" });
const scheduleOpen = async (page: Page) => {
  await expect(scheduleRegion(page).getByRole("img", { name: /scan clock/i })).toBeVisible();
};
const openSheet = async (page: Page) => {
  await scheduleRegion(page).getByRole("button", { name: "Every company's scans" }).click();
  await expect(page.getByRole("dialog", { name: "Every company's scans" }).getByRole("table").first()).toBeVisible();
};
const timers = async (page: Page) => {
  await installSettingsRoutes(page);
  await mockGet(page, "/api/schedule?**", (route) => route.fulfill({ json: timerSchedule }));
};
export const schedule: MoveProofState[] = [
  {
    name: "schedule-plan",
    path: "/settings/schedule",
    routes: installSettingsRoutes,
    ready: async (page) => {
      await scheduleOpen(page);
      await expect(page.getByRole("complementary", { name: "When scans run" }).getByLabel("Full scan done by")).toBeVisible();
    },
  },
  {
    name: "schedule-plan-sheet",
    path: "/settings/schedule",
    routes: installSettingsRoutes,
    ready: async (page) => {
      await scheduleOpen(page);
      await openSheet(page);
    },
  },
  {
    name: "schedule-timers",
    path: "/settings/schedule",
    routes: timers,
    ready: async (page) => {
      await scheduleOpen(page);
      await expect(scheduleRegion(page).getByRole("group", { name: "Scheduler policy" })).toBeVisible();
    },
  },
  {
    name: "schedule-timers-sheet",
    path: "/settings/schedule",
    routes: timers,
    ready: async (page) => {
      await scheduleOpen(page);
      await openSheet(page);
    },
  },
];
