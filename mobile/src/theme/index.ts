/**
 * Design system do GasFlow Driver — identidade Obsidian/Energia.
 *
 * Uma única fonte de verdade para cor, tipografia, espaçamento, raio, sombra,
 * movimento e layout. Nenhuma tela deve escrever hex solto.
 *
 * Direção visual:
 * - Obsidian #101114 como fundo;
 * - superfícies discretas em camadas (card, card elevado, Grafite #24262B para
 *   controles e estados elevados);
 * - Laranja Energia #FF6B00 só para ação/destaque;
 * - Dourado Confiança #F5B52E para atenção e pendência de sincronização;
 * - Verde de sucesso para confirmações, nunca para ações primárias;
 * - Branco #F4F4F4 para texto principal (nunca #fff puro);
 * - Sora nos títulos, Inter no corpo. Os arquivos estão em
 *   `android/app/src/main/assets/fonts` (RN resolve a família pelo nome).
 *
 * A superfície é sólida e calma: sem brilho, sem vidro decorativo e sem sombra
 * pesada. Profundidade vem de luminosidade e borda de 1 dp.
 */

export const colors = {
  /** Obsidian — fundo base. */
  background: "#101114",
  /** Fundo elevado (cabeçalhos, barras, sheet). */
  backgroundSecondary: "#16181C",
  /** Card discreto — primeira camada acima do Obsidian. */
  surfaceCard: "#181A1F",
  /** Card em destaque (próxima entrega, hero). */
  surfaceCardStrong: "#1D1F25",
  /** Poço de campo/trilha — abaixo do card. */
  surfaceInset: "#0D0F12",
  /** Grafite — superfície oficial de controles e estados elevados. */
  surface: "#24262B",
  /** Grafite interativo (linha pressionada). */
  surfaceHover: "#2C2F36",
  /** Superfície muted (trilhas, chips neutros). */
  surfaceMuted: "#33363D",
  border: "rgba(244, 244, 244, 0.09)",
  borderStrong: "rgba(244, 244, 244, 0.16)",
  /** Texto principal — branco suave (#F4F4F4), nunca #fff puro. */
  foreground: "#F4F4F4",
  /** Texto secundário com contraste AA sobre o Obsidian. */
  mutedForeground: "#B0B4BE",
  /** Texto terciário (placeholders, legendas não essenciais). */
  faint: "#8E919C",
  /** Laranja Energia — ação e destaque. */
  brand: "#FF6B00",
  brandHover: "#FF8A33",
  brandSoft: "rgba(255, 107, 0, 0.14)",
  brandGlow: "rgba(255, 107, 0, 0.28)",
  /** Borda/realce laranja padronizada (evita rgba solto nas telas). */
  brandBorder: "rgba(255, 107, 0, 0.38)",
  /** Dourado Confiança — atenção, pendência de sincronização. */
  gold: "#F5B52E",
  goldSoft: "rgba(245, 181, 46, 0.13)",
  goldBorder: "rgba(245, 181, 46, 0.36)",
  success: "#34D399",
  successSoft: "rgba(52, 211, 153, 0.13)",
  successBorder: "rgba(52, 211, 153, 0.34)",
  warning: "#F5B52E",
  warningSoft: "rgba(245, 181, 46, 0.13)",
  warningBorder: "rgba(245, 181, 46, 0.36)",
  danger: "#F87171",
  dangerSoft: "rgba(248, 113, 113, 0.13)",
  dangerBorder: "rgba(248, 113, 113, 0.34)",
  info: "#60A5FA",
  infoSoft: "rgba(96, 165, 250, 0.13)",
  infoBorder: "rgba(96, 165, 250, 0.32)",
  white: "#F4F4F4",
  overlay: "rgba(10, 11, 13, 0.76)",
} as const;

/**
 * Famílias tipográficas. O nome tem de ser igual ao arquivo em
 * `android/app/src/main/assets/fonts` (sem o peso). O Android procura
 * `<família>_bold` quando o peso é ≥ 700 — por isso cada família tem dois
 * arquivos (regular e bold). Sem os arquivos no build, o Android cai na fonte
 * do sistema — a tela não quebra.
 */
export const fonts = {
  display: "Sora",
  text: "Inter",
} as const;

/**
 * Tokens de vidro mantidos para compatibilidade de imports antigos. O visual
 * atual usa superfícies sólidas; estes valores não são aplicados em cards.
 */
export const glass = {
  surface: "rgba(255, 255, 255, 0.055)",
  surfaceStrong: "rgba(255, 255, 255, 0.085)",
  surfaceSoft: "rgba(255, 255, 255, 0.035)",
  border: "rgba(255, 255, 255, 0.10)",
  borderStrong: "rgba(255, 255, 255, 0.17)",
  highlight: "rgba(255, 255, 255, 0.20)",
  fallbackSurface: "#24262B",
  shadowColor: "#000000",
} as const;

/** Grade de 4 dp. Respiros de layout usam múltiplos de 8 quando possível. */
export const spacing = {
  xxs: 2,
  xs: 4,
  sm: 8,
  md: 12,
  lg: 16,
  xl: 20,
  xxl: 24,
  xxxl: 32,
} as const;

/** Raios por nível: chip/controle curto, card, sheet e pílula. */
export const radius = {
  sm: 8,
  md: 12,
  control: 14,
  lg: 16,
  xl: 20,
  xxl: 24,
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

/** Sombras suaves — usadas só em overlays e navegação flutuante. */
export const shadows = {
  card: {
    shadowColor: glass.shadowColor,
    shadowOffset: { width: 0, height: 4 },
    shadowOpacity: 0.2,
    shadowRadius: 10,
    elevation: 1,
  },
  floating: {
    shadowColor: glass.shadowColor,
    shadowOffset: { width: 0, height: 12 },
    shadowOpacity: 0.36,
    shadowRadius: 24,
    elevation: 10,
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
  tabBarHeight: 64,
  /** Altura total reservada acima da safe area para a barra + respiro. */
  tabBarReserve: 76,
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
  /** Área de toque mínima exigida no briefing mobile (§5.3). */
  minTouchTarget: 44,
  /** Altura mínima de botão primário. */
  buttonHeight: 52,
} as const;

/**
 * Movimento. Curvas e durações iguais em todo o app:
 * toque 120–150 ms, entrada 250 ms, saída 175 ms, hero 500 ms, stagger 50 ms.
 */
export const motion = {
  /** Resposta ao toque. */
  press: 130,
  /** Entrada de conteúdo (fade/slide). */
  enter: 250,
  /** Saída de conteúdo. */
  exit: 175,
  /** Transição de destaque (hero). */
  hero: 500,
  /** Intervalo entre itens de uma lista animada. */
  stagger: 50,
  /** Aliases históricos. */
  fast: 130,
  base: 250,
  slow: 500,
  /** Escala do feedback de toque. */
  pressScale: 0.97,
} as const;

/** Curva padrão de todas as animações: cubic-bezier(0.32, 0.72, 0, 1). */
export const easing = [0.32, 0.72, 0, 1] as const;

/** Paleta de cada status de entrega (rótulo + cor de chip). */
export const statusTheme: Record<string, { label: string; fg: string; bg: string }> = {
  PENDING: { label: "Aguardando atribuição", fg: colors.gold, bg: colors.goldSoft },
  ASSIGNED: { label: "Atribuída", fg: colors.info, bg: colors.infoSoft },
  DISPATCHED: { label: "Despachada", fg: colors.info, bg: colors.infoSoft },
  EN_ROUTE: { label: "Em rota", fg: colors.brand, bg: colors.brandSoft },
  ARRIVED: { label: "No local", fg: colors.gold, bg: colors.goldSoft },
  DELIVERED: { label: "Entregue", fg: colors.success, bg: colors.successSoft },
  FAILED: { label: "Falhou", fg: colors.danger, bg: colors.dangerSoft },
  /** Cancelada é desfecho próprio, não uma falha: rótulo e cor separados. */
  CANCELLED: { label: "Cancelada", fg: colors.mutedForeground, bg: colors.surface },
  CANCELED: { label: "Cancelada", fg: colors.mutedForeground, bg: colors.surface },
};
