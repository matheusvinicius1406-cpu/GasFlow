/**
 * MetricCard — número + rótulo (indicadores do dashboard e histórico).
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

function MetricCard({ label, value, hint, tone = "default", glyph, style }: Props) {
  const color = TONE[tone];
  return (
    <View
      style={[styles.card, style]}
      accessible
      accessibilityLabel={`${label}: ${value}${hint ? `, ${hint}` : ""}`}
    >
      <View style={styles.top}>
        <Text style={styles.label} numberOfLines={1}>
          {label}
        </Text>
        {glyph ? (
          <Glyph name={glyph} size={15} color={tone === "default" ? colors.faint : color} />
        ) : null}
      </View>
      <Text
        style={[styles.value, { color }]}
        numberOfLines={1}
        adjustsFontSizeToFit
        minimumFontScale={0.7}
        maxFontSizeMultiplier={1.2}
      >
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

export default React.memo(MetricCard);

const styles = StyleSheet.create({
  card: {
    backgroundColor: colors.surfaceCard,
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: radius.lg,
    paddingHorizontal: spacing.md,
    paddingVertical: spacing.md,
    minHeight: 80,
    justifyContent: "space-between",
  },
  top: { flexDirection: "row", alignItems: "center", justifyContent: "space-between", gap: spacing.xs },
  label: {
    fontFamily: fonts.text,
    color: colors.mutedForeground,
    fontSize: typography.caption,
    fontWeight: "600",
    flexShrink: 1,
  },
  value: {
    fontFamily: fonts.display,
    fontSize: 24,
    fontWeight: "700",
    marginTop: spacing.xs,
    fontVariant: ["tabular-nums"],
  },
  hint: { color: colors.faint, fontSize: typography.micro, marginTop: 2 },
});
