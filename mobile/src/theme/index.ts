/**
 * Design system do app do entregador.
 *
 * Direção visual: dark premium (grafite/preto) com laranja como única cor de
 * ação. Tokens espelham a marca do web, mas com superfícies mais profundas e
 * tipografia mais assertiva para uso em rua (sol, luvas, pressa).
 *
 * Regra: telas importam daqui — nunca hex solto em StyleSheet.
 */

export const colors = {
  /** Fundo das telas (page). */
  background: "#08080A",
  /** Fundo secundário (header/hero). */
  backgroundSecondary: "#0D0D11",
  /** Superfície de card. */
  surface: "#15151A",
  /** Superfície elevada (modal, card em destaque). */
  surfaceRaised: "#1B1B21",
  /** Superfície em repouso interativo (row pressionada). */
  surfaceHover: "#22222A",
  /** Superfície muted (chips, trilhas de progresso). */
  surfaceMuted: "#26262F",
  border: "#26262E",
  borderStrong: "#3A3A46",
  /** Linha quase invisível para separar blocos densos. */
  hairline: "rgba(255, 255, 255, 0.06)",
  foreground: "#FAFAFA",
  /** Texto de apoio mais suave que mutedForeground. */
  textSubtle: "#8A8A96",
  mutedForeground: "#A6A6B2",
  brand: "#FF6B1A",
  brandHover: "#E85A0C",
  /** Texto escuro sobre o laranja (contraste AA). */
  brandContrast: "#140A03",
  brandSoft: "rgba(255, 107, 26, 0.14)",
  brandGlow: "rgba(255, 107, 26, 0.22)",
  secondary: "#7C3AED",
  success: "#2ED573",
  successSoft: "rgba(46, 213, 115, 0.14)",
  warning: "#F5B301",
  warningSoft: "rgba(245, 179, 1, 0.14)",
  danger: "#FF5A5F",
  dangerSoft: "rgba(255, 90, 95, 0.14)",
  info: "#4C8DFF",
  infoSoft: "rgba(76, 141, 255, 0.14)",
  white: "#FFFFFF",
  /** Scrim dos overlays. */
  overlay: "rgba(0, 0, 0, 0.66)",
} as const;

export const spacing = {
  xs: 4,
  sm: 8,
  md: 12,
  lg: 16,
  xl: 20,
  xxl: 24,
  xxxl: 32,
} as const;

export const radius = {
  sm: 8,
  md: 12,
  lg: 14,
  xl: 18,
  xxl: 24,
  full: 999,
} as const;

export const typography = {
  display: 34,
  h1: 26,
  h2: 21,
  h3: 17,
  body: 15,
  bodySm: 14,
  label: 13,
  caption: 12,
  /** Números grandes (km, contadores). */
  numeric: 40,
} as const;

/** Sombras Android/iOS no padrão do tema (elevação sutil sobre o card). */
export const shadows = {
  card: {
    shadowColor: "#000000",
    shadowOffset: { width: 0, height: 2 },
    shadowOpacity: 0.35,
    shadowRadius: 6,
    elevation: 3,
  },
  floating: {
    shadowColor: "#000000",
    shadowOffset: { width: 0, height: 10 },
    shadowOpacity: 0.45,
    shadowRadius: 18,
    elevation: 12,
  },
  brand: {
    shadowColor: colors.brand,
    shadowOffset: { width: 0, height: 6 },
    shadowOpacity: 0.3,
    shadowRadius: 12,
    elevation: 6,
  },
} as const;

/** Paleta de cada status de entrega (rótulo + cor de chip). */
export const statusTheme: Record<string, { label: string; fg: string; bg: string }> = {
  PENDING: { label: "Pendente", fg: colors.mutedForeground, bg: colors.surfaceMuted },
  ASSIGNED: { label: "Atribuída", fg: colors.info, bg: colors.infoSoft },
  DISPATCHED: { label: "Despachada", fg: colors.info, bg: colors.infoSoft },
  EN_ROUTE: { label: "Em rota", fg: colors.brand, bg: colors.brandSoft },
  ARRIVED: { label: "No local", fg: colors.warning, bg: colors.warningSoft },
  DELIVERED: { label: "Entregue", fg: colors.success, bg: colors.successSoft },
  FAILED: { label: "Falhou", fg: colors.danger, bg: colors.dangerSoft },
};
