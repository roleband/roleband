/* What a link to another screen of the app carries to open it in a new tab.
 * `opener` starts that tab with a copy of this one's sessionStorage, where the
 * key to an engine that authenticates is kept (api/localAuthentication.ts): a
 * tab opened without it is refused and locks. It also lets the page opened
 * reach this one, so it is for the app's own screens only; a link that leaves
 * RoleBand takes `rel="noreferrer"` (ui/ExternalLink). */
export const APP_NEW_TAB = { target: "_blank", rel: "opener" } as const;
