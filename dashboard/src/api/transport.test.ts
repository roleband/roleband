import { createHash, createHmac, webcrypto } from "node:crypto";
import { beforeEach, describe, expect, it, vi } from "vitest";

/* A screen says "open your Radar from the app" only for a tab the engine holds refused; any other
   failure to authenticate an answer is a failure a retry may fix. Requests go through the real
   localAuthentication, against an engine stand-in that signs and proves like the real one. */

const secret = "a7".repeat(32);
const keyId = "b4".repeat(16);
const ticket = "c5".repeat(32);
const storage = "roleband.local-session";
const digest = (value: string | Uint8Array) => createHash("sha256").update(value).digest("hex");
const mac = (value: string) => createHmac("sha256", Buffer.from(secret, "hex")).update(value).digest("hex");
const session = (key_id = keyId, key = secret) => JSON.stringify({ key_id, secret: key, origin: window.location.origin });

function proven(authorization: string, body: string | Uint8Array<ArrayBuffer> = "{}"): Response {
  return new Response(body, { headers: { "X-RoleBand-Proof": mac(`response-v1\n${authorization}\n200\n${digest(body)}`) } });
}

beforeEach(() => {
  vi.resetModules();
  vi.stubGlobal("crypto", webcrypto);
  window.sessionStorage.clear();
  window.history.replaceState(null, "", "/");
});

async function transport() {
  const { getJSON, ApiError } = await import("./transport");
  const { engineLocked } = await import("./localAuthentication");
  const failure = (url: string) => getJSON(url).then(() => null, (error: unknown) => error);
  return { ApiError, engineLocked, failure };
}

describe("authentication failures as a screen says them", () => {
  it("says a tab whose handoff the engine refused is locked", async () => {
    window.history.replaceState(null, "", `/#roleband=${ticket}`);
    vi.stubGlobal("fetch", vi.fn(async () => new Response('{"detail":"spent"}', { status: 401 })));
    const { ApiError, engineLocked, failure } = await transport();
    const refused = await failure("/api/read");
    expect(engineLocked()).toBe(true);
    expect(refused).toBeInstanceOf(ApiError);
    expect(refused).toMatchObject({ code: "engine-locked", status: 401 });
    expect(await failure("/api/other")).toMatchObject({ code: "engine-locked" });
  });

  it("says a tab is locked when the engine's answer to its handoff cannot be read", async () => {
    window.history.replaceState(null, "", `/#roleband=${ticket}`);
    vi.stubGlobal("fetch", vi.fn(async () => new Response("<html>gateway</html>")));
    const { engineLocked, failure } = await transport();
    expect(await failure("/api/read")).toMatchObject({ code: "engine-locked" });
    expect(engineLocked()).toBe(true);
  });

  it("does not say an answer too large to prove is a lock", async () => {
    window.sessionStorage.setItem(storage, session());
    const body = new Uint8Array(16 * 1024 * 1024 + 1);
    vi.stubGlobal("fetch", vi.fn(async (_url: string, init: RequestInit) => proven(new Headers(init.headers).get("Authorization")!, body)));
    const { engineLocked, failure } = await transport();
    expect(await failure("/api/read")).toMatchObject({ code: "server" });
    expect(engineLocked()).toBe(false);
  });

  it("does not say a request it would not sign is a lock", async () => {
    window.sessionStorage.setItem(storage, session());
    const network = vi.fn();
    vi.stubGlobal("fetch", network);
    const { engineLocked, failure } = await transport();
    expect(await failure("http://outside.invalid/api/read")).toMatchObject({ code: "server" });
    expect(network).not.toHaveBeenCalled();
    expect(engineLocked()).toBe(false);
  });

  it("does not say a reply to a key a fresh handoff replaced is a lock", async () => {
    const staleId = "d6".repeat(16);
    window.sessionStorage.setItem(storage, session(staleId, "e8".repeat(32)));
    let answerStale!: (response: Response) => void;
    vi.stubGlobal("fetch", vi.fn((url: string, init?: RequestInit) => {
      if (url === "/api/local-auth/browser-session") {
        return Promise.resolve(new Response(session()));
      }
      const authorization = new Headers(init?.headers).get("Authorization")!;
      if (authorization.includes(staleId)) return new Promise<Response>((resolve) => { answerStale = resolve; });
      return Promise.resolve(proven(authorization));
    }));
    const { engineLocked, failure } = await transport();
    const stale = failure("/api/stale");
    await vi.waitFor(() => expect(answerStale).toBeDefined());
    window.history.replaceState(null, "", `/#roleband=${ticket}`);
    expect(await failure("/api/fresh")).toBeNull();
    answerStale(new Response('{"sentinel":"foreign"}'));
    expect(await stale).toMatchObject({ code: "server" });
    expect(engineLocked()).toBe(false);
  });
});
