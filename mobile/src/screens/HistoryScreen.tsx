/**
 * HistoryScreen — entregas concluídas/falhas (somente leitura).
 *
 * Honestidade dos dados (inalterada):
 * - a lista vem de `GET /driver/history` (estados finais, escopados pelo token);
 * - data inválida não é inventada: aparece "data não registrada";
 * - comprovante é mostrado como contagem/assinatura, sem thumbnail.
 *
 * Visual: resumo em métricas de vidro, linhas com status e estados de
 * carregamento/erro/vazio consistentes com o resto do app.
 */

import React from "react";
import { FlatList, RefreshControl, StyleSheet, Text, View } from "react-native";

import AppNav from "../components/layout/AppNav";
import type { TabKey } from "../components/layout/GlassTabBar";
import Button from "../components/ui/Button";
import EmptyState from "../components/ui/EmptyState";
import ErrorState from "../components/ui/ErrorState";
import GlassCard from "../components/ui/GlassCard";
import Glyph from "../components/ui/Glyph";
import LoadingState from "../components/ui/LoadingState";
import MetricCard from "../components/ui/MetricCard";
import Screen from "../components/ui/Screen";
import StatusChip from "../components/ui/StatusChip";
import { useResponsive } from "../hooks/useResponsive";
import { formatHistoryDate, historySummary, type HistoryItem } from "../logic/history";
import { colors, glass, radius, spacing, typography } from "../theme";
import { gridItemWidth } from "../theme/responsive";

interface Props {
  items: HistoryItem[];
  loading: boolean;
  refreshing?: boolean;
  error?: string | null;
  hasMore: boolean;
  onRefresh: () => void;
  onLoadMore: () => void;
  /** Navegação entre abas (barra inferior / rail). */
  onOpenToday?: () => void;
  onOpenDeliveries?: () => void;
  onOpenProfile?: () => void;
}

function HistoryRow({ item }: { item: HistoryItem }) {
  const date = formatHistoryDate(item.deliveredAt);
  const meta: string[] = [];
  if (date) meta.push(date);
  else meta.push("Data não registrada");
  if (item.photoCount > 0) meta.push(`${item.photoCount} foto${item.photoCount > 1 ? "s" : ""}`);
  if (item.hasSignature) meta.push("Assinatura");

  return (
    <GlassCard style={styles.row} padded={false}>
      <View style={styles.rowInner}>
        <View style={styles.rowTop}>
          <Text style={styles.name} numberOfLines={2}>
            {item.customerName}
          </Text>
          <StatusChip status={item.status} small />
        </View>

        {item.addressText ? (
          <View style={styles.addressRow}>
            <Glyph name="pin" size={13} color={colors.mutedForeground} />
            <Text style={styles.address} numberOfLines={2}>
              {item.addressText}
            </Text>
          </View>
        ) : null}

        <View style={styles.metaRow}>
          {meta.map((entry, index) => (
            <View key={`${entry}-${index}`} style={styles.metaPill}>
              <Text style={styles.meta} numberOfLines={1}>
                {entry}
              </Text>
            </View>
          ))}
        </View>
      </View>
    </GlassCard>
  );
}

export default function HistoryScreen({
  items,
  loading,
  refreshing,
  error,
  hasMore,
  onRefresh,
  onLoadMore,
  onOpenToday,
  onOpenDeliveries,
  onOpenProfile,
}: Props) {
  const responsive = useResponsive();
  const summary = historySummary(items);

  const contentWidth =
    Math.min(
      responsive.width - responsive.gutter * 2 - responsive.sidebarInset,
      responsive.contentMaxWidth ?? Number.MAX_SAFE_INTEGER,
    ) || responsive.width - responsive.gutter * 2;
  const metricColumns = responsive.isTablet ? 3 : responsive.compact ? 1 : 2;
  const metricWidth = gridItemWidth(contentWidth, metricColumns, 0, spacing.sm);

  const goTab = (tab: TabKey) => {
    if (tab === "today") onOpenToday?.();
    else if (tab === "deliveries") onOpenDeliveries?.();
    else if (tab === "profile") onOpenProfile?.();
  };

  return (
    <Screen nav={<AppNav active="history" onNavigate={goTab} testIDPrefix="history-tab" />}>
      <FlatList
        data={items}
        keyExtractor={(item) => item.deliveryId}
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
          <View style={styles.header}>
            <View style={styles.titleRow}>
              <View>
                <Text style={styles.title} allowFontScaling maxFontSizeMultiplier={1.2}>
                  Histórico
                </Text>
                <Text style={styles.subtitle}>Entregas finalizadas e sincronizadas</Text>
              </View>
              <View style={styles.titleBadge}>
                <Glyph name="history" size={19} color={colors.brand} />
              </View>
            </View>

            <View style={styles.metricsGrid}>
              <MetricCard
                label="Entregues"
                value={summary.delivered}
                tone="success"
                glyph="check"
                style={{ width: metricWidth }}
              />
              <MetricCard
                label="Falhas"
                value={summary.failed}
                tone={summary.failed > 0 ? "danger" : "default"}
                glyph="alert"
                style={{ width: metricWidth }}
              />
              {responsive.isTablet ? (
                <MetricCard
                  label="Nesta lista"
                  value={items.length}
                  glyph="route"
                  style={{ width: metricWidth }}
                />
              ) : null}
            </View>

            {error ? (
              <View style={styles.errorWrap}>
                <ErrorState
                  tone="warning"
                  title="Não foi possível atualizar"
                  message={error}
                  onRetry={onRefresh}
                  retryLabel="Tentar de novo"
                />
              </View>
            ) : null}
          </View>
        }
        ListEmptyComponent={
          loading ? (
            <LoadingState label="Carregando histórico…" skeleton={3} />
          ) : (
            <EmptyState
              glyph="history"
              title="Nenhuma entrega finalizada"
              message="Entregas concluídas ou com falha aparecem aqui depois de sincronizadas."
            />
          )
        }
        renderItem={({ item }) => <HistoryRow item={item} />}
        ItemSeparatorComponent={() => <View style={styles.separator} />}
        ListFooterComponent={
          hasMore ? (
            <View style={styles.footer}>
              <Button
                title={loading ? "Carregando…" : "Carregar mais"}
                onPress={onLoadMore}
                variant="glass"
                disabled={loading}
                testID="history-load-more"
              />
            </View>
          ) : items.length > 0 ? (
            <Text style={styles.endNote}>Fim da lista · puxe para atualizar</Text>
          ) : null
        }
      />
    </Screen>
  );
}

const styles = StyleSheet.create({
  list: { flex: 1 },
  content: { paddingBottom: spacing.xxl, flexGrow: 1 },
  header: { marginBottom: spacing.md },
  titleRow: { flexDirection: "row", alignItems: "center", justifyContent: "space-between", gap: spacing.md },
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
  metricsGrid: { flexDirection: "row", flexWrap: "wrap", gap: spacing.sm, marginTop: spacing.lg },
  errorWrap: { marginTop: spacing.lg },
  row: { overflow: "hidden" },
  rowInner: { padding: spacing.lg, gap: spacing.xs },
  rowTop: { flexDirection: "row", alignItems: "flex-start", justifyContent: "space-between", gap: spacing.sm },
  name: { flex: 1, color: colors.foreground, fontSize: typography.body, fontWeight: "700" },
  addressRow: { flexDirection: "row", alignItems: "flex-start", gap: 6, marginTop: 2 },
  address: { flex: 1, color: colors.mutedForeground, fontSize: typography.bodySm, lineHeight: 19 },
  metaRow: { flexDirection: "row", flexWrap: "wrap", gap: spacing.xs + 2, marginTop: spacing.sm },
  metaPill: {
    backgroundColor: glass.surfaceSoft,
    borderWidth: 1,
    borderColor: glass.border,
    borderRadius: radius.full,
    paddingHorizontal: spacing.sm + 2,
    paddingVertical: 3,
  },
  meta: { color: colors.mutedForeground, fontSize: typography.micro, fontWeight: "600" },
  separator: { height: spacing.sm },
  footer: { marginTop: spacing.md },
  endNote: {
    color: colors.mutedForeground,
    fontSize: typography.micro,
    textAlign: "center",
    marginTop: spacing.lg,
  },
});
