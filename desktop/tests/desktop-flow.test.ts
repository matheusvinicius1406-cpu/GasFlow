/**
 * Testes do fluxo nativo do Desktop (splash → readiness → login/restauração →
 * rota interna), sem Electron/GUI.
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import path from "node:path";
import { createRequire } from "node:module";

const req = createRequire(__filename);
const flowPath = path.resolve(__dirname, "../dist/main/desktop-flow.js");
const flow = req(flowPath);

test("checkReadiness: sucesso em /health + /ready", async () => {
  const calls: string[] = [];
  const fakeFetch = async (url: string) => {
    calls.push(url);
    return { ok: true, status: 200 } as Response;
  };
  const result = await flow.checkReadiness("http://127.0.0.1:8000", {
    fetchImpl: fakeFetch,
    timeoutMs: 100,
    maxAttempts: 3,
    retryDelayMs: 1,
    sleep: async () => undefined,
  });
  assert.deepEqual(result, { ok: true, attempts: 1, detail: "ready" });
  assert.deepEqual(calls, ["http://127.0.0.1:8000/health", "http://127.0.0.1:8000/ready"]);
});

test("checkReadiness: retry limitado quando falha e não passa de maxAttempts", async () => {
  let attemptsSeen = 0;
  let sleeps = 0;
  const fakeFetch = async () => {
    attemptsSeen += 1;
    throw Object.assign(new Error("boom"), { name: "TimeoutError" });
  };
  const result = await flow.checkReadiness("http://127.0.0.1:8000", {
    fetchImpl: fakeFetch,
    maxAttempts: 3,
    retryDelayMs: 5,
    timeoutMs: 10,
    sleep: async () => {
      sleeps += 1;
    },
  });
  assert.equal(result.ok, false);
  assert.equal(result.attempts, 3);
  assert.equal(result.detail, "timeout");
  assert.equal(attemptsSeen, 3);
  assert.equal(sleeps, 2, "sem sleep depois da última tentativa");
});

test("checkReadiness: /ready 503 é falha (não pronto)", async () => {
  const fakeFetch = async (url: string) =>
    ({ ok: !url.endsWith("/ready"), status: url.endsWith("/ready") ? 503 : 200 }) as Response;
  const result = await flow.checkReadiness("http://x", {
    fetchImpl: fakeFetch,
    maxAttempts: 1,
    sleep: async () => undefined,
  });
  assert.equal(result.ok, false);
  assert.equal(result.detail, "ready HTTP 503");
});

test("isInternalAppUrl: só mesma origem e /app ou /admin", () => {
  const base = "http://127.0.0.1:8000";
  assert.equal(flow.isInternalAppUrl("http://127.0.0.1:8000/app", base), true);
  assert.equal(flow.isInternalAppUrl("http://127.0.0.1:8000/app/orders?x=1", base), true);
  assert.equal(flow.isInternalAppUrl("http://127.0.0.1:8000/admin/users", base), true);
  assert.equal(flow.isInternalAppUrl("http://127.0.0.1:8000/", base), false, "storefront público bloqueado");
  assert.equal(flow.isInternalAppUrl("http://127.0.0.1:8000/produtos", base), false);
  assert.equal(flow.isInternalAppUrl("http://127.0.0.1:8000/pedir", base), false);
  assert.equal(flow.isInternalAppUrl("http://127.0.0.1:8000/acompanhar", base), false);
  assert.equal(flow.isInternalAppUrl("https://evil.example/app", base), false);
  assert.equal(flow.isInternalAppUrl("javascript:alert(1)", base), false);
  assert.equal(flow.isInternalAppUrl("", base), false);
});

test("isInternalAppUrl: base HTTPS do Home Server", () => {
  const base = "https://gasflow.exemplo.com";
  assert.equal(flow.isInternalAppUrl("https://gasflow.exemplo.com/app/dispatch", base), true);
  assert.equal(flow.isInternalAppUrl("http://gasflow.exemplo.com/app", base), false, "sem downgrade de esquema");
  assert.equal(flow.isInternalAppUrl("https://gasflow.exemplo.com/app..evil", base), false);
  assert.equal(flow.isInternalAppUrl("https://gasflow.exemplo.com.evil.com/app", base), false);
});

test("safeInternalRoute: fallback sempre para /app", () => {
  const base = "http://127.0.0.1:8000";
  assert.equal(flow.safeInternalRoute(null, base), "/app");
  assert.equal(flow.safeInternalRoute("/produtos", base), "/app");
  assert.equal(flow.safeInternalRoute("https://evil.example/app", base), "/app");
  assert.equal(flow.safeInternalRoute("/app/orders?status=open", base), "/app/orders?status=open");
  assert.equal(flow.safeInternalRoute("/admin/users", base), "/admin/users");
});

test("parseDeepLink/findDeepLink: aceita só rotas internas e rejeita traversal/externo", () => {
  assert.equal(flow.parseDeepLink("/app/orders/123"), "/app/orders/123");
  assert.equal(flow.parseDeepLink("gasflow://app/orders/123"), "/app/orders/123");
  assert.equal(flow.parseDeepLink("gasflow://admin/users"), "/admin/users");
  assert.equal(flow.parseDeepLink("gasflow://evil/app"), null);
  assert.equal(flow.parseDeepLink("https://evil.example/app"), null);
  assert.equal(flow.parseDeepLink("/produtos"), null);
  assert.equal(flow.parseDeepLink("/app/../produtos"), null);
  assert.equal(flow.parseDeepLink("//evil.example/app"), null);
  assert.equal(flow.parseDeepLink("/app\\evil"), null);
  assert.equal(flow.findDeepLink(["GasFlow.exe", "--flag", "/produtos", "/app/dispatch"]), "/app/dispatch");
  assert.equal(flow.findDeepLink(["GasFlow.exe", "--flag"]), null);
});

test("shouldRestoreSession: padrão mostrar login; restaura só com opt-in + token validado", () => {
  assert.equal(flow.shouldRestoreSession({ restoreSession: false, storedToken: "t", validated: true }), false);
  assert.equal(flow.shouldRestoreSession({ restoreSession: true, storedToken: null, validated: true }), false);
  assert.equal(flow.shouldRestoreSession({ restoreSession: true, storedToken: "t", validated: false }), false);
  assert.equal(flow.shouldRestoreSession({ restoreSession: true, storedToken: "t", validated: true }), true);
});

test("validateSessionToken consulta /auth/me com Bearer e trata falha como inválido", async () => {
  let seenUrl = "";
  let seenAuth = "";
  const okFetch = async (url: string, init?: RequestInit) => {
    seenUrl = url;
    seenAuth = String((init?.headers as Record<string, string>)?.Authorization || "");
    return { ok: true, status: 200 } as Response;
  };
  assert.equal(await flow.validateSessionToken("https://gasflow.example/", "tok-1", okFetch), true);
  assert.equal(seenUrl, "https://gasflow.example/auth/me");
  assert.equal(seenAuth, "Bearer tok-1");
  const failFetch = async () => ({ ok: false, status: 401 }) as Response;
  assert.equal(await flow.validateSessionToken("http://x", "tok", failFetch), false);
  const throwFetch = async () => {
    throw new Error("down");
  };
  assert.equal(await flow.validateSessionToken("http://x", "tok", throwFetch), false);
  assert.equal(await flow.validateSessionToken("http://x", "", okFetch), false);
});

test("validateLoginPayload valida entrada sem exigir/expor segredo", () => {
  assert.deepEqual(flow.validateLoginPayload({ username: " admin ", password: "senha" }), {
    ok: true,
    username: "admin",
    password: "senha",
  });
  assert.equal(flow.validateLoginPayload(null).ok, false);
  assert.equal(flow.validateLoginPayload({ username: "", password: "x" }).ok, false);
  assert.equal(flow.validateLoginPayload({ username: "admin", password: "" }).ok, false);
  assert.equal(flow.validateLoginPayload({ username: "a".repeat(101), password: "x" }).ok, false);
  assert.equal(flow.validateLoginPayload({ username: "admin", password: "p".repeat(201) }).ok, false);
});
