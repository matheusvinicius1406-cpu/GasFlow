/**
 * SectionLabel — cabeçalho de seção com ação opcional à direita.
 */

import React from "react";
import { Pressable, StyleSheet, Text, View } from "react-native";

import { colors, spacing, typography } from "../../theme";

interface Props {
  title: string;
  actionLabel?: string;
  onAction?: () => void;
  style?: object;
}

export default function SectionLabel({ title, actionLabel, onAction, style }: Props) {
  return (
    <View style={[styles.row, style]}>
      <Text style={styles.title}>{title}</Text>
      {actionLabel && onAction ? (
        <Pressable onPress={onAction} accessibilityRole="button" hitSlop={8}>
          <Text style={styles.action}>{actionLabel}</Text>
        </Pressable>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  row: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    marginBottom: spacing.md,
  },
  title: {
    color: colors.foreground,
    fontSize: typography.h3,
    fontWeight: "800",
    letterSpacing: -0.2,
  },
  action: { color: colors.brand, fontSize: typography.label, fontWeight: "800" },
});
