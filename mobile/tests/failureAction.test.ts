/**
 * Contrato da ação `fail` — app ↔ backend.
 *
 * Bug real encontrado na auditoria M2.20: o app enviava `{ reason }` enquanto
 * `ActionRequest` (driver_api.py) lê `failure_reason`; o motivo caía sempre em
 * `OTHER`, sem erro visível. Estes testes travam o contrato:
 *
 *   POST /driver/deliveries/{id}/fail
 *   { "failure_reason": "CUSTOMER_ABSENT", "idempotency_key": "..." }
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

import { failureActionBody, postDeliveryAction } from "../src/logic/api.ts";
import {
  FAILURE_REASONS,
  normalizeFailureReason,
  type FailureReason,
} from "../src/logic/deliveryFlow.ts";

const HERE = dirname(fileURLToPath(import.meta.url));

test("failureActionBody: converte `reason` legado em `failure_reason`", () => {
  const body = failureActionBody({ reason: "CUSTOMER_ABSENT" });
  assert.equal(body.failure_reason, "CUSTOMER_ABSENT");
  assert.equal("reason" in body, false, "campo legado não pode ir para o backend");
});

test("failureActionBody: preserva `failure_reason` e não o sobrescreve com o legado", () => {
  const body = failureActionBody({ failure_reason: "REFUSED", reason: "OTHER" });
  assert.equal(body.failure_reason, "REFUSED");
  assert.equal("reason" in body, false);
});

test("failureActionBody: sem motivo explícito cai em OTHER (nunca undefined)", () => {
  assert.equal(failureActionBody({}).failure_reason, "OTHER");
  assert.equal(failureActionBody({ failure_reason: undefined }).failure_reason, "OTHER");
});

test("failureActionBody: mantém outros campos do payload (online/offline iguais)", () => {
  const body = failureActionBody({ reason: "WEATHER", failure_notes: "chuva forte" });
  assert.equal(body.failure_reason, "WEATHER");
  assert.equal(body.failure_notes, "chuva forte");
});

test("postDeliveryAction: envia failure_reason (e idempotency_key) no /fail", async () => {
  // Caixa mutável: o TS não estreita um `let` atribuído dentro de um callback
  // assíncrono, então `captured.url` cairia em `never` depois do assert.
  const captured: { value: { url: string; init: RequestInit } | null } = { value: null };
  const fetchFn = (async (url: string, init: RequestInit) => {
    captured.value = { url, init };
    return { ok: true, json: async () => ({ success: true }) } as Response;
  }) as unknown as typeof fetch;

  await postDeliveryAction(fetchFn, "http://host/", "tok", {
    deliveryId: "del-1",
    action: "fail",
    clientActionId: "cid-1",
    payload: { reason: "ADDRESS_INVALID" },
  });

  assert.ok(captured.value, "fetch deve ser chamado");
  assert.equal(captured.value.url, "http://host/driver/deliveries/del-1/fail");
  const sent = JSON.parse(String(captured.value.init.body)) as Record<string, unknown>;
  assert.equal(sent.failure_reason, "ADDRESS_INVALID");
  assert.equal(sent.idempotency_key, "cid-1");
  assert.equal("reason" in sent, false, "não pode vazar o nome antigo do campo");
});

test("postDeliveryAction: ações que não são fail não ganham failure_reason", async () => {
  let body: Record<string, unknown> = {};
  const fetchFn = (async (_url: string, init: RequestInit) => {
    body = JSON.parse(String(init.body)) as Record<string, unknown>;
    return { ok: true, json: async () => ({ success: true }) } as Response;
  }) as unknown as typeof fetch;

  await postDeliveryAction(fetchFn, "http://host", "tok", {
    deliveryId: "del-1",
    action: "complete",
    clientActionId: "cid-2",
    payload: { proof_type: "MANUAL_CONFIRMATION" },
  });

  assert.equal("failure_reason" in body, false);
  assert.equal(body.proof_type, "MANUAL_CONFIRMATION");
  assert.equal(body.idempotency_key, "cid-2");
});

test("FAILURE_REASONS espelha exatamente DeliveryFailureReason do backend", () => {
  const pyPath = join(HERE, "..", "..", "backend", "app", "domain", "delivery", "delivery.py");
  const source = readFileSync(pyPath, "utf8");
  const block = /class DeliveryFailureReason\(str, Enum\):\r?\n((?:\s+\w+ = "[^"]+"\r?\n)+)/.exec(source);
  assert.ok(block, "enum DeliveryFailureReason não encontrado");
  const backend = [...block![1].matchAll(/^\s+(\w+) = "([^"]+)"$/gm)].map((m) => m[2]);
  assert.deepEqual(
    FAILURE_REASONS.map((r) => r.value),
    backend,
    "lista do app divergiu do enum do backend",
  );
});

test("normalizeFailureReason: desconhecido vira OTHER; válidos passam", () => {
  assert.equal(normalizeFailureReason("CUSTOMER_ABSENT"), "CUSTOMER_ABSENT");
  assert.equal(normalizeFailureReason("NAO_EXISTE"), "OTHER");
  assert.equal(normalizeFailureReason(undefined), "OTHER");
  assert.equal(normalizeFailureReason(42), "OTHER");
});

test("todos os motivos da UI são aceitos pelo enum do backend", () => {
  const tipo: FailureReason[] = FAILURE_REASONS.map((r) => r.value);
  assert.equal(new Set(tipo).size, tipo.length, "motivos duplicados");
  for (const value of tipo) assert.equal(normalizeFailureReason(value), value);
});
