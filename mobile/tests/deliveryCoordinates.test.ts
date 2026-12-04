/**
 * Contrato de coordenadas da entrega (Fase 2 — P0).
 *
 * O backend já envia `address.lat/lng`; o app precisa validar e transportar
 * esses campos até a navegação. Cobrem: mapeamento, ausência explícita e
 * sanitização de valores inválidos (nunca "0,0" nem coordenada aproximada).
 */
import { test } from "node:test";
import assert from "node:assert/strict";

import { fetchMyDeliveries, parseCoordinate, toCoordinatePair } from "../src/logic/api.ts";
import { buildNavigationCandidates } from "../src/logic/location/navigation.ts";

function deliveriesResponse(items: unknown[]): typeof fetch {
  return (async () => ({ ok: true, json: async () => ({ deliveries: items }) } as Response)) as unknown as typeof fetch;
}

test("coordenadas: mapeia address.lat/lng do backend para o DTO", async () => {
  const list = await fetchMyDeliveries(
    deliveriesResponse([
      {
        id: "dlv-1",
        customer_name: "Maria",
        status: "ASSIGNED",
        address: {
          street: "Rua Itabaiana",
          number: "120",
          neighborhood: "Centro",
          city: "Aracaju",
          lat: -10.9472,
          lng: -37.0731,
        },
      },
    ]),
    "http://dep:8000",
    "tok",
  );

  assert.equal(list[0].latitude, -10.9472);
  assert.equal(list[0].longitude, -37.0731);
  assert.match(list[0].address, /Rua Itabaiana, 120/);
});

test("coordenadas: ausência é explícita (null) e não vira 0,0", async () => {
  const list = await fetchMyDeliveries(
    deliveriesResponse([
      { id: "a", customer_name: "A", status: "ASSIGNED", address: { street: "Rua A", lat: null, lng: null } },
      { id: "b", customer_name: "B", status: "ASSIGNED", address: { street: "Rua B" } },
      { id: "c", customer_name: "C", status: "ASSIGNED", address: { street: "Rua C", lat: "-10.9", lng: "-37.1" } },
    ]),
    "http://dep:8000",
    "tok",
  );

  for (const delivery of list.slice(0, 2)) {
    assert.equal(delivery.latitude, null);
    assert.equal(delivery.longitude, null);
  }
  // Strings numéricas do JSON também são aceitas (lat/lon do Nominatim vêm assim).
  assert.equal(list[2].latitude, -10.9);
  assert.equal(list[2].longitude, -37.1);
});

test("coordenadas: valores fora da faixa ou inválidos são descartados em par", async () => {
  const list = await fetchMyDeliveries(
    deliveriesResponse([
      { id: "a", customer_name: "A", status: "X", address: { lat: 95, lng: 10 } },
      { id: "b", customer_name: "B", status: "X", address: { lat: -10, lng: 200 } },
      { id: "c", customer_name: "C", status: "X", address: { lat: "abc", lng: "-37" } },
      { id: "d", customer_name: "D", status: "X", address: { lat: 10, lng: null } },
    ]),
    "http://dep:8000",
    "tok",
  );

  for (const delivery of list) {
    assert.equal(delivery.latitude, null, delivery.delivery_id);
    assert.equal(delivery.longitude, null, delivery.delivery_id);
  }

  assert.deepEqual(toCoordinatePair(-90, 180), { latitude: -90, longitude: 180 });
  assert.deepEqual(toCoordinatePair(1, 1), { latitude: 1, longitude: 1 });
  assert.equal(parseCoordinate(""), null);
  assert.equal(parseCoordinate(Number.NaN), null);
});

test("coordenadas: navegação usa o ponto real quando presente", () => {
  const candidates = buildNavigationCandidates({
    address: "Rua Itabaiana, 120",
    latitude: -10.9472,
    longitude: -37.0731,
  });
  assert.match(candidates[0].url, /ll=-10\.9472%2C-37\.0731/);
  assert.doesNotMatch(candidates[0].url, /q=Rua/);
});

test("coordenadas: sem ponto, navegação cai no endereço e não inventa destino", () => {
  const candidates = buildNavigationCandidates({ address: "Rua Itabaiana, 120", latitude: null, longitude: null });
  assert.match(candidates[0].url, /q=Rua%20Itabaiana/);
  assert.deepEqual(buildNavigationCandidates({ latitude: null, longitude: null }), []);
});
