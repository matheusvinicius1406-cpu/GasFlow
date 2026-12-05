/**
 * RouteTodayScreen — dashboard operacional do entregador.
 *
 * Mostra o progresso do dia, o estado confirmado de disponibilidade, a
 * conexão real com o Home Server e a fila de entregas. O layout é pensado
 * para leitura rápida em pé: número grande, hierarquia clara e alvos >= 44dp.
 */

import React from "react";
import {
  FlatList,
  Pressable,
  RefreshControl,
  StyleSheet,
  Text,
  TouchableOpacity,
  View,
} from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import Button from "../components/ui/Button";
import Card from "../components/ui/Card";
import ConnectionPill from "../components/ui/ConnectionPill";
import EmptyState from "../components/ui/EmptyState";
import SectionLabel from "../components/ui/SectionLabel";
import StatusChip from "../components/ui/StatusChip";
import type { ConnectionDisplay } from "../logic/connectionManager";
import {
  type DriverAvailability,
  availabilityActionLabel,
  availabilityLabel,
  isPaused,
} from "../logic/availability";
import { colors, radius, spacing, typography } from "../theme";

export interface RouteDelivery {
  delivery_id: string;
  customer_name: string;
  address: string;
  status: string;
}

interface Props {
  deliveries: RouteDelivery[];
  onStartRoute: () => void;
  onOpenDelivery: (deliveryId: string) => void;
  /** Abre o assistente de IA (backend central). */
  onOpenAssistant?: () => void;
  /** Fase 7.5: km percorridos hoje (vem do /driver/me). */
  todayDistanceKm?: number;
  /** Estado confirmado pelo servidor (nunca inferido da conexão). */
  availability?: DriverAvailability;
  onToggleAvailability: () => void;
  availabilityBusy?: boolean;
  /** Estado real do canal (público/LAN/offline). */
  connection?: ConnectionDisplay;
  onRetryConnection?: () => void;
  refreshing?: boolean;
  onRefresh?: () => void;
}

function statusBarColor(status: string): string {
  if (status === "DELIVERED") return colors.success;
  if (status === "FAILED") return colors.danger;
  if (status === "EN_ROUTE") return colors.brand;
  if (status === "ARRIVED") return colors.warning;
  if (status === "ASSIGNED" || status === "DISPATCHED") return colors.info;
  return colors.borderStrong;
}

export default function RouteTodayScreen({
  deliveries,
  onStartRoute,
  onOpenDelivery,
  onOpenAssistant,
  todayDistanceKm,
  availability = "AVAILABLE",
  onToggleAvailability,
  availabilityBusy = false,
  connection,
  onRetryConnection,
  refreshing = false,
  onRefresh,
}: Props) {
  const insets = useSafeAreaInsets();
  const total = deliveries.length;
  const done = deliveries.filter((d) => d.status === "DELIVERED").length;
  const remaining = Math.max(total - done, 0);
  const percent = total > 0 ? Math.round((done / total) * 100) : 0;
  const paused = isPaused(availability);

  return (
    <View style={styles.screen}>
      <FlatList
        data={deliveries}
        keyExtractor={(d) => d.delivery_id}
        contentContainerStyle={[styles.list, { paddingBottom: insets.bottom + spacing.xxxl }]}
        showsVerticalScrollIndicator={false}
        refreshControl={
          onRefresh ? (
            <RefreshControl
              refreshing={refreshing}
              onRefresh={onRefresh}
              tintColor={colors.brand}
              colors={[colors.brand]}
              progressBackgroundColor={colors.surfaceRaised}
            />
          ) : undefined
        }
        ListHeaderComponent={
          <View style={{ paddingTop: insets.top + spacing.md }}>
            <View style={styles.topBar}>
              <View style={styles.topText}>
                <Text style={styles.eyebrow}>Rota do dia</Text>
                <Text style={styles.title}>Olá, entregador.</Text>
              </View>
              {onOpenAssistant ? (
                <Pressable
                  onPress={onOpenAssistant}
                  accessibilityRole="button"
                  accessibilityLabel="Abrir assistente de IA"
                  testID="open-assistant"
                  style={({ pressed }) => [styles.assistantButton, pressed && styles.pressed]}
                >
                  <Text style={styles.assistantGlyph}>✦</Text>
                  <Text style={styles.assistantLabel}>IA</Text>
                </Pressable>
              ) : null}
            </View>

            {connection ? (
              <View style={styles.connectionRow}>
                <ConnectionPill display={connection} onRetry={onRetryConnection} compact />
              </View>
            ) : null}

            <Card highlighted style={styles.heroCard}>
              <View style={styles.heroTop}>
                <View>
                  <Text style={styles.heroLabel}>Concluídas hoje</Text>
                  <View style={styles.percentRow}>
                    <Text style={styles.percent}>{percent}</Text>
                    <Text style={styles.percentSign}>%</Text>
                  </View>
                  <Text style={styles.heroSub}>
                    {done} de {total} {total === 1 ? "entrega" : "entregas"}
                  </Text>
                </View>

                <View style={styles.heroRight}>
                  <Text style={styles.heroRightValue}>{remaining}</Text>
                  <Text style={styles.heroRightLabel}>restantes</Text>
                </View>
              </View>

              <View style={styles.track}>
                <View style={[styles.trackFill, { width: `${percent}%` }]} />
              </View>

              <View style={styles.statsRow}>
                <View style={styles.stat}>
                  <Text style={styles.statValue}>{total}</Text>
                  <Text style={styles.statLabel}>total</Text>
                </View>
                <View style={styles.statDivider} />
                <View style={styles.stat}>
                  <Text style={styles.statValue}>{done}</Text>
                  <Text style={styles.statLabel}>concluídas</Text>
                </View>
                <View style={styles.statDivider} />
                <View style={styles.stat}>
                  <Text style={styles.statValue}>
                    {typeof todayDistanceKm === "number" ? todayDistanceKm.toFixed(1) : "—"}
                  </Text>
                  <Text style={styles.statLabel}>km hoje</Text>
                </View>
              </View>

              <View style={styles.availabilityRow}>
                <View
                  style={[
                    styles.availabilityChip,
                    { backgroundColor: paused ? colors.warningSoft : colors.successSoft },
                  ]}
                >
                  <View
                    style={[
                      styles.availabilityDot,
                      { backgroundColor: paused ? colors.warning : colors.success },
                    ]}
                  />
                  <Text
                    style={[
                      styles.availabilityText,
                      { color: paused ? colors.warning : colors.success },
                    ]}
                  >
                    {availabilityLabel(availability)}
                  </Text>
                </View>
                <TouchableOpacity
                  onPress={onToggleAvailability}
                  disabled={availabilityBusy}
                  testID="toggle-availability"
                  accessibilityRole="button"
                  accessibilityLabel={availabilityActionLabel(availability)}
                  style={[styles.availabilityButton, availabilityBusy ? styles.busy : null]}
                >
                  <Text style={styles.availabilityButtonText}>
                    {availabilityBusy ? "Atualizando…" : availabilityActionLabel(availability)}
                  </Text>
                </TouchableOpacity>
              </View>

              <View style={styles.heroAction}>
                <Button
                  title="Iniciar Rota"
                  onPress={onStartRoute}
                  testID="start-route"
                  accessibilityLabel="Iniciar rota do dia"
                />
              </View>
            </Card>

            <SectionLabel
              title={total > 0 ? `Entregas (${total})` : "Entregas"}
              style={styles.sectionLabel}
            />
          </View>
        }
        ListEmptyComponent={
          <EmptyState
            glyph="✓"
            title="Nenhuma entrega por aqui"
            message="Quando a base atribuir entregas, elas aparecem nesta lista na ordem da rota."
          />
        }
        renderItem={({ item, index }) => (
          <TouchableOpacity
            style={styles.item}
            onPress={() => onOpenDelivery(item.delivery_id)}
            accessibilityRole="button"
            accessibilityLabel={`Entrega para ${item.customer_name}`}
            activeOpacity={0.75}
          >
            <View style={[styles.statusBar, { backgroundColor: statusBarColor(item.status) }]} />
            <View style={styles.itemIndex}>
              <Text style={styles.itemIndexText}>{index + 1}</Text>
            </View>
            <View style={styles.itemBody}>
              <Text style={styles.customer} numberOfLines={1}>
                {item.customer_name}
              </Text>
              <Text style={styles.address} numberOfLines={2}>
                {item.address}
              </Text>
              <View style={styles.itemFooter}>
                <StatusChip status={item.status} />
              </View>
            </View>
            <Text style={styles.chevron}>›</Text>
          </TouchableOpacity>
        )}
        ItemSeparatorComponent={() => <View style={styles.separator} />}
      />
    </View>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.background },
  list: { paddingHorizontal: spacing.lg },
  topBar: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    marginBottom: spacing.md,
  },
  topText: { flex: 1 },
  eyebrow: {
    color: colors.brand,
    fontSize: 11,
    fontWeight: "900",
    letterSpacing: 2.2,
    textTransform: "uppercase",
  },
  title: {
    color: colors.foreground,
    fontSize: typography.h1,
    fontWeight: "900",
    letterSpacing: -0.7,
    marginTop: 2,
  },
  assistantButton: {
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
    borderWidth: 1,
    borderColor: colors.borderStrong,
    backgroundColor: colors.surface,
    borderRadius: radius.full,
    paddingHorizontal: spacing.md,
    height: 40,
  },
  assistantGlyph: { color: colors.brand, fontSize: 14 },
  assistantLabel: { color: colors.foreground, fontSize: typography.caption, fontWeight: "800" },
  pressed: { opacity: 0.7 },
  connectionRow: { marginBottom: spacing.md },
  heroCard: { padding: spacing.lg },
  heroTop: { flexDirection: "row", justifyContent: "space-between", alignItems: "flex-start" },
  heroLabel: {
    color: colors.mutedForeground,
    fontSize: typography.caption,
    fontWeight: "700",
    letterSpacing: 0.4,
  },
  percentRow: { flexDirection: "row", alignItems: "flex-end", marginTop: 2 },
  percent: { color: colors.foreground, fontSize: 46, fontWeight: "900", letterSpacing: -2 },
  percentSign: { color: colors.brand, fontSize: typography.h2, fontWeight: "900", marginBottom: 8, marginLeft: 2 },
  heroSub: { color: colors.mutedForeground, fontSize: typography.label, marginTop: 2 },
  heroRight: {
    alignItems: "center",
    backgroundColor: colors.backgroundSecondary,
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: radius.lg,
    paddingHorizontal: spacing.lg,
    paddingVertical: spacing.md,
    minWidth: 78,
  },
  heroRightValue: { color: colors.brand, fontSize: typography.h1, fontWeight: "900" },
  heroRightLabel: { color: colors.textSubtle, fontSize: 10, fontWeight: "700", letterSpacing: 0.6, textTransform: "uppercase" },
  track: {
    height: 10,
    borderRadius: radius.full,
    backgroundColor: colors.surfaceMuted,
    overflow: "hidden",
    marginTop: spacing.lg,
  },
  trackFill: { height: "100%", borderRadius: radius.full, backgroundColor: colors.brand },
  statsRow: {
    flexDirection: "row",
    alignItems: "center",
    marginTop: spacing.lg,
    paddingTop: spacing.md,
    borderTopWidth: 1,
    borderTopColor: colors.hairline,
  },
  stat: { flex: 1, alignItems: "center" },
  statValue: { color: colors.foreground, fontSize: typography.h3, fontWeight: "900" },
  statLabel: { color: colors.textSubtle, fontSize: 10, fontWeight: "700", letterSpacing: 0.6, textTransform: "uppercase", marginTop: 2 },
  statDivider: { width: 1, height: 24, backgroundColor: colors.hairline },
  availabilityRow: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    marginTop: spacing.lg,
    paddingTop: spacing.md,
    borderTopWidth: 1,
    borderTopColor: colors.hairline,
    gap: spacing.md,
  },
  availabilityChip: {
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
    borderRadius: radius.full,
    paddingHorizontal: spacing.md,
    paddingVertical: 6,
  },
  availabilityDot: { width: 7, height: 7, borderRadius: 4 },
  availabilityText: { fontSize: 11, fontWeight: "800", letterSpacing: 0.4, textTransform: "uppercase" },
  availabilityButton: {
    borderWidth: 1,
    borderColor: colors.borderStrong,
    borderRadius: radius.md,
    paddingHorizontal: spacing.md,
    paddingVertical: spacing.sm,
    minHeight: 40,
    justifyContent: "center",
  },
  availabilityButtonText: { color: colors.foreground, fontSize: typography.caption, fontWeight: "800" },
  busy: { opacity: 0.5 },
  heroAction: { marginTop: spacing.lg },
  sectionLabel: { marginTop: spacing.xxl },
  item: {
    flexDirection: "row",
    alignItems: "center",
    gap: spacing.md,
    backgroundColor: colors.surface,
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: radius.xl,
    paddingVertical: spacing.lg,
    paddingLeft: spacing.lg,
    paddingRight: spacing.md,
    overflow: "hidden",
  },
  statusBar: { position: "absolute", left: 0, top: 0, bottom: 0, width: 3 },
  itemIndex: {
    width: 34,
    height: 34,
    borderRadius: 17,
    backgroundColor: colors.backgroundSecondary,
    borderWidth: 1,
    borderColor: colors.border,
    alignItems: "center",
    justifyContent: "center",
  },
  itemIndexText: { color: colors.foreground, fontSize: typography.label, fontWeight: "900" },
  itemBody: { flex: 1 },
  customer: { color: colors.foreground, fontSize: typography.h3, fontWeight: "800", letterSpacing: -0.2 },
  address: { color: colors.mutedForeground, fontSize: typography.bodySm, lineHeight: 19, marginTop: 3 },
  itemFooter: { marginTop: spacing.sm },
  chevron: { color: colors.textSubtle, fontSize: 26, fontWeight: "300", marginLeft: 2 },
  separator: { height: spacing.sm },
});
