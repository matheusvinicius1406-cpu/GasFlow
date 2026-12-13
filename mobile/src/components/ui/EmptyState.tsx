/**
 * EmptyState — estado vazio centralizado (rota sem entregas, sem conexão…).
 *
 * Usado também como base dos estados de erro/offline: o glifo muda, a
 * mensagem muda e o usuário sempre tem um próximo passo claro.
 */

import React, { type ReactNode } from "react";
import { StyleSheet, Text, View } from "react-native";

import { colors, fonts, glass, radius, spacing, typography } from "../../theme";
import Glyph, { type GlyphName } from "./Glyph";

interface Props {
  glyph?: GlyphName | string;
  title: string;
  message?: string;
  children?: ReactNode;
  tone?: "default" | "brand" | "success" | "danger" | "info";
}

const TONE: Record<NonNullable<Props["tone"]>, string> = {
  default: colors.mutedForeground,
  brand: colors.brand,
  success: colors.success,
  danger: colors.danger,
  info: colors.info,
};

export default function EmptyState({ glyph = "history", title, message, children, tone = "default" }: Props) {
  const color = TONE[tone];
  const isGlyphName = typeof glyph === "string" && glyph.length > 1 && !/^\W$/.test(glyph);

  return (
    <View style={styles.wrap}>
      <View style={[styles.glyphCircle, { borderColor: `${color}44`, backgroundColor: `${color}14` }]}>
        {isGlyphName ? (
          <Glyph name={glyph as GlyphName} size={26} color={color} />
        ) : (
          <Text style={[styles.glyph, { color }]}>{glyph}</Text>
        )}
      </View>
      <Text style={styles.title}>{title}</Text>
      {message ? <Text style={styles.message}>{message}</Text> : null}
      {children ? <View style={styles.actions}>{children}</View> : null}
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: { alignItems: "center", paddingHorizontal: spacing.xl, paddingVertical: spacing.xxxl },
  glyphCircle: {
    width: 64,
    height: 64,
    borderRadius: radius.full,
    borderWidth: 1,
    alignItems: "center",
    justifyContent: "center",
    marginBottom: spacing.lg,
  },
  glyph: { fontSize: 26 },
  title: {
    fontFamily: fonts.display,
    color: colors.foreground,
    fontSize: typography.h3,
    fontWeight: "700",
    marginBottom: spacing.xs,
    textAlign: "center",
  },
  message: {
    color: colors.mutedForeground,
    fontSize: typography.bodySm,
    textAlign: "center",
    lineHeight: 20,
    maxWidth: 360,
  },
  actions: { marginTop: spacing.xl, alignSelf: "stretch", gap: spacing.sm },
});
