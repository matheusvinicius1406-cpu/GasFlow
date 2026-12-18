/**
 * GlassSidebar — navegação lateral para tablet / tela grande.
 *
 * Dois estados:
 * - recolhida (rail de 84 dp): só ícones, sempre visível, não empurra o conteúdo
 *   (as telas já reservam `layout.sidebarRail` de padding);
 * - expandida (252 dp): logo, nome do entregador, rótulos, conexão, GPS, saída.
 *
 * A expansão é um overlay de superfície sólida — não causa reflow no conteúdo,
 * o que evita "pulos" ao alternar em tablet.
 */

import React, { useState } from "react";
import { StyleSheet, Text, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { availabilityLabel, type DriverAvailability } from "../../logic/availability";
import type { LocationState } from "../../logic/location/provider";
import { colors, fonts, layout, radius, spacing, typography } from "../../theme";
import Button from "../ui/Button";
import ConnectionIndicator, { type ConnectionMode } from "../ui/ConnectionIndicator";
import Glyph, { type GlyphName } from "../ui/Glyph";
import GpsIndicator from "../ui/GpsIndicator";
import PressableScale from "../ui/PressableScale";
import type { TabKey } from "./GlassTabBar";

interface Props {
  active: TabKey;
  onNavigate: (tab: TabKey) => void;
  driverName?: string | null;
  connectionMode?: ConnectionMode;
  locationState?: LocationState | null;
  availability?: DriverAvailability;
  onLogout?: () => void;
}

const ITEMS: { key: TabKey; label: string; glyph: GlyphName; accessibility: string }[] = [
  { key: "today", label: "Início", glyph: "home", accessibility: "Início, rota do dia" },
  { key: "deliveries", label: "Entregas", glyph: "route", accessibility: "Entregas da rota" },
  { key: "history", label: "Histórico", glyph: "history", accessibility: "Histórico de entregas" },
  { key: "profile", label: "Perfil", glyph: "profile", accessibility: "Perfil e configurações" },
];

export default function GlassSidebar({
  active,
  onNavigate,
  driverName,
  connectionMode = "checking",
  locationState,
  availability = "AVAILABLE",
  onLogout,
}: Props) {
  const insets = useSafeAreaInsets();
  const [expanded, setExpanded] = useState(false);

  return (
    <View
      style={[
        styles.rail,
        expanded && styles.railExpanded,
        { paddingTop: insets.top + spacing.lg, paddingBottom: insets.bottom + spacing.lg },
      ]}
    >
      <View style={styles.brandRow}>
        <View style={styles.brandMark}>
          <Glyph name="route" size={20} color={colors.brand} />
        </View>
        {expanded ? (
          <View style={styles.brandText}>
            <Text style={styles.brandName} numberOfLines={1}>
              GasFlow
            </Text>
            <Text style={styles.brandRole} numberOfLines={1}>
              Driver PRO
            </Text>
          </View>
        ) : null}
      </View>

      <View style={styles.items}>
        {ITEMS.map((item) => {
          const selected = item.key === active;
          return (
            <PressableScale
              key={item.key}
              onPress={() => onNavigate(item.key)}
              accessibilityLabel={item.accessibility}
              accessibilityRole="tab"
              accessibilityState={{ selected }}
              testID={`sidebar-${item.key}`}
              style={[styles.item, selected && styles.itemActive]}
            >
              <View style={styles.itemRow}>
                <Glyph name={item.glyph} size={21} color={selected ? colors.brand : colors.mutedForeground} />
                {expanded ? (
                  <Text style={[styles.itemLabel, selected && styles.itemLabelActive]} numberOfLines={1}>
                    {item.label}
                  </Text>
                ) : null}
              </View>
            </PressableScale>
          );
        })}
      </View>

      <View style={styles.spacer} />

      {expanded ? (
        <View style={styles.statusBlock}>
          <ConnectionIndicator mode={connectionMode} small />
          <GpsIndicator state={locationState} small />
          <Text style={styles.availability} numberOfLines={1}>
            {availabilityLabel(availability)}
          </Text>
          {driverName ? (
            <Text style={styles.driver} numberOfLines={1}>
              {driverName}
            </Text>
          ) : null}
          {onLogout ? <Button title="Sair" variant="ghost" size="sm" onPress={onLogout} /> : null}
        </View>
      ) : null}

      <PressableScale
        onPress={() => setExpanded((value) => !value)}
        accessibilityLabel={expanded ? "Recolher menu lateral" : "Expandir menu lateral"}
        accessibilityState={{ expanded }}
        testID="sidebar-toggle"
        style={styles.toggle}
      >
        <View style={[styles.toggleInner, expanded && styles.toggleInnerExpanded]}>
          <Glyph name="chevron" size={15} color={colors.mutedForeground} />
        </View>
      </PressableScale>
    </View>
  );
}

const styles = StyleSheet.create({
  rail: {
    width: layout.sidebarRail,
    borderRightWidth: 1,
    borderRightColor: colors.border,
    backgroundColor: colors.surfaceCard,
    paddingHorizontal: spacing.sm,
    alignItems: "center",
  },
  railExpanded: { width: layout.sidebarExpanded, alignItems: "stretch", paddingHorizontal: spacing.md },
  brandRow: { flexDirection: "row", alignItems: "center", gap: spacing.sm, marginBottom: spacing.xl },
  brandMark: {
    width: 40,
    height: 40,
    borderRadius: radius.md,
    borderWidth: 1,
    borderColor: colors.brandBorder,
    backgroundColor: colors.brandSoft,
    alignItems: "center",
    justifyContent: "center",
  },
  brandText: { flex: 1 },
  brandName: { fontFamily: fonts.display, color: colors.foreground, fontSize: typography.body, fontWeight: "800" },
  brandRole: { color: colors.brand, fontSize: typography.micro, fontWeight: "700", letterSpacing: 1 },
  items: { gap: spacing.xs, width: "100%" },
  item: {
    borderRadius: radius.md,
    minHeight: layout.hitTarget,
    justifyContent: "center",
    paddingHorizontal: spacing.sm,
  },
  itemActive: { backgroundColor: colors.brandSoft },
  itemRow: { flexDirection: "row", alignItems: "center", gap: spacing.md },
  itemLabel: { fontFamily: fonts.text, color: colors.mutedForeground, fontSize: typography.bodySm, fontWeight: "600", flexShrink: 1 },
  itemLabelActive: { color: colors.foreground, fontWeight: "700" },
  spacer: { flex: 1 },
  statusBlock: { gap: spacing.sm, marginBottom: spacing.md },
  availability: { color: colors.foreground, fontSize: typography.caption, fontWeight: "700" },
  driver: { color: colors.mutedForeground, fontSize: typography.caption },
  toggle: {
    alignSelf: "center",
    marginTop: spacing.sm,
    minWidth: layout.hitTarget,
    minHeight: layout.hitTarget,
    alignItems: "center",
    justifyContent: "center",
  },
  toggleInner: {
    width: 40,
    height: 40,
    borderRadius: radius.full,
    borderWidth: 1,
    borderColor: colors.border,
    backgroundColor: colors.surface,
    alignItems: "center",
    justifyContent: "center",
    transform: [{ rotate: "180deg" }],
  },
  toggleInnerExpanded: { transform: [{ rotate: "0deg" }] },
});
