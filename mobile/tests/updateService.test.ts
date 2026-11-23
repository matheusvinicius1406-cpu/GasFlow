/**
 * Orquestração da checagem: rede → validação → cache → decisão.
 *
 * O download/instalação real é Kotlin (não testável aqui); estes testes cobrem
 * todos os caminhos de rede/cache que decidem se a UI aparece.
 */
import { test } from "node:test";
import assert from "node:assert/strict";

import {
  checkForAppUpdate,
  updateFileName,
  type UpdateServiceDeps,
} from "../src/logic/updateService.ts";
import type { ManifestStorage } from "../src/logic/updateCache.ts";
import { manifestCacheKey } from "../src/logic/updateCache.ts";
import type { CurrentAppInfo, UpdateManifest } from "../src/logic/updateManifest.ts";

const CURRENT: CurrentAppInfo = {
  versionName: "1.2.1",
  versionCode: 4,
  runtimeVersion: "gasflow-rn076-1",
  channel: "stable",
};

const MANIFEST: UpdateManifest = {
  schema_version: 1,
  application_id: "com.gasflowdriver",
  channel: "stable",
  version_name: "1.2.2",
  version_code: 5,
  minimum_supported_version_code: 4,
  runtime_version: "gasflow-rn076-1",
  apk_url:
    "https://github.com/matheusvinicius1406-cpu/GasFlow/releases/download/mobile-v1.2.2/GasFlowDriver-1.2.2.apk",
  apk_sha256: "a".repeat(64),
  apk_size_bytes: 52_000_000,
  release_date: "2026-11-05",
  changelog: ["teste"],
  mandatory: false,
};

function memoryStorage(initial: Record<string, string> = {}): ManifestStorage {
  const data = new Map(Object.entries(initial));
  return {
    getItem: async (key) => data.get(key) ?? null,
    setItem: async (key, value) => {
      data.set(key, value);
    },
    removeItem: async (key) => {
      data.delete(key);
    },
  };
}

function jsonFetch(payload: unknown): typeof fetch {
  return (async () => ({
    ok: true,
    status: 200,
    json: async () => payload,
  })) as unknown as typeof fetch;
}

function failingFetch(message = "Network request failed"): typeof fetch {
  return (async () => {
    throw new Error(message);
  }) as unknown as typeof fetch;
}

function deps(overrides: Partial<UpdateServiceDeps> = {}): UpdateServiceDeps {
  return {
    fetchFn: jsonFetch(MANIFEST),
    storage: memoryStorage(),
    now: () => 1_000,
    urlForChannel: () => "https://example.test/stable.json",
    timeoutMs: 100,
    androidSdk: 34,
    ...overrides,
  };
}

test("rede OK + versão nova → update e grava cache", async () => {
  const storage = memoryStorage();
  const outcome = await checkForAppUpdate(CURRENT, deps({ storage }));
  assert.equal(outcome.status, "update");
  assert.equal(outcome.source, "network");
  assert.equal(outcome.manifest?.version_code, 5);
  assert.equal(outcome.evaluation?.required, false);
  assert.equal(await storage.getItem(manifestCacheKey("stable")), JSON.stringify(MANIFEST));
});

test("rede OK + versão já instalada → none", async () => {
  const outcome = await checkForAppUpdate(
    { ...CURRENT, versionCode: 5, versionName: "1.2.2" },
    deps(),
  );
  assert.equal(outcome.status, "none");
  assert.equal(outcome.evaluation?.reason, "already_current");
});

test("rede OK + downgrade → none (nunca instala versão menor)", async () => {
  const outcome = await checkForAppUpdate(
    { ...CURRENT, versionCode: 6, versionName: "1.2.3" },
    deps({ fetchFn: jsonFetch({ ...MANIFEST, version_code: 5 }) }),
  );
  assert.equal(outcome.status, "none");
  assert.equal(outcome.evaluation?.reason, "downgrade_blocked");
});

test("manifesto inválido sem cache → error", async () => {
  const outcome = await checkForAppUpdate(
    CURRENT,
    deps({ fetchFn: jsonFetch({ schema_version: 999 }) }),
  );
  assert.equal(outcome.status, "error");
  assert.equal(outcome.manifest, null);
  assert.match(outcome.error ?? "", /manifesto inválido/);
});

test("manifesto inválido com cache válido → usa cache revalidado", async () => {
  const storage = memoryStorage({
    [manifestCacheKey("stable")]: JSON.stringify(MANIFEST),
  });
  const outcome = await checkForAppUpdate(
    CURRENT,
    deps({ storage, fetchFn: jsonFetch({ foo: "bar" }) }),
  );
  assert.equal(outcome.status, "update");
  assert.equal(outcome.source, "cache");
  assert.equal(outcome.manifest?.version_code, 5);
});

test("internet indisponível sem cache → offline", async () => {
  const outcome = await checkForAppUpdate(
    CURRENT,
    deps({ fetchFn: failingFetch("Network request failed") }),
  );
  assert.equal(outcome.status, "offline");
  assert.equal(outcome.source, null);
  assert.match(outcome.error ?? "", /Network request failed/);
});

test("internet indisponível com cache antigo → ainda avisa atualização", async () => {
  const storage = memoryStorage({
    [manifestCacheKey("stable")]: JSON.stringify(MANIFEST),
  });
  const outcome = await checkForAppUpdate(
    CURRENT,
    deps({ storage, fetchFn: failingFetch("timeout") }),
  );
  assert.equal(outcome.status, "update");
  assert.equal(outcome.source, "cache");
});

test("cache corrompido não vira atualização", async () => {
  const storage = memoryStorage({ [manifestCacheKey("stable")]: "{oops" });
  const outcome = await checkForAppUpdate(
    CURRENT,
    deps({ storage, fetchFn: failingFetch() }),
  );
  assert.equal(outcome.status, "offline");
  assert.equal(outcome.manifest, null);
});

test("HTTP não-2xx é tratado como falha de rede", async () => {
  const fetchFn = (async () => ({
    ok: false,
    status: 503,
    json: async () => MANIFEST,
  })) as unknown as typeof fetch;
  const outcome = await checkForAppUpdate(CURRENT, deps({ fetchFn }));
  assert.equal(outcome.status, "offline");
  assert.match(outcome.error ?? "", /503/);
});

test("abort por timeout cai para cache/offline sem travar", async () => {
  const fetchFn = (async () => {
    const error = new Error("This operation was aborted");
    error.name = "AbortError";
    throw error;
  }) as unknown as typeof fetch;
  const outcome = await checkForAppUpdate(CURRENT, deps({ fetchFn }));
  assert.equal(outcome.status, "offline");
  assert.equal(outcome.checkedAt, 1_000);
});

test("nome do arquivo baixado é estável e sem path", () => {
  assert.equal(updateFileName(MANIFEST), "GasFlowDriver-1.2.2-5.apk");
});
