/**
 * Divider — separador hairline do tema (com rótulo opcional).
 */

import React from "react";
import { StyleSheet, Text, View } from "react-native";

import { colors, spacing, typography } from "../../theme";

interface Props {
  label?: string;
  /** Espaçamento vertical aplicado ao redor. */
  spaced?: boolean;
}

export default function Divider({ label, spaced = true }: Props) {
  if (!label) {
    return <View style={[styles.line, spaced && styles.spaced]} />;
  }
  return (
    <View style={[styles.row, spaced && styles.spaced]}>
      <View style={styles.line} />
      <Text style={styles.label}>{label}</Text>
      <View style={styles.line} />
    </View>
  );
}

const styles = StyleSheet.create({
  line: {
    flex: 1,
    height: StyleSheet.hairlineWidth,
    backgroundColor: colors.border,
  },
  spaced: { marginVertical: spacing.lg },
  row: { flexDirection: "row", alignItems: "center", gap: spacing.md },
  label: {
    color: colors.mutedForeground,
    fontSize: typography.micro,
    fontWeight: "700",
    letterSpacing: 0.8,
    textTransform: "uppercase",
  },
});
