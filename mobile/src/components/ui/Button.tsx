/**
 * Button — botão do design system.
 *
 * `primary` é a única ação combustível da tela: laranja sólido, texto escuro
 * e uma sombra quente discreta. Os demais níveis são contorno/superfície.
 * O toque tem micro-feedback de escala (barato, roda na thread nativa).
 */

import React, { useRef } from "react";
import {
  ActivityIndicator,
  Animated,
  Pressable,
  StyleSheet,
  Text,
  type ViewStyle,
} from "react-native";

import { colors, radius, spacing, typography, shadows } from "../../theme";

export type ButtonVariant = "primary" | "secondary" | "ghost" | "danger" | "success";

interface Props {
  title: string;
  onPress: () => void;
  variant?: ButtonVariant;
  loading?: boolean;
  disabled?: boolean;
  fullWidth?: boolean;
  testID?: string;
  accessibilityLabel?: string;
  style?: ViewStyle;
  compact?: boolean;
}

const TONE: Record<ButtonVariant, { fg: string; bg: string; pressed: string; border: string }> = {
  primary: { fg: colors.brandContrast, bg: colors.brand, pressed: colors.brandHover, border: colors.brand },
  success: { fg: colors.background, bg: colors.success, pressed: "#26B962", border: colors.success },
  secondary: { fg: colors.foreground, bg: colors.surfaceRaised, pressed: colors.surfaceHover, border: colors.borderStrong },
  ghost: { fg: colors.mutedForeground, bg: "transparent", pressed: colors.surfaceMuted, border: "transparent" },
  danger: { fg: colors.danger, bg: colors.dangerSoft, pressed: "rgba(255, 90, 95, 0.24)", border: "rgba(255, 90, 95, 0.55)" },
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
  compact = false,
}: Props) {
  const scale = useRef(new Animated.Value(1)).current;
  const tone = TONE[variant];
  const inactive = disabled || loading;

  const animate = (toValue: number) => {
    Animated.spring(scale, {
      toValue,
      useNativeDriver: true,
      friction: 8,
      tension: 220,
    }).start();
  };

  return (
    <Animated.View
      style={[
        fullWidth ? styles.fullWidth : styles.hug,
        { transform: [{ scale }] },
        style,
      ]}
    >
      <Pressable
        accessibilityRole="button"
        accessibilityLabel={accessibilityLabel ?? title}
        accessibilityState={{ disabled: inactive, busy: loading }}
        disabled={inactive}
        onPress={onPress}
        onPressIn={() => animate(0.97)}
        onPressOut={() => animate(1)}
        testID={testID}
        style={[
          styles.base,
          compact ? styles.compact : null,
          variant === "primary" || variant === "success" ? shadows.brand : null,
          { backgroundColor: tone.bg, borderColor: tone.border },
          inactive && styles.inactive,
        ]}
      >
        {loading ? (
          <ActivityIndicator size="small" color={tone.fg} />
        ) : (
          <Text style={[styles.label, compact ? styles.labelCompact : null, { color: tone.fg }]} numberOfLines={1}>
            {title}
          </Text>
        )}
      </Pressable>
    </Animated.View>
  );
}

const styles = StyleSheet.create({
  base: {
    minHeight: 52,
    borderWidth: 1,
    borderRadius: radius.lg,
    paddingHorizontal: spacing.xl,
    paddingVertical: spacing.md,
    alignItems: "center",
    justifyContent: "center",
    flexDirection: "row",
  },
  compact: { minHeight: 42, paddingVertical: spacing.sm, paddingHorizontal: spacing.lg },
  fullWidth: { alignSelf: "stretch" },
  hug: { alignSelf: "auto" },
  inactive: { opacity: 0.45 },
  label: { fontSize: typography.body, fontWeight: "800", letterSpacing: 0.2 },
  labelCompact: { fontSize: typography.label },
});
