/**
 * Design system do GasFlow Driver PRO — "Liquid Glass".
 *
 * Uma única fonte de verdade para cor, tipografia, espaçamento, raio, sombra,
 * vidro, movimento e layout. Nenhuma tela deve escrever hex solto.
 *
 * Regras da direção visual:
 * - fundo preto azulado com profundidade (camadas, não gradiente pesado);
 * - superfícies translúcidas com borda clara discreta (glassmorphism);
 * - contraste sempre suficiente para leitura em luz do sol;
 * - efeitos são opcionais: quem não tem blur/GPU recebe a versão sólida
 *   (`glass.fallbackSurface`), e a interface continua bonita.
 */

export const colors = {
  /** Fundo profundo (quase preto, azulado). */
  background: "#06070b",
  /** Fundo elevado (headers, sheet). */
  backgroundSecondary: "#0b0d14",
  /** Grafite: superfície de card sólida (fallback do vidro). */
  surface: "#12151d",
  /** Grafite interativo (linha pressionada). */
  surfaceHover: "#191d28",
  /** Superfície muted (trilhas, chips neutros). */
  surfaceMuted: "#242936",
  border: "rgba(255, 255, 255, 0.08)",
  borderStrong: "rgba(255, 255, 255, 0.14)",
  /** Texto principal — branco suave, nunca #fff puro. */
  foreground: "#f6f7fb",
  /** Texto secundário com contraste AA sobre o fundo escuro. */
  mutedForeground: "#a2abbb",
  brand: "#f97316",
  brandHover: "#fb8f3d",
  brandSoft: "rgba(249, 115, 22, 0.16)",
  brandGlow: "rgba(249, 115, 22, 0.28)",
  secondary: "#8b5cf6",
  success: "#34d399",
  successSoft: "rgba(52, 211, 153, 0.14)",
  warning: "#fbbf24",
  warningSoft: "rgba(251, 191, 36, 0.14)",
  danger: "#f87171",
  dangerSoft: "rgba(248, 113, 113, 0.14)",
  info: "#60a5fa",
  infoSoft: "rgba(96, 165, 250, 0.14)",
  white: "#ffffff",
  overlay: "rgba(3, 4, 8, 0.66)",
} as const;

/**
 * Tokens do vidro. `surface` é aplicado sobre o fundo com camadas; `border` e
 * `highlight` criam a aresta iluminada típica do Liquid Glass.
 */
export const glass = {
  /** Superfície translúcida padrão. */
  surface: "rgba(255, 255, 255, 0.055)",
  /** Superfície mais presente (hero, barra de navegação). */
  surfaceStrong: "rgba(255, 255, 255, 0.085)",
  /** Superfície sutil (linhas, chips). */
  surfaceSoft: "rgba(255, 255, 255, 0.035)",
  border: "rgba(255, 255, 255, 0.10)",
  borderStrong: "rgba(255, 255, 255, 0.17)",
  /** Linha interna superior que simula o reflexo. */
  highlight: "rgba(255, 255, 255, 0.20)",
  /** Base sólida usada quando o efeito translúcido não é suportado. */
  fallbackSurface: "#12151d",
  /** Sombra de elevação (leve — vidro não tem sombra dura). */
  shadowColor: "#000000",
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
  lg: 16,
  xl: 22,
  xxl: 28,
  full: 999,
} as const;

export const typography = {
  display: 32,
  h1: 26,
  h2: 21,
  h3: 17,
  body: 15,
  bodySm: 14,
  label: 13,
  caption: 12,
  micro: 11,
} as const;

/** Sombras suaves (nada de elevação pesada sobre o vidro). */
export const shadows = {
  card: {
    shadowColor: glass.shadowColor,
    shadowOffset: { width: 0, height: 6 },
    shadowOpacity: 0.28,
    shadowRadius: 14,
    elevation: 2,
  },
  floating: {
    shadowColor: glass.shadowColor,
    shadowOffset: { width: 0, height: 14 },
    shadowOpacity: 0.42,
    shadowRadius: 28,
    elevation: 12,
  },
} as const;

/** Breakpoints de largura lógica (dp) usados pelo layout responsivo. */
export const breakpoints = {
  compact: 320,
  phone: 360,
  large: 400,
  ultrawide: 440,
  tablet: 600,
  wide: 840,
} as const;

/** Dimensões de layout compartilhadas (dp). */
export const layout = {
  /** Altura da barra inferior (sem a safe area). */
  tabBarHeight: 62,
  /** Largura da sidebar recolhida (rail de ícones). */
  sidebarRail: 84,
  /** Largura da sidebar expandida. */
  sidebarExpanded: 252,
  /** Largura máxima de leitura em telas grandes. */
  contentMaxWidth: 720,
  /** Largura máxima em tablet (2 colunas). */
  contentMaxWidthWide: 980,
  /** Área de toque mínima (Material/Android). */
  hitTarget: 48,
  /** Altura mínima de botão primário. */
  buttonHeight: 52,
} as const;

/** Durações de animação (ms) — curtas, para não pesar em aparelho de entrada. */
export const motion = {
  fast: 110,
  base: 180,
  slow: 280,
  /** Paralaxe/escala do feedback de toque. */
  pressScale: 0.97,
} as const;

/** Paleta de cada status de entrega (rótulo + cor de chip). */
export const statusTheme: Record<string, { label: string; fg: string; bg: string }> = {
  PENDING: { label: "Pendente", fg: colors.mutedForeground, bg: "rgba(255,255,255,0.06)" },
  ASSIGNED: { label: "Atribuída", fg: colors.info, bg: colors.infoSoft },
  DISPATCHED: { label: "Despachada", fg: colors.info, bg: colors.infoSoft },
  EN_ROUTE: { label: "Em rota", fg: colors.brand, bg: colors.brandSoft },
  ARRIVED: { label: "No local", fg: colors.warning, bg: colors.warningSoft },
  DELIVERED: { label: "Entregue", fg: colors.success, bg: colors.successSoft },
  FAILED: { label: "Falhou", fg: colors.danger, bg: colors.dangerSoft },
  /** Cancelada é desfecho próprio, não uma falha: rótulo e cor separados. */
  CANCELLED: { label: "Cancelada", fg: colors.mutedForeground, bg: "rgba(255,255,255,0.05)" },
  CANCELED: { label: "Cancelada", fg: colors.mutedForeground, bg: "rgba(255,255,255,0.05)" },
};
