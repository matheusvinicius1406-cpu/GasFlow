/**
 * Testes da camada de localização (Fase 4) — módulos puros, node --test.
 *
 * Cobrem: validação de coordenadas, distância geodésica, formatação,
 * avaliação de idade/precisão e a máquina de estados de produto
 * (permissão → GPS → leitura), incluindo a regra "nunca posição velha como
 * atual".
 */
import { test } from "node:test";
import assert from "node:assert/strict";

import {
  DEFAULT_ACCURACY_THRESHOLD_M,
  DEFAULT_MAX_AGE_MS,
  assessFix,
  formatDistanceMeters,
  haversineMeters,
  isValidCoordinates,
  straightLineDistance,
  type LocationFix,
} from "../src/logic/location/geo.ts";
import {
  formatAge,
  locationStateLabel,
  locationStateTone,
  resolveLocationState,
} from "../src/logic/location/provider.ts";

const NOW = new Date("2026-12-04T12:00:00Z").getTime();

function fix(overrides: Partial<LocationFix> = {}): LocationFix {
  return {
    latitude: -10.9472,
    longitude: -37.0731,
    accuracy: 12,
    timestamp: NOW - 5_000,
    ...overrides,
  };
}

// ── Coordenadas e distância ─────────────────────────────────

test("coordenadas: aceita valores válidos e rejeita NaN/fora do planeta", () => {
  assert.equal(isValidCoordinates({ latitude: 0, longitude: 0 }), true);
  assert.equal(isValidCoordinates({ latitude: -90, longitude: 180 }), true);
  assert.equal(isValidCoordinates({ latitude: 91, longitude: 0 }), false);
  assert.equal(isValidCoordinates({ latitude: 0, longitude: -181 }), false);
  assert.equal(isValidCoordinates({ latitude: Number.NaN, longitude: 0 }), false);
  assert.equal(isValidCoordinates(null), false);
  assert.equal(isValidCoordinates({}), false);
});

test("distância: haversine confere com distâncias conhecidas", () => {
  // Aracaju (SE) → Maceió (AL): ~205 km em linha reta.
  const d = haversineMeters(
    { latitude: -10.9472, longitude: -37.0731 },
    { latitude: -9.6658, longitude: -35.7353 },
  );
  assert.ok(d > 200_000 && d < 215_000, `esperado ~205 km, veio ${d}`);

  // Mesmo ponto ⇒ 0.
  assert.equal(haversineMeters({ latitude: -10.9, longitude: -37.1 }, { latitude: -10.9, longitude: -37.1 }), 0);
});

test("distância: coordenada inválida devolve NaN (nunca 0)", () => {
  const d = haversineMeters({ latitude: -10.9, longitude: -37.1 }, { latitude: Number.NaN, longitude: -37.1 });
  assert.equal(Number.isNaN(d), true);
  assert.equal(formatDistanceMeters(d), null);
  assert.equal(straightLineDistance({ latitude: -10.9, longitude: -37.1 }, null), null);
});

test("distância: formatação pt-BR em metros e km", () => {
  assert.equal(formatDistanceMeters(0), "0 m");
  assert.equal(formatDistanceMeters(84.6), "85 m");
  assert.equal(formatDistanceMeters(999), "999 m");
  assert.equal(formatDistanceMeters(1_420), "1,4 km");
  assert.equal(formatDistanceMeters(12_400), "12 km");
  assert.equal(formatDistanceMeters(-1), null);
  assert.equal(formatDistanceMeters(Number.POSITIVE_INFINITY), null);

  const straight = straightLineDistance(
    { latitude: -10.9472, longitude: -37.0731 },
    { latitude: -10.95, longitude: -37.08 },
  );
  assert.ok(straight);
  assert.match(straight!.label, /em linha reta$/);
});

// ── Qualidade da leitura ────────────────────────────────────

test("qualidade: leitura recente e precisa é válida", () => {
  const a = assessFix(fix(), { now: NOW });
  assert.equal(a.quality, "valid");
  assert.equal(a.ageMs, 5_000);
});

test("qualidade: leitura velha vence leitura imprecisa (mais perigosa)", () => {
  const a = assessFix(fix({ accuracy: 500, timestamp: NOW - 10 * 60_000 }), { now: NOW });
  assert.equal(a.quality, "stale");
  assert.equal(a.ageMs, 600_000);
});

test("qualidade: precisão acima do limite é imprecisa; sem accuracy também", () => {
  const imprecise = assessFix(fix({ accuracy: DEFAULT_ACCURACY_THRESHOLD_M + 1 }), { now: NOW });
  assert.equal(imprecise.quality, "imprecise");
  assert.equal(assessFix(fix({ accuracy: null }), { now: NOW }).quality, "imprecise");
  assert.equal(assessFix(fix({ accuracy: DEFAULT_ACCURACY_THRESHOLD_M }), { now: NOW }).quality, "valid");
});

test("qualidade: limites são configuráveis e timestamp ausente é stale", () => {
  assert.equal(assessFix(fix(), { now: NOW, maxAgeMs: 1_000 }).quality, "stale");
  assert.equal(assessFix(fix(), { now: NOW, accuracyThresholdM: 5 }).quality, "imprecise");
  assert.equal(assessFix(fix({ timestamp: Number.NaN }), { now: NOW }).quality, "stale");
  assert.equal(assessFix(null, { now: NOW }).quality, "unavailable");
});

test("qualidade: relógio adiantado não gera idade negativa", () => {
  const a = assessFix(fix({ timestamp: NOW + 30_000 }), { now: NOW });
  assert.equal(a.ageMs, 0);
  assert.equal(a.quality, "valid");
});

// ── Máquina de estados de produto ───────────────────────────

test("estado: permissão negada/bloqueada precede qualquer leitura", () => {
  const denied = resolveLocationState({ fix: fix(), permission: "denied", now: NOW });
  assert.equal(denied.kind, "permission_denied");
  assert.equal(denied.kind === "permission_denied" && denied.canAskAgain, true);

  const blocked = resolveLocationState({ fix: fix(), permission: "blocked", now: NOW });
  assert.equal(blocked.kind, "permission_denied");
  assert.equal(blocked.kind === "permission_denied" && blocked.canAskAgain, false);
});

test("estado: GPS desligado tem precedência sobre leitura", () => {
  const state = resolveLocationState({ fix: fix(), permission: "granted", gpsEnabled: false, now: NOW });
  assert.equal(state.kind, "gps_disabled");
});

test("estado: GPS desconhecido (null) não vira 'desativado'", () => {
  const state = resolveLocationState({ fix: fix(), permission: "granted", gpsEnabled: null, now: NOW });
  assert.equal(state.kind, "valid");
});

test("estado: sem leitura é unavailable; velha é stale com idade", () => {
  const unavailable = resolveLocationState({ fix: null, permission: "granted", now: NOW });
  assert.equal(unavailable.kind, "unavailable");

  const stale = resolveLocationState({
    fix: fix({ timestamp: NOW - DEFAULT_MAX_AGE_MS - 1_000 }),
    permission: "granted",
    now: NOW,
  });
  assert.equal(stale.kind, "stale");
  assert.equal(stale.kind === "stale" && stale.ageMs, DEFAULT_MAX_AGE_MS + 1_000);
});

test("estado: imprecisa carrega o raio de incerteza", () => {
  const state = resolveLocationState({ fix: fix({ accuracy: 240 }), permission: "granted", now: NOW });
  assert.equal(state.kind, "imprecise");
  assert.equal(state.kind === "imprecise" && state.accuracyM, 240);
});

test("estado: rótulos e tons nunca afirmam 'atual' para leitura velha", () => {
  const stale = resolveLocationState({
    fix: fix({ timestamp: NOW - 3 * 60_000 }),
    permission: "granted",
    now: NOW,
  });
  const label = locationStateLabel(stale);
  assert.match(label, /Desatualizada/);
  assert.equal(locationStateTone(stale), "warning");
  assert.equal(locationStateLabel({ kind: "valid", fix: fix(), ageMs: 1_000 }), "Sinal bom (12 m)");
  assert.equal(locationStateTone({ kind: "gps_disabled" }), "danger");
  assert.equal(formatAge(45_000), "45 s");
  assert.equal(formatAge(3 * 60_000), "3 min");
  assert.equal(formatAge(2 * 60 * 60_000), "2 h");
});
