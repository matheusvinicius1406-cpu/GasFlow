/**
 * ErrorState — erro recuperável com ação explícita.
 *
 * Nunca mostra stack trace nem detalhe técnico: mensagem em português e o que
 * fazer em seguida. O detalhe técnico (quando existe) vai para o log, não para
 * a tela.
 */

import React from "react";
import { StyleSheet, Text, View } from "react-native";

import { colors, fonts, glass, radius, spacing, typography } from "../../theme";
import Button from "./Button";
import Glyph from "./Glyph";

interface Props {
  title?: string;
  message: string;
  onRetry?: () => void;
  retryLabel?: string;
  tone?: "danger" | "warning";
}

export default function ErrorState({
  title = "Algo deu errado",
  message,
  onRetry,
  retryLabel = "Tentar de novo",
  tone = "danger",
}: Props) {
  const color = tone === "warning" ? colors.warning : colors.danger;
  return (
    <View style={styles.wrap} accessibilityLiveRegion="polite">
      <View style={[styles.badge, { borderColor: `${color}55`, backgroundColor: `${color}14` }]}>
        <Glyph name="alert" size={24} color={color} />
      </View>
      <Text style={styles.title}>{title}</Text>
      <Text style={styles.message}>{message}</Text>
      {onRetry ? (
        <View style={styles.action}>
          <Button title={retryLabel} variant="glass" onPress={onRetry} />
        </View>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: {
    alignItems: "center",
    padding: spacing.xl,
    backgroundColor: glass.surfaceSoft,
    borderRadius: radius.xl,
    borderWidth: 1,
    borderColor: glass.border,
    gap: spacing.sm,
  },
  badge: {
    width: 52,
    height: 52,
    borderRadius: radius.full,
    borderWidth: 1,
    alignItems: "center",
    justifyContent: "center",
    marginBottom: spacing.xs,
  },
  title: {
    fontFamily: fonts.display,
    color: colors.foreground,
    fontSize: typography.h3,
    fontWeight: "700",
    textAlign: "center",
  },
  message: {
    color: colors.mutedForeground,
    fontSize: typography.bodySm,
    textAlign: "center",
    lineHeight: 20,
    maxWidth: 380,
  },
  action: { alignSelf: "stretch", marginTop: spacing.md },
});
