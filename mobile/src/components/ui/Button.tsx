/**
 * Button — botão do design system.
 *
 * Variantes:
 *   primary  · laranja GasFlow, texto escuro (ação principal, uma por tela);
 *   success  · confirmação de entrega;
 *   glass    · superfície elevada (ação secundária de destaque);
 *   secondary· contorno discreto (ações neutras lado a lado);
 *   ghost    · sem fundo (terciária/links);
 *   danger   · reportar problema.
 *
 * Acessibilidade: área de toque mínima de 44–52 dp, `loading` bloqueia toque
 * duplicado, `accessibilityState.busy` anunciado, rótulo explícito e ícone
 * opcional da mesma família (`Glyph`).
 */

import React from "react";
import { ActivityIndicator, StyleSheet, Text, type StyleProp, type ViewStyle } from "react-native";

import { colors, fonts, layout, radius, spacing, typography } from "../../theme";
import Glyph, { type GlyphName } from "./Glyph";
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
  /** Ícone da família Glyph, exibido antes do rótulo. */
  icon?: GlyphName;
}

const TONE: Record<ButtonVariant, { fg: string; bg: string; border: string }> = {
  primary: {
    fg: colors.background,
    bg: colors.brand,
    border: colors.brand,
  },
  success: {
    fg: colors.background,
    bg: colors.success,
    border: colors.success,
  },
  glass: {
    fg: colors.foreground,
    bg: colors.surfaceCardStrong,
    border: colors.borderStrong,
  },
  secondary: {
    fg: colors.foreground,
    bg: "transparent",
    border: colors.borderStrong,
  },
  ghost: {
    fg: colors.mutedForeground,
    bg: "transparent",
    border: "transparent",
  },
  danger: {
    fg: colors.danger,
    bg: colors.dangerSoft,
    border: colors.dangerBorder,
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
  icon,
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
        <>
          {icon ? <Glyph name={icon} size={size === "sm" ? 17 : 19} color={tone.fg} /> : null}
          <Text
            style={[styles.label, size === "sm" && styles.labelSm, { color: tone.fg }]}
            numberOfLines={2}
            allowFontScaling
            maxFontSizeMultiplier={1.25}
          >
            {title}
          </Text>
        </>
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
    gap: spacing.sm,
  },
  baseSm: {
    minHeight: layout.minTouchTarget,
    paddingHorizontal: spacing.lg,
    paddingVertical: spacing.sm,
    borderRadius: radius.control,
  },
  fullWidth: { alignSelf: "stretch" },
  hug: { alignSelf: "flex-start" },
  inactive: { opacity: 0.48 },
  label: {
    fontFamily: fonts.display,
    fontSize: typography.body,
    fontWeight: "700",
    letterSpacing: 0,
    textAlign: "center",
    flexShrink: 1,
  },
  labelSm: { fontFamily: fonts.display, fontSize: typography.bodySm, fontWeight: "700" },
});
