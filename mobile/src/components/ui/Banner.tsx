/**
 * Banner — faixa de aviso no topo da tela (offline, erro de conexão…).
 *
 * Vidro tingido com barra lateral colorida e ícone: lê bem sobre qualquer fundo
 * e não depende só da cor (há ícone + texto).
 */

import React, { type ReactNode } from "react";
import { StyleSheet, Text, View } from "react-native";

import { colors, glass, radius, spacing, typography } from "../../theme";
import Glyph from "./Glyph";

export type BannerTone = "warning" | "info" | "danger" | "success";

interface Props {
  children: ReactNode;
  tone?: BannerTone;
}

const TONE: Record<BannerTone, { fg: string; bg: string }> = {
  warning: { fg: colors.warning, bg: colors.warningSoft },
  info: { fg: colors.info, bg: colors.infoSoft },
  danger: { fg: colors.danger, bg: colors.dangerSoft },
  success: { fg: colors.success, bg: colors.successSoft },
};

export default function Banner({ children, tone = "warning" }: Props) {
  const style = TONE[tone];
  return (
    <View
      style={[styles.banner, { backgroundColor: style.bg, borderColor: style.fg }]}
      accessibilityLiveRegion="polite"
    >
      <Glyph name={tone === "danger" || tone === "warning" ? "alert" : "check"} size={16} color={style.fg} />
      <Text style={[styles.text, { color: style.fg }]}>{children}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  banner: {
    flexDirection: "row",
    alignItems: "center",
    gap: spacing.sm,
    paddingHorizontal: spacing.lg,
    paddingVertical: spacing.sm + 2,
    borderRadius: radius.md,
    borderWidth: 1,
    borderColor: glass.border,
    marginHorizontal: spacing.lg,
    marginTop: spacing.sm,
  },
  text: { flex: 1, fontSize: typography.label, fontWeight: "600", lineHeight: 18 },
});
