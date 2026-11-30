import type { Page } from "@playwright/test";
import { expect } from "@playwright/test";
import type { MoveProofState } from "./state";
import { installProfileRoutes } from "./walk";

/* Profile › Direction around the walk's questions: the guide sheet with its
   two group names (`features/scope/ScopeGuide`), the rail's "Review changes"
   card that an unsaved answer opens, and the Summary's two blocks
   (`features/scope/walk/`), each headed by its block name. */
const steps = (page: Page) => page.getByRole("tablist", { name: "Steps" });

export const profile: MoveProofState[] = [
  {
    name: "profile-guide",
    path: "/profile/direction",
    routes: installProfileRoutes,
    ready: async (page) => {
      await page.getByRole("button", { name: "How your radar works" }).click();
      const guide = page.getByRole("dialog", { name: "How your radar works" });
      await expect(guide.getByText("Decide", { exact: true })).toBeVisible();
      await expect(guide.getByText("Sharpen, optional", { exact: true })).toBeVisible();
    },
  },
  {
    name: "profile-review",
    path: "/profile/direction",
    routes: installProfileRoutes,
    ready: async (page) => {
      await page.getByLabel("Working with customers").check();
      const review = page.getByRole("region", { name: "Review changes" });
      await expect(review.getByRole("button", { name: "Save" })).toBeVisible();
    },
  },
  {
    name: "profile-summary",
    path: "/profile/direction",
    routes: installProfileRoutes,
    ready: async (page) => {
      await steps(page).getByRole("tab", { name: "Summary", exact: true }).click();
      await expect(page.getByRole("region", { name: "Tuned for", exact: true })).toBeVisible();
      await expect(page.getByRole("region", { name: "In focus", exact: true })).toBeVisible();
    },
  },
];
