/**
 * Button — botão do design system (Liquid Glass).
 *
 * Variantes:
 *   primary  · laranja GasFlow com brilho suave (ação principal, uma por tela);
 *   success  · confirmação de entrega;
 *   glass    · superfície translúcida (ação secundária “de vidro”);
 *   secondary· contorno discreto (ações neutras lado a lado);
 *   ghost    · sem fundo (terciária/links);
 *   danger   · reportar problema.
 *
 * Acessibilidade: área de toque mínima de 48 dp, `loading` bloqueia toque
 * duplicado, `accessibilityState.busy` anunciado e rótulo explícito.
 */

import React from "react";
import { ActivityIndicator, StyleSheet, Text, type StyleProp, type ViewStyle } from "react-native";

import { colors, fonts, glass, layout, radius, shadows, spacing, typography } from "../../theme";
import PressableScale from "./PressableScale";

export type ButtonVariant = "primary" | "secondary" | "ghost" | "danger" | "success" | "glass";

interface Props {
  title: string;
  onPress: () => void;
  variant?: ButtonVariant;
  loading?: boolean;
  disabled?: boolean;
  fullWidth?: boolean;
  testID?: string;
  accessibilityLabel?: string;
  style?: StyleProp<ViewStyle>;
  /** Compacto (linhas de card) sem perder a área de toque. */
  size?: "md" | "sm";
}

const TONE: Record<
  ButtonVariant,
  { fg: string; bg: string; pressed: string; border: string; glow?: string }
> = {
  primary: {
    fg: "#140A00",
    bg: colors.brand,
    pressed: colors.brandHover,
    border: "rgba(255, 255, 255, 0.18)",
    glow: colors.brandGlow,
  },
  success: {
    fg: "#04160e",
    bg: colors.success,
    pressed: "#2bbd88",
    border: "rgba(255, 255, 255, 0.18)",
    glow: "rgba(52, 211, 153, 0.30)",
  },
  glass: {
    fg: colors.foreground,
    bg: glass.surfaceStrong,
    pressed: "rgba(255, 255, 255, 0.14)",
    border: glass.borderStrong,
  },
  secondary: {
    fg: colors.foreground,
    bg: "transparent",
    pressed: "rgba(255, 255, 255, 0.06)",
    border: glass.border,
  },
  ghost: {
    fg: colors.mutedForeground,
    bg: "transparent",
    pressed: "rgba(255, 255, 255, 0.05)",
    border: "transparent",
  },
  danger: {
    fg: colors.danger,
    bg: colors.dangerSoft,
    pressed: "rgba(248, 113, 113, 0.24)",
    border: "rgba(248, 113, 113, 0.34)",
  },
};

export default function Button({
  title,
  onPress,
  variant = "primary",
  loading = false,
  disabled = false,
  fullWidth = true,
  testID,
  accessibilityLabel,
  style,
  size = "md",
}: Props) {
  const tone = TONE[variant];
  const inactive = disabled || loading;

  return (
    <PressableScale
      onPress={() => {
        if (!inactive) onPress();
      }}
      disabled={inactive}
      testID={testID}
      accessibilityLabel={accessibilityLabel ?? title}
      accessibilityState={{ disabled: inactive, busy: loading }}
      style={[
        styles.base,
        size === "sm" && styles.baseSm,
        tone.glow ? shadows.card : null,
        {
          backgroundColor: tone.bg,
          borderColor: tone.border,
        },
        fullWidth ? styles.fullWidth : styles.hug,
        inactive && styles.inactive,
        style,
      ]}
    >
      {loading ? (
        <ActivityIndicator size="small" color={tone.fg} />
      ) : (
        <Text
          style={[styles.label, size === "sm" && styles.labelSm, { color: tone.fg }]}
          numberOfLines={1}
          allowFontScaling
        >
          {title}
        </Text>
      )}
    </PressableScale>
  );
}

const styles = StyleSheet.create({
  base: {
    minHeight: layout.buttonHeight,
    borderWidth: 1,
    borderRadius: radius.lg,
    paddingHorizontal: spacing.xl,
    paddingVertical: spacing.md,
    alignItems: "center",
    justifyContent: "center",
    flexDirection: "row",
  },
  baseSm: {
    minHeight: layout.hitTarget,
    paddingHorizontal: spacing.lg,
    paddingVertical: spacing.sm,
    borderRadius: radius.md,
  },
  fullWidth: { alignSelf: "stretch" },
  hug: { alignSelf: "flex-start" },
  inactive: { opacity: 0.5 },
  label: {
    fontFamily: fonts.display,
    fontSize: typography.body,
    fontWeight: "700",
    letterSpacing: 0.1,
  },
  labelSm: { fontFamily: fonts.display, fontSize: typography.bodySm, fontWeight: "700" },
});
