/**
 * Credencial assinada do relay no mobile (Onda 2).
 *
 * Vetor conhecido gerado pela implementação de referência do backend
 * (#105, `relay_driver_token.py::mint_driver_relay_token`) e conferido
 * pela do relay (`driver_token.py::verify_driver_token`):
 *   driver_id="driver-123", device_id=null, exp=1766086400,
 *   scope="driver.location", segredo DE TESTE abaixo.
 * O mobile não conhece segredo nenhum — só lê o payload e apresenta o
 * token. O teste prova que cliente e servidor falam o mesmo formato:
 * a mesma entrada produz o mesmo token nos dois lados.
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import { createHmac } from "node:crypto";

import {
  chooseRelayCredential,
  createKeychainRelayStorage,
  createMemoryRelayStorage,
  parseRelayDriverToken,
} from "../src/logic/relayCredential.ts";
import { sendPosition } from "../src/logic/tracking.ts";

const TEST_SECRET = "TEST-ONLY-secret-for-vector-0123456789";
const VECTOR_TOKEN =
  "v1.eyJkZXZpY2VfaWQiOm51bGwsImRyaXZlcl9pZCI6ImRyaXZlci0xMjMiLCJleHAiOjE3NjYwODY0MDAsInNjb3BlIjoiZHJpdmVyLmxvY2F0aW9uIn0.i8EY1T5P_kNCa5elMtMSl0pIs43qYQhcxQ04X0cbpwg";
const VECTOR_NOW = 1_766_000_000; // antes do exp (1766086400)

function b64url(raw: Buffer): string {
  return raw.toString("base64").replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

/** Referência do protocolo #105 (espelho do mint do backend) — só teste. */
function mintReference(driverId: string, exp: number, secret = TEST_SECRET): string {
  // json.dumps(sort_keys=True, separators=(",", ":")) do Python:
  const payloadJson = `{"device_id":null,"driver_id":${JSON.stringify(driverId)},"exp":${exp},"scope":"driver.location"}`;
  const signingInput = `v1.${b64url(Buffer.from(payloadJson, "utf8"))}`;
  const signature = createHmac("sha256", secret).update(signingInput, "ascii").digest();
  return `${signingInput}.${b64url(signature)}`;
}

test("vetor conhecido: mesma entrada → mesmo token do backend/relay", () => {
  assert.equal(mintReference("driver-123", 1_766_086_400), VECTOR_TOKEN);
});

test("parse lê o payload do vetor (driver, exp, escopo)", () => {
  assert.deepEqual(parseRelayDriverToken(VECTOR_TOKEN), {
    driver_id: "driver-123",
    device_id: null,
    exp: 1_766_086_400,
    scope: "driver.location",
  });
});

test("parse recusa formato/escopo quebrados", () => {
  assert.equal(parseRelayDriverToken(null), null);
  assert.equal(parseRelayDriverToken(""), null);
  assert.equal(parseRelayDriverToken("token-legado-compartilhado"), null);
  assert.equal(parseRelayDriverToken("v2.abc.def"), null);
  const wrongScope = mintReference("driver-123", 1_766_086_400).replace(
    /v1\.[^.]+\./,
    `v1.${b64url(Buffer.from('{"device_id":null,"driver_id":"driver-123","exp":1766086400,"scope":"admin"}'))}.`,
  );
  assert.equal(parseRelayDriverToken(wrongScope), null);
});

test("escolha: assinado válido do próprio entregador vence o legado", () => {
  const choice = chooseRelayCredential({
    signedToken: VECTOR_TOKEN,
    legacyToken: "legado",
    driverId: "driver-123",
    nowSeconds: VECTOR_NOW,
  });
  assert.deepEqual(choice, { kind: "signed", token: VECTOR_TOKEN });
});

test("escolha: expirado, de outro entregador ou ausente cai para o legado", () => {
  for (const signedToken of [VECTOR_TOKEN, mintReference("outro", 1_766_086_400), null]) {
    const choice = chooseRelayCredential({
      signedToken,
      legacyToken: "legado",
      driverId: "driver-123",
      nowSeconds: signedToken === VECTOR_TOKEN ? 1_766_086_400 : VECTOR_NOW,
    });
    assert.deepEqual(choice, { kind: "legacy", token: "legado" });
  }
});

test("escolha: sem assinado válido e sem legado = none (JWT direto/fila)", () => {
  assert.deepEqual(
    chooseRelayCredential({ signedToken: null, legacyToken: "", driverId: "driver-123" }),
    { kind: "none", token: "" },
  );
});

test("sendPosition cloud envia o token assinado no X-Relay-Token", async () => {
  const seen: { url: string; headers: Record<string, string> } = { url: "", headers: {} };
  const fetchFn = (async (url: string, init: RequestInit) => {
    seen.url = url;
    seen.headers = init.headers as Record<string, string>;
    return { ok: true, status: 200, json: async () => ({}) };
  }) as unknown as typeof fetch;

  const via = await sendPosition(
    fetchFn,
    {
      connection: { mode: "cloud", baseUrl: "https://relay.example.test" },
      token: "jwt",
      relayToken: "legado",
      relayDriverToken: mintReference("driver-123", Math.floor(Date.now() / 1000) + 3600),
      driverId: "driver-123",
      tenantId: "default",
    },
    { latitude: -1.4, longitude: -48.5, timestamp: Date.now() },
  );
  assert.equal(via, "cloud");
  assert.match(seen.url, /\/driver\/location$/);
  assert.match(seen.headers["X-Relay-Token"], /^v1\./);
});

test("sendPosition sem credencial relay usa o caminho direto com JWT", async () => {
  let seenHeaders: Record<string, string> = {};
  const fetchFn = (async (_url: string, init: RequestInit) => {
    seenHeaders = init.headers as Record<string, string>;
    return { ok: true, status: 200, json: async () => ({}) };
  }) as unknown as typeof fetch;

  const via = await sendPosition(
    fetchFn,
    {
      connection: { mode: "cloud", baseUrl: "https://server.example.test" },
      token: "jwt-do-entregador",
      relayToken: "",
      relayDriverToken: null,
      driverId: "driver-123",
      tenantId: "default",
    },
    { latitude: -1.4, longitude: -48.5, timestamp: Date.now() },
  );
  assert.equal(via, "cloud");
  assert.equal(seenHeaders.Authorization, "Bearer jwt-do-entregador");
  assert.equal(seenHeaders["X-Relay-Token"], undefined);
});

test("storage em memória e keychain (serviço próprio)", async () => {
  const memory = createMemoryRelayStorage();
  assert.equal(await memory.get(), null);
  await memory.set(VECTOR_TOKEN);
  assert.equal(await memory.get(), VECTOR_TOKEN);
  await memory.clear();
  assert.equal(await memory.get(), null);

  const calls: unknown[] = [];
  const keychain = {
    setGenericPassword: async (user: string, pass: string, opts?: Record<string, unknown>) => {
      calls.push(["set", user, pass, opts]);
      return true;
    },
    getGenericPassword: async (opts?: Record<string, unknown>) => {
      calls.push(["get", opts]);
      return { password: VECTOR_TOKEN };
    },
    resetGenericPassword: async (opts?: Record<string, unknown>) => {
      calls.push(["reset", opts]);
      return true;
    },
  };
  const storage = createKeychainRelayStorage(keychain);
  await storage.set(VECTOR_TOKEN);
  assert.equal(await storage.get(), VECTOR_TOKEN);
  await storage.clear();
  assert.deepEqual(
    calls.map((c) => (c as unknown[])[0]),
    ["set", "get", "reset"],
  );
  for (const call of calls) {
    const opts = (call as unknown[]).at(-1) as Record<string, unknown>;
    assert.equal(opts.service, "gasflow.driver.relay");
  }
});
