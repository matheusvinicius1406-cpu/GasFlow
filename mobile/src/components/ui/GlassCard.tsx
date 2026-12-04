/**
 * GlassCard — superfície translúcida do design system (Liquid Glass).
 *
 * Composição do efeito, sem blur (que exige lib nativa):
 *   camada 1: fundo translúcido (o que dá a sensação de vidro sobre o fundo);
 *   camada 2: aresta superior iluminada (reflexo de 1 dp);
 *   camada 3: brilho lateral opcional (`accent`) para cards em destaque.
 *
 * Contraste: o texto é sempre `colors.foreground` sobre grafite translúcido,
 * que mantém leitura mesmo sem os efeitos. Em aparelho sem GPU/efeito, use
 * `solid` — a interface continua consistente.
 */

import React, { type ReactNode } from "react";
import { StyleSheet, View, type StyleProp, type ViewStyle } from "react-native";

import { colors, glass, radius, shadows, spacing } from "../../theme";

export type GlassTone = "default" | "brand" | "success" | "danger" | "info" | "muted";

interface Props {
  children: ReactNode;
  /** Padding interno padrão (spacing.lg). */
  padded?: boolean;
  tone?: GlassTone;
  /** Superfície mais presente (hero, destaque). */
  strong?: boolean;
  /** Aresta colorida de destaque. */
  accent?: boolean;
  /** Sem transparência (fallback de aparelho/uso sobre outro vidro). */
  solid?: boolean;
  style?: StyleProp<ViewStyle>;
}

const TONE_BORDER: Record<GlassTone, string> = {
  default: glass.border,
  brand: "rgba(249, 115, 22, 0.30)",
  success: "rgba(52, 211, 153, 0.26)",
  danger: "rgba(248, 113, 113, 0.28)",
  info: "rgba(96, 165, 250, 0.26)",
  muted: "rgba(255, 255, 255, 0.06)",
};

const TONE_TINT: Record<GlassTone, string | null> = {
  default: null,
  brand: "rgba(249, 115, 22, 0.05)",
  success: "rgba(52, 211, 153, 0.04)",
  danger: "rgba(248, 113, 113, 0.04)",
  info: "rgba(96, 165, 250, 0.04)",
  muted: null,
};

const TONE_ACCENT: Record<GlassTone, string> = {
  default: colors.brand,
  brand: colors.brand,
  success: colors.success,
  danger: colors.danger,
  info: colors.info,
  muted: colors.mutedForeground,
};

export default function GlassCard({
  children,
  padded = true,
  tone = "default",
  strong = false,
  accent = false,
  solid = false,
  style,
}: Props) {
  const tint = TONE_TINT[tone];

  return (
    <View
      style={[
        styles.base,
        { borderColor: TONE_BORDER[tone] },
        solid
          ? { backgroundColor: glass.fallbackSurface }
          : { backgroundColor: strong ? glass.surfaceStrong : glass.surface },
        padded && styles.padded,
        style,
      ]}
    >
      <View pointerEvents="none" style={styles.highlight} />
      {tint ? <View pointerEvents="none" style={[styles.tint, { backgroundColor: tint }]} /> : null}
      {accent ? (
        <View pointerEvents="none" style={[styles.accent, { backgroundColor: TONE_ACCENT[tone] }]} />
      ) : null}
      {children}
    </View>
  );
}

const styles = StyleSheet.create({
  base: {
    borderWidth: 1,
    borderRadius: radius.xl,
    overflow: "hidden",
    ...shadows.card,
  },
  padded: { padding: spacing.lg },
  highlight: {
    position: "absolute",
    top: 0,
    left: spacing.lg,
    right: spacing.lg,
    height: StyleSheet.hairlineWidth,
    backgroundColor: glass.highlight,
  },
  tint: { ...StyleSheet.absoluteFillObject },
  accent: {
    position: "absolute",
    left: 0,
    top: spacing.lg,
    bottom: spacing.lg,
    width: 3,
    borderTopRightRadius: 3,
    borderBottomRightRadius: 3,
  },
});
