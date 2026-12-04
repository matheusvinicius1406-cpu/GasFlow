/**
 * Testes da geocodificação (Fase 4) — módulo puro, node --test.
 *
 * Cobrem: desligado por padrão (política OSM), URL de reverse, cache, limite
 * de 1 req/s, resposta inválida e falha de rede sem lançar.
 */
import { test } from "node:test";
import assert from "node:assert/strict";

import {
  GeocodingService,
  NOMINATIM_ATTRIBUTION,
  buildReverseUrl,
  type GeocodingConfig,
} from "../src/logic/location/geocoding.ts";

const BASE: GeocodingConfig = {
  baseUrl: "https://geo.gasflow.internal/nominatim",
  userAgent: "GasFlowDriver/1.2.2 (suporte@marcosgas.example)",
  language: "pt-BR",
};

interface Call {
  url: string;
  init?: RequestInit;
}

function responder(payload: unknown, ok = true): { calls: Call[]; fetchFn: typeof fetch } {
  const calls: Call[] = [];
  const fetchFn = (async (url: string, init?: RequestInit) => {
    calls.push({ url: String(url), init });
    return {
      ok,
      json: async () => payload,
    } as Response;
  }) as unknown as typeof fetch;
  return { calls, fetchFn };
}

test("geocoding: desligado sem baseUrl ou sem User-Agent", async () => {
  const { calls, fetchFn } = responder({});

  const semBase = new GeocodingService({ ...BASE, baseUrl: null }, { fetchFn });
  assert.equal(semBase.enabled, false);
  assert.equal(await semBase.reverse(-10.9, -37.1), null);

  const semUa = new GeocodingService({ ...BASE, userAgent: "  " }, { fetchFn });
  assert.equal(semUa.enabled, false);
  assert.equal(await semUa.reverse(-10.9, -37.1), null);

  const baseInvalida = new GeocodingService({ ...BASE, baseUrl: "ftp://x" }, { fetchFn });
  assert.equal(baseInvalida.enabled, false);

  assert.equal(calls.length, 0, "serviço desligado não faz requisição");
});

test("geocoding: URL de reverse usa jsonv2, idioma e e-mail opcional", () => {
  const url = new URL(buildReverseUrl("https://geo.local/nominatim/", -10.9472, -37.0731, {
    language: "pt-BR",
    email: "ops@example.com",
  }));
  assert.equal(url.pathname, "/nominatim/reverse");
  assert.equal(url.searchParams.get("format"), "jsonv2");
  assert.equal(url.searchParams.get("lat"), "-10.9472");
  assert.equal(url.searchParams.get("lon"), "-37.0731");
  assert.equal(url.searchParams.get("accept-language"), "pt-BR");
  assert.equal(url.searchParams.get("email"), "ops@example.com");
});

test("geocoding: resposta válida é normalizada com atribuição OSM", async () => {
  const { calls, fetchFn } = responder({
    display_name: "Rua Itabaiana, 120, Aracaju, Sergipe, Brasil",
    lat: "-10.9471",
    lon: "-37.0730",
  });
  const service = new GeocodingService(BASE, { fetchFn, now: () => 1_000 });
  const result = await service.reverse(-10.9472, -37.0731);

  assert.ok(result);
  assert.equal(result!.displayName, "Rua Itabaiana, 120, Aracaju, Sergipe, Brasil");
  assert.equal(result!.attribution, NOMINATIM_ATTRIBUTION);
  assert.equal(calls.length, 1);
  const headers = calls[0].init?.headers as Record<string, string>;
  assert.match(headers["User-Agent"], /^GasFlowDriver\//);
});

test("geocoding: cache evita segunda requisição da mesma coordenada", async () => {
  let now = 1_000;
  const { calls, fetchFn } = responder({ display_name: "Ponto", lat: "-10.9", lon: "-37.1" });
  const service = new GeocodingService({ ...BASE, minIntervalMs: 0, cacheTtlMs: 60_000 }, {
    fetchFn,
    now: () => now,
  });

  const first = await service.reverse(-10.94724, -37.07311);
  const second = await service.reverse(-10.94721, -37.07314); // mesma célula de 4 casas
  assert.ok(first && second);
  assert.equal(calls.length, 1);
  assert.equal(service.cachedEntries, 1);

  // depois do TTL volta a consultar
  now += 120_000;
  await service.reverse(-10.94724, -37.07311);
  assert.equal(calls.length, 2);
});

test("geocoding: respeita o intervalo mínimo de 1 req/s (política OSM)", async () => {
  const sleeps: number[] = [];
  const { calls, fetchFn } = responder({ display_name: "Ponto", lat: "-10.9", lon: "-37.1" });
  let now = 10_000;
  const service = new GeocodingService(BASE, {
    fetchFn,
    now: () => now,
    sleep: async (ms) => {
      sleeps.push(ms);
      now += ms;
    },
  });

  await service.reverse(-10.1, -37.1);
  await service.reverse(-10.2, -37.2); // coordenada diferente, sem cache

  assert.equal(calls.length, 2);
  assert.equal(sleeps.length, 1);
  assert.ok(sleeps[0] > 0 && sleeps[0] <= 1_000, `espera ${sleeps[0]}`);
});

test("geocoding: falha de rede, HTTP != 200 e payload inválido devolvem null", async () => {
  const falha = new GeocodingService(BASE, {
    fetchFn: (async () => {
      throw new Error("rede");
    }) as unknown as typeof fetch,
  });
  assert.equal(await falha.reverse(-10.1, -37.1), null);

  const http500 = new GeocodingService(BASE, { fetchFn: responder({}, false).fetchFn });
  assert.equal(await http500.reverse(-10.1, -37.1), null);

  const semNome = new GeocodingService(BASE, { fetchFn: responder({ lat: "-10.1", lon: "-37.1" }).fetchFn });
  assert.equal(await semNome.reverse(-10.1, -37.1), null);

  const coordenadaInvalida = new GeocodingService(BASE, { fetchFn: responder({}).fetchFn });
  assert.equal(await coordenadaInvalida.reverse(Number.NaN, -37.1), null);
});
