/**
 * ConnectionIndicator — estado da conexão (LAN / nuvem / offline).
 *
 * O rótulo nunca depende só da cor: há ponto + texto. "Conectando…" é um estado
 * real (probe inicial), não um erro.
 */

import React from "react";
import { StyleSheet, Text, View } from "react-native";

import { colors, radius, spacing, typography } from "../../theme";

export type ConnectionMode = "lan" | "cloud" | "offline" | "checking";

interface Props {
  mode: ConnectionMode;
  /** Compacto (sidebar/barra). */
  small?: boolean;
}

export const CONNECTION_INFO: Record<ConnectionMode, { label: string; fg: string; bg: string }> = {
  lan: { label: "Depósito (LAN)", fg: colors.success, bg: colors.successSoft },
  cloud: { label: "Nuvem", fg: colors.info, bg: colors.infoSoft },
  offline: { label: "Offline", fg: colors.warning, bg: colors.warningSoft },
  checking: { label: "Conectando…", fg: colors.mutedForeground, bg: "rgba(255,255,255,0.06)" },
};

export default function ConnectionIndicator({ mode, small = false }: Props) {
  const info = CONNECTION_INFO[mode] ?? CONNECTION_INFO.checking;
  return (
    <View
      style={[styles.chip, small && styles.chipSmall, { backgroundColor: info.bg, borderColor: `${info.fg}55` }]}
      accessible
      accessibilityLabel={`Conexão: ${info.label}`}
    >
      <View style={[styles.dot, { backgroundColor: info.fg }]} />
      <Text
        style={[styles.label, small && styles.labelSmall, { color: info.fg }]}
        numberOfLines={1}
        allowFontScaling
        maxFontSizeMultiplier={1.3}
      >
        {info.label}
      </Text>
    </View>
  );
}

const styles = StyleSheet.create({
  chip: {
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
    borderWidth: 1,
    borderRadius: radius.full,
    paddingHorizontal: spacing.md,
    paddingVertical: 5,
    alignSelf: "flex-start",
  },
  chipSmall: { paddingHorizontal: spacing.sm + 2, paddingVertical: 3 },
  dot: { width: 6, height: 6, borderRadius: 3 },
  label: { fontSize: typography.caption, fontWeight: "700" },
  labelSmall: { fontSize: typography.micro },
});
