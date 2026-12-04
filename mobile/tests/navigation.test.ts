/**
 * Testes da navegação externa (Fase 6) — módulo puro, node --test.
 *
 * Cobrem: candidatos com/sem coordenadas, ordem de preferência, fallback
 * quando o app não abre e a regra de nunca inventar destino.
 */
import { test } from "node:test";
import assert from "node:assert/strict";

import {
  buildNavigationCandidates,
  openNavigation,
  type NavigationDeps,
} from "../src/logic/location/navigation.ts";

const TARGET_WITH_COORDS = {
  address: "Rua Itabaiana, 120 — Centro, Aracaju",
  latitude: -10.9472,
  longitude: -37.0731,
};

test("navegação: com coordenadas, usa lat/lng e mantém a ordem Waze → Google → geo", () => {
  const candidates = buildNavigationCandidates(TARGET_WITH_COORDS);
  assert.equal(candidates.length, 3);
  assert.deepEqual(
    candidates.map((c) => c.provider),
    ["waze", "google-maps", "geo"],
  );
  assert.match(candidates[0].url, /^https:\/\/waze\.com\/ul\?ll=-10\.9472%2C-37\.0731&navigate=yes$/);
  assert.match(candidates[1].url, /destination=-10\.9472%2C-37\.0731/);
  assert.match(candidates[2].url, /^geo:-10\.9472,-37\.0731\?q=/);
});

test("navegação: sem coordenadas usa apenas o endereço (URL-encoded)", () => {
  const candidates = buildNavigationCandidates({ address: "Rua Itabaiana, 120 — Centro" });
  assert.equal(candidates.length, 3);
  assert.ok(candidates.every((c) => c.url.includes("Rua%20Itabaiana%2C%20120")));
  assert.match(candidates[0].url, /^https:\/\/waze\.com\/ul\?q=/);
});

test("navegação: sem endereço e sem coordenadas não há candidato", () => {
  assert.deepEqual(buildNavigationCandidates({}), []);
  assert.deepEqual(buildNavigationCandidates({ address: "   " }), []);
  assert.deepEqual(buildNavigationCandidates({ latitude: Number.NaN, longitude: 10 }), []);
});

test("navegação: abre o app preferido primeiro", async () => {
  const opened: string[] = [];
  const deps: NavigationDeps = {
    openUrl: async (url) => {
      opened.push(url);
    },
  };
  const result = await openNavigation(TARGET_WITH_COORDS, deps, "google-maps");
  assert.equal(result.opened, true);
  assert.equal(result.provider, "google-maps");
  assert.match(String(result.url), /google\.com\/maps/);
  assert.equal(opened.length, 1);
});

test("navegação: URL que falha cai no próximo candidato", async () => {
  const attempts: string[] = [];
  const deps: NavigationDeps = {
    openUrl: async (url) => {
      attempts.push(url);
      if (url.includes("waze.com")) throw new Error("app ausente");
    },
  };
  const result = await openNavigation(TARGET_WITH_COORDS, deps);
  assert.equal(result.opened, true);
  assert.equal(result.provider, "google-maps");
  assert.equal(attempts.length, 2);
});

test("navegação: canOpenUrl=false bloqueia geo: mas não os links https", async () => {
  const opened: string[] = [];
  const deps: NavigationDeps = {
    canOpenUrl: async (url) => !url.startsWith("geo:"),
    openUrl: async (url) => {
      opened.push(url);
    },
  };
  const result = await openNavigation(TARGET_WITH_COORDS, deps, "geo");
  // geo: bloqueado ⇒ tenta Waze (https) e abre.
  assert.equal(result.opened, true);
  assert.equal(result.provider, "waze");
  assert.equal(opened.some((u) => u.startsWith("geo:")), false);
});

test("navegação: nada abre ⇒ resultado explicativo, sem lançar", async () => {
  const deps: NavigationDeps = {
    openUrl: async () => {
      throw new Error("nenhum handler");
    },
  };
  const result = await openNavigation(TARGET_WITH_COORDS, deps);
  assert.equal(result.opened, false);
  assert.equal(result.provider, null);
  assert.equal(result.url, null);
  assert.ok(result.reason && result.reason.length > 0);

  const empty = await openNavigation({}, deps);
  assert.equal(empty.opened, false);
  assert.match(String(empty.reason), /sem endereço/i);
});
