import { createHash, createHmac } from "node:crypto";
import type { BrowserContext, Request, Route } from "@playwright/test";
import { test as base } from "./fixtures";

/* The mocked API behind an engine that authenticates, as packaged Windows does
 * (docs/decisions/0003-windows-local-http.md): one ticket buys one key, a
 * request without a valid signature is refused before any mock answers it, and
 * every answer carries the proof the dashboard checks.
 *
 * Mocks set on `page` answer the tabs it opens too, so a new tab loads its real
 * screen instead of meeting the unmocked-API guard. */

const TICKET = "c5".repeat(32);
const KEY = { key_id: "b4".repeat(16), secret: "a7".repeat(32) };

/** The fragment the app opens a tab with, to end the first address with. */
export const HANDOFF = `#roleband=${TICKET}`;

const digest = (value: string | Buffer) => createHash("sha256").update(value).digest("hex");
const mac = (message: string) => createHmac("sha256", Buffer.from(KEY.secret, "hex")).update(message).digest("hex");

function signed(request: Request): boolean {
  const url = new URL(request.url());
  const [id, stamp, nonce, signature] = (request.headers().authorization ?? "").replace(/^RoleBand /, "").split(":");
  return id === KEY.key_id && signature === mac(["request-v1", id, stamp, nonce, request.method(), url.origin,
    url.pathname + url.search, digest(request.postData() ?? "")].join("\n"));
}

/** `route`, with the engine's proof on whatever a mock answers. */
function proving(route: Route, authorization: string): Route {
  const fulfill: Route["fulfill"] = (options = {}) => {
    const { json, body, status = 200, headers, contentType, ...rest } = options;
    if (rest.path !== undefined || rest.response !== undefined) throw new Error("Only json and body answers can be proved here");
    const sent = json === undefined ? body ?? "" : JSON.stringify(json);
    return route.fulfill({
      status, body: sent, contentType: contentType ?? "application/json",
      headers: { ...headers, "X-RoleBand-Proof": mac(`response-v1\n${authorization}\n${status}\n${digest(sent)}`) },
    });
  };
  return new Proxy(route, {
    get(target, name) {
      if (name === "fulfill") return fulfill;
      const value: unknown = Reflect.get(target, name);
      return typeof value === "function" ? value.bind(target) : value;
    },
  });
}

function authenticate(context: BrowserContext, refused: string[]): void {
  const register = context.route.bind(context);
  let spent = false;
  context.route = (url, handler, options) => register(url, (route, request) => {
    const { origin, pathname } = new URL(request.url());
    // The dev server's modules and stood-in outside sites are not the engine's.
    if (!pathname.startsWith("/api/")) return handler(route, request);
    if (pathname === "/api/local-auth/browser-session") {
      const good = !spent && (request.postDataJSON() as { ticket: string }).ticket === TICKET;
      spent = true;
      if (good) return route.fulfill({ json: { ...KEY, origin } });
    } else if (signed(request)) {
      return handler(proving(route, request.headers().authorization), request);
    }
    refused.push(`${request.method()} ${pathname}`);
    return route.fulfill({ status: 401, json: {
      detail: { code: "engine-locked", params: {}, message: "Engine authentication required" },
    } });
  }, options);
}

/** `test` on an engine that authenticates. `refused` lists the requests it turned away. */
export const test = base.extend<{ refused: string[] }>({
  refused: async ({}, use) => { await use([]); },
  context: async ({ context, refused }, use) => {
    authenticate(context, refused);
    await use(context);
  },
  page: async ({ page, context }, use) => {
    page.route = context.route;
    await use(page);
  },
});
