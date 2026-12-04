/** Testes da lógica de histórico e comprovantes (Fase 3). */

import assert from "node:assert/strict";
import test from "node:test";

import {
  formatHistoryDate,
  historyStatusLabel,
  historySummary,
  isHistoryStatus,
  mergeHistoryPages,
  toHistoryItem,
  toHistoryItems,
  type HistoryItem,
} from "../src/logic/history.ts";
import {
  MAX_PHOTOS_PER_DELIVERY,
  canAttachProof,
  proofCandidateError,
  proofKindLabel,
} from "../src/logic/proofs.ts";
import { resolveBackgroundLocation } from "../src/logic/nativeBackgroundLocation.ts";

function item(id: string, status = "DELIVERED"): HistoryItem {
  return {
    deliveryId: id,
    customerName: "Cliente",
    addressText: "Rua A, 1",
    status,
    deliveredAt: null,
    photoCount: 0,
    hasSignature: false,
  };
}

test("histórico: só estados finais entram", () => {
  assert.equal(isHistoryStatus("DELIVERED"), true);
  assert.equal(isHistoryStatus("FAILED"), true);
  assert.equal(isHistoryStatus("EN_ROUTE"), false);
  assert.equal(isHistoryStatus(null), false);

  const raw = {
    id: "dlv-1",
    status: "DELIVERED",
    customer_name: "Maria",
    address: { street: "Rua Itabaiana", number: "120", neighborhood: "Centro", city: "Aracaju" },
    delivered_at: "2026-12-04T12:00:00",
    proof: { type: "PHOTO", media_count: 2, has_signature: true },
  };
  const mapped = toHistoryItem(raw);
  assert.ok(mapped);
  assert.equal(mapped.customerName, "Maria");
  assert.match(mapped.addressText, /Rua Itabaiana, 120/);
  assert.equal(mapped.photoCount, 2);
  assert.equal(mapped.hasSignature, true);

  assert.equal(toHistoryItem({ ...raw, status: "ARRIVED" }), null);
  assert.equal(
    toHistoryItems({ deliveries: [raw, { ...raw, id: "dlv-2", status: "ASSIGNED" }] }).length,
    1,
  );
});

test("histórico: merge de páginas não duplica e preserva ordem", () => {
  const first = [item("a"), item("b")];
  const merged = mergeHistoryPages(first, [item("b"), item("c", "FAILED")]);
  assert.deepEqual(
    merged.map((i) => i.deliveryId),
    ["a", "b", "c"],
  );
  assert.deepEqual(mergeHistoryPages([], []), []);
});

test("histórico: resumo e rótulos", () => {
  assert.equal(historyStatusLabel("DELIVERED"), "Entregue");
  assert.equal(historyStatusLabel("FAILED"), "Falhou");
  assert.deepEqual(historySummary([item("a"), item("b", "FAILED"), item("c")]), {
    delivered: 2,
    failed: 1,
  });
  assert.equal(formatHistoryDate(null), null);
  assert.equal(formatHistoryDate("não é data"), null);
  assert.match(formatHistoryDate("2026-12-04T12:00:00Z", "UTC") ?? "", /04\/12\/2026/);
});

test("comprovante: limites e formatos espelham o backend", () => {
  assert.equal(proofCandidateError({ kind: "PHOTO", sizeBytes: 1024, mimeType: "image/jpeg" }), null);
  assert.match(proofCandidateError({ kind: "PHOTO", sizeBytes: 0 }) ?? "", /vazio/);
  assert.match(proofCandidateError({ kind: "PHOTO", sizeBytes: 7 * 1024 * 1024 }) ?? "", /6 MB/);
  assert.match(proofCandidateError({ kind: "PHOTO", mimeType: "application/pdf" }) ?? "", /Formato/);
  assert.match(
    proofCandidateError({ kind: "PHOTO", existingPhotos: MAX_PHOTOS_PER_DELIVERY }) ?? "",
    /Limite/,
  );
  assert.match(proofCandidateError({ kind: "SIGNATURE", existingSignatures: 1 }) ?? "", /assinatura/);
  assert.equal(proofKindLabel("PHOTO"), "Foto");
  assert.equal(canAttachProof("ARRIVED"), true);
  assert.equal(canAttachProof("DELIVERED"), false);
});

test("background nativo: ausência do módulo degrada sem lançar", async () => {
  const missing = resolveBackgroundLocation(null);
  assert.equal(missing.available, false);
  assert.equal(await missing.start(), false);
  assert.equal(await missing.stop(), false);
  assert.equal(await missing.isRunning(), false);

  const broken = resolveBackgroundLocation({ GasFlowBackgroundLocation: { start: () => true } });
  assert.equal(broken.available, false, "módulo incompleto não é considerado disponível");

  let started = 0;
  const adapter = resolveBackgroundLocation({
    GasFlowBackgroundLocation: {
      isAvailable: () => true,
      start: () => {
        started += 1;
        return true;
      },
      stop: () => true,
      getStatus: () => ({ running: true }),
    },
  });
  assert.equal(adapter.available, true);
  assert.equal(await adapter.start({ intervalSeconds: 30 }), true);
  assert.equal(started, 1);
  assert.equal(await adapter.isRunning(), true);
  assert.equal(await adapter.stop(), true);
});

test("histórico: chamada HTTP envia token e normaliza has_more", async () => {
  const { fetchDeliveryHistory } = await import("../src/logic/api.ts");
  let captured: { url?: string; auth?: string } = {};
  const fakeFetch = (async (url: string, init?: RequestInit) => {
    captured = { url, auth: (init?.headers as Record<string, string> | undefined)?.Authorization };
    return {
      ok: true,
      status: 200,
      json: async () => ({
        deliveries: [{ id: "dlv-1", status: "DELIVERED", customer_name: "Ana" }],
        has_more: true,
      }),
    } as Response;
  }) as unknown as typeof fetch;

  const page = await fetchDeliveryHistory(fakeFetch, "http://dep:8000/", "tok", { limit: 5, offset: 10 });
  assert.match(captured.url ?? "", /\/driver\/history\?limit=5&offset=10$/);
  assert.equal(captured.auth, "Bearer tok");
  assert.equal(page.hasMore, true);
  assert.equal(page.deliveries[0].id, "dlv-1");
});

test("comprovante: multipart com kind/file e erro do servidor preservado", async () => {
  const { uploadDeliveryProof, ProofRejectedError } = await import("../src/logic/api.ts");
  const appended: Array<[string, unknown]> = [];
  const form = { append: (k: string, v: unknown) => appended.push([k, v]) } as unknown as FormData;
  let captured: { url?: string; method?: string; auth?: string } = {};
  const okFetch = (async (url: string, init?: RequestInit) => {
    captured = {
      url,
      method: init?.method,
      auth: (init?.headers as Record<string, string> | undefined)?.Authorization,
    };
    return {
      ok: true,
      status: 200,
      json: async () => ({ proof: { proof_id: "p1", kind: "PHOTO", sha256: "a".repeat(64) } }),
    } as Response;
  }) as unknown as typeof fetch;

  const proof = await uploadDeliveryProof(
    okFetch,
    "http://dep:8000",
    "tok",
    "dlv/1",
    "PHOTO",
    { uri: "file:///foto.jpg", name: "foto.jpg", type: "image/jpeg" },
    () => form,
  );
  assert.equal(captured.method, "POST");
  assert.match(captured.url ?? "", /\/driver\/deliveries\/dlv%2F1\/proof$/);
  assert.equal(captured.auth, "Bearer tok");
  assert.deepEqual(appended[0], ["kind", "PHOTO"]);
  assert.equal((appended.at(-1)?.[1] as { name: string }).name, "foto.jpg");
  assert.equal(proof.proof_id, "p1");

  const rejectFetch = (async () =>
    ({ ok: false, status: 409, json: async () => ({ detail: "PROOF_LOCKED" }) }) as Response) as unknown as typeof fetch;
  await assert.rejects(
    () =>
      uploadDeliveryProof(rejectFetch, "http://dep", "tok", "dlv", "PHOTO", {
        uri: "file:///a.jpg",
        name: "a.jpg",
        type: "image/jpeg",
      }, () => form),
    (error: unknown) => error instanceof ProofRejectedError && error.status === 409 && /PROOF_LOCKED/.test(error.message),
  );
});
