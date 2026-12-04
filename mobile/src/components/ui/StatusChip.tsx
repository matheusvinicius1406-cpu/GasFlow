/**
 * StatusChip — status da entrega como "selo" de vidro colorido.
 *
 * O status é indicado por cor E por texto (não depende só de cor — acessível a
 * daltonismo e a leitores de tela).
 */

import React from "react";
import { StyleSheet, Text, View } from "react-native";

import { colors, radius, spacing, statusTheme, typography } from "../../theme";

interface Props {
  status: string;
  /** Ponto colorido à esquerda do rótulo. */
  dot?: boolean;
  /** Tamanho reduzido (linhas de lista compactas). */
  small?: boolean;
}

export default function StatusChip({ status, dot = true, small = false }: Props) {
  const theme = statusTheme[status] ?? {
    label: status,
    fg: colors.mutedForeground,
    bg: "rgba(255, 255, 255, 0.06)",
  };

  return (
    <View
      style={[styles.chip, small && styles.chipSmall, { backgroundColor: theme.bg }]}
      accessible
      accessibilityLabel={`Status: ${theme.label}`}
    >
      {dot ? <View style={[styles.dot, { backgroundColor: theme.fg }]} /> : null}
      <Text
        style={[styles.label, small && styles.labelSmall, { color: theme.fg }]}
        numberOfLines={1}
        allowFontScaling
      >
        {theme.label}
      </Text>
    </View>
  );
}

const styles = StyleSheet.create({
  chip: {
    flexDirection: "row",
    alignItems: "center",
    alignSelf: "flex-start",
    borderRadius: radius.full,
    paddingHorizontal: spacing.md,
    paddingVertical: 5,
    gap: 6,
    borderWidth: 1,
    borderColor: "rgba(255, 255, 255, 0.07)",
  },
  chipSmall: { paddingHorizontal: spacing.sm + 2, paddingVertical: 3 },
  dot: { width: 6, height: 6, borderRadius: 3 },
  label: { fontSize: typography.caption, fontWeight: "700", letterSpacing: 0.2 },
  labelSmall: { fontSize: typography.micro },
});
