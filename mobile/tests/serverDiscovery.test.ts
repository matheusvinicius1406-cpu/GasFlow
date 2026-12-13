/**
 * Descoberta de servidor — o app aprende o IP atual pelo documento público e
 * recusa um servidor com `server_id` diferente do fixado no primeiro contato.
 */
import { test } from "node:test";
import assert from "node:assert/strict";

import {
  WELL_KNOWN_PATH,
  createMemoryServerPinStorage,
  discoverServer,
  fetchServerIdentity,
  isTrustedServer,
  lanCandidates,
  mergeCandidates,
  parseServerIdentity,
} from "../src/logic/serverDiscovery.ts";

const SERVER_ID = "11111111-2222-3333-4444-555555555555";
const FINGERPRINT = "sha256:" + "a".repeat(64);

function document(overrides: Record<string, unknown> = {}) {
  return {
    schema: "gasflow.server.v1",
    server_id: SERVER_ID,
    name: "GasFlow Home Server",
    api_version: "v1",
    public_endpoint: "https://gasflow-server.shares.zrok.io",
    lan_endpoints: ["http://192.168.0.218:8090", "http://localhost:8090", "http://192.168.0.218:8090"],
    fingerprint: FINGERPRINT,
    ...overrides,
  };
}

test("parseServerIdentity aceita o documento e descarta loopback/duplicata", () => {
  const identity = parseServerIdentity(document());
  assert.ok(identity);
  assert.equal(identity.serverId, SERVER_ID);
  assert.equal(identity.fingerprint, FINGERPRINT);
  assert.deepEqual(identity.lanEndpoints, ["http://192.168.0.218:8090"]);
  assert.equal(identity.publicEndpoint, "https://gasflow-server.shares.zrok.io");
});

test("parseServerIdentity rejeita schema errado, server_id curto ou fingerprint inválido", () => {
  assert.equal(parseServerIdentity(null), null);
  assert.equal(parseServerIdentity({}), null);
  assert.equal(parseServerIdentity(document({ schema: "outra.coisa" })), null);
  assert.equal(parseServerIdentity(document({ server_id: "abc" })), null);
  assert.equal(parseServerIdentity(document({ fingerprint: "md5:123" })), null);
});

test("isTrustedServer: primeiro contato confia, depois exige o mesmo server_id", () => {
  const identity = parseServerIdentity(document());
  assert.ok(identity);
  assert.equal(isTrustedServer(identity, null), true);
  assert.equal(isTrustedServer(identity, SERVER_ID), true);
  assert.equal(isTrustedServer(identity, "outro-servidor-1234"), false);
});

test("lanCandidates transforma os endereços anunciados em candidatos LAN", () => {
  const identity = parseServerIdentity(document());
  assert.ok(identity);
  assert.deepEqual(lanCandidates(identity), [
    { baseUrl: "http://192.168.0.218:8090", mode: "lan" },
  ]);
});

test("mergeCandidates mantém a ordem e remove URL repetida", () => {
  const merged = mergeCandidates(
    [
      { baseUrl: "https://public", mode: "cloud" },
      { baseUrl: "http://192.168.0.218:8090", mode: "lan" },
    ],
    [
      { baseUrl: "http://192.168.0.218:8090/", mode: "lan" },
      { baseUrl: "http://192.168.0.50:8090", mode: "lan" },
    ],
  );
  assert.deepEqual(merged.map((c) => c.baseUrl), [
    "https://public",
    "http://192.168.0.218:8090",
    "http://192.168.0.50:8090",
  ]);
});

test("fetchServerIdentity consulta o well-known e respeita o pino", async () => {
  const calls: string[] = [];
  const fetchFn = (async (url: string) => {
    calls.push(url);
    return { ok: true, json: async () => document() } as Response;
  }) as typeof fetch;

  const identity = await fetchServerIdentity(fetchFn, "https://gasflow-server.shares.zrok.io/", SERVER_ID);
  assert.ok(identity);
  assert.equal(calls[0], `https://gasflow-server.shares.zrok.io${WELL_KNOWN_PATH}`);

  const refused = await fetchServerIdentity(fetchFn, "https://gasflow-server.shares.zrok.io", "outro-servidor-1234");
  assert.equal(refused, null);
});

test("fetchServerIdentity devolve null em erro/timeout/HTTP inválido", async () => {
  const boom = (async () => {
    throw new Error("timeout");
  }) as unknown as typeof fetch;
  assert.equal(await fetchServerIdentity(boom, "https://x"), null);

  const notOk = (async () => ({ ok: false, json: async () => ({}) }) as Response) as typeof fetch;
  assert.equal(await fetchServerIdentity(notOk, "https://x"), null);
});

test("discoverServer fixa o server_id no primeiro contato e reusa depois", async () => {
  const storage = createMemoryServerPinStorage();
  const fetchFn = (async () => ({ ok: true, json: async () => document() }) as Response) as typeof fetch;

  const first = await discoverServer(fetchFn, ["https://gasflow-server.shares.zrok.io"], storage);
  assert.ok(first.identity);
  assert.equal(first.pinnedNow, true);
  assert.equal(await storage.get(), SERVER_ID);
  assert.deepEqual(first.candidates, [{ baseUrl: "http://192.168.0.218:8090", mode: "lan" }]);

  const second = await discoverServer(fetchFn, ["https://gasflow-server.shares.zrok.io"], storage);
  assert.equal(second.pinnedNow, false);
});

test("discoverServer tenta o próximo seed quando o primeiro não responde", async () => {
  const storage = createMemoryServerPinStorage();
  const fetchFn = (async (url: string) =>
    url.startsWith("https://ok") ? ({ ok: true, json: async () => document() } as Response) : Promise.reject(new Error("down"))) as unknown as typeof fetch;

  const result = await discoverServer(fetchFn, ["https://down", "https://ok"], storage);
  assert.ok(result.identity);
  assert.equal(result.identity?.serverId, SERVER_ID);
});
