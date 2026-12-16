/**
 * DeliveriesScreen — a aba "Entregas": a lista operacional, focada em executar.
 *
 * Por que uma tela separada de Início:
 * - o Início responde "como está o meu dia" (progresso, disponibilidade,
 *   próxima parada);
 * - esta tela responde "o que eu faço agora": todas as paradas, filtráveis e
 *   pesquisáveis, com a situação real de cada uma e o selo de quem ainda não
 *   subiu.
 *
 * Regras de honestidade:
 * - a lista vem do backend/cache da rota; nada é inventado aqui;
 * - "Aguardando sincronização" só aparece quando existe ação pendente na fila
 *   offline para aquela entrega (`pendingSyncIds`), nunca por status;
 * - busca e filtro são locais e preservam a ordem e a numeração da rota;
 * - a contagem dos chips acompanha o resultado da busca, nunca a rota inteira
 *   escondida pelo texto digitado.
 */

import React, { useMemo, useState } from "react";
import {
  FlatList,
  RefreshControl,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  View,
} from "react-native";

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
  searchDeliveries,
  type DeliveryFilter,
} from "../logic/deliveryList";
import { colors, fonts, radius, spacing, typography } from "../theme";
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

const CLOSED_STATUSES = ["DELIVERED", "FAILED", "CANCELLED", "CANCELED"];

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
  const [query, setQuery] = useState("");

  const pendingSet = useMemo(() => new Set(pendingSyncIds), [pendingSyncIds]);
  const searched = useMemo(() => searchDeliveries(deliveries, query), [deliveries, query]);
  const counts = useMemo(
    () => deliveryListCounts(searched, pendingSet),
    [searched, pendingSet],
  );
  // O filtro escolhido nunca "prende" o entregador numa tela vazia quando há
  // entregas em outras situações.
  const activeFilter = reconcileFilter(filter, counts);
  const visible = useMemo(
    () => filterDeliveries(searched, activeFilter, pendingSet),
    [searched, activeFilter, pendingSet],
  );
  const routePositions = useMemo(() => {
    const map = new Map<string, number>();
    deliveries.forEach((delivery, index) => map.set(delivery.delivery_id, index));
    return map;
  }, [deliveries]);
  const nextOpenId = useMemo(
    () => deliveries.find((delivery) => !CLOSED_STATUSES.includes(delivery.status))?.delivery_id,
    [deliveries],
  );

  const trimmedQuery = query.trim();
  const searching = trimmedQuery.length > 0;
  const noSearchResults = searching && searched.length === 0 && deliveries.length > 0;

  const goTab = (tab: TabKey) => {
    if (tab === "today") onOpenToday?.();
    else if (tab === "history") onOpenHistory?.();
    else if (tab === "profile") onOpenProfile?.();
  };

  return (
    <Screen topInset nav={<AppNav active="deliveries" onNavigate={goTab} testIDPrefix="deliveries-tab" />}>
      <FlatList
        data={visible}
        keyExtractor={(item) => item.delivery_id}
        style={styles.list}
        showsVerticalScrollIndicator={false}
        contentContainerStyle={styles.content}
        keyboardShouldPersistTaps="handled"
        refreshControl={
          <RefreshControl
            refreshing={Boolean(refreshing)}
            onRefresh={onRefresh}
            tintColor={colors.brand}
            colors={[colors.brand]}
            progressBackgroundColor={colors.surfaceCard}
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
              {deliveries.length > 0 ? (
                <View style={styles.countPill}>
                  <Text style={styles.countPillText}>
                    {searching ? `${searched.length} de ${deliveries.length}` : `${deliveries.length}`}
                  </Text>
                </View>
              ) : null}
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
              <GlassCard tone="warning" style={styles.syncCard}>
                <View style={styles.syncRow}>
                  <Glyph name="sync" size={17} color={colors.gold} />
                  <Text style={styles.syncText}>
                    {counts.pendingSync} entrega{counts.pendingSync > 1 ? "s" : ""} com ação salva
                    neste aparelho aguardando envio ao servidor.
                  </Text>
                </View>
              </GlassCard>
            ) : null}

            <View style={styles.searchBox}>
              <Glyph name="search" size={18} color={colors.faint} />
              <TextInput
                value={query}
                onChangeText={setQuery}
                placeholder="Buscar por cliente, endereço ou pedido"
                placeholderTextColor={colors.faint}
                style={styles.searchInput}
                autoCapitalize="none"
                autoCorrect={false}
                returnKeyType="search"
                accessibilityLabel="Buscar entregas por cliente, endereço ou número do pedido"
                testID="deliveries-search"
                allowFontScaling
                maxFontSizeMultiplier={1.25}
              />
              {query.length > 0 ? (
                <PressableScale
                  onPress={() => setQuery("")}
                  accessibilityLabel="Limpar busca"
                  testID="deliveries-search-clear"
                  style={styles.searchClear}
                  scaleTo={0.92}
                >
                  <Glyph name="close" size={16} color={colors.mutedForeground} />
                </PressableScale>
              ) : null}
            </View>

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
          ) : noSearchResults ? (
            <EmptyState
              glyph="search"
              title="Nada encontrado"
              message={`Nenhuma entrega corresponde a “${trimmedQuery}”. Tente outro nome, endereço ou número de pedido.`}
            >
              <Button
                title="Limpar busca"
                variant="secondary"
                size="sm"
                icon="close"
                onPress={() => setQuery("")}
                testID="deliveries-search-empty-clear"
              />
            </EmptyState>
          ) : (
            <EmptyState
              glyph="check"
              title="Nada nesta situação"
              message={`Não há entregas em “${DELIVERY_FILTER_LABELS[activeFilter]}”. Toque em “Todas” para ver a rota completa.`}
            />
          )
        }
        renderItem={({ item, index }) => (
          <View style={styles.cardGap}>
            <DeliveryCard
              delivery={item}
              index={(routePositions.get(item.delivery_id) ?? index) + 1}
              onPress={() => onOpenDelivery(item.delivery_id)}
              onNavigate={onNavigateDelivery ? () => onNavigateDelivery(item) : undefined}
              compact={responsive.compact}
              highlighted={item.delivery_id === nextOpenId}
              pendingSync={isPendingSync(item.delivery_id, pendingSet)}
            />
          </View>
        )}
        ListFooterComponent={
          deliveries.length > 0 && visible.length > 0 ? (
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
      keyboardShouldPersistTaps="handled"
    >
      {DELIVERY_FILTER_ORDER.map((filter) => {
        const selected = filter === active;
        const count = counts[filter];
        return (
          <PressableScale
            key={filter}
            onPress={() => onSelect(filter)}
            testID={`deliveries-filter-${filter}`}
            accessibilityRole="tab"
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
  title: {
    fontFamily: fonts.display,
    color: colors.foreground,
    fontSize: typography.h1,
    fontWeight: "800",
    letterSpacing: -0.4,
  },
  subtitle: { color: colors.mutedForeground, fontSize: typography.label, marginTop: 3 },
  countPill: {
    minHeight: 32,
    borderRadius: radius.full,
    borderWidth: 1,
    borderColor: colors.border,
    backgroundColor: colors.surfaceCard,
    paddingHorizontal: spacing.md,
    alignItems: "center",
    justifyContent: "center",
  },
  countPillText: {
    color: colors.mutedForeground,
    fontSize: typography.caption,
    fontWeight: "700",
    fontVariant: ["tabular-nums"],
  },
  loadingWrap: { marginTop: spacing.lg },
  errorWrap: { marginTop: spacing.lg },
  syncCard: { marginTop: spacing.lg, padding: spacing.md },
  syncRow: { flexDirection: "row", alignItems: "flex-start", gap: spacing.sm },
  syncText: { flex: 1, color: colors.foreground, fontSize: typography.caption, lineHeight: 18 },
  searchBox: {
    flexDirection: "row",
    alignItems: "center",
    gap: spacing.sm,
    minHeight: 48,
    marginTop: spacing.lg,
    paddingLeft: spacing.md,
    paddingRight: spacing.xs,
    borderRadius: radius.control,
    borderWidth: 1,
    borderColor: colors.border,
    backgroundColor: colors.surfaceInset,
  },
  searchInput: {
    flex: 1,
    minHeight: 46,
    color: colors.foreground,
    fontFamily: fonts.text,
    fontSize: typography.bodySm,
    paddingVertical: spacing.sm,
  },
  searchClear: {
    width: 44,
    height: 44,
    alignItems: "center",
    justifyContent: "center",
  },
  chipScroll: { marginTop: spacing.md, marginBottom: spacing.md, flexGrow: 0 },
  chipRow: { gap: spacing.sm, paddingRight: spacing.md, alignItems: "center" },
  chip: {
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
    minHeight: 44,
    paddingHorizontal: spacing.md,
    borderRadius: radius.full,
    borderWidth: 1,
    borderColor: colors.border,
    backgroundColor: colors.surfaceCard,
  },
  chipCompact: { paddingHorizontal: spacing.md },
  chipSelected: { borderColor: colors.brandBorder, backgroundColor: colors.brandSoft },
  // Filtro sem resultado continua legível (sem opacidade no texto, que
  // derrubaria o contraste abaixo de AA). A diferença é só a superfície.
  chipEmpty: { backgroundColor: colors.surfaceInset, borderColor: colors.border },
  chipLabel: { color: colors.mutedForeground, fontSize: typography.label, fontWeight: "600" },
  chipLabelSelected: { color: colors.brand, fontWeight: "700" },
  chipCount: {
    minWidth: 20,
    paddingHorizontal: 5,
    borderRadius: radius.full,
    backgroundColor: colors.surface,
    alignItems: "center",
    justifyContent: "center",
  },
  chipCountSelected: { backgroundColor: colors.brandBorder },
  chipCountText: {
    color: colors.mutedForeground,
    fontSize: typography.micro,
    fontWeight: "800",
    fontVariant: ["tabular-nums"],
  },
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
