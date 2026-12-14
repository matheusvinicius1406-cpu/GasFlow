/**
 * LoadingState — carregamento com pulso suave (nunca texto solto "…").
 *
 * Uma única animação em loop, com `useNativeDriver` e parada no unmount.
 * Respeita "remover animações" do sistema: nesse caso mostra o indicador
 * estático (o conteúdo não muda, só o movimento).
 */

import React, { useEffect, useRef, useState } from "react";
import { AccessibilityInfo, Animated, Easing, StyleSheet, Text, View } from "react-native";

import { colors, fonts, glass, radius, spacing, typography } from "../../theme";

interface Props {
  label?: string;
  message?: string;
  /** Linhas de esqueleto (lista/lista de cards). */
  skeleton?: number;
}

export default function LoadingState({ label = "Carregando…", message, skeleton = 2 }: Props) {
  const pulse = useRef(new Animated.Value(0.45)).current;
  const [reduce, setReduce] = useState(false);

  useEffect(() => {
    let mounted = true;
    void AccessibilityInfo.isReduceMotionEnabled().then((value) => {
      if (mounted) setReduce(value);
    });
    return () => {
      mounted = false;
    };
  }, []);

  useEffect(() => {
    if (reduce) {
      pulse.setValue(0.75);
      return;
    }
    const loop = Animated.loop(
      Animated.sequence([
        Animated.timing(pulse, {
          toValue: 1,
          duration: 720,
          easing: Easing.inOut(Easing.quad),
          useNativeDriver: true,
        }),
        Animated.timing(pulse, {
          toValue: 0.45,
          duration: 720,
          easing: Easing.inOut(Easing.quad),
          useNativeDriver: true,
        }),
      ]),
    );
    loop.start();
    return () => loop.stop();
  }, [pulse, reduce]);

  return (
    <View style={styles.wrap} accessibilityRole="progressbar" accessibilityLabel={label}>
      <View style={styles.skeletons}>
        {Array.from({ length: Math.max(1, skeleton) }).map((_, index) => (
          <Animated.View key={index} style={[styles.skeleton, { opacity: pulse }]}>
            <View style={styles.skeletonLine} />
            <View style={[styles.skeletonLine, styles.skeletonLineShort]} />
          </Animated.View>
        ))}
      </View>
      <Text style={styles.label}>{label}</Text>
      {message ? <Text style={styles.message}>{message}</Text> : null}
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: { padding: spacing.lg, alignItems: "center", gap: spacing.md },
  skeletons: { alignSelf: "stretch", gap: spacing.sm },
  skeleton: {
    backgroundColor: glass.surfaceSoft,
    borderWidth: 1,
    borderColor: glass.border,
    borderRadius: radius.lg,
    padding: spacing.lg,
    gap: spacing.sm,
  },
  skeletonLine: {
    height: 10,
    borderRadius: radius.full,
    backgroundColor: "rgba(255, 255, 255, 0.10)",
    width: "72%",
  },
  skeletonLineShort: { width: "45%", backgroundColor: "rgba(255, 255, 255, 0.06)" },
  label: { fontFamily: fonts.display, color: colors.foreground, fontSize: typography.bodySm, fontWeight: "700" },
  message: { color: colors.mutedForeground, fontSize: typography.caption, textAlign: "center" },
});
