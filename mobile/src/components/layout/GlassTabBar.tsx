/**
 * GlassTabBar — barra inferior do smartphone.
 *
 * Regras:
 * - barra sólida de largura total, com divisor superior fino e safe area;
 * - altura 64 dp + safe area; alvo de toque >= 48 dp por item;
 * - seleção indicada por cor + peso + traço superior (não só por cor);
 * - a barra não cobre conteúdo: as telas reservam `layout.tabBarReserve`.
 */

import React from "react";
import { StyleSheet, Text, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { colors, fonts, layout, spacing, typography } from "../../theme";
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
      style={[styles.wrap, { paddingBottom: Math.max(insets.bottom, spacing.xs) }]}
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
              accessibilityRole="tab"
              accessibilityState={{ selected }}
              scaleTo={0.95}
              style={styles.item}
            >
              <View style={styles.itemInner}>
                <View style={[styles.indicator, selected && styles.indicatorActive]} />
                <Glyph
                  name={tab.glyph}
                  size={compact ? 21 : 22}
                  color={selected ? colors.brand : colors.faint}
                />
                <Text
                  style={[styles.label, selected && styles.labelActive]}
                  numberOfLines={1}
                  adjustsFontSizeToFit
                  minimumFontScale={0.85}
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
    backgroundColor: colors.backgroundSecondary,
    borderTopWidth: 1,
    borderTopColor: colors.border,
    paddingHorizontal: spacing.xs,
  },
  bar: {
    flexDirection: "row",
    alignItems: "stretch",
    height: layout.tabBarHeight,
  },
  item: { flex: 1, minHeight: layout.hitTarget, minWidth: 0 },
  itemInner: {
    flex: 1,
    alignItems: "center",
    justifyContent: "center",
    gap: 5,
    paddingTop: spacing.sm,
    paddingBottom: spacing.xs,
    paddingHorizontal: spacing.xs,
  },
  indicator: {
    position: "absolute",
    top: 0,
    width: 24,
    height: 3,
    borderBottomLeftRadius: 3,
    borderBottomRightRadius: 3,
    backgroundColor: "transparent",
  },
  indicatorActive: { backgroundColor: colors.brand },
  label: {
    fontFamily: fonts.text,
    color: colors.faint,
    fontSize: typography.micro,
    fontWeight: "600",
    letterSpacing: 0,
    textAlign: "center",
  },
  labelActive: { color: colors.brand, fontWeight: "700" },
});
