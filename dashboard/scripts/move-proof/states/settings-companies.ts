import { expect } from "@playwright/test";
import { installSettingsRoutes } from "../../../tests/ux/settingsHarness";
import type { MoveProofState } from "./state";

/* Settings › Companies (`features/companies/`): the register's column head
   band and, beside it, the sector index with its SECTORS label. */
export const settingsCompanies: MoveProofState[] = [
  {
    name: "settings-companies-register",
    path: "/settings/companies",
    routes: installSettingsRoutes,
    ready: async (page) => {
      await expect(page.getByRole("region", { name: "FAANG", exact: true })).toBeVisible();
      await expect(page.getByRole("navigation", { name: "Sectors" })).toBeVisible();
    },
  },
];
