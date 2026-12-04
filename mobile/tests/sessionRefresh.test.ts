/**
 * Ciclo de vida da autenticação (Fase 2 — P0).
 *
 * Cobrem: leitura de `exp` do JWT, renovação proativa, single-flight,
 * retry único no 401, refresh recusado ⇒ sessão encerrada, erro de rede ⇒
 * sessão preservada, endpoints de auth sem token antigo e persistência do
 * refresh no Keystore (via fake).
 */
import { test } from "node:test";
import assert from "node:assert/strict";

import { needsRefresh, decodeJwtPayload, jwtExpiresAtMs } from "../src/logic/jwt.ts";
import { createSessionFetch } from "../src/logic/sessionRefresh.ts";
import {
  createKeychainRefreshStorage,
  createMemoryRefreshStorage,
  setRefreshTokenStorage,
  getRefreshTokenStorage,
} from "../src/logic/refreshStorage.ts";
import {
  createMemoryTokenStorage,
  setTokenStorage,
  type KeychainLike,
} from "../src/logic/tokenStorage.ts";
import { useSessionStore, restorePersistedSession } from "../src/logic/session.ts";

const NOW = 1_800_000_000_000; // fixo, em ms

function base64Url(value: string): string {
  const chars = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
  const bytes = Array.from(value, (c) => c.charCodeAt(0));
  let out = "";
  for (let i = 0; i < bytes.length; i += 3) {
    const b0 = bytes[i];
    const b1 = bytes[i + 1];
    const b2 = bytes[i + 2];
    out += chars[b0 >> 2];
    out += chars[((b0 & 3) << 4) | ((b1 ?? 0) >> 4)];
    out += b1 === undefined ? "" : chars[((b1 & 15) << 2) | ((b2 ?? 0) >> 6)];
    out += b2 === undefined ? "" : chars[b2 & 63];
  }
  return out.replace(/\+/g, "-").replace(/\//g, "_");
}

function jwt(expSecondsFromNow: number, nowMs = NOW): string {
  const header = base64Url(JSON.stringify({ alg: "HS256", typ: "JWT" }));
  const payload = base64Url(
    JSON.stringify({ sub: "u1", sid: "s1", platform: "mobile", exp: Math.floor(nowMs / 1000) + expSecondsFromNow }),
  );
  return `${header}.${payload}.signature`;
}

interface HarnessOptions {
  accessToken?: string | null;
  refreshToken?: string | null;
  refreshStatus?: number;
  refreshNetworkError?: boolean;
  firstDriverStatus?: number;
}

function makeHarness(options: HarnessOptions = {}) {
  let tokens = {
    accessToken: options.accessToken === undefined ? "access-old" : options.accessToken,
    refreshToken: options.refreshToken === undefined ? "refresh-old" : options.refreshToken,
  };
  const saved: Array<{ accessToken: string; refreshToken: string }> = [];
  const driverUrls: string[] = [];
  const authHeaders: Array<string | undefined> = [];
  let refreshCalls = 0;
  let expired = 0;

  const fetchFn = (async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    if (url.endsWith("/auth/refresh")) {
      refreshCalls += 1;
      if (options.refreshNetworkError) throw new Error("sem rede");
      if ((options.refreshStatus ?? 200) !== 200) {
        return { ok: false, status: options.refreshStatus ?? 401, json: async () => ({}) } as Response;
      }
      return {
        ok: true,
        status: 200,
        json: async () => ({ access_token: "access-new", refresh_token: "refresh-new", expires_in: 900 }),
      } as Response;
    }
    driverUrls.push(url);
    authHeaders.push((init?.headers as Record<string, string> | undefined)?.Authorization);
    const status = options.firstDriverStatus !== undefined && driverUrls.length === 1 ? options.firstDriverStatus : 200;
    return { ok: status < 400, status, json: async () => ({ deliveries: [] }) } as Response;
  }) as unknown as typeof fetch;

  const session = createSessionFetch({
    fetchFn,
    getBaseUrl: () => "http://dep:8000",
    getTokens: () => tokens,
    saveTokens: (next) => {
      saved.push(next);
      tokens = { accessToken: next.accessToken, refreshToken: next.refreshToken };
    },
    onExpired: () => {
      expired += 1;
    },
    now: () => NOW,
  });

  return {
    session,
    saved,
    driverUrls,
    authHeaders,
    get refreshCalls() {
      return refreshCalls;
    },
    get expired() {
      return expired;
    },
    get tokens() {
      return tokens;
    },
  };
}

// ── JWT ─────────────────────────────────────────────────────

test("jwt: decodifica payload e exp sem atob", () => {
  const token = jwt(600);
  assert.equal(decodeJwtPayload(token)?.platform, "mobile");
  assert.equal(jwtExpiresAtMs(token), Math.floor(NOW / 1000) * 1000 + 600_000);
});

test("jwt: token opaco/inválido não agenda renovação", () => {
  assert.equal(decodeJwtPayload("opaco-123"), null);
  assert.equal(decodeJwtPayload(null), null);
  assert.equal(jwtExpiresAtMs("a.b.c"), null);
  assert.equal(needsRefresh("opaco", NOW), false);
});

test("jwt: renova dentro da margem de 2 min, não antes", () => {
  assert.equal(needsRefresh(jwt(30), NOW), true);
  assert.equal(needsRefresh(jwt(119), NOW), true);
  assert.equal(needsRefresh(jwt(600), NOW), false);
});

// ── Renovação ───────────────────────────────────────────────

test("sessão: renova proativamente antes de vencer e persiste o par", async () => {
  const h = makeHarness({ accessToken: jwt(30), refreshToken: "refresh-old" });
  const res = await h.session.fetchFn("http://dep:8000/driver/deliveries");

  assert.equal(res.status, 200);
  assert.equal(h.refreshCalls, 1);
  assert.deepEqual(h.saved, [{ accessToken: "access-new", refreshToken: "refresh-new" }]);
  assert.equal(h.authHeaders[0], "Bearer access-new");
});

test("sessão: token longe de vencer não dispara refresh", async () => {
  const h = makeHarness({ accessToken: jwt(900) });
  await h.session.fetchFn("http://dep:8000/driver/deliveries");
  assert.equal(h.refreshCalls, 0);
  assert.equal(h.authHeaders[0], `Bearer ${jwt(900)}`);
});

test("sessão: chamadas concorrentes fazem UMA única renovação (single-flight)", async () => {
  const h = makeHarness({ accessToken: jwt(30) });
  await Promise.all([
    h.session.fetchFn("http://dep:8000/driver/deliveries"),
    h.session.fetchFn("http://dep:8000/driver/me"),
    h.session.fetchFn("http://dep:8000/driver/location"),
  ]);
  assert.equal(h.refreshCalls, 1);
  assert.equal(h.saved.length, 1);
  assert.deepEqual(h.driverUrls.length, 3);
});

test("sessão: 401 renova e repete a requisição uma vez com o token novo", async () => {
  const h = makeHarness({ firstDriverStatus: 401, refreshToken: "refresh-old" });
  const res = await h.session.fetchFn("http://dep:8000/driver/me");

  assert.equal(res.status, 200);
  assert.equal(h.refreshCalls, 1);
  assert.equal(h.driverUrls.length, 2, "original + retry");
  assert.equal(h.authHeaders[0], "Bearer access-old");
  assert.equal(h.authHeaders[1], "Bearer access-new");
});

test("sessão: refresh recusado encerra a sessão UMA vez e devolve o 401", async () => {
  const h = makeHarness({ firstDriverStatus: 401, refreshStatus: 401 });
  const res = await h.session.fetchFn("http://dep:8000/driver/me");

  assert.equal(res.status, 401);
  assert.equal(h.expired, 1);
  assert.equal(h.driverUrls.length, 1, "não repete sem token novo");
  assert.equal(h.refreshCalls, 1);
});

test("sessão: falha de REDE no refresh NÃO desloga (offline preserva a sessão)", async () => {
  const h = makeHarness({ firstDriverStatus: 401, refreshNetworkError: true });
  const res = await h.session.fetchFn("http://dep:8000/driver/me");

  assert.equal(res.status, 401);
  assert.equal(h.expired, 0);
  assert.equal(h.saved.length, 0);
});

test("sessão: login/refresh nunca recebem Authorization antigo", async () => {
  const h = makeHarness({ accessToken: jwt(30) });
  await h.session.fetchFn("http://dep:8000/auth/login", { method: "POST" });
  assert.equal(h.refreshCalls, 0, "login não pode disparar renovação");
  assert.equal(h.authHeaders[0], undefined, "login não leva token antigo");
});

test("sessão: relay/terceiro não recebe JWT nem dispara renovação", async () => {
  const h = makeHarness({ accessToken: jwt(30) });
  const relay = createSessionFetch({
    fetchFn: (async (input: RequestInfo | URL, init?: RequestInit) => {
      h.authHeaders.push((init?.headers as Record<string, string> | undefined)?.Authorization);
      h.driverUrls.push(String(input));
      return { ok: true, status: 200, json: async () => ({ accepted: 1 }) } as Response;
    }) as unknown as typeof fetch,
    getBaseUrl: () => "http://dep:8000",
    getTokens: () => ({ accessToken: jwt(30), refreshToken: "refresh-old" }),
    saveTokens: () => undefined,
    onExpired: () => undefined,
    now: () => NOW,
    shouldAttachAuth: (url) => url.startsWith("http://dep:8000"),
  });

  await relay.fetchFn("https://relay.example/driver/location", { method: "POST" });
  assert.equal(h.refreshCalls, 0, "relay não renova sessão");
  assert.equal(h.authHeaders.at(-1), undefined, "relay não pode ver o JWT");
});

test("sessão: sem refresh token, 401 não tenta renovar", async () => {
  const h = makeHarness({ refreshToken: null, firstDriverStatus: 401 });
  const res = await h.session.fetchFn("http://dep:8000/driver/me");
  assert.equal(res.status, 401);
  assert.equal(h.refreshCalls, 0);
  assert.equal(h.expired, 0);
});

// ── Persistência segura ─────────────────────────────────────

test("refreshStorage: Keychain guarda em serviço próprio e limpa", async () => {
  const store = new Map<string, string>();
  let usedService = "";
  const keychain: KeychainLike = {
    async setGenericPassword(_user, password, options) {
      usedService = String(options?.service ?? "");
      store.set(usedService, password);
    },
    async getGenericPassword(options) {
      const key = String(options?.service ?? "");
      return store.has(key) ? { password: store.get(key) } : false;
    },
    async resetGenericPassword(options) {
      store.delete(String(options?.service ?? ""));
    },
  };

  const storage = createKeychainRefreshStorage(keychain);
  await storage.set("refresh-1");
  assert.equal(await storage.get(), "refresh-1");
  assert.equal(usedService, "gasflow.driver.refresh");
  assert.notEqual(usedService, "gasflow.driver.session", "não pode sobrescrever o access");
  await storage.clear();
  assert.equal(await storage.get(), null);
});

test("sessão: refresh persistido é restaurado no boot e limpo no logout", async () => {
  const access = createMemoryTokenStorage();
  const refresh = createMemoryRefreshStorage();
  setTokenStorage(access);
  setRefreshTokenStorage(refresh);
  useSessionStore.setState({
    accessToken: null,
    refreshToken: null,
    driverId: null,
    mustChangePassword: false,
  });

  useSessionStore.getState().setSession({ access_token: "acc", refresh_token: "ref", driver_id: "d1" });
  await new Promise((r) => setTimeout(r, 0));
  assert.equal(await refresh.get(), "ref");

  // Reabrir o app: estado zerado, storages mantidos.
  useSessionStore.setState({ accessToken: null, refreshToken: null });
  assert.equal(await restorePersistedSession(), true);
  assert.equal(useSessionStore.getState().accessToken, "acc");
  assert.equal(useSessionStore.getState().refreshToken, "ref");

  useSessionStore.getState().clearSession();
  await new Promise((r) => setTimeout(r, 0));
  assert.equal(await refresh.get(), null);
  assert.equal(await getRefreshTokenStorage().get(), null);
});
