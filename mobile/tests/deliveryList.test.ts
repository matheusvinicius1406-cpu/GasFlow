/**
 * Lista de entregas — filtros e situações exigidas pela missão.
 *
 * Cobre: as seis situações (pendente, em andamento, concluída, cancelada,
 * falha, aguardando sincronização), a ordem preservada, status desconhecido e
 * a reconciliação do filtro quando ele fica vazio.
 */

import assert from "node:assert/strict";
import test from "node:test";

import {
  DELIVERY_FILTER_LABELS,
  DELIVERY_FILTER_ORDER,
  deliveryListCounts,
  filterDeliveries,
  isCancelledStatus,
  isOpenStatus,
  isPendingSync,
  matchesDeliverySearch,
  matchesFilter,
  reconcileFilter,
  searchDeliveries,
  type ClassifiableDelivery,
} from "../src/logic/deliveryList.ts";

const ROUTE: ClassifiableDelivery[] = [
  { delivery_id: "d1", status: "PENDING" },
  { delivery_id: "d2", status: "ASSIGNED" },
  { delivery_id: "d3", status: "EN_ROUTE" },
  { delivery_id: "d4", status: "ARRIVED" },
  { delivery_id: "d5", status: "DELIVERED" },
  { delivery_id: "d6", status: "FAILED" },
  { delivery_id: "d7", status: "CANCELLED" },
];

test("conta as seis situações sem sobreposição", () => {
  const counts = deliveryListCounts(ROUTE, ["d5"]);
  assert.equal(counts.all, 7);
  assert.equal(counts.waiting, 2);
  assert.equal(counts.active, 2);
  assert.equal(counts.delivered, 1);
  assert.equal(counts.failed, 1);
  assert.equal(counts.cancelled, 1);
  assert.equal(counts.pendingSync, 1);
  // 2 + 2 + 1 + 1 + 1 = 7: nenhuma entrega contada em duas situações.
  assert.equal(
    counts.waiting + counts.active + counts.delivered + counts.failed + counts.cancelled,
    counts.all,
  );
});

test("cada filtro devolve exatamente a sua situação", () => {
  assert.deepEqual(
    filterDeliveries(ROUTE, "waiting").map((d) => d.delivery_id),
    ["d1", "d2"],
  );
  assert.deepEqual(
    filterDeliveries(ROUTE, "active").map((d) => d.delivery_id),
    ["d3", "d4"],
  );
  assert.deepEqual(
    filterDeliveries(ROUTE, "delivered").map((d) => d.delivery_id),
    ["d5"],
  );
  assert.deepEqual(
    filterDeliveries(ROUTE, "failed").map((d) => d.delivery_id),
    ["d6"],
  );
  assert.deepEqual(
    filterDeliveries(ROUTE, "cancelled").map((d) => d.delivery_id),
    ["d7"],
  );
});

test("aguardando sincronização vem da fila offline, nunca do status", () => {
  const pending = new Set(["d3"]);
  assert.deepEqual(
    filterDeliveries(ROUTE, "pendingSync", pending).map((d) => d.delivery_id),
    ["d3"],
  );
  // Sem fila informada, nada está "aguardando sync" — não se inventa estado.
  assert.deepEqual(filterDeliveries(ROUTE, "pendingSync", null), []);
  assert.deepEqual(filterDeliveries(ROUTE, "pendingSync", []), []);
  assert.equal(isPendingSync("d3", pending), true);
  assert.equal(isPendingSync("d1", pending), false);
});

test("filtro preserva a ordem da rota", () => {
  const filtered = filterDeliveries(ROUTE, "active");
  assert.deepEqual(filtered.map((d) => d.delivery_id), ["d3", "d4"]);
  // Cópia: filtrar não muta nem compartilha a referência do array original.
  assert.notEqual(filterDeliveries(ROUTE, "all"), ROUTE);
});

test("status desconhecido aparece em 'todas' e não casa filtro específico", () => {
  const unknown: ClassifiableDelivery = { delivery_id: "x", status: "RETURNING" };
  assert.equal(matchesFilter(unknown, "all"), true);
  assert.equal(matchesFilter(unknown, "waiting"), false);
  assert.equal(matchesFilter(unknown, "active"), false);
  assert.equal(matchesFilter(unknown, "delivered"), false);
  assert.equal(matchesFilter(unknown, "failed"), false);
  assert.equal(matchesFilter(unknown, "cancelled"), false);
  assert.equal(deliveryListCounts([unknown]).all, 1);
});

test("cancelada e falha são situações distintas", () => {
  const cancelled: ClassifiableDelivery = { delivery_id: "c", status: "CANCELLED" };
  const failed: ClassifiableDelivery = { delivery_id: "f", status: "FAILED" };
  assert.equal(matchesFilter(cancelled, "failed"), false);
  assert.equal(matchesFilter(failed, "cancelled"), false);
  // Grafia alternativa aceita sem criar uma terceira situação.
  assert.equal(isCancelledStatus("CANCELED"), true);
  assert.equal(isOpenStatus("CANCELLED"), false);
  assert.equal(isOpenStatus("EN_ROUTE"), true);
});

test("filtro que ficou vazio volta para 'todas' quando há entregas", () => {
  const counts = deliveryListCounts([{ delivery_id: "d", status: "PENDING" }]);
  assert.equal(reconcileFilter("failed", counts), "all");
  assert.equal(reconcileFilter("waiting", counts), "waiting");
  assert.equal(reconcileFilter("all", counts), "all");
  // Rota vazia: mantém o filtro escolhido (o estado vazio é honesto).
  const empty = deliveryListCounts([]);
  assert.equal(reconcileFilter("failed", empty), "failed");
});

test("rótulos e ordem dos filtros cobrem as seis situações", () => {
  assert.deepEqual([...DELIVERY_FILTER_ORDER], [
    "all",
    "waiting",
    "active",
    "delivered",
    "failed",
    "cancelled",
    "pendingSync",
  ]);
  for (const filter of DELIVERY_FILTER_ORDER) {
    assert.ok(DELIVERY_FILTER_LABELS[filter].length > 0);
  }
});

const SEARCHABLE = [
  {
    delivery_id: "GF-1041",
    customer_name: "Maria Souza",
    address: "Rua das Flores, 100 — Centro",
    status: "EN_ROUTE",
  },
  {
    delivery_id: "GF-1042",
    customer_name: "José Carlos Lima",
    address: "Av. Central, 890 — Parque Verde",
    status: "PENDING",
  },
  {
    delivery_id: "GF-1043",
    customer_name: "Restaurante Sabor Caseiro",
    address: "Rua do Comércio, 77 — Centro",
    status: "DELIVERED",
  },
];

test("busca ignora acentos e maiúsculas em cliente, endereço e pedido", () => {
  assert.deepEqual(
    searchDeliveries(SEARCHABLE, "jose").map((d) => d.delivery_id),
    ["GF-1042"],
  );
  assert.deepEqual(
    searchDeliveries(SEARCHABLE, "COMERCIO").map((d) => d.delivery_id),
    ["GF-1043"],
  );
  assert.deepEqual(
    searchDeliveries(SEARCHABLE, "1041").map((d) => d.delivery_id),
    ["GF-1041"],
  );
});

test("busca com vários termos exige todos e preserva a ordem da rota", () => {
  assert.deepEqual(
    searchDeliveries(SEARCHABLE, "rua centro").map((d) => d.delivery_id),
    ["GF-1041", "GF-1043"],
  );
  assert.deepEqual(searchDeliveries(SEARCHABLE, "maria central"), []);
  assert.equal(matchesDeliverySearch(SEARCHABLE[0], "  "), true);
});

test("busca vazia devolve cópia da rota; busca sem resultado devolve vazio", () => {
  const all = searchDeliveries(SEARCHABLE, "   ");
  assert.deepEqual(all.map((d) => d.delivery_id), SEARCHABLE.map((d) => d.delivery_id));
  assert.notEqual(all, SEARCHABLE);
  assert.deepEqual(searchDeliveries(SEARCHABLE, "inexistente"), []);
});
