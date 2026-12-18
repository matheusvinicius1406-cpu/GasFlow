/**
 * GlassCard — superfície de card do design system.
 *
 * O nome foi mantido por compatibilidade com as telas e testes existentes, mas
 * o visual atual é uma superfície sólida e discreta: fundo `surfaceCard`,
 * borda de 1 dp e, quando pedido, faixa lateral semântica. Sem brilho, sem
 * vidro decorativo e sem sombra pesada.
 *
 * `tone` comunica significado (marca, sucesso, atenção, perigo, informação);
 * nunca é usado como decoração.
 */

import React, { type ReactNode } from "react";
import { StyleSheet, View, type StyleProp, type ViewStyle } from "react-native";

import { colors, radius, spacing } from "../../theme";

export type GlassTone = "default" | "brand" | "success" | "danger" | "info" | "muted" | "warning";

interface Props {
  children: ReactNode;
  /** Padding interno padrão (spacing.lg). */
  padded?: boolean;
  tone?: GlassTone;
  /** Superfície mais presente (hero, destaque). */
  strong?: boolean;
  /** Aresta colorida de destaque. */
  accent?: boolean;
  /** Compatibilidade: superfície sempre sólida neste design. */
  solid?: boolean;
  style?: StyleProp<ViewStyle>;
}

const TONE_BORDER: Record<GlassTone, string> = {
  default: colors.border,
  brand: colors.brandBorder,
  success: colors.successBorder,
  danger: colors.dangerBorder,
  info: colors.infoBorder,
  warning: colors.warningBorder,
  muted: colors.border,
};

/** Tinta mínima apenas no card de destaque; demais tons ficam limpos. */
const TONE_TINT: Record<GlassTone, string | null> = {
  default: null,
  brand: colors.brandSoft,
  success: null,
  danger: null,
  info: null,
  warning: null,
  muted: null,
};

const TONE_ACCENT: Record<GlassTone, string> = {
  default: colors.brand,
  brand: colors.brand,
  success: colors.success,
  danger: colors.danger,
  info: colors.info,
  warning: colors.gold,
  muted: colors.mutedForeground,
};

export default function GlassCard({
  children,
  padded = true,
  tone = "default",
  strong = false,
  accent = false,
  style,
}: Props) {
  const tint = TONE_TINT[tone];

  return (
    <View
      style={[
        styles.base,
        { borderColor: TONE_BORDER[tone] },
        { backgroundColor: strong ? colors.surfaceCardStrong : colors.surfaceCard },
        padded && styles.padded,
        style,
      ]}
    >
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
  },
  padded: { padding: spacing.lg },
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
