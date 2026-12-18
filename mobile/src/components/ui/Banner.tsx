/**
 * Banner — faixa de aviso no topo da tela (offline, erro de conexão…).
 *
 * Vidro tingido com barra lateral colorida e ícone: lê bem sobre qualquer fundo
 * e não depende só da cor (há ícone + texto).
 */

import React, { type ReactNode } from "react";
import { StyleSheet, Text, View } from "react-native";

import { colors, radius, spacing, typography } from "../../theme";
import Glyph from "./Glyph";

export type BannerTone = "warning" | "info" | "danger" | "success";

interface Props {
  children: ReactNode;
  tone?: BannerTone;
}

const TONE: Record<BannerTone, { fg: string; bg: string; border: string }> = {
  warning: { fg: colors.warning, bg: colors.warningSoft, border: colors.warningBorder },
  info: { fg: colors.info, bg: colors.infoSoft, border: colors.infoBorder },
  danger: { fg: colors.danger, bg: colors.dangerSoft, border: colors.dangerBorder },
  success: { fg: colors.success, bg: colors.successSoft, border: colors.successBorder },
};

export default function Banner({ children, tone = "warning" }: Props) {
  const style = TONE[tone];
  return (
    <View
      style={[styles.banner, { backgroundColor: style.bg, borderColor: style.border }]}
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
    borderRadius: radius.control,
    borderWidth: 1,
    marginHorizontal: spacing.lg,
    marginTop: spacing.sm,
  },
  text: { flex: 1, fontSize: typography.label, fontWeight: "600", lineHeight: 18 },
});
