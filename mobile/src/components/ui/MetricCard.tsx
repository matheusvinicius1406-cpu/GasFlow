/**
 * MetricCard — número + rótulo em vidro (contadores do dashboard).
 *
 * Recebe a largura calculada pela tela (grade responsiva) para não depender de
 * `flex: 1` em listas que quebram em 1 coluna no celular compacto.
 */

import React from "react";
import { StyleSheet, Text, View, type StyleProp, type ViewStyle } from "react-native";

import { colors, fonts, radius, spacing, typography } from "../../theme";
import Glyph, { type GlyphName } from "./Glyph";

interface Props {
  label: string;
  value: string | number;
  hint?: string;
  tone?: "default" | "brand" | "success" | "danger" | "info";
  glyph?: GlyphName;
  style?: StyleProp<ViewStyle>;
}

const TONE: Record<NonNullable<Props["tone"]>, string> = {
  default: colors.foreground,
  brand: colors.brand,
  success: colors.success,
  danger: colors.danger,
  info: colors.info,
};

export default function MetricCard({ label, value, hint, tone = "default", glyph, style }: Props) {
  const color = TONE[tone];
  return (
    <View style={[styles.card, style]}>
      <View style={styles.top}>
        <Text style={styles.label} numberOfLines={1}>
          {label}
        </Text>
        {glyph ? <Glyph name={glyph} size={15} color={tone === "default" ? colors.mutedForeground : color} /> : null}
      </View>
      <Text style={[styles.value, { color }]} numberOfLines={1} adjustsFontSizeToFit minimumFontScale={0.7}>
        {value}
      </Text>
      {hint ? (
        <Text style={styles.hint} numberOfLines={1}>
          {hint}
        </Text>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  card: {
    backgroundColor: "rgba(255, 255, 255, 0.045)",
    borderWidth: 1,
    borderColor: "rgba(255, 255, 255, 0.08)",
    borderRadius: radius.lg,
    paddingHorizontal: spacing.md,
    paddingVertical: spacing.md,
    minHeight: 82,
    justifyContent: "space-between",
  },
  top: { flexDirection: "row", alignItems: "center", justifyContent: "space-between", gap: spacing.xs },
  label: {
    fontFamily: fonts.text,
    color: colors.mutedForeground,
    fontSize: typography.micro,
    fontWeight: "700",
    letterSpacing: 0.7,
    textTransform: "uppercase",
    flexShrink: 1,
  },
  value: { fontFamily: fonts.display, fontSize: 24, fontWeight: "700", marginTop: spacing.xs },
  hint: { color: colors.mutedForeground, fontSize: typography.micro, marginTop: 2 },
});
