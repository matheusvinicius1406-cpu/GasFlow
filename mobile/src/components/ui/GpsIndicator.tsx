/**
 * GpsIndicator — qualidade da localização (valid / imprecise / stale / negada).
 *
 * Usa o MESMO `locationStateLabel` da lógica pura: leitura velha nunca aparece
 * como atual (o rótulo diz a idade). Sem localização, mostra o motivo.
 */

import React from "react";
import { StyleSheet, Text, View } from "react-native";

import {
  locationStateLabel,
  locationStateTone,
  type LocationState,
} from "../../logic/location/provider";
import { colors, radius, spacing, typography } from "../../theme";

interface Props {
  state: LocationState | null | undefined;
  small?: boolean;
}

const TONE_COLOR: Record<"success" | "warning" | "danger" | "muted", string> = {
  success: colors.success,
  warning: colors.warning,
  danger: colors.danger,
  muted: colors.mutedForeground,
};

export default function GpsIndicator({ state, small = false }: Props) {
  const tone = TONE_COLOR[locationStateTone(state)];
  const label = locationStateLabel(state);

  return (
    <View
      style={[styles.chip, small && styles.chipSmall, { backgroundColor: `${tone}1f`, borderColor: `${tone}55` }]}
      accessible
      accessibilityLabel={`GPS: ${label}`}
    >
      <View style={[styles.dot, { backgroundColor: tone }]} />
      <Text
        style={[styles.label, small && styles.labelSmall, { color: tone }]}
        numberOfLines={1}
        allowFontScaling
        maxFontSizeMultiplier={1.3}
      >
        GPS: {label}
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
    maxWidth: "100%",
  },
  chipSmall: { paddingHorizontal: spacing.sm + 2, paddingVertical: 3 },
  dot: { width: 6, height: 6, borderRadius: 3 },
  label: { fontSize: typography.caption, fontWeight: "700", flexShrink: 1 },
  labelSmall: { fontSize: typography.micro },
});
