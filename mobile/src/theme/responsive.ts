/**
 * responsive — matemática de layout do app (módulo PURO).
 *
 * Nada aqui importa React Native: é o que permite testar breakpoints,
 * orientação e escala de fonte em `node --test`, sem emulador. O hook que lê a
 * janela de verdade vive em `src/hooks/useResponsive.ts`.
 *
 * Princípios:
 * - largura LÓGICA (dp), nunca pixel físico;
 * - escala de fonte do sistema entra no cálculo (não só o DPI);
 * - o layout nunca assume um aparelho específico (Galaxy S10 inclusive).
 */

// Extensão explícita: este módulo também roda em `node --test` (type stripping),
// onde imports sem extensão não resolvem.
import { breakpoints, layout } from "./index.ts";

export type SizeClass = "compact" | "phone" | "large" | "ultrawide" | "tablet";
export type NavigationMode = "tabs" | "rail";

export interface LayoutInput {
  width: number;
  height: number;
  /** Escala de fonte do sistema (PixelRatio.getFontScale()). */
  fontScale?: number;
}

export interface ResponsiveLayout {
  width: number;
  height: number;
  fontScale: number;
  sizeClass: SizeClass;
  /** Tablet: navegação lateral em vez de barra inferior. */
  isTablet: boolean;
  isLandscape: boolean;
  /** Espaçamento lateral das telas (dp). */
  gutter: number;
  /** Colunas para grades (métricas, cards). */
  columns: number;
  /** Largura máxima de leitura, ou null para ocupar tudo. */
  contentMaxWidth: number | null;
  /** Navegação: barra inferior (tela estreita) ou rail lateral. */
  navigation: NavigationMode;
  /** Padding esquerdo quando existe rail lateral. */
  sidebarInset: number;
  /** Tela estreita ou fonte muito ampliada: empilhar tudo. */
  compact: boolean;
  /** Fator aplicado a elementos gráficos (não a fontes). */
  density: number;
  /** Altura reservada no fim do conteúdo (barra inferior + respiro). */
  bottomInset: number;
}

const PHONE_GUTTER = 16;
const COMPACT_GUTTER = 12;
const TABLET_GUTTER = 24;

/** Classifica a largura lógica em uma categoria de tela. */
export function classifyWidth(width: number): SizeClass {
  if (!Number.isFinite(width) || width <= 0) return "compact";
  if (width >= breakpoints.tablet) return "tablet";
  if (width >= breakpoints.ultrawide) return "ultrawide";
  if (width >= breakpoints.large) return "large";
  if (width >= breakpoints.phone) return "phone";
  return "compact";
}

export function gutterFor(sizeClass: SizeClass): number {
  if (sizeClass === "compact") return COMPACT_GUTTER;
  if (sizeClass === "tablet") return TABLET_GUTTER;
  return PHONE_GUTTER;
}

/**
 * Colunas de grade. Métricas curtas ficam legíveis em 2 colunas a partir de
 * 360 dp; em tablet cabem 4 sem apertar.
 */
export function columnsFor(width: number): number {
  if (!Number.isFinite(width) || width <= 0) return 1;
  if (width >= breakpoints.tablet) return 4;
  if (width >= breakpoints.phone) return 2;
  return 1;
}

/**
 * Resolve o layout completo. Função pura e determinística: é a base dos testes
 * de responsividade da missão.
 */
export function resolveLayout({ width, height, fontScale = 1 }: LayoutInput): ResponsiveLayout {
  const safeWidth = Number.isFinite(width) && width > 0 ? width : breakpoints.phone;
  const safeHeight = Number.isFinite(height) && height > 0 ? height : 640;
  const safeScale = Number.isFinite(fontScale) && fontScale > 0 ? fontScale : 1;

  const sizeClass = classifyWidth(safeWidth);
  const isTablet = safeWidth >= breakpoints.tablet;
  const isLandscape = safeWidth > safeHeight;
  const navigation: NavigationMode = isTablet ? "rail" : "tabs";

  // Fonte ampliada rouba largura útil: a partir de 1,3x tratamos como compacto
  // para empilhar ações em vez de espremer texto.
  const compact = safeWidth < breakpoints.phone || safeScale >= 1.3;

  const contentMaxWidth = isTablet
    ? safeWidth >= breakpoints.wide
      ? layout.contentMaxWidthWide
      : layout.contentMaxWidth
    : null;

  return {
    width: safeWidth,
    height: safeHeight,
    fontScale: safeScale,
    sizeClass,
    isTablet,
    isLandscape,
    gutter: gutterFor(sizeClass),
    columns: columnsFor(safeWidth),
    contentMaxWidth,
    navigation,
    sidebarInset: navigation === "rail" ? layout.sidebarRail : 0,
    compact,
    density: compact ? 0.94 : 1,
    bottomInset: navigation === "tabs" ? layout.tabBarHeight : 0,
  };
}

/** Ações lado a lado só quando há largura; abaixo disso empilham. */
export function shouldStackActions(width: number): boolean {
  return !Number.isFinite(width) || width < 380;
}

/** Largura utilizável de um card/métrica dentro da grade. */
export function gridItemWidth(
  containerWidth: number,
  columns: number,
  gutter: number,
  gap: number = 12,
): number {
  if (!Number.isFinite(containerWidth) || containerWidth <= 0) return 0;
  const safeColumns = Math.max(1, Math.floor(columns));
  const inner = containerWidth - gutter * 2 - gap * (safeColumns - 1);
  return Math.max(0, Math.floor(inner / safeColumns));
}
