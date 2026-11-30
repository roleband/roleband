import { expect } from "@playwright/test";
import { mockGet } from "../../../tests/ux/fixtures";
import { installBoardRoutes, twoJobList } from "../../../tests/ux/boardHarness";
import type { MoveProofState } from "./state";

/* The Radar with a search the server read as filters. */
export const radar: MoveProofState[] = [
  {
    name: "radar-interpreted",
    path: "/",
    routes: async (page) => {
      await installBoardRoutes(page);
      await mockGet(page, "/api/jobs?**", (route) => route.fulfill({ json: {
        ...twoJobList,
        parsed: {
          company: ["google"], level_band: ["staff"], family: [], workplace_type: [], location_group: [],
          comp_min: null, comp_max: null, remainder: "",
        },
      } }));
    },
    ready: async (page) => {
      await expect(page.getByRole("group", { name: "Interpreted filters" })).toBeVisible();
    },
  },
];
