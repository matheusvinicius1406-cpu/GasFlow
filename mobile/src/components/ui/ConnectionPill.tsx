/**
 * ConnectionPill — estado real do canal com o Home Server.
 *
 * Não inventa estado: recebe `tone` do resolvedor de conexão. Quando offline,
 * expõe "Tentar novamente" — a recuperação visual exigida no fluxo de login.
 */

import React from "react";
import { ActivityIndicator, Pressable, StyleSheet, Text, View } from "react-native";

import { colors, radius, spacing, typography } from "../../theme";
import type { ConnectionDisplay } from "../../logic/connectionManager";

interface Props {
  display: ConnectionDisplay;
  onRetry?: () => void;
  compact?: boolean;
}

const TONE: Record<ConnectionDisplay["tone"], { fg: string; bg: string; border: string }> = {
  online: { fg: colors.success, bg: colors.successSoft, border: "rgba(46, 213, 115, 0.4)" },
  reconnecting: { fg: colors.warning, bg: colors.warningSoft, border: "rgba(245, 179, 1, 0.4)" },
  offline: { fg: colors.danger, bg: colors.dangerSoft, border: "rgba(255, 90, 95, 0.4)" },
};

export default function ConnectionPill({ display, onRetry, compact = false }: Props) {
  const tone = TONE[display.tone];
  return (
    <View style={[styles.wrap, compact ? styles.wrapCompact : null]}>
      <View style={[styles.pill, { backgroundColor: tone.bg, borderColor: tone.border }]}>
        {display.tone === "reconnecting" ? (
          <ActivityIndicator size="small" color={tone.fg} style={styles.spinner} />
        ) : (
          <View style={[styles.dot, { backgroundColor: tone.fg }]} />
        )}
        <Text style={[styles.label, { color: tone.fg }]} numberOfLines={1}>
          {display.label}
        </Text>
      </View>

      {compact ? null : <Text style={styles.hint}>{display.hint}</Text>}

      {display.canRetry && onRetry ? (
        <Pressable
          accessibilityRole="button"
          accessibilityLabel="Tentar conectar novamente"
          onPress={onRetry}
          hitSlop={8}
          style={styles.retry}
        >
          <Text style={styles.retryText}>Tentar novamente</Text>
        </Pressable>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: { alignItems: "center", gap: spacing.sm },
  wrapCompact: { alignItems: "flex-start", gap: 0 },
  pill: {
    flexDirection: "row",
    alignItems: "center",
    gap: spacing.sm,
    borderWidth: 1,
    borderRadius: radius.full,
    paddingHorizontal: spacing.md,
    paddingVertical: 6,
  },
  dot: { width: 7, height: 7, borderRadius: 4 },
  spinner: { transform: [{ scale: 0.7 }] },
  label: { fontSize: typography.caption, fontWeight: "800", letterSpacing: 0.3 },
  hint: {
    color: colors.textSubtle,
    fontSize: typography.caption,
    textAlign: "center",
    lineHeight: 16,
  },
  retry: { paddingVertical: 2, paddingHorizontal: spacing.sm },
  retryText: { color: colors.brand, fontSize: typography.caption, fontWeight: "800" },
});
