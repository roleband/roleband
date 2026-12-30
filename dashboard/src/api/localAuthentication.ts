/* Browser credentials stay in this tab and the tabs the app opens from it, which start with a copy
 * (ui/newTab.ts, `openNewTabsSignedIn`). Only request-bound signatures leave them. */
type Session = { key_id: string; secret: string; origin: string };
const STORAGE = "roleband.local-session";
const HANDOFF = "#roleband=";
const encoder = new TextEncoder();
const hex64 = /^[0-9a-f]{64}$/;
const hex32 = /^[0-9a-f]{32}$/;

export class LocalAuthenticationError extends Error {}

/* What this tab holds:
 * - none: no key in memory; storage may hold one from before the page loaded;
 * - ticket: a handoff not yet exchanged;
 * - exchanging: the handoff's exchange, which every request waits for;
 * - keyed: the key requests are signed with;
 * - refused: a refusal only a fresh app handoff clears, which locks the tab.
 * Every change replaces the object, and work begun under one state changes it only while that
 * object is still current (`move`). An exchange or a request that a fresh handoff overtook settles
 * without touching the handoff's key or lock. */
type None = { kind: "none" };
type Ticket = { kind: "ticket"; ticket: string };
type Exchanging = { kind: "exchanging"; pending: Promise<Keyed> };
type Keyed = { kind: "keyed"; session: Session };
type Refused = { kind: "refused"; error: LocalAuthenticationError };
type State = None | Ticket | Exchanging | Keyed | Refused;

let state: State = { kind: "none" };
const lockListeners = new Set<() => void>();

/** Whether this tab holds a refusal that only a fresh app handoff clears. */
export function engineLocked(): boolean {
  return state.kind === "refused";
}

export function subscribeEngineLock(listener: () => void): () => void {
  lockListeners.add(listener);
  return () => { lockListeners.delete(listener); };
}

/** Replaces `from` with `to`, unless something else replaced `from` first. */
function move(from: State, to: State): boolean {
  if (state !== from) return false;
  const was = engineLocked();
  state = to;
  if (engineLocked() !== was) for (const listener of lockListeners) listener();
  return true;
}

/** Locks the tab if it still holds `from`, and returns the refusal for the request that met it. */
function refuse(from: State, reason: string): LocalAuthenticationError {
  const error = new LocalAuthenticationError(reason);
  if (move(from, { kind: "refused", error })) forgetStored();
  return error;
}

/** The ticket in a fragment, or null when the fragment is not a handoff the app wrote. */
function handoffIn(hash: string): string | null {
  if (!hash.startsWith(HANDOFF)) return null;
  const ticket = hash.slice(HANDOFF.length);
  return hex64.test(ticket) ? ticket : null;
}

export function captureBrowserHandoff(): void {
  const { hash, pathname, search } = window.location;
  if (!hash.startsWith(HANDOFF)) return;
  window.history.replaceState(window.history.state, "", pathname + search);
  // The app writes only 64 lowercase hex digits. Anything else is no handoff and leaves the key and
  // the lock this tab holds as they are.
  const ticket = handoffIn(hash);
  if (ticket === null) return;
  move(state, { kind: "ticket", ticket });
  forgetStored();
}

/** The app reopening this address in a tab that already shows it changes only the fragment, which
 * loads nothing and leaves every screen holding the refusal it last read. The tab takes the ticket
 * at once, so no request of this page can offer it a second time, and loads the page again once the
 * ticket's key is stored, where the new page finds it. A key that storage refused lives only in this
 * page, so the page stays; a refused ticket locks the tab, which says so. */
export function watchBrowserHandoff(reload: () => void = () => window.location.reload()): () => void {
  const changed = (event: HashChangeEvent) => {
    captureBrowserHandoff();
    // A request that ran before this event may have taken the ticket already: its exchange is the
    // one to wait for.
    if (handoffIn(new URL(event.newURL).hash) === null) return;
    void session().then((now) => { if (now === state && now.kind === "keyed" && kept(now.session)) reload(); }, () => {});
  };
  window.addEventListener("hashchange", changed);
  return () => window.removeEventListener("hashchange", changed);
}

/** The link to another screen of the app that `event` lands on, if the click asks for a new tab or window. */
function newTabLink(event: MouseEvent): HTMLAnchorElement | null {
  const asked = event.type === "auxclick" ? event.button === 1
    : event.button === 0 && (event.metaKey || event.ctrlKey || event.shiftKey);
  if (!asked || !(event.target instanceof Element)) return null;
  const link = event.target.closest("a[href]");
  // A blob: address names this origin too, and in an editor a click with a key held is the editor's.
  return link instanceof HTMLAnchorElement && !link.isContentEditable && !link.hasAttribute("download")
    && link.protocol === window.location.protocol && link.origin === window.location.origin ? link : null;
}

function openSignedIn(event: MouseEvent): void {
  const link = newTabLink(event);
  if (link === null || event.defaultPrevented || state.kind !== "keyed" || !kept(state.session)) return;
  // The browser reads the keys held from the click under way, so the tab opens behind this one, in
  // front of it or in a window of its own as the person asked.
  const tab = window.open(link.href, "_blank");
  // Refused, as by a popup blocker: the browser's own new tab is still better than none.
  if (tab === null) return;
  event.preventDefault();
  // The copy is made as the tab opens, so neither page needs a hold on the other after that.
  tab.opener = null;
}

/** Opens the new tabs the person asks for with a key held or the middle button. The browser starts
 * its own without a copy of sessionStorage, whatever the link's `rel`, so on an engine that
 * authenticates they would be locked. A page with no stored key leaves every click to the browser.
 *
 * Each click is taken at its link, not here: a handler that cancels a click on its way down, as the
 * one ending a card's drag does, is respected, and one that stops it on its way up does not hide it. */
export function openNewTabsSignedIn(): () => void {
  // The same listener is added to a link only once, however often it is clicked.
  const reach = (event: MouseEvent) => newTabLink(event)?.addEventListener(event.type as "click" | "auxclick", openSignedIn);
  window.addEventListener("click", reach, true);
  window.addEventListener("auxclick", reach, true);
  return () => {
    window.removeEventListener("click", reach, true);
    window.removeEventListener("auxclick", reach, true);
  };
}

function forgetStored(): void {
  try { window.sessionStorage.removeItem(STORAGE); } catch { /* Private browsing may refuse storage. */ }
}

/** Whether storage holds `session`, so a page loaded again in this tab finds it. */
function kept(session: Session): boolean {
  try {
    const raw = window.sessionStorage.getItem(STORAGE);
    return raw !== null && (JSON.parse(raw) as { key_id?: unknown } | null)?.key_id === session.key_id;
  } catch {
    return false;
  }
}

function valid(value: unknown): value is Session {
  if (!value || typeof value !== "object") return false;
  const session = value as Partial<Session>;
  return typeof session.key_id === "string" && hex32.test(session.key_id)
    && typeof session.secret === "string" && hex64.test(session.secret)
    && session.origin === window.location.origin;
}

/** The key this tab stored before the page loaded, if it holds a valid one. */
function restore(from: None): Keyed | None {
  let stored: unknown;
  try {
    const raw = window.sessionStorage.getItem(STORAGE);
    // Every request without a key reaches here, so storage is written only to drop a bad entry.
    if (raw === null) return from;
    stored = JSON.parse(raw);
  } catch { /* Dropped below. */ }
  if (!valid(stored)) {
    forgetStored();
    return from;
  }
  const keyed: Keyed = { kind: "keyed", session: stored };
  move(from, keyed);
  return keyed;
}

function exchange(from: Ticket): Promise<Keyed> {
  // Current before the exchange begins, since the exchange decides by it what it may change.
  const exchanging = { kind: "exchanging" } as Exchanging;
  move(from, exchanging);
  exchanging.pending = redeem(exchanging, from.ticket);
  return exchanging.pending;
}

async function redeem(exchanging: Exchanging, ticket: string): Promise<Keyed> {
  let response: Response;
  try {
    response = await fetch("/api/local-auth/browser-session", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ ticket }),
      redirect: "error", cache: "no-store", credentials: "omit",
    });
  } catch (unreached) {
    // Nothing answered, so nothing refused the ticket: the next request offers it again.
    move(exchanging, { kind: "ticket", ticket });
    throw unreached;
  }
  if (!response.ok) throw refuse(exchanging, "browser-handoff-refused");
  // An answer was given, so the ticket is spent: one that carries no key is a refusal too.
  let received: unknown;
  try { received = await response.json(); } catch { /* Refused below. */ }
  if (!valid(received)) throw refuse(exchanging, "invalid-browser-session");
  const keyed: Keyed = { kind: "keyed", session: received };
  if (move(exchanging, keyed)) {
    try { window.sessionStorage.setItem(STORAGE, JSON.stringify(received)); } catch { /* The key lives in this page only. */ }
  }
  return keyed;
}

async function session(): Promise<Keyed | None> {
  captureBrowserHandoff();
  const now = state;
  switch (now.kind) {
    case "ticket": return exchange(now);
    case "exchanging": return now.pending;
    case "keyed": return now;
    case "refused": throw now.error;
    case "none": return restore(now);
  }
}

/** Whether a refusal is the engine's answer to a request that carries no key. */
async function lockedOut(response: Response): Promise<boolean> {
  try {
    const body = (await response.clone().json()) as { detail?: { code?: unknown } | null } | null;
    return body?.detail?.code === "engine-locked";
  } catch {
    return false;
  }
}

function hex(value: ArrayBuffer | Uint8Array): string {
  return [...new Uint8Array(value instanceof Uint8Array ? value.buffer : value)]
    .map((byte) => byte.toString(16).padStart(2, "0")).join("");
}

function bytes(value: string): Uint8Array<ArrayBuffer> {
  return Uint8Array.from(value.match(/../g) ?? [], (pair) => Number.parseInt(pair, 16));
}

async function digest(value: Uint8Array<ArrayBuffer>): Promise<string> {
  return hex(await crypto.subtle.digest("SHA-256", value));
}

async function responseBytes(response: Response): Promise<Uint8Array<ArrayBuffer>> {
  const reader = response.clone().body?.getReader();
  const chunks: Uint8Array[] = [];
  let size = 0;
  if (reader) {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      size += value.byteLength;
      if (size > 16 * 1024 * 1024) {
        // A clone and its response read one source, and a cancellation settles only once both are
        // cancelled, so neither is awaited.
        void reader.cancel().catch(() => {});
        void response.body?.cancel().catch(() => {});
        throw new LocalAuthenticationError("engine-response-too-large");
      }
      chunks.push(value);
    }
  }
  const body = new Uint8Array(size);
  let offset = 0;
  for (const chunk of chunks) { body.set(chunk, offset); offset += chunk.byteLength; }
  return body;
}

type Signed = { response: Response; authorization: string };

async function signedFetch(credential: Session, key: CryptoKey, url: string, target: URL, init?: RequestInit): Promise<Signed> {
  const method = init?.method ?? "GET";
  const stamp = String(Math.floor(Date.now() / 1000));
  const nonce = hex(crypto.getRandomValues(new Uint8Array(16)));
  const message = ["request-v1", credential.key_id, stamp, nonce, method, credential.origin,
    target.pathname + target.search, await digest(encoder.encode((init?.body as string | undefined) ?? ""))].join("\n");
  const signed = hex(await crypto.subtle.sign("HMAC", key, encoder.encode(message)));
  const authorization = /* not copy */ `RoleBand ${credential.key_id}:${stamp}:${nonce}:${signed}`;
  const headers = new Headers(init?.headers);
  headers.set("Authorization", authorization);
  const response = await fetch(url, { ...init, headers, redirect: "error", cache: "no-store", credentials: "omit" });
  return { response, authorization };
}

/** Waits until the wall clock reads a later second than `than`, or reports that it did not within
 * two seconds, as when the clock is stepped back. */
async function laterSecond(than: number): Promise<boolean> {
  const deadline = performance.now() + 2000;
  while (Math.floor(Date.now() / 1000) <= than) {
    if (performance.now() >= deadline) return false;
    await new Promise((resolve) => setTimeout(resolve, Math.min(1000 - (Date.now() % 1000) + 1, 250)));
  }
  return true;
}

export async function localFetch(url: string, init?: RequestInit): Promise<Response> {
  const held = await session();
  if (held.kind === "none") {
    const response = await (init === undefined ? fetch(url) : fetch(url, init));
    // An engine that authenticates refuses every request without a key, and only a handoff gives
    // the tab one. The screen that asked still reads the engine's own answer.
    if (response.status === 401 && await lockedOut(response)) refuse(held, "browser-session-missing");
    return response;
  }
  const credential = held.session;
  const target = new URL(url, window.location.origin);
  if (target.origin !== credential.origin || (init?.body !== undefined && typeof init.body !== "string")) {
    throw new LocalAuthenticationError("invalid-engine-request-target");
  }
  const key = await crypto.subtle.importKey("raw", bytes(credential.secret), { name: "HMAC", hash: "SHA-256" }, false, ["sign", "verify"]);
  let { response, authorization } = await signedFetch(credential, key, url, target, init);
  // An API process refuses, with a 401 and no proof, a signature stamped in or before the second it
  // started, so a request that waited through an API restart comes back like this. The engine
  // accepts one signed in a later second than the refusal; a listener that is not the engine cannot
  // prove that one either. Other replies without a proof are not sent again: the request may
  // already have reached a route, and a write may have taken effect.
  if (response.status === 401 && !response.headers.has("X-RoleBand-Proof")
      && await laterSecond(Math.floor(Date.now() / 1000))) {
    void response.body?.cancel().catch(() => {});
    ({ response, authorization } = await signedFetch(credential, key, url, target, init));
  }
  const proof = response.headers.get("X-RoleBand-Proof") ?? "";
  const responseMessage = `response-v1\n${authorization}\n${response.status}\n${await digest(await responseBytes(response))}`;
  if (!hex64.test(proof) || !await crypto.subtle.verify("HMAC", key, bytes(proof), encoder.encode(responseMessage))) {
    // The tab holds the refusal until a fresh app handoff rather than falling back to an unsigned
    // request. A key a later handoff has already replaced locks nothing: the reply is refused and
    // the new key kept.
    throw refuse(held, "engine-identity-unverified");
  }
  return response;
}
