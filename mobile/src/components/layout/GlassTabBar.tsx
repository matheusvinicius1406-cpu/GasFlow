/**
 * GlassTabBar — barra inferior de vidro (smartphone).
 *
 * Regras:
 * - respeita a safe area (gestos e botões);
 * - cada item tem área de toque de 48 dp e rótulo textual (acessibilidade);
 * - seleção indicada por cor + barra superior + estado `selected` (não só cor);
 * - a barra não cobre conteúdo: as telas reservam `layout.tabBarHeight`.
 */

import React from "react";
import { StyleSheet, Text, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { colors, glass, layout, radius, shadows, spacing, typography } from "../../theme";
import Glyph, { type GlyphName } from "../ui/Glyph";
import PressableScale from "../ui/PressableScale";

export type TabKey = "today" | "deliveries" | "history" | "profile";

interface Props {
  active: TabKey;
  onNavigate: (tab: TabKey) => void;
  /** Estreita a barra em telas compactas. */
  compact?: boolean;
  testIDPrefix?: string;
}

const TABS: { key: TabKey; label: string; glyph: GlyphName; accessibility: string }[] = [
  { key: "today", label: "Início", glyph: "home", accessibility: "Início, rota do dia" },
  { key: "deliveries", label: "Entregas", glyph: "route", accessibility: "Entregas da rota" },
  { key: "history", label: "Histórico", glyph: "history", accessibility: "Histórico de entregas" },
  { key: "profile", label: "Perfil", glyph: "profile", accessibility: "Perfil e configurações" },
];

export default function GlassTabBar({ active, onNavigate, compact = false, testIDPrefix = "tab" }: Props) {
  const insets = useSafeAreaInsets();

  return (
    <View
      pointerEvents="box-none"
      style={[styles.wrap, { paddingBottom: Math.max(insets.bottom, spacing.sm) }]}
    >
      <View style={styles.bar} accessibilityRole="tablist">
        {TABS.map((tab) => {
          const selected = tab.key === active;
          return (
            <PressableScale
              key={tab.key}
              onPress={() => onNavigate(tab.key)}
              testID={`${testIDPrefix}-${tab.key}`}
              accessibilityLabel={tab.accessibility}
              accessibilityRole="button"
              accessibilityState={{ selected }}
              style={[styles.item, compact && styles.itemCompact]}
            >
              <View style={styles.itemInner}>
                <View style={[styles.indicator, selected && styles.indicatorActive]} />
                <Glyph name={tab.glyph} size={compact ? 20 : 21} color={selected ? colors.brand : colors.mutedForeground} />
                <Text
                  style={[styles.label, selected && styles.labelActive]}
                  numberOfLines={1}
                  adjustsFontSizeToFit
                  minimumFontScale={0.8}
                  allowFontScaling
                  maxFontSizeMultiplier={1.15}
                >
                  {tab.label}
                </Text>
              </View>
            </PressableScale>
          );
        })}
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: {
    paddingHorizontal: spacing.md,
    paddingTop: spacing.xs,
  },
  bar: {
    flexDirection: "row",
    alignItems: "stretch",
    height: layout.tabBarHeight,
    borderRadius: radius.xxl,
    borderWidth: 1,
    borderColor: glass.borderStrong,
    backgroundColor: "rgba(14, 17, 24, 0.92)",
    ...shadows.floating,
    overflow: "hidden",
  },
  item: { flex: 1, minHeight: layout.hitTarget, minWidth: 0 },
  itemCompact: { flex: 1, minWidth: 0 },
  itemInner: {
    flex: 1,
    alignItems: "center",
    justifyContent: "center",
    gap: 3,
    paddingVertical: spacing.sm,
    paddingHorizontal: 2,
  },
  indicator: {
    position: "absolute",
    top: 0,
    width: 26,
    height: 2,
    borderRadius: 2,
    backgroundColor: "transparent",
  },
  indicatorActive: { backgroundColor: colors.brand },
  label: { color: colors.mutedForeground, fontSize: typography.micro, fontWeight: "700", textAlign: "center" },
  labelActive: { color: colors.brand },
});
