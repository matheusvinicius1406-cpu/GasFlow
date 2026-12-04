import { test } from "node:test";
import assert from "node:assert/strict";

import { askAssistant } from "../src/logic/api.ts";

function fakeFetch(status: number, body: unknown, capture?: { url?: string; init?: RequestInit }) {
  return (async (url: string, init: RequestInit) => {
    if (capture) {
      capture.url = url;
      capture.init = init;
    }
    return {
      ok: status >= 200 && status < 300,
      status,
      json: async () => body,
    };
  }) as unknown as typeof fetch;
}

test("askAssistant envia token e módulo para a API central", async () => {
  const capture: { url?: string; init?: RequestInit } = {};
  const reply = await askAssistant(
    fakeFetch(200, { message: "Olá", error: null, conversation_id: "c1" }, capture),
    "http://servidor/",
    "jwt-token",
    "quais entregas tenho?",
    null,
  );

  assert.equal(capture.url, "http://servidor/ai/chat");
  assert.equal(capture.init?.method, "POST");
  const headers = capture.init?.headers as Record<string, string>;
  assert.equal(headers.Authorization, "Bearer jwt-token");
  assert.match(String(capture.init?.body), /"module":"mobile.assistant"/);
  assert.equal(reply.message, "Olá");
  assert.equal(reply.conversation_id, "c1");
});

test("askAssistant propaga conversation_id existente", async () => {
  const capture: { url?: string; init?: RequestInit } = {};
  await askAssistant(
    fakeFetch(200, { message: "ok", error: null, conversation_id: "c2" }, capture),
    "http://servidor",
    "jwt",
    "e agora?",
    "c2",
  );

  assert.match(String(capture.init?.body), /"conversation_id":"c2"/);
});

test("askAssistant devolve erro de política sem inventar resposta", async () => {
  const reply = await askAssistant(
    fakeFetch(200, { message: "", error: "AI_DISABLED", conversation_id: null }),
    "http://servidor",
    "jwt",
    "oi",
    null,
  );

  assert.equal(reply.message, "");
  assert.equal(reply.error, "AI_DISABLED");
});

test("askAssistant não chama a API sem token", async () => {
  let called = false;
  const fetchFn = (async () => {
    called = true;
    return { ok: true, status: 200, json: async () => ({}) };
  }) as unknown as typeof fetch;

  await assert.rejects(() => askAssistant(fetchFn, "http://servidor", "", "oi", null));
  // O guard do backend é a última palavra: sem token a chamada não é feita.
  assert.equal(called, false);
});
