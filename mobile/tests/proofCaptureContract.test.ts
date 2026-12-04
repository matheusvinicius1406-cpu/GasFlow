/**
 * Contrato dos helpers puros usados pela tela de comprovante.
 *
 * O que NÃO é testado aqui: a captura nativa (módulo Kotlin) e a rasterização
 * da assinatura — dependem de Android/aparelho. Ver relatório Fase 4.
 */

import assert from "node:assert/strict";
import test from "node:test";

import {
  MAX_PHOTO_BYTES,
  capturedProofError,
  toProofPick,
} from "../src/logic/proofs.ts";

test("toProofPick preserva nome e tipo informados pela captura", () => {
  const pick = toProofPick(
    { uri: "file:///tmp/a.jpg", name: "photo_1.jpg", mimeType: "image/jpeg", sizeBytes: 1234 },
    "PHOTO",
  );
  assert.deepEqual(pick, { uri: "file:///tmp/a.jpg", name: "photo_1.jpg", type: "image/jpeg" });
});

test("toProofPick deriva extensão do mime quando o nome falta", () => {
  assert.equal(toProofPick({ uri: "file:///tmp/s" }, "SIGNATURE").name, "signature.png");
  assert.equal(toProofPick({ uri: "file:///tmp/s" }, "SIGNATURE").type, "image/png");
  assert.equal(toProofPick({ uri: "file:///tmp/p", mimeType: "image/webp" }, "PHOTO").name, "photo.webp");
});

test("capturedProofError recusa arquivo ausente, vazio e acima do limite", () => {
  assert.match(String(capturedProofError("PHOTO", null)), /Nenhum arquivo/);
  assert.match(String(capturedProofError("PHOTO", { uri: "file:///x", sizeBytes: 0 })), /vazio/);
  assert.match(
    String(capturedProofError("PHOTO", { uri: "file:///x", sizeBytes: MAX_PHOTO_BYTES + 1 })),
    /6 MB/,
  );
});

test("capturedProofError aplica os limites por entrega", () => {
  assert.match(String(capturedProofError("PHOTO", { uri: "file:///x" }, 3, 0)), /3 fotos/);
  assert.match(String(capturedProofError("SIGNATURE", { uri: "file:///x" }, 0, 1)), /já tem assinatura/);
  assert.equal(capturedProofError("PHOTO", { uri: "file:///x", sizeBytes: 1000 }, 2, 0), null);
});
