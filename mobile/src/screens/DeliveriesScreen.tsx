/**
 * DeliveriesScreen — a aba "Entregas": a lista operacional, focada em executar.
 *
 * Por que uma tela separada de Início:
 * - o Início responde "como está o meu dia" (progresso, disponibilidade,
 *   próxima parada);
 * - esta tela responde "o que eu faço agora": todas as paradas, filtráveis,
 *   com a situação real de cada uma e o selo de quem ainda não subiu.
 *
 * Regras de honestidade:
 * - a lista vem do backend/cache da rota; nada é inventado aqui;
 * - "Aguardando sincronização" só aparece quando existe ação pendente na fila
 *   offline para aquela entrega (`pendingSyncIds`), nunca por status;
 * - filtro que ficou vazio volta para "Todas" em vez de fingir rota vazia;
 * - a ordem exibida é a da rota — filtrar não reordena.
 *
 * Responsividade: chips rolam na horizontal (nunca comprimem rótulo), o card
 * empilha ações em tela estreita e a lista é virtualizada (`FlatList`).
 */

import React, { useMemo, useState } from "react";
import { FlatList, RefreshControl, ScrollView, StyleSheet, Text, View } from "react-native";

import AppNav from "../components/layout/AppNav";
import type { TabKey } from "../components/layout/GlassTabBar";
import type { ConnectionMode } from "../components/ui/ConnectionIndicator";
import Button from "../components/ui/Button";
import DeliveryCard from "../components/ui/DeliveryCard";
import EmptyState from "../components/ui/EmptyState";
import ErrorState from "../components/ui/ErrorState";
import GlassCard from "../components/ui/GlassCard";
import Glyph from "../components/ui/Glyph";
import LoadingState from "../components/ui/LoadingState";
import PressableScale from "../components/ui/PressableScale";
import Screen from "../components/ui/Screen";
import { useResponsive } from "../hooks/useResponsive";
import {
  DELIVERY_FILTER_LABELS,
  DELIVERY_FILTER_ORDER,
  deliveryListCounts,
  filterDeliveries,
  isPendingSync,
  reconcileFilter,
  type DeliveryFilter,
} from "../logic/deliveryList";
import { colors, glass, radius, spacing, typography } from "../theme";
import type { RouteDelivery } from "./RouteTodayScreen";

interface Props {
  deliveries: RouteDelivery[];
  loading?: boolean;
  refreshing?: boolean;
  error?: string | null;
  /** IDs de entrega com ação pendente na fila offline (selo de sincronização). */
  pendingSyncIds?: readonly string[];
  onRefresh: () => void;
  onOpenDelivery: (deliveryId: string) => void;
  onNavigateDelivery?: (delivery: RouteDelivery) => void;
  onOpenToday?: () => void;
  onOpenHistory?: () => void;
  onOpenProfile?: () => void;
  connectionMode?: ConnectionMode;
}

export default function DeliveriesScreen({
  deliveries,
  loading = false,
  refreshing = false,
  error = null,
  pendingSyncIds = [],
  onRefresh,
  onOpenDelivery,
  onNavigateDelivery,
  onOpenToday,
  onOpenHistory,
  onOpenProfile,
  connectionMode,
}: Props) {
  const responsive = useResponsive();
  const [filter, setFilter] = useState<DeliveryFilter>("all");

  const pendingSet = useMemo(() => new Set(pendingSyncIds), [pendingSyncIds]);
  const counts = useMemo(
    () => deliveryListCounts(deliveries, pendingSet),
    [deliveries, pendingSet],
  );
  // O filtro escolhido nunca "prende" o entregador numa tela vazia quando há
  // entregas em outras situações.
  const activeFilter = reconcileFilter(filter, counts);
  const visible = useMemo(
    () => filterDeliveries(deliveries, activeFilter, pendingSet),
    [deliveries, activeFilter, pendingSet],
  );

  const goTab = (tab: TabKey) => {
    if (tab === "today") onOpenToday?.();
    else if (tab === "history") onOpenHistory?.();
    else if (tab === "profile") onOpenProfile?.();
  };

  return (
    <Screen nav={<AppNav active="deliveries" onNavigate={goTab} testIDPrefix="deliveries-tab" />}>
      <FlatList
        data={visible}
        keyExtractor={(item) => item.delivery_id}
        style={styles.list}
        showsVerticalScrollIndicator={false}
        contentContainerStyle={styles.content}
        refreshControl={
          <RefreshControl
            refreshing={Boolean(refreshing)}
            onRefresh={onRefresh}
            tintColor={colors.brand}
            colors={[colors.brand]}
            progressBackgroundColor={colors.surface}
          />
        }
        ListHeaderComponent={
          <View>
            <View style={styles.titleRow}>
              <View style={styles.titleText}>
                <Text style={styles.title} allowFontScaling maxFontSizeMultiplier={1.2}>
                  Entregas
                </Text>
                <Text style={styles.subtitle}>Todas as paradas da sua rota de hoje</Text>
              </View>
              <View style={styles.titleBadge}>
                <Glyph name="route" size={19} color={colors.brand} />
              </View>
            </View>

            {loading && deliveries.length === 0 ? (
              <View style={styles.loadingWrap}>
                <LoadingState label="Carregando entregas…" skeleton={3} />
              </View>
            ) : null}

            {error ? (
              <View style={styles.errorWrap}>
                <ErrorState
                  tone="warning"
                  title="Não foi possível atualizar a rota"
                  message={error}
                  onRetry={onRefresh}
                  retryLabel="Tentar de novo"
                />
              </View>
            ) : null}

            {counts.pendingSync > 0 ? (
              <GlassCard tone="brand" style={styles.syncCard}>
                <View style={styles.syncRow}>
                  <Glyph name="signal" size={16} color={colors.brand} />
                  <Text style={styles.syncText}>
                    {counts.pendingSync} entrega{counts.pendingSync > 1 ? "s" : ""} com ação salva
                    neste aparelho aguardando envio ao servidor.
                  </Text>
                </View>
              </GlassCard>
            ) : null}

            <FilterChips
              active={activeFilter}
              counts={counts}
              onSelect={setFilter}
              compact={responsive.compact}
            />
          </View>
        }
        ListEmptyComponent={
          loading && deliveries.length === 0 ? null : deliveries.length === 0 ? (
            <EmptyState
              glyph="route"
              tone="brand"
              title="Nenhuma entrega por aqui"
              message="Quando a base atribuir entregas, elas aparecem nesta lista na ordem da rota."
            />
          ) : (
            <EmptyState
              glyph="check"
              title="Nada nesta situação"
              message={`Não há entregas em "${DELIVERY_FILTER_LABELS[activeFilter]}". Toque em "Todas" para ver a rota completa.`}
            />
          )
        }
        renderItem={({ item, index }) => (
          <View style={styles.cardGap}>
            <DeliveryCard
              delivery={item}
              index={index + 1}
              onPress={() => onOpenDelivery(item.delivery_id)}
              onNavigate={onNavigateDelivery ? () => onNavigateDelivery(item) : undefined}
              compact={responsive.compact}
              pendingSync={isPendingSync(item.delivery_id, pendingSet)}
            />
          </View>
        )}
        ListFooterComponent={
          deliveries.length > 0 ? (
            <View style={styles.footer}>
              {connectionMode === "offline" ? (
                <Text style={styles.footerNote}>
                  Sem conexão — a rota exibida é a última sincronizada e as ações ficam na fila.
                </Text>
              ) : (
                <Text style={styles.footerNote}>Puxe para baixo para atualizar a rota.</Text>
              )}
            </View>
          ) : null
        }
      />
    </Screen>
  );
}

/**
 * Chips de filtro com contador. Rolagem horizontal para nunca comprimir rótulo
 * (com fonte ampliada o texto continua legível em vez de virar reticências).
 */
function FilterChips({
  active,
  counts,
  onSelect,
  compact,
}: {
  active: DeliveryFilter;
  counts: ReturnType<typeof deliveryListCounts>;
  onSelect: (filter: DeliveryFilter) => void;
  compact: boolean;
}) {
  return (
    <ScrollView
      horizontal
      showsHorizontalScrollIndicator={false}
      style={styles.chipScroll}
      contentContainerStyle={styles.chipRow}
      accessibilityRole="tablist"
    >
      {DELIVERY_FILTER_ORDER.map((filter) => {
        const selected = filter === active;
        const count = counts[filter];
        return (
          <PressableScale
            key={filter}
            onPress={() => onSelect(filter)}
            testID={`deliveries-filter-${filter}`}
            accessibilityRole="button"
            accessibilityLabel={`Filtrar por ${DELIVERY_FILTER_LABELS[filter]}, ${count} entrega${count === 1 ? "" : "s"}`}
            accessibilityState={{ selected }}
            style={[
              styles.chip,
              compact && styles.chipCompact,
              selected && styles.chipSelected,
              count === 0 && !selected && styles.chipEmpty,
            ]}
          >
            <Text
              style={[styles.chipLabel, selected && styles.chipLabelSelected]}
              numberOfLines={1}
              allowFontScaling
              maxFontSizeMultiplier={1.25}
            >
              {DELIVERY_FILTER_LABELS[filter]}
            </Text>
            <View style={[styles.chipCount, selected && styles.chipCountSelected]}>
              <Text style={[styles.chipCountText, selected && styles.chipCountTextSelected]}>
                {count}
              </Text>
            </View>
          </PressableScale>
        );
      })}
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  list: { flex: 1 },
  content: { paddingBottom: spacing.xxl, flexGrow: 1 },
  titleRow: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    gap: spacing.md,
  },
  titleText: { flex: 1 },
  title: { color: colors.foreground, fontSize: typography.h1, fontWeight: "800", letterSpacing: -0.4 },
  subtitle: { color: colors.mutedForeground, fontSize: typography.caption, marginTop: 2 },
  titleBadge: {
    width: 44,
    height: 44,
    borderRadius: radius.md,
    borderWidth: 1,
    borderColor: "rgba(249, 115, 22, 0.32)",
    backgroundColor: colors.brandSoft,
    alignItems: "center",
    justifyContent: "center",
  },
  loadingWrap: { marginTop: spacing.lg },
  errorWrap: { marginTop: spacing.lg },
  syncCard: { marginTop: spacing.lg, padding: spacing.md },
  syncRow: { flexDirection: "row", alignItems: "flex-start", gap: spacing.sm },
  syncText: { flex: 1, color: colors.foreground, fontSize: typography.caption, lineHeight: 18 },
  chipScroll: { marginTop: spacing.lg, marginBottom: spacing.md, flexGrow: 0 },
  chipRow: { gap: spacing.sm, paddingRight: spacing.md, alignItems: "center" },
  chip: {
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
    minHeight: 40,
    paddingHorizontal: spacing.md,
    borderRadius: radius.full,
    borderWidth: 1,
    borderColor: glass.border,
    backgroundColor: glass.surfaceSoft,
  },
  chipCompact: { minHeight: 44, paddingHorizontal: spacing.md },
  chipSelected: { borderColor: "rgba(249, 115, 22, 0.5)", backgroundColor: colors.brandSoft },
  chipEmpty: { opacity: 0.55 },
  chipLabel: { color: colors.mutedForeground, fontSize: typography.label, fontWeight: "700" },
  chipLabelSelected: { color: colors.brand },
  chipCount: {
    minWidth: 20,
    paddingHorizontal: 5,
    borderRadius: radius.full,
    backgroundColor: "rgba(255,255,255,0.08)",
    alignItems: "center",
    justifyContent: "center",
  },
  chipCountSelected: { backgroundColor: "rgba(249, 115, 22, 0.28)" },
  chipCountText: { color: colors.mutedForeground, fontSize: typography.micro, fontWeight: "800" },
  chipCountTextSelected: { color: colors.brandHover },
  cardGap: { marginBottom: spacing.sm },
  footer: { marginTop: spacing.md },
  footerNote: {
    color: colors.mutedForeground,
    fontSize: typography.micro,
    textAlign: "center",
    lineHeight: 16,
  },
});
