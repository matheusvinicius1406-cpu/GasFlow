/**
 * Endpoints — garante a política de produto: sem servidor digitado, sem
 * loopback, endpoint público primeiro e fallback LAN só quando o build define.
 */
import { test } from "node:test";
import assert from "node:assert/strict";

import {
  PUBLIC_BASE_URL,
  endpointHost,
  getConnectionCandidates,
} from "../src/logic/endpoints.ts";
import { resolveCandidates } from "../src/logic/connection.ts";

test("endpoint público configurado é HTTPS persistente", () => {
  assert.equal(PUBLIC_BASE_URL, "https://gasflow-server.shares.zrok.io");
  assert.match(PUBLIC_BASE_URL, /^https:\/\//);
  assert.doesNotMatch(PUBLIC_BASE_URL, /localhost|127\.0\.0\.1|10\.0\.2\.2/);
});

test("candidatos: público primeiro, nenhum loopback", () => {
  const candidates = getConnectionCandidates();
  assert.equal(candidates.length, 1);
  assert.equal(candidates[0].baseUrl, PUBLIC_BASE_URL);
  assert.equal(candidates[0].mode, "cloud");
  for (const candidate of candidates) {
    assert.doesNotMatch(candidate.baseUrl, /localhost|127\.0\.0\.1|0\.0\.0\.0|10\.0\.2\.2/);
  }
});

test("endpointHost exibe só o host", () => {
  assert.equal(endpointHost("https://gasflow-server.shares.zrok.io"), "gasflow-server.shares.zrok.io");
  assert.equal(endpointHost("http://192.168.0.190:8000/api"), "192.168.0.190:8000");
  assert.equal(endpointHost(null), "");
  assert.equal(endpointHost(""), "");
});

test("resolveCandidates respeita a ordem e cai para o segundo quando o primeiro falha", async () => {
  const fetchOk = (async (url: string) =>
    ({ ok: url.startsWith("https://ok") }) as Response) as typeof fetch;

  const first = await resolveCandidates(
    [
      { baseUrl: "https://ok.example", mode: "cloud" },
      { baseUrl: "https://down.example", mode: "lan" },
    ],
    fetchOk,
  );
  assert.deepEqual(first, { mode: "cloud", baseUrl: "https://ok.example" });

  const second = await resolveCandidates(
    [
      { baseUrl: "https://down.example", mode: "cloud" },
      { baseUrl: "https://ok.example", mode: "lan" },
    ],
    fetchOk,
  );
  assert.deepEqual(second, { mode: "lan", baseUrl: "https://ok.example" });
});

test("resolveCandidates sem candidato ou sem resposta vira offline", async () => {
  const fetchDown = (async () => {
    throw new Error("network");
  }) as typeof fetch;

  assert.deepEqual(await resolveCandidates([], fetchDown), { mode: "offline", baseUrl: null });
  assert.deepEqual(
    await resolveCandidates([{ baseUrl: "https://down.example", mode: "cloud" }], fetchDown),
    { mode: "offline", baseUrl: null },
  );
});
