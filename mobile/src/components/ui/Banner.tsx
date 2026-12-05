/**
 * Banner — faixa de aviso no topo da tela (offline, erro de conexão).
 * Fica dentro do fluxo da tela (não é overlay) e some quando o estado volta.
 */

import React, { type ReactNode } from "react";
import { StyleSheet, Text, View } from "react-native";

import { colors, radius, spacing, typography } from "../../theme";

export type BannerTone = "warning" | "info" | "danger" | "success";

interface Props {
  children: ReactNode;
  tone?: BannerTone;
}

const TONE: Record<BannerTone, { fg: string; bg: string; border: string; glyph: string }> = {
  warning: { fg: colors.warning, bg: colors.warningSoft, border: "rgba(245, 179, 1, 0.32)", glyph: "!" },
  info: { fg: colors.info, bg: colors.infoSoft, border: "rgba(76, 141, 255, 0.32)", glyph: "i" },
  danger: { fg: colors.danger, bg: colors.dangerSoft, border: "rgba(255, 90, 95, 0.32)", glyph: "!" },
  success: { fg: colors.success, bg: colors.successSoft, border: "rgba(46, 213, 115, 0.32)", glyph: "✓" },
};

export default function Banner({ children, tone = "warning" }: Props) {
  const style = TONE[tone];
  return (
    <View style={[styles.banner, { backgroundColor: style.bg, borderColor: style.border }]}>
      <View style={[styles.glyphCircle, { borderColor: style.fg }]}>
        <Text style={[styles.glyph, { color: style.fg }]}>{style.glyph}</Text>
      </View>
      <Text style={[styles.text, { color: style.fg }]}>{children}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  banner: {
    flexDirection: "row",
    alignItems: "center",
    gap: spacing.sm,
    marginHorizontal: spacing.lg,
    marginTop: spacing.sm,
    paddingHorizontal: spacing.md,
    paddingVertical: spacing.sm,
    borderWidth: 1,
    borderRadius: radius.md,
  },
  glyphCircle: {
    width: 18,
    height: 18,
    borderRadius: 9,
    borderWidth: 1,
    alignItems: "center",
    justifyContent: "center",
  },
  glyph: { fontSize: 11, fontWeight: "900", lineHeight: 14 },
  text: { flex: 1, fontSize: typography.caption, fontWeight: "700", lineHeight: 16 },
});
