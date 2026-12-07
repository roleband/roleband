/* First setup's two ways in, which follow the welcome's sharing question:
   the specs that walk setup by hand pass through them. */

import type { Page } from "@playwright/test";
import { msg } from "../../src/test/msg";
import { expect } from "./fixtures";

export const DOORS_URL = /\/welcome\/setup$/;

/** On the two ways into setup, choose By hand: the walk opens. */
export async function byHand(page: Page) {
  await expect(page).toHaveURL(DOORS_URL);
  await page.getByRole("button", { name: msg("profile-setup-door-hand") }).click();
}

/** Back from the walk's first step lands on the two ways; their own Back goes
 *  on to the welcome. */
export async function backThroughDoors(page: Page) {
  await expect(page).toHaveURL(DOORS_URL);
  await page.getByRole("button", { name: msg("profile-welcome-wizard-back") }).click();
}
