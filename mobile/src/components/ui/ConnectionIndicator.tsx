/**
 * ConnectionIndicator — estado da conexão (LAN / nuvem / offline).
 *
 * O rótulo nunca depende só da cor: há ponto + texto. "Conectando…" é um estado
 * real (probe inicial), não um erro. Offline expõe recuperação explícita.
 */

import React from "react";
import { ActivityIndicator, Pressable, StyleSheet, Text, View } from "react-native";

import { colors, radius, spacing, typography } from "../../theme";

export type ConnectionMode = "lan" | "cloud" | "offline" | "checking";

interface Props {
  mode: ConnectionMode;
  /** Compacto (sidebar/barra). */
  small?: boolean;
  /** Revalidação em andamento com estado anterior conhecido. */
  reconnecting?: boolean;
  /** Linha de apoio (host ou instrução). */
  hint?: string;
  /** Refaz o probe do Home Server. */
  onRetry?: () => void;
}

export const CONNECTION_INFO: Record<ConnectionMode, { label: string; fg: string; bg: string }> = {
  lan: { label: "Depósito (LAN)", fg: colors.success, bg: colors.successSoft },
  cloud: { label: "Nuvem", fg: colors.info, bg: colors.infoSoft },
  offline: { label: "Offline", fg: colors.warning, bg: colors.warningSoft },
  checking: { label: "Conectando…", fg: colors.mutedForeground, bg: "rgba(255,255,255,0.06)" },
};

export default function ConnectionIndicator({
  mode,
  small = false,
  reconnecting = false,
  hint,
  onRetry,
}: Props) {
  const info = CONNECTION_INFO[mode] ?? CONNECTION_INFO.checking;
  const fg = reconnecting ? colors.warning : info.fg;
  const bg = reconnecting ? colors.warningSoft : info.bg;
  const label = reconnecting ? "Reconectando…" : info.label;

  return (
    <View style={styles.wrap}>
      <View
        style={[styles.chip, small && styles.chipSmall, { backgroundColor: bg, borderColor: `${fg}55` }]}
        accessible
        accessibilityLabel={`Conexão: ${label}`}
      >
        {reconnecting || mode === "checking" ? (
          <ActivityIndicator size="small" color={fg} style={styles.spinner} />
        ) : (
          <View style={[styles.dot, { backgroundColor: fg }]} />
        )}
        <Text
          style={[styles.label, small && styles.labelSmall, { color: fg }]}
          numberOfLines={1}
          allowFontScaling
          maxFontSizeMultiplier={1.3}
        >
          {label}
        </Text>
      </View>

      {hint ? <Text style={styles.hint}>{hint}</Text> : null}

      {mode === "offline" && !reconnecting && onRetry ? (
        <Pressable
          onPress={onRetry}
          accessibilityRole="button"
          accessibilityLabel="Tentar conectar novamente"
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
  wrap: { alignItems: "center", gap: spacing.xs },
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
  spinner: { transform: [{ scale: 0.65 }] },
  label: { fontSize: typography.caption, fontWeight: "700" },
  labelSmall: { fontSize: typography.micro },
  hint: {
    color: colors.mutedForeground,
    fontSize: typography.micro,
    textAlign: "center",
    lineHeight: 15,
    maxWidth: 300,
  },
  retry: { paddingVertical: 2, paddingHorizontal: spacing.sm, minHeight: 32, justifyContent: "center" },
  retryText: { color: colors.brand, fontSize: typography.caption, fontWeight: "800" },
});
