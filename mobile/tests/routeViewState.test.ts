/**
 * Testes dos estados de dados do dashboard (briefing mobile §5.2).
 * Regra central: "0 de 0" nunca aparece em carregamento nem em falha de rede.
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import { resolveRouteView, STALE_AFTER_MS } from "../src/logic/routeViewState.ts";

const base = {
  loading: false,
  hasSnapshot: true,
  lastFetchFailed: false,
  lastUpdatedAt: 1_000_000,
  count: 3,
  connectionMode: "lan",
};

test("routeView: primeira carga não mostra contadores", () => {
  const view = resolveRouteView({ ...base, loading: true, hasSnapshot: false, count: 0 });
  assert.equal(view.status, "loading");
  assert.equal(view.showCounters, false);
  assert.equal(view.canRetry, false);
});

test("routeView: sem snapshot e consulta falha vira erro, não 0 de 0", () => {
  const view = resolveRouteView({
    ...base,
    hasSnapshot: false,
    lastFetchFailed: true,
    lastUpdatedAt: null,
    count: 0,
  });
  assert.equal(view.status, "error");
  assert.equal(view.showCounters, false);
  assert.equal(view.canRetry, true);
});

test("routeView: offline sem snapshot orienta que a fila está salva", () => {
  const view = resolveRouteView({
    ...base,
    hasSnapshot: false,
    connectionMode: "offline",
    lastUpdatedAt: null,
    count: 0,
  });
  assert.equal(view.status, "error");
  assert.equal(view.canRetry, false);
  assert.match(view.detail ?? "", /salvas no aparelho/);
});

test("routeView: servidor respondeu vazio = aguardando atribuição", () => {
  const empty = resolveRouteView({ ...base, count: 0, now: 1_000_100 });
  assert.equal(empty.status, "empty");
  assert.equal(empty.showCounters, false);
  assert.match(empty.headline, /Sem entregas atribuídas/);
});

test("routeView: operação disponível mostra contadores e hora", () => {
  const view = resolveRouteView({ ...base, now: 1_000_100 });
  assert.equal(view.status, "ready");
  assert.equal(view.showCounters, true);
  assert.match(view.freshness ?? "", /Atualizado às/);
});

test("routeView: snapshot velho ou consulta falha mantém dado com aviso", () => {
  const old = resolveRouteView({ ...base, now: 1_000_000 + STALE_AFTER_MS + 1 });
  assert.equal(old.status, "stale");
  assert.equal(old.showCounters, true);
  assert.match(old.freshness ?? "", /Dados de/);

  const failed = resolveRouteView({ ...base, lastFetchFailed: true, now: 1_000_100 });
  assert.equal(failed.status, "stale");
  assert.equal(failed.showCounters, true);
});

test("routeView: offline com snapshot nunca finge dado atualizado", () => {
  const view = resolveRouteView({ ...base, connectionMode: "offline", now: 1_000_100 });
  assert.equal(view.status, "stale");
  assert.equal(view.canRetry, false);
  assert.equal(view.headline, "Sem conexão");
});
