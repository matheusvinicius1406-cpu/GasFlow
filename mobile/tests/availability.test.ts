import assert from "node:assert/strict";
import { test } from "node:test";

import {
  availabilityActionLabel,
  availabilityLabel,
  isPaused,
  nextAvailability,
  normalizeAvailability,
} from "../src/logic/availability.ts";

test("normaliza o status do /driver/me", () => {
  assert.equal(normalizeAvailability("PAUSED"), "PAUSED");
  assert.equal(normalizeAvailability("available"), "AVAILABLE");
  assert.equal(normalizeAvailability(" UNAVAILABLE "), "UNAVAILABLE");
});

test("status nulo ou desconhecido cai em AVAILABLE (nunca inventa pausa)", () => {
  assert.equal(normalizeAvailability(null), "AVAILABLE");
  assert.equal(normalizeAvailability(undefined), "AVAILABLE");
  assert.equal(normalizeAvailability(""), "AVAILABLE");
  assert.equal(normalizeAvailability("OFFLINE"), "AVAILABLE");
});

test("toggle alterna apenas entre pausar e voltar", () => {
  assert.equal(nextAvailability("AVAILABLE"), "PAUSED");
  assert.equal(nextAvailability("PAUSED"), "AVAILABLE");
  assert.equal(nextAvailability("UNAVAILABLE"), "PAUSED");
});

test("rótulos são coerentes com o estado", () => {
  assert.equal(isPaused("PAUSED"), true);
  assert.equal(isPaused("AVAILABLE"), false);
  assert.equal(availabilityLabel("PAUSED"), "Pausado");
  assert.equal(availabilityLabel("AVAILABLE"), "Disponível");
  assert.equal(availabilityLabel("UNAVAILABLE"), "Indisponível");
  assert.equal(availabilityActionLabel("PAUSED"), "Ficar disponível");
  assert.equal(availabilityActionLabel("AVAILABLE"), "Pausar");
});
