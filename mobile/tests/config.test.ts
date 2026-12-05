/**
 * Testes do config de conexão.
 *
 * O app não tem default de localhost: a configuração efetiva vive em
 * `endpoints.ts` (fonte única) e os overrides existem apenas para testes e
 * para injetar relay. Este teste garante que nenhum default de loopback
 * voltou a aparecer.
 */
import { test } from "node:test";
import assert from "node:assert/strict";

import {
  DEFAULT_CONNECTION_CONFIG,
  getConnectionConfig,
  getConnectionTargets,
  resetConnectionConfig,
  setConnectionConfig,
} from "../src/logic/config.ts";

test("config: defaults neutros (sem localhost/emulador)", () => {
  resetConnectionConfig();
  const cfg = getConnectionConfig();
  assert.equal(cfg.lanBaseUrl, "");
  assert.equal(cfg.cloudBaseUrl, "");
  assert.equal(cfg.relayToken, "");
  assert.deepEqual(cfg, DEFAULT_CONNECTION_CONFIG);
  assert.doesNotMatch(JSON.stringify(cfg), /127\.0\.0\.1|localhost|10\.0\.2\.2/);
});

test("config: override parcial (desktop injeta relay + token)", () => {
  resetConnectionConfig();
  setConnectionConfig({ cloudBaseUrl: "https://relay.gasflow.app", relayToken: "sec" });
  const cfg = getConnectionConfig();
  assert.equal(cfg.cloudBaseUrl, "https://relay.gasflow.app");
  assert.equal(cfg.relayToken, "sec");
  assert.equal(cfg.lanBaseUrl, DEFAULT_CONNECTION_CONFIG.lanBaseUrl, "LAN preservada");

  const targets = getConnectionTargets();
  assert.equal(targets.lan, null);
  assert.deepEqual(targets.cloud, { baseUrl: "https://relay.gasflow.app", relayToken: "sec" });
});

test("config: nuvem vazia vira target cloud null (offline)", () => {
  resetConnectionConfig();
  const targets = getConnectionTargets();
  assert.equal(targets.cloud, null);
  assert.equal(targets.lan, null);
});
