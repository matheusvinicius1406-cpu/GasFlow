/**
 * Cache do manifesto e dispensa de atualização opcional.
 */
import { test } from "node:test";
import assert from "node:assert/strict";

import {
  clearDismissed,
  dismissUpdate,
  isUpdateDismissed,
  manifestCacheKey,
  readCachedManifest,
  writeCachedManifest,
  type ManifestStorage,
} from "../src/logic/updateCache.ts";
import type { UpdateManifest } from "../src/logic/updateManifest.ts";

function memoryStorage(initial: Record<string, string> = {}): ManifestStorage & {
  data: Map<string, string>;
} {
  const data = new Map(Object.entries(initial));
  return {
    data,
    getItem: async (key) => data.get(key) ?? null,
    setItem: async (key, value) => {
      data.set(key, value);
    },
    removeItem: async (key) => {
      data.delete(key);
    },
  };
}

const manifest: UpdateManifest = {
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

test("cache grava e lê o manifesto por canal", async () => {
  const storage = memoryStorage();
  await writeCachedManifest(storage, manifest);
  const cached = await readCachedManifest(storage, "stable");
  assert.deepEqual(cached, manifest);
  assert.equal(await readCachedManifest(storage, "beta"), null);
  assert.ok(storage.data.has(manifestCacheKey("stable")));
});

test("cache com JSON inválido devolve null (não derruba o app)", async () => {
  const storage = memoryStorage({ [manifestCacheKey("stable")]: "{not json" });
  assert.equal(await readCachedManifest(storage, "stable"), null);
});

test("falha de storage na leitura devolve null", async () => {
  const storage: ManifestStorage = {
    getItem: async () => {
      throw new Error("disk");
    },
    setItem: async () => undefined,
  };
  assert.equal(await readCachedManifest(storage, "stable"), null);
});

test("falha de storage na escrita é ignorada", async () => {
  const storage: ManifestStorage = {
    getItem: async () => null,
    setItem: async () => {
      throw new Error("disk full");
    },
  };
  await assert.doesNotReject(writeCachedManifest(storage, manifest));
});

test("dispensa é por versionCode e pode ser limpa", async () => {
  const storage = memoryStorage();
  assert.equal(await isUpdateDismissed(storage, 5), false);
  await dismissUpdate(storage, 5);
  assert.equal(await isUpdateDismissed(storage, 5), true);
  assert.equal(await isUpdateDismissed(storage, 6), false);
  await clearDismissed(storage, 5);
  assert.equal(await isUpdateDismissed(storage, 5), false);
});

test("falha ao ler dispensa não bloqueia atualização", async () => {
  const storage: ManifestStorage = {
    getItem: async () => {
      throw new Error("disk");
    },
    setItem: async () => undefined,
  };
  assert.equal(await isUpdateDismissed(storage, 5), false);
  await assert.doesNotReject(dismissUpdate(storage, 5));
});
