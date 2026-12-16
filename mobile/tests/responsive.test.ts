/**
 * Responsividade — testes da matemática de layout (módulo puro).
 *
 * Cobre os breakpoints exigidos pela missão (320/360/393/412/440/600+),
 * orientação, escala de fonte e a decisão de navegação (barra x rail).
 *
 * O que NÃO é testado aqui: renderização real. Sem emulador/aparelho nesta VM,
 * nenhuma tela foi vista em pixels — ver relatório.
 */

import assert from "node:assert/strict";
import test from "node:test";

import { resolveLayout, classifyWidth, columnsFor, shouldStackActions, gridItemWidth } from "../src/theme/responsive.ts";

const PHONE_HEIGHT = 800;

function layout(width: number, height = PHONE_HEIGHT, fontScale = 1) {
  return resolveLayout({ width, height, fontScale });
}

test("classifica as larguras de referência da missão", () => {
  assert.equal(classifyWidth(320), "compact");
  assert.equal(classifyWidth(360), "phone");
  assert.equal(classifyWidth(393), "phone");
  assert.equal(classifyWidth(412), "large");
  assert.equal(classifyWidth(440), "ultrawide");
  assert.equal(classifyWidth(600), "tablet");
  assert.equal(classifyWidth(900), "tablet");
});

test("largura inválida cai em um layout utilizável (nunca quebra)", () => {
  const result = layout(Number.NaN);
  assert.equal(result.sizeClass, "phone");
  assert.ok(result.width > 0 && result.height > 0);
});

test("320 dp: 1 coluna, gutter compacto, sem sidebar", () => {
  const result = layout(320);
  assert.equal(result.columns, 1);
  assert.equal(result.gutter, 12);
  assert.equal(result.navigation, "tabs");
  assert.equal(result.sidebarInset, 0);
});

test("360/393 dp: 2 colunas e gutter de 16", () => {
  for (const width of [360, 393]) {
    const result = layout(width);
    assert.equal(result.columns, 2, `largura ${width}`);
    assert.equal(result.gutter, 16, `largura ${width}`);
  }
});

test("412/440 dp continuam em barra inferior (não viram tablet)", () => {
  for (const width of [412, 440]) {
    const result = layout(width);
    assert.equal(result.navigation, "tabs", `largura ${width}`);
    assert.equal(result.isTablet, false);
  }
});

test("larguras de aparelho reais (360, 384, 393, 411 e 430 dp) cabem em 2 colunas", () => {
  for (const width of [360, 384, 393, 411, 430]) {
    const result = layout(width, 869);
    assert.equal(result.navigation, "tabs", `largura ${width}`);
    assert.equal(result.columns, 2, `largura ${width}`);
    assert.equal(result.compact, false, `largura ${width}`);
    assert.equal(result.gutter, 16, `largura ${width}`);
    assert.ok(gridItemWidth(width - result.gutter * 2, result.columns, 0, 8) >= 150, `largura ${width}`);
  }
});

test("600+ dp: navegação lateral, 4 colunas e largura máxima de leitura", () => {
  const tablet = layout(600, 960);
  assert.equal(tablet.navigation, "rail");
  assert.equal(tablet.isTablet, true);
  assert.equal(tablet.columns, 4);
  assert.ok(tablet.sidebarInset > 0);
  assert.ok(tablet.contentMaxWidth !== null && tablet.contentMaxWidth <= 980);

  const wide = layout(1000, 1200);
  assert.equal(wide.navigation, "rail");
  assert.ok((wide.contentMaxWidth ?? 0) >= 900);
});

test("orientação horizontal é detectada e não perde o layout", () => {
  const portrait = layout(393, 851);
  const landscape = layout(851, 393);
  assert.equal(portrait.isLandscape, false);
  assert.equal(landscape.isLandscape, true);
  assert.equal(landscape.navigation, "rail");
});

test("fonte ampliada (1.3x) força modo compacto e empilha ações", () => {
  const normal = layout(360, 800, 1);
  const enlarged = layout(360, 800, 1.3);
  assert.equal(normal.compact, false);
  assert.equal(enlarged.compact, true);
  assert.ok(enlarged.density < 1);
});

test("ações só ficam lado a lado com largura suficiente", () => {
  assert.equal(shouldStackActions(320), true);
  assert.equal(shouldStackActions(360), true);
  assert.equal(shouldStackActions(393), false);
  assert.equal(shouldStackActions(600), false);
});

test("grade nunca devolve largura negativa e respeita o gutter", () => {
  // (320 - 12*2 - 8*3) / 4 = 68
  assert.equal(gridItemWidth(320, 4, 12, 8), 68);
  assert.equal(gridItemWidth(0, 2, 12, 8), 0);
  assert.equal(gridItemWidth(Number.NaN, 2, 12, 8), 0);
});

test("bottomInset reserva a barra somente no modo tabs", () => {
  assert.ok(layout(393).bottomInset > 0);
  assert.equal(layout(800, 1000).bottomInset, 0);
});

test("colunas por largura (função isolada)", () => {
  assert.equal(columnsFor(320), 1);
  assert.equal(columnsFor(360), 2);
  assert.equal(columnsFor(599), 2);
  assert.equal(columnsFor(600), 4);
});
