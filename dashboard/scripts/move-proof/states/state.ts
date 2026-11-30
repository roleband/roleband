import type { Page } from "@playwright/test";

/** One screen state the capture records: the routes it needs, the address it
 *  opens, and the steps that drive the screen into the state. `ready` waits on
 *  what a person sees (roles and text, never class names, since a move may
 *  change those) and returns once the state is on screen. */
export interface MoveProofState {
  name: string;
  path: string;
  routes: (page: Page) => Promise<void>;
  ready: (page: Page) => Promise<void>;
}
