/**
 * Identidade da instalação (`app_installation_id`) — teste puro.
 */
import { test } from "node:test";
import assert from "node:assert/strict";

import {
  MAX_INSTALLATION_ID,
  createMemoryInstallationStorage,
  generateInstallationId,
  getInstallationId,
  setInstallationStorage,
} from "../src/logic/installationId.ts";

test("gera ID com prefixo, sem espaços e dentro do limite do backend", () => {
  const id = generateInstallationId(1_700_000_000_000, () => 0.5);
  assert.match(id, /^inst-[0-9a-z]+-[0-9a-z]+$/);
  assert.ok(id.length <= MAX_INSTALLATION_ID);
  assert.equal(id, id.trim());
});

test("gera IDs distintos com entropia distinta", () => {
  const a = generateInstallationId(1_700_000_000_000, () => 0.1);
  const b = generateInstallationId(1_700_000_000_000, () => 0.9);
  assert.notEqual(a, b);
});

test("persiste o ID na primeira leitura e reutiliza depois", async () => {
  setInstallationStorage(createMemoryInstallationStorage());

  const first = await getInstallationId();
  const second = await getInstallationId();

  assert.ok(first.length > 0);
  assert.equal(first, second);
});

test("storage quebrado não derruba o app", async () => {
  let reads = 0;
  setInstallationStorage({
    get: async () => {
      reads += 1;
      throw new Error("storage indisponível");
    },
    set: async () => {
      throw new Error("disco cheio");
    },
  });

  const id = await getInstallationId();
  assert.ok(id.startsWith("inst-"));
  assert.equal(reads, 1);
});
