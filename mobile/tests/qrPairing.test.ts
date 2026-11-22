/**
 * Protocolo de vinculação por QR Code (D2) — testes puros em `node --test`.
 *
 * O backend é coberto por `backend/tests/test_qr_challenge.py` e
 * `test_qr_challenge_api.py`; aqui garantimos que o app:
 *  - rejeita payload fora do formato sem tocar na rede;
 *  - envia exatamente o contrato esperado (`qr_payload`, `device_name`,
 *    `app_installation_id`) no endpoint público;
 *  - converte qualquer rejeição em erro genérico (sem oráculo).
 */
import { test } from "node:test";
import assert from "node:assert/strict";

import {
  QR_PAYLOAD_PREFIX,
  PairingError,
  consumeQrChallenge,
  parsePairingPayload,
} from "../src/logic/qrPairing.ts";

const SECRET = "a".repeat(64);
const VALID = `${QR_PAYLOAD_PREFIX}:11111111-2222-3333-4444-555555555555:${SECRET}`;

function jsonResponse(body: unknown, init: { status?: number } = {}) {
  return {
    ok: (init.status ?? 200) < 400,
    status: init.status ?? 200,
    json: async () => body,
  } as unknown as Response;
}

test("payload válido é decomposto em challenge_id e segredo", () => {
  const parsed = parsePairingPayload(VALID);
  assert.deepEqual(parsed, {
    challengeId: "11111111-2222-3333-4444-555555555555",
    secret: SECRET,
  });
});

test("payload válido com espaços nas bordas é aceito", () => {
  assert.ok(parsePairingPayload(`  ${VALID}\n`));
});

test("rejeita prefixo desconhecido", () => {
  assert.equal(parsePairingPayload(VALID.replace(QR_PAYLOAD_PREFIX, "OUTRO")), null);
});

test("rejeita quantidade de partes diferente de 3", () => {
  assert.equal(parsePairingPayload(`${QR_PAYLOAD_PREFIX}:abc`), null);
  assert.equal(parsePairingPayload(`${QR_PAYLOAD_PREFIX}:a:b:c`), null);
});

test("rejeita segredo que não é hex de 64 caracteres", () => {
  assert.equal(parsePairingPayload(`${QR_PAYLOAD_PREFIX}:id:${"a".repeat(63)}`), null);
  assert.equal(parsePairingPayload(`${QR_PAYLOAD_PREFIX}:id:${"g".repeat(64)}`), null);
  assert.equal(parsePairingPayload(`${QR_PAYLOAD_PREFIX}:id:${"A".repeat(64)}`), null);
});

test("rejeita challenge_id vazio ou texto gigante", () => {
  assert.equal(parsePairingPayload(`${QR_PAYLOAD_PREFIX}::${SECRET}`), null);
  assert.equal(parsePairingPayload(`${QR_PAYLOAD_PREFIX}:${"x".repeat(65)}:${SECRET}`), null);
  assert.equal(parsePairingPayload("x".repeat(201)), null);
});

test("consome no endpoint público com o corpo exato do contrato", async () => {
  // Caixa mutável: evita o estreitamento `never` do TS depois do assert.
  const captured: { value: { url: string; init: RequestInit } | null } = { value: null };
  const fetchFn = (async (url: string, init: RequestInit) => {
    captured.value = { url, init };
    return jsonResponse({
      ok: true,
      access_token: "access-1",
      refresh_token: "refresh-1",
      role: "DRIVER",
      tenant_id: "default",
      user: { id: "u1", username: "driver", driver_id: "DRV-1" },
      expires_at: "2026-11-11T12:00:00",
    });
  }) as unknown as typeof fetch;

  const session = await consumeQrChallenge(
    fetchFn,
    "https://gasflow.local/",
    VALID,
    "Galaxy S10",
    "install-1",
  );

  assert.equal(session.access_token, "access-1");
  assert.equal(session.role, "DRIVER");
  assert.equal(session.user.driver_id, "DRV-1");

  assert.ok(captured.value);
  assert.equal(captured.value.url, "https://gasflow.local/auth/challenge/consume");
  assert.equal(captured.value.init.method, "POST");
  assert.equal((captured.value.init.headers as Record<string, string>)["Content-Type"], "application/json");
  assert.deepEqual(JSON.parse(String(captured.value.init.body)), {
    qr_payload: VALID,
    device_name: "Galaxy S10",
    app_installation_id: "install-1",
  });
});

test("payload inválido falha sem chamar a rede", async () => {
  let called = false;
  const fetchFn = (async () => {
    called = true;
    return jsonResponse({});
  }) as unknown as typeof fetch;

  await assert.rejects(
    () => consumeQrChallenge(fetchFn, "https://x", "lixo", "dev", "inst"),
    (err: unknown) => err instanceof PairingError && err.code === "invalid_payload",
  );
  assert.equal(called, false);
});

test("401 do backend vira erro genérico, sem distinguir o motivo", async () => {
  const fetchFn = (async () =>
    jsonResponse({ detail: "Invalid or expired challenge" }, { status: 401 })) as unknown as typeof fetch;

  await assert.rejects(
    () => consumeQrChallenge(fetchFn, "https://x", VALID, "dev", "inst"),
    (err: unknown) =>
      err instanceof PairingError &&
      err.code === "rejected" &&
      err.message === "QR Code inválido ou expirado",
  );
});

test("resposta 200 sem tokens é tratada como rejeição", async () => {
  const fetchFn = (async () => jsonResponse({ ok: true })) as unknown as typeof fetch;

  await assert.rejects(
    () => consumeQrChallenge(fetchFn, "https://x", VALID, "dev", "inst"),
    (err: unknown) => err instanceof PairingError && err.code === "rejected",
  );
});

test("falha de rede não vaza detalhe técnico", async () => {
  const fetchFn = (async () => {
    throw new Error("ECONNREFUSED 192.168.0.10:8000");
  }) as unknown as typeof fetch;

  await assert.rejects(
    () => consumeQrChallenge(fetchFn, "https://x", VALID, "dev", "inst"),
    (err: unknown) => err instanceof PairingError && err.code === "rejected",
  );
});

test("device_name e installation_id são truncados nos limites do backend", async () => {
  let body: Record<string, string> = {};
  const fetchFn = (async (_url: string, init: RequestInit) => {
    body = JSON.parse(String(init.body));
    return jsonResponse({
      access_token: "a",
      refresh_token: "r",
      role: "DRIVER",
      tenant_id: "default",
      user: { id: "u", username: "d" },
    });
  }) as unknown as typeof fetch;

  await consumeQrChallenge(fetchFn, "https://x", VALID, "d".repeat(500), "i".repeat(500));

  assert.equal(body.device_name.length, 200);
  assert.equal(body.app_installation_id.length, 100);
});
