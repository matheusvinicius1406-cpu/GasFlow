/**
 * Card — superfície de conteúdo.
 *
 * Gradiente não existe sem dependência nativa extra: simulamos profundidade
 * com duas camadas (borda hairline + brilho superior translúcido). O resultado
 * é o mesmo "vidro grafite" do desktop, sem custo de GPU.
 */

import React, { type ReactNode } from "react";
import { StyleSheet, View, type StyleProp, type ViewStyle } from "react-native";

import { colors, radius, shadows, spacing } from "../../theme";

interface Props {
  children: ReactNode;
  padded?: boolean;
  style?: StyleProp<ViewStyle>;
  /** Realça o card (borda laranja suave) para o bloco principal da tela. */
  highlighted?: boolean;
}

export default function Card({ children, padded = true, style, highlighted = false }: Props) {
  return (
    <View style={[styles.card, highlighted && styles.highlighted, style]}>
      <View pointerEvents="none" style={styles.sheen} />
      <View style={padded ? styles.padded : undefined}>{children}</View>
    </View>
  );
}

const styles = StyleSheet.create({
  card: {
    backgroundColor: colors.surface,
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: radius.xl,
    overflow: "hidden",
    ...shadows.card,
  },
  highlighted: { borderColor: "rgba(255, 107, 26, 0.45)" },
  sheen: {
    position: "absolute",
    top: 0,
    left: 0,
    right: 0,
    height: 1,
    backgroundColor: "rgba(255, 255, 255, 0.07)",
  },
  padded: { padding: spacing.lg },
});
