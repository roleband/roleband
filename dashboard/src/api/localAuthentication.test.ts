import { createHash, createHmac, webcrypto } from "node:crypto";
import { afterEach, beforeEach, describe, expect, it, onTestFinished, vi } from "vitest";

const keyHex = "a7".repeat(32);
const keyId = "b4".repeat(16);
const ticket = "c5".repeat(32);
const storage = "roleband.local-session";
const digest = (value: string) => createHash("sha256").update(value).digest("hex");
const mac = (value: string) => createHmac("sha256", Buffer.from(keyHex, "hex")).update(value).digest("hex");

/** Opens the tab the way the app does, so the session is stored by the code under test. */
function enterThroughHandoff(): void {
  window.history.replaceState(null, "", `/#roleband=${ticket}`);
}

function exchanged(): Response {
  return new Response(JSON.stringify({ key_id: keyId, secret: keyHex, origin: window.location.origin }));
}

/** The engine's answer to a request without a key, or with one it does not know. */
const lockedOut = JSON.stringify({ detail: { code: "engine-locked", params: {}, message: "Engine authentication required" } });

/** A reply carrying the proof the engine makes with the key that signed `authorization`. */
function proven(authorization: string, body = "{}", status = 200): Response {
  return new Response(body, { status, headers: { "X-RoleBand-Proof": mac(`response-v1\n${authorization}\n${status}\n${digest(body)}`) } });
}

/** The engine: each ticket is good for one exchange, a request signed with the key it issued gets a
 * proven reply, and a request without a key is refused. `offered` records every ticket presented. */
function engine(offered: string[]) {
  return vi.fn(async (url: string, init?: RequestInit) => {
    if (url === "/api/local-auth/browser-session") {
      const presented = JSON.parse(init!.body as string).ticket as string;
      const spent = offered.includes(presented);
      offered.push(presented);
      return spent ? new Response(lockedOut, { status: 401 }) : exchanged();
    }
    const authorization = new Headers(init?.headers).get("Authorization");
    return authorization === null ? new Response(lockedOut, { status: 401 }) : proven(authorization);
  });
}

/** Changes the fragment the way the app reopening this address does, and waits for its event. */
async function handOver(fragment: string): Promise<void> {
  const arrived = new Promise((resolve) => window.addEventListener("hashchange", resolve, { once: true }));
  window.location.hash = fragment;
  await arrived;
}

/** Runs `pending` on the fake clock. Web Crypto settles on its own threads, in real time, so this
 * yields real turns of the event loop until `pending` settles, and moves the fake clock only when
 * the code under test waits on a timer, straight to that timer. The stamps a test sees then do not
 * depend on how long signing takes on the machine. The test's own timeout bounds a promise that
 * never settles. */
async function settle<T>(pending: Promise<T>): Promise<T> {
  let done = false;
  const tracked = pending.finally(() => { done = true; });
  tracked.catch(() => {});
  while (!done) {
    await new Promise((resolve) => setImmediate(resolve));
    if (!done && vi.getTimerCount() > 0) await vi.advanceTimersToNextTimerAsync();
  }
  return tracked;
}

afterEach(() => {
  vi.useRealTimers();
});

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout", "Date", "performance"] });
  vi.resetModules();
  vi.stubGlobal("crypto", webcrypto);
  window.sessionStorage.clear();
  window.history.replaceState(null, "", "/");
});

describe("local browser authentication", () => {
  it("removes a private handoff from the address before network access, then exchanges it once for concurrent reads", async () => {
    window.history.replaceState(null, "", `/?source=app#roleband=${ticket}`);
    let exchanges = 0;
    const nonces = new Set<string>();
    const network = vi.fn(async (url: string, init?: RequestInit) => {
      expect(window.location.hash).toBe("");
      if (url === "/api/local-auth/browser-session") {
        exchanges += 1;
        expect(JSON.parse(init!.body as string)).toEqual({ ticket });
        expect(init!.redirect).toBe("error");
        expect(init!.credentials).toBe("omit");
        return new Response(JSON.stringify({ key_id: keyId, secret: keyHex, origin: window.location.origin }));
      }
      const authorization = new Headers(init?.headers).get("Authorization")!;
      expect(authorization).not.toContain(keyHex);
      const [id, stamp, nonce, signed] = authorization.slice("RoleBand ".length).split(":");
      expect(id).toBe(keyId);
      expect(nonces.has(nonce!)).toBe(false);
      nonces.add(nonce!);
      const canonical = ["request-v1", id, stamp, nonce, init?.method ?? "GET", window.location.origin, url, digest("")].join("\n");
      expect(signed).toBe(mac(canonical));
      const body = JSON.stringify({ sentinel: "account-private-history" });
      return new Response(body, { headers: { "X-RoleBand-Proof": mac(`response-v1\n${authorization}\n200\n${digest(body)}`) } });
    });
    vi.stubGlobal("fetch", network);
    const { captureBrowserHandoff, localFetch } = await import("./localAuthentication");
    captureBrowserHandoff();
    expect(window.location.hash).toBe("");
    expect(window.location.search).toBe("?source=app");
    expect(network).not.toHaveBeenCalled();
    const [first, second] = await Promise.all([localFetch("/api/read?first=1"), localFetch("/api/read?second=2")]);
    expect(await first.json()).toEqual({ sentinel: "account-private-history" });
    expect(await second.json()).toEqual({ sentinel: "account-private-history" });
    expect(exchanges).toBe(1);
    expect(nonces.size).toBe(2);
    expect(window.sessionStorage.getItem(storage)).not.toContain(ticket);
  });

  it("signs the exact Unicode JSON body and forwards cancellation", async () => {
    window.sessionStorage.setItem(storage, JSON.stringify({ key_id: keyId, secret: keyHex, origin: window.location.origin }));
    const body = JSON.stringify({ value: "你好, café" });
    const controller = new AbortController();
    vi.stubGlobal("fetch", vi.fn(async (url: string, init: RequestInit) => {
      const authorization = new Headers(init.headers).get("Authorization")!;
      const [id, stamp, nonce, signed] = authorization.slice("RoleBand ".length).split(":");
      expect(signed).toBe(mac(["request-v1", id, stamp, nonce, "POST", window.location.origin, url, digest(body)].join("\n")));
      expect(init.signal).toBe(controller.signal);
      expect(new Headers(init.headers).get("Content-Type")).toBe("application/json");
      const response = '{"saved":true}';
      return new Response(response, { headers: { "X-RoleBand-Proof": mac(`response-v1\n${authorization}\n200\n${digest(response)}`) } });
    }));
    const { localFetch } = await import("./localAuthentication");
    const response = await localFetch("/api/write?save=1", { method: "POST", body, signal: controller.signal, headers: { "Content-Type": "application/json" } });
    expect(await response.json()).toEqual({ saved: true });
  });

  it.each(["missing", "altered-body"])("refuses a %s response and holds the refusal without unsigned retries", async (failure) => {
    window.sessionStorage.setItem(storage, JSON.stringify({ key_id: keyId, secret: keyHex, origin: window.location.origin }));
    const network = vi.fn(async (_url: string, init: RequestInit) => {
      const authorization = new Headers(init.headers).get("Authorization")!;
      const headers: Record<string, string> = failure === "missing" ? {} : { "X-RoleBand-Proof": mac(`response-v1\n${authorization}\n200\n${digest('{"sentinel":"private"}')}`) };
      return new Response('{"sentinel":"foreign"}', { status: failure === "missing" ? 401 : 200, headers });
    });
    vi.stubGlobal("fetch", network);
    const { engineLocked, localFetch } = await import("./localAuthentication");
    await expect(settle(localFetch("/api/read"))).rejects.toThrow();
    expect(engineLocked()).toBe(true);
    expect(window.sessionStorage.getItem(storage)).toBeNull();
    await expect(localFetch("/api/read")).rejects.toThrow();
    // A reply with no proof at all is signed once more before the tab locks; a wrong proof is not.
    expect(network).toHaveBeenCalledTimes(failure === "missing" ? 2 : 1);
    expect(network.mock.calls[0]?.[1]?.redirect).toBe("error");
  });

  it("keeps the key and the tab open when a signed request gets no answer, as when it is redirected", async () => {
    window.sessionStorage.setItem(storage, JSON.stringify({ key_id: keyId, secret: keyHex, origin: window.location.origin }));
    // `redirect: "error"` makes the browser reject a redirect as a network failure.
    const network = vi.fn(async (_url: string, init: RequestInit) => {
      if (init.redirect === "error") throw new TypeError("Failed to fetch");
      return new Response('{"sentinel":"followed"}');
    });
    vi.stubGlobal("fetch", network);
    const { engineLocked, localFetch } = await import("./localAuthentication");
    await expect(localFetch("/api/read")).rejects.toBeInstanceOf(TypeError);
    expect(engineLocked()).toBe(false);
    expect(JSON.parse(window.sessionStorage.getItem(storage)!).key_id).toBe(keyId);
    await expect(localFetch("/api/read")).rejects.toBeInstanceOf(TypeError);
    expect(network).toHaveBeenCalledTimes(2);
    expect(network.mock.calls.map(([, init]) => new Headers(init.headers).get("Authorization")?.split(":")[0]))
      .toEqual([`RoleBand ${keyId}`, `RoleBand ${keyId}`]);
  });

  it.each([
    ["read", "GET", undefined],
    ["write", "POST", '{"value":"café"}'],
  ])("signs a %s refused during an API restart again, in a later second, and keeps the session", async (_case, method, body) => {
    enterThroughHandoff();
    vi.setSystemTime(1_800_000_000_400);
    let started: number | null = null;
    const seen: { stamp: number; nonce: string }[] = [];
    const network = vi.fn(async (url: string, init: RequestInit) => {
      if (url === "/api/local-auth/browser-session") return exchanged();
      const authorization = new Headers(init.headers).get("Authorization")!;
      const [id, stamp, nonce, signed] = authorization.slice("RoleBand ".length).split(":");
      expect(signed).toBe(mac(["request-v1", id, stamp, nonce, method, window.location.origin, url, digest(body ?? "")].join("\n")));
      expect(init.body).toBe(body);
      seen.push({ stamp: Number(stamp), nonce: nonce! });
      // The new API process started while this request waited; it accepts only later stamps.
      started ??= Math.floor(Date.now() / 1000);
      if (Number(stamp) <= started) return new Response('{"detail":"locked"}', { status: 401 });
      const reply = '{"sentinel":"account-private-history"}';
      return new Response(reply, { headers: { "X-RoleBand-Proof": mac(`response-v1\n${authorization}\n200\n${digest(reply)}`) } });
    });
    vi.stubGlobal("fetch", network);
    const { localFetch } = await import("./localAuthentication");
    const response = await settle(localFetch("/api/read", { method, body }));
    expect(await response.json()).toEqual({ sentinel: "account-private-history" });
    expect(seen).toHaveLength(2);
    expect(seen[1]!.stamp).toBe(started! + 1);
    expect(seen[1]!.nonce).not.toBe(seen[0]!.nonce);
    expect(window.sessionStorage.getItem(storage)).not.toBeNull();
    await settle(localFetch("/api/read", { method, body }));
    expect(seen).toHaveLength(3);
  });

  it("locks the tab when the second signature also comes back without a proof", async () => {
    enterThroughHandoff();
    vi.setSystemTime(1_800_000_000_400);
    const stamps: number[] = [];
    const network = vi.fn(async (url: string, init?: RequestInit) => {
      if (url === "/api/local-auth/browser-session") return exchanged();
      stamps.push(Number(new Headers(init?.headers).get("Authorization")!.split(":")[1]));
      return new Response('{"sentinel":"foreign"}', { status: 401 });
    });
    vi.stubGlobal("fetch", network);
    const { localFetch, LocalAuthenticationError } = await import("./localAuthentication");
    await expect(settle(localFetch("/api/read"))).rejects.toBeInstanceOf(LocalAuthenticationError);
    expect(stamps).toEqual([1_800_000_000, 1_800_000_001]);
    expect(window.sessionStorage.getItem(storage)).toBeNull();
    await expect(settle(localFetch("/api/read"))).rejects.toBeInstanceOf(LocalAuthenticationError);
    expect(stamps).toHaveLength(2);
  });

  it("lets a fresh handoff replace the key an earlier engine gave a tab at the same address", async () => {
    // An installed release keeps its address across engines, so a tab can hold a key the new engine never issued.
    const staleId = "d6".repeat(16);
    window.sessionStorage.setItem(storage, JSON.stringify({ key_id: staleId, secret: "e8".repeat(32), origin: window.location.origin }));
    vi.setSystemTime(1_800_000_000_400);
    const signedWith: string[] = [];
    const network = vi.fn(async (url: string, init?: RequestInit) => {
      if (url === "/api/local-auth/browser-session") return exchanged();
      const authorization = new Headers(init?.headers).get("Authorization")!;
      const [id, stamp, nonce, signed] = authorization.slice("RoleBand ".length).split(":");
      signedWith.push(id!);
      if (id !== keyId || signed !== mac(["request-v1", id, stamp, nonce, "GET", window.location.origin, url, digest("")].join("\n"))) {
        return new Response('{"detail":"locked"}', { status: 401 });
      }
      const reply = '{"sentinel":"account-private-history"}';
      return new Response(reply, { headers: { "X-RoleBand-Proof": mac(`response-v1\n${authorization}\n200\n${digest(reply)}`) } });
    });
    vi.stubGlobal("fetch", network);
    const { engineLocked, localFetch, LocalAuthenticationError } = await import("./localAuthentication");
    expect(engineLocked()).toBe(false);
    await expect(settle(localFetch("/api/read"))).rejects.toBeInstanceOf(LocalAuthenticationError);
    expect(signedWith).toEqual([staleId, staleId]);
    expect(engineLocked()).toBe(true);
    enterThroughHandoff();
    const response = await settle(localFetch("/api/read"));
    expect(engineLocked()).toBe(false);
    expect(await response.json()).toEqual({ sentinel: "account-private-history" });
    expect(signedWith.slice(2)).toEqual([keyId]);
    expect(JSON.parse(window.sessionStorage.getItem(storage)!).key_id).toBe(keyId);
  });

  it("locks the tab when the engine refuses its handoff, and tells whoever listens once", async () => {
    enterThroughHandoff();
    const network = vi.fn(async () => new Response('{"detail":"refused"}', { status: 403 }));
    vi.stubGlobal("fetch", network);
    const { engineLocked, localFetch, subscribeEngineLock } = await import("./localAuthentication");
    const heard = vi.fn();
    const stop = subscribeEngineLock(heard);
    await expect(localFetch("/api/read")).rejects.toThrow("browser-handoff-refused");
    await expect(localFetch("/api/read")).rejects.toThrow("browser-handoff-refused");
    expect(engineLocked()).toBe(true);
    expect(heard).toHaveBeenCalledTimes(1);
    expect(network).toHaveBeenCalledTimes(1);
    stop();
  });

  it("keeps a tab open when a refused handoff was already replaced by a fresh one", async () => {
    enterThroughHandoff();
    let refuse!: (response: Response) => void;
    const network = vi.fn((url: string, init?: RequestInit) => {
      if (url !== "/api/local-auth/browser-session") {
        const authorization = new Headers(init?.headers).get("Authorization")!;
        return Promise.resolve(new Response("{}", { headers: { "X-RoleBand-Proof": mac(`response-v1
${authorization}
200
${digest("{}")}`) } }));
      }
      if (network.mock.calls.length === 1) return new Promise<Response>((resolve) => { refuse = resolve; });
      return Promise.resolve(exchanged());
    });
    vi.stubGlobal("fetch", network);
    const { engineLocked, localFetch } = await import("./localAuthentication");
    const first = localFetch("/api/read");
    await vi.waitFor(() => expect(network).toHaveBeenCalledTimes(1));
    enterThroughHandoff();
    const second = settle(localFetch("/api/read"));
    refuse(new Response("{}", { status: 403 }));
    await expect(first).rejects.toThrow("browser-handoff-refused");
    expect((await second).status).toBe(200);
    expect(engineLocked()).toBe(false);
  });

  it("offers the ticket again when nothing answered its exchange, and does not lock the tab", async () => {
    enterThroughHandoff();
    const offered: string[] = [];
    const network = vi.fn(async (url: string, init?: RequestInit) => {
      if (url === "/api/local-auth/browser-session") {
        offered.push(JSON.parse(init!.body as string).ticket);
        if (offered.length === 1) throw new TypeError("Failed to fetch");
        return exchanged();
      }
      const authorization = new Headers(init?.headers).get("Authorization")!;
      return new Response("{}", { headers: { "X-RoleBand-Proof": mac(`response-v1
${authorization}
200
${digest("{}")}`) } });
    });
    vi.stubGlobal("fetch", network);
    const { engineLocked, localFetch, LocalAuthenticationError } = await import("./localAuthentication");
    const unreached = await localFetch("/api/read").catch((error: unknown) => error);
    expect(unreached).toBeInstanceOf(TypeError);
    expect(unreached).not.toBeInstanceOf(LocalAuthenticationError);
    expect(engineLocked()).toBe(false);
    expect((await localFetch("/api/read")).status).toBe(200);
    expect(offered).toEqual([ticket, ticket]);
    expect(JSON.parse(window.sessionStorage.getItem(storage)!).key_id).toBe(keyId);
  });

  it("keeps the key a handoff brought when a request signed before it fails its proof afterwards", async () => {
    const staleId = "d6".repeat(16);
    window.sessionStorage.setItem(storage, JSON.stringify({ key_id: staleId, secret: "e8".repeat(32), origin: window.location.origin }));
    let answerStale!: (response: Response) => void;
    const network = vi.fn((url: string, init?: RequestInit) => {
      if (url === "/api/local-auth/browser-session") return Promise.resolve(exchanged());
      const authorization = new Headers(init?.headers).get("Authorization")!;
      if (authorization.includes(staleId)) return new Promise<Response>((resolve) => { answerStale = resolve; });
      return Promise.resolve(new Response("{}", { headers: { "X-RoleBand-Proof": mac(`response-v1
${authorization}
200
${digest("{}")}`) } }));
    });
    vi.stubGlobal("fetch", network);
    const { engineLocked, localFetch } = await import("./localAuthentication");
    const stale = localFetch("/api/stale");
    await vi.waitFor(() => expect(answerStale).toBeDefined());
    enterThroughHandoff();
    expect((await localFetch("/api/fresh")).status).toBe(200);
    // A 200 without a proof is refused at once, after the handoff has landed.
    answerStale(new Response('{"sentinel":"foreign"}'));
    await expect(stale).rejects.toThrow("engine-identity-unverified");
    expect(engineLocked()).toBe(false);
    expect(JSON.parse(window.sessionStorage.getItem(storage)!).key_id).toBe(keyId);
    expect((await localFetch("/api/after")).status).toBe(200);
  });

  it("keeps a newer handoff's key when a key from an exchange it overtook is refused", async () => {
    const olderTicket = "a1".repeat(32);
    const olderId = "f2".repeat(16);
    window.history.replaceState(null, "", `/#roleband=${olderTicket}`);
    const answers = new Map<string, (response: Response) => void>();
    const network = vi.fn((url: string, init?: RequestInit) => {
      if (url === "/api/local-auth/browser-session") {
        const offered = JSON.parse(init!.body as string).ticket as string;
        return new Promise<Response>((resolve) => { answers.set(offered, resolve); });
      }
      const authorization = new Headers(init?.headers).get("Authorization")!;
      // The engine that issued the newer key does not know the older one.
      if (authorization.includes(olderId)) return Promise.resolve(new Response('{"sentinel":"foreign"}'));
      return Promise.resolve(new Response("{}", { headers: { "X-RoleBand-Proof": mac(`response-v1
${authorization}
200
${digest("{}")}`) } }));
    });
    vi.stubGlobal("fetch", network);
    const { engineLocked, localFetch } = await import("./localAuthentication");
    const older = localFetch("/api/older");
    await vi.waitFor(() => expect(answers.has(olderTicket)).toBe(true));
    enterThroughHandoff();
    const newer = localFetch("/api/newer");
    await vi.waitFor(() => expect(answers.has(ticket)).toBe(true));
    answers.get(ticket)!(exchanged());
    expect((await newer).status).toBe(200);
    answers.get(olderTicket)!(new Response(JSON.stringify({ key_id: olderId, secret: "f3".repeat(32), origin: window.location.origin })));
    await expect(older).rejects.toThrow("engine-identity-unverified");
    expect(engineLocked()).toBe(false);
    expect(JSON.parse(window.sessionStorage.getItem(storage)!).key_id).toBe(keyId);
    expect((await localFetch("/api/after")).status).toBe(200);
  });

  it.each([
    ["once its key is stored", 200, 1],
    ["not at all when the engine refuses the ticket", 403, 0],
  ])("loads the page again after a request took the ticket before the fragment's event, %s", async (_case, status, reloads) => {
    const network = vi.fn(async (url: string, init?: RequestInit) => {
      if (url === "/api/local-auth/browser-session") return status === 200 ? exchanged() : new Response("{}", { status });
      return proven(new Headers(init?.headers).get("Authorization")!);
    });
    vi.stubGlobal("fetch", network);
    const { engineLocked, localFetch, watchBrowserHandoff } = await import("./localAuthentication");
    const storedAtReload: (string | null)[] = [];
    const stop = watchBrowserHandoff(() => storedAtReload.push(window.sessionStorage.getItem(storage)));
    const navigated = new Promise((resolve) => window.addEventListener("hashchange", resolve, { once: true }));
    window.location.hash = `roleband=${ticket}`;
    // A poll that runs before the queued event: it takes the ticket and clears the fragment.
    const took = localFetch("/api/poll").catch((error: unknown) => error);
    expect(window.location.hash).toBe("");
    await navigated;
    if (status === 200) {
      expect(((await took) as Response).status).toBe(200);
      await vi.waitFor(() => expect(storedAtReload).toHaveLength(1));
      expect(JSON.parse(storedAtReload[0]!).key_id).toBe(keyId);
    } else {
      expect(String(await took)).toContain("browser-handoff-refused");
    }
    await new Promise((resolve) => setImmediate(resolve));
    expect(storedAtReload).toHaveLength(reloads);
    expect(engineLocked()).toBe(status !== 200);
    expect(network.mock.calls.filter(([url]) => url === "/api/local-auth/browser-session")).toHaveLength(1);
    stop();
  });

  it("loads the page again when the app hands a ticket to a tab already open at this address, and only then", async () => {
    const offered: string[] = [];
    vi.stubGlobal("fetch", engine(offered));
    const { watchBrowserHandoff } = await import("./localAuthentication");
    const reload = vi.fn();
    const stop = watchBrowserHandoff(reload);
    await handOver("main-content");
    await new Promise((resolve) => setImmediate(resolve));
    expect(reload).not.toHaveBeenCalled();
    expect(window.location.hash).toBe("#main-content");
    await handOver(`roleband=${ticket}`);
    await vi.waitFor(() => expect(reload).toHaveBeenCalledTimes(1));
    expect(offered).toEqual([ticket]);
    stop();
    await handOver(`roleband=${"f9".repeat(32)}`);
    await new Promise((resolve) => setImmediate(resolve));
    expect(reload).toHaveBeenCalledTimes(1);
    expect(offered).toEqual([ticket]);
  });

  it("takes a ticket handed to an open tab at once, so a request before the page loads again cannot spend it twice", async () => {
    const offered: string[] = [];
    vi.stubGlobal("fetch", engine(offered));
    const { localFetch, watchBrowserHandoff } = await import("./localAuthentication");
    // The address the page loads again at, and what the tab has stored when it does.
    const reloads: { address: string; stored: string | null }[] = [];
    const stop = watchBrowserHandoff(() => reloads.push({ address: window.location.href, stored: window.sessionStorage.getItem(storage) }));
    await handOver(`roleband=${ticket}`);
    // The page being replaced still runs: a screen polls as the window comes to the front.
    const poll = localFetch("/api/poll");
    await vi.waitFor(() => expect(reloads).toHaveLength(1));
    expect((await poll).status).toBe(200);
    stop();
    // The page loads again at that address, with what the tab kept.
    window.history.replaceState(null, "", reloads[0]!.address);
    vi.resetModules();
    const loaded = await import("./localAuthentication");
    loaded.captureBrowserHandoff();
    const read = await loaded.localFetch("/api/read").catch((error: unknown) => error);
    expect(offered).toEqual([ticket]);
    expect(loaded.engineLocked()).toBe(false);
    expect((read as Response).status).toBe(200);
    expect(JSON.parse(reloads[0]!.stored!).key_id).toBe(keyId);
  });

  it("keeps the page, and the key a handoff brought, when the browser refuses this site storage", async () => {
    const blocked = vi.spyOn(window, "sessionStorage", "get").mockImplementation(() => {
      throw new DOMException("Access is denied for this document.", "SecurityError");
    });
    try {
      const offered: string[] = [];
      vi.stubGlobal("fetch", engine(offered));
      const { engineLocked, localFetch, watchBrowserHandoff } = await import("./localAuthentication");
      const reload = vi.fn();
      const stop = watchBrowserHandoff(reload);
      await handOver(`roleband=${ticket}`);
      expect((await localFetch("/api/read")).status).toBe(200);
      await new Promise((resolve) => setImmediate(resolve));
      // Loading the page again would lose the only copy of the key.
      expect(reload).not.toHaveBeenCalled();
      expect((await localFetch("/api/again")).status).toBe(200);
      expect(offered).toEqual([ticket]);
      expect(engineLocked()).toBe(false);
      stop();
    } finally {
      blocked.mockRestore();
    }
  });

  it.each([
    ["not hex", "not-a-ticket"],
    ["upper case", "C5".repeat(32)],
    ["short", "c5".repeat(31)],
  ])("drops a handoff that is %s from the address and keeps the key the tab holds", async (_case, malformed) => {
    window.sessionStorage.setItem(storage, JSON.stringify({ key_id: keyId, secret: keyHex, origin: window.location.origin }));
    const offered: string[] = [];
    vi.stubGlobal("fetch", engine(offered));
    const { engineLocked, localFetch } = await import("./localAuthentication");
    window.history.replaceState(null, "", `/#roleband=${malformed}`);
    const read = await localFetch("/api/read").catch((error: unknown) => error);
    expect(window.location.hash).toBe("");
    expect(offered).toEqual([]);
    expect(engineLocked()).toBe(false);
    expect((read as Response).status).toBe(200);
    expect(JSON.parse(window.sessionStorage.getItem(storage)!).key_id).toBe(keyId);
  });

  it("keeps a locked tab locked when a malformed handoff reaches it", async () => {
    enterThroughHandoff();
    const network = vi.fn(async () => new Response(lockedOut, { status: 401 }));
    vi.stubGlobal("fetch", network);
    const { engineLocked, localFetch, subscribeEngineLock } = await import("./localAuthentication");
    await expect(localFetch("/api/read")).rejects.toThrow("browser-handoff-refused");
    const heard = vi.fn();
    const stop = subscribeEngineLock(heard);
    window.history.replaceState(null, "", "/#roleband=not-a-ticket");
    await expect(localFetch("/api/read")).rejects.toThrow("browser-handoff-refused");
    expect(window.location.hash).toBe("");
    expect(engineLocked()).toBe(true);
    expect(heard).not.toHaveBeenCalled();
    expect(network).toHaveBeenCalledTimes(1);
    stop();
  });

  it("locks a tab without a key once the engine refuses it for having none, until the app hands it a ticket", async () => {
    const offered: string[] = [];
    const network = engine(offered);
    vi.stubGlobal("fetch", network);
    const { engineLocked, localFetch, LocalAuthenticationError, subscribeEngineLock } = await import("./localAuthentication");
    const heard = vi.fn();
    const stop = subscribeEngineLock(heard);
    const refused = await localFetch("/api/read");
    expect(network).toHaveBeenCalledExactlyOnceWith("/api/read");
    // The screen that asked still reads the engine's own answer.
    expect(refused.status).toBe(401);
    expect(await refused.text()).toBe(lockedOut);
    expect(engineLocked()).toBe(true);
    expect(heard).toHaveBeenCalledTimes(1);
    await expect(localFetch("/api/other")).rejects.toBeInstanceOf(LocalAuthenticationError);
    expect(network).toHaveBeenCalledTimes(1);
    enterThroughHandoff();
    expect((await localFetch("/api/after")).status).toBe(200);
    expect(engineLocked()).toBe(false);
    expect(heard).toHaveBeenCalledTimes(2);
    expect(offered).toEqual([ticket]);
    stop();
  });

  it.each([
    ["another code", JSON.stringify({ detail: { code: "consent-required", params: {}, message: "Consent required" } })],
    ["English only", JSON.stringify({ detail: "Not authenticated" })],
    ["no JSON", "Unauthorized"],
  ])("leaves a tab without a key open after a 401 with %s", async (_case, body) => {
    const network = vi.fn(async () => new Response(body, { status: 401 }));
    vi.stubGlobal("fetch", network);
    const { engineLocked, localFetch } = await import("./localAuthentication");
    const refused = await localFetch("/api/read");
    expect(await refused.text()).toBe(body);
    expect(engineLocked()).toBe(false);
    await localFetch("/api/read");
    expect(network).toHaveBeenCalledTimes(2);
  });

  it("locks the tab with an authentication error when the engine answers a handoff with something that is not JSON", async () => {
    enterThroughHandoff();
    vi.stubGlobal("fetch", vi.fn(async () => new Response("<html>gateway</html>", { headers: { "Content-Type": "text/html" } })));
    const { engineLocked, localFetch, LocalAuthenticationError } = await import("./localAuthentication");
    const failure = await localFetch("/api/read").catch((error: unknown) => error);
    expect(failure).toBeInstanceOf(LocalAuthenticationError);
    expect(String(failure)).toContain("invalid-browser-session");
    expect(engineLocked()).toBe(true);
  });

  it("does not send a write again when the reply without a proof is not a refusal", async () => {
    enterThroughHandoff();
    const writes = vi.fn(async (url: string) => (url === "/api/local-auth/browser-session"
      ? exchanged() : new Response("Internal Server Error", { status: 500 })));
    vi.stubGlobal("fetch", writes);
    const { localFetch, LocalAuthenticationError } = await import("./localAuthentication");
    await expect(settle(localFetch("/api/write", { method: "POST", body: "{}" }))).rejects.toBeInstanceOf(LocalAuthenticationError);
    expect(writes.mock.calls.filter(([url]) => url === "/api/write")).toHaveLength(1);
  });

  it("locks without signing again when the clock does not reach a later second within two seconds", async () => {
    enterThroughHandoff();
    const stepped = 1_800_000_000_400;
    vi.setSystemTime(stepped);
    const clock = vi.spyOn(Date, "now").mockReturnValue(stepped);
    const reads = vi.fn(async (url: string) => (url === "/api/local-auth/browser-session"
      ? exchanged() : new Response('{"detail":"locked"}', { status: 401 })));
    vi.stubGlobal("fetch", reads);
    try {
      const { localFetch, LocalAuthenticationError } = await import("./localAuthentication");
      const started = performance.now();
      await expect(settle(localFetch("/api/read"))).rejects.toBeInstanceOf(LocalAuthenticationError);
      expect(performance.now() - started).toBeGreaterThanOrEqual(2000);
      expect(reads.mock.calls.filter(([url]) => url === "/api/read")).toHaveLength(1);
      expect(window.sessionStorage.getItem(storage)).toBeNull();
    } finally {
      clock.mockRestore();
    }
  });

  it("fails a request whose answer is larger than the transport bound, without locking the tab", async () => {
    window.sessionStorage.setItem(storage, JSON.stringify({ key_id: keyId, secret: keyHex, origin: window.location.origin }));
    const body = new Uint8Array(16 * 1024 * 1024 + 1);
    vi.stubGlobal("fetch", vi.fn(async (_url: string, init: RequestInit) => {
      const authorization = new Headers(init.headers).get("Authorization")!;
      return new Response(body, { headers: { "X-RoleBand-Proof": mac(`response-v1\n${authorization}\n200\n${createHash("sha256").update(body).digest("hex")}`) } });
    }));
    const { engineLocked, localFetch } = await import("./localAuthentication");
    await expect(localFetch("/api/read")).rejects.toThrow("engine-response-too-large");
    expect(engineLocked()).toBe(false);
    expect(JSON.parse(window.sessionStorage.getItem(storage)!).key_id).toBe(keyId);
  });

  it("refuses to send credentials to another origin", async () => {
    window.sessionStorage.setItem(storage, JSON.stringify({ key_id: keyId, secret: keyHex, origin: window.location.origin }));
    const network = vi.fn();
    vi.stubGlobal("fetch", network);
    const { localFetch } = await import("./localAuthentication");
    await expect(localFetch("http://outside.invalid/api/read")).rejects.toThrow();
    expect(network).not.toHaveBeenCalled();
  });

  it("preserves unsigned source development requests without a browser session", async () => {
    const response = new Response('{"source":true}');
    const network = vi.fn().mockResolvedValue(response);
    vi.stubGlobal("fetch", network);
    const { localFetch } = await import("./localAuthentication");
    expect(await localFetch("/api/read")).toBe(response);
    expect(network).toHaveBeenCalledExactlyOnceWith("/api/read");
  });

  it("leaves storage alone on requests without a browser session", async () => {
    const network = vi.fn(async () => new Response("{}"));
    vi.stubGlobal("fetch", network);
    const items = new Map<string, string>();
    const writes: string[] = [];
    const recording = {
      getItem: (key: string) => items.get(key) ?? null,
      setItem: (key: string, value: string) => { writes.push(`set ${key}`); items.set(key, value); },
      removeItem: (key: string) => { writes.push(`remove ${key}`); items.delete(key); },
    };
    const stored = vi.spyOn(window, "sessionStorage", "get").mockReturnValue(recording as unknown as Storage);
    try {
      const { localFetch } = await import("./localAuthentication");
      await localFetch("/api/read");
      await localFetch("/api/write", { method: "POST", body: "{}" });
      expect(network).toHaveBeenCalledTimes(2);
      expect(writes).toEqual([]);
    } finally {
      stored.mockRestore();
    }
  });

  it.each([
    ["another origin", JSON.stringify({ key_id: keyId, secret: keyHex, origin: "http://outside.invalid" })],
    ["damaged", "{not json"],
  ])("drops a stored session from %s and sends unsigned", async (_case, stored) => {
    window.sessionStorage.setItem(storage, stored);
    const network = vi.fn(async () => new Response("{}"));
    vi.stubGlobal("fetch", network);
    const { localFetch } = await import("./localAuthentication");
    await localFetch("/api/read");
    expect(window.sessionStorage.getItem(storage)).toBeNull();
    expect(network).toHaveBeenCalledExactlyOnceWith("/api/read");
  });

  describe("a new tab the person asks for", () => {
    const company = '<a href="/company/openai"><span>OpenAI</span></a>';

    /** The page, signed in unless told otherwise, with `html` in it. `refused` is a popup blocker. */
    async function page(html: string, { signedIn = true, refused = false } = {}) {
      vi.stubGlobal("fetch", engine([]));
      const { localFetch, openNewTabsSignedIn } = await import("./localAuthentication");
      if (signedIn) {
        enterThroughHandoff();
        await settle(localFetch("/api/jobs"));
      }
      const tab = { opener: window as Window | null };
      const open = vi.spyOn(window, "open").mockReturnValue(refused ? null : tab as Window);
      document.body.innerHTML = html;
      onTestFinished(openNewTabsSignedIn());
      onTestFinished(() => { open.mockRestore(); document.body.innerHTML = ""; });
      return { open, tab };
    }

    /** Clicks the innermost element. True when the browser is left to follow the link itself. */
    function browserFollows(type: "click" | "auxclick", init: MouseEventInit): boolean {
      const target = [...document.body.querySelectorAll("*")].pop()!;
      const event = new MouseEvent(type, { bubbles: true, cancelable: true, ...init });
      let left = false;
      // Read last, then cancelled: jsdom cannot navigate.
      const last = (seen: Event) => { left = !seen.defaultPrevented; seen.preventDefault(); };
      window.addEventListener(type, last, { once: true });
      target.dispatchEvent(event);
      window.removeEventListener(type, last);
      return left;
    }

    it("is opened by the page, once for each click, and keeps no hold on this one", async () => {
      const { open, tab } = await page(company);
      expect(browserFollows("click", { ctrlKey: true })).toBe(false);
      expect(tab.opener).toBeNull();
      expect(browserFollows("auxclick", { button: 1 })).toBe(false);
      expect(browserFollows("click", { shiftKey: true })).toBe(false);
      expect(browserFollows("click", { metaKey: true })).toBe(false);
      expect(open.mock.calls).toEqual(Array(4).fill([`${window.location.origin}/company/openai`, "_blank"]));
    });

    it("is left to the browser on a page that holds no key", async () => {
      const { open } = await page(company, { signedIn: false });
      expect(browserFollows("click", { ctrlKey: true })).toBe(true);
      expect(open).not.toHaveBeenCalled();
    });

    it("is left to the browser when it refuses the page a tab", async () => {
      const { open } = await page(company, { refused: true });
      expect(browserFollows("click", { ctrlKey: true })).toBe(true);
      expect(open).toHaveBeenCalledOnce();
    });

    it.each([
      ["a plain click", company, "click", {}],
      ["the right button", company, "auxclick", { button: 2 }],
      ["an employer's page", '<a href="https://example.test/jobs">Apply</a>', "click", { ctrlKey: true }],
      ["a file to save", '<a href="/cv.pdf" download>CV</a>', "click", { ctrlKey: true }],
      ["a file held in memory", `<a href="blob:${window.location.origin}/0f">CV</a>`, "click", { ctrlKey: true }],
      ["something that is no link", "<button>Save</button>", "click", { ctrlKey: true }],
    ] as const)("is not made of %s", async (_name, html, type, init) => {
      const { open } = await page(html);
      expect(browserFollows(type, init)).toBe(true);
      expect(open).not.toHaveBeenCalled();
    });

    it("is not made of a link in an editor, which opens its own", async () => {
      const { open } = await page(company);
      // jsdom does not say what is editable.
      Object.defineProperty(document.body.querySelector("a")!, "isContentEditable", { value: true });
      expect(browserFollows("click", { ctrlKey: true })).toBe(true);
      expect(open).not.toHaveBeenCalled();
    });

    it.each([
      ["cancels and stops, as the one ending a drag does", (event: Event) => { event.preventDefault(); event.stopPropagation(); }],
      ["only cancels", (event: Event) => event.preventDefault()],
    ])("is not opened by a click that a handler on its way down %s", async (_name, handler) => {
      const { open } = await page(`<div>${company}</div>`);
      document.body.firstElementChild!.addEventListener("click", handler, { capture: true, once: true });
      browserFollows("click", { ctrlKey: true });
      expect(open).not.toHaveBeenCalled();
      browserFollows("click", { ctrlKey: true });
      expect(open).toHaveBeenCalledOnce();
    });

    it("is opened from a link that keeps its clicks from the row around it", async () => {
      const { open } = await page(`<div>${company}</div>`);
      document.body.firstElementChild!.addEventListener("click", (event) => event.stopPropagation());
      browserFollows("click", { ctrlKey: true });
      expect(open).toHaveBeenCalledOnce();
    });
  });
});
