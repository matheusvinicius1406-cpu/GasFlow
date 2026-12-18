/**
 * RouteTodayScreen — centro operacional do entregador (Dashboard).
 *
 * Hierarquia (uma mão, sol forte, tela pequena):
 *   1. Quem sou eu + estado real da conexão/GPS.
 *   2. Situação do dia: disponibilidade, progresso e contadores.
 *   3. Próxima entrega em destaque (abrir/navegar).
 *   4. Lista da rota.
 *
 * Regras de honestidade (inalteradas):
 * - disponibilidade exibida é a confirmada pelo servidor;
 * - GPS vem de `LocationState`; leitura velha NUNCA aparece como atual;
 * - distância só quando o servidor calculou (`todayDistanceKm`) ou quando há as
 *   duas coordenadas — e sempre rotulada como linha reta;
 * - carregamento/erro/sem dados nunca viram "0 de 0".
 */

import React from "react";
import { FlatList, StyleSheet, Text, View } from "react-native";

import AppNav from "../components/layout/AppNav";
import type { TabKey } from "../components/layout/GlassTabBar";
import Button from "../components/ui/Button";
import ConnectionIndicator, { type ConnectionMode } from "../components/ui/ConnectionIndicator";
import DeliveryCard from "../components/ui/DeliveryCard";
import EmptyState from "../components/ui/EmptyState";
import ErrorState from "../components/ui/ErrorState";
import GlassCard from "../components/ui/GlassCard";
import Glyph from "../components/ui/Glyph";
import GpsIndicator from "../components/ui/GpsIndicator";
import LoadingState from "../components/ui/LoadingState";
import MetricCard from "../components/ui/MetricCard";
import PressableScale from "../components/ui/PressableScale";
import Screen from "../components/ui/Screen";
import StatusChip from "../components/ui/StatusChip";
import {
  type DriverAvailability,
  availabilityActionLabel,
  availabilityLabel,
  isPaused,
} from "../logic/availability";
import { straightLineDistance } from "../logic/location/geo";
import type { LocationState } from "../logic/location/provider";
import { resolveRouteView } from "../logic/routeViewState";
import { useResponsive } from "../hooks/useResponsive";
import { colors, fonts, radius, spacing, typography } from "../theme";
import { gridItemWidth } from "../theme/responsive";

export interface RouteDelivery {
  delivery_id: string;
  customer_name: string;
  address: string;
  status: string;
  /** Coordenada do endereço quando o backend a possui (senão null). */
  latitude?: number | null;
  longitude?: number | null;
}

export type { ConnectionMode };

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
  /** Nome do entregador (vem do /driver/me) — usado na saudação. */
  driverName?: string | null;
  /** Conexão ativa resolvida no boot (LAN/nuvem/offline). */
  connectionMode?: ConnectionMode;
  /** Estado real da localização (cache de GPS nunca é mostrado como atual). */
  locationState?: LocationState | null;
  /** Abre a navegação para a entrega (Waze/Google Maps/mapa do aparelho). */
  onNavigateDelivery?: (delivery: RouteDelivery) => void;
  /** Abre a aba de entregas (lista completa com filtros). */
  onOpenDeliveries?: () => void;
  /** Abre o histórico de entregas finalizadas. */
  onOpenHistory?: () => void;
  /** Abre o perfil/configurações. */
  onOpenProfile?: () => void;
  /** Primeira consulta ao servidor ainda em andamento. */
  loading?: boolean;
  /** Última consulta ao servidor falhou (há ou não snapshot local). */
  dataError?: boolean;
  /** Epoch ms da última consulta bem-sucedida. */
  lastUpdatedAt?: number | null;
  /** Recarrega a rota (usado nos estados vazio, velho e de erro). */
  onRetry?: () => void;
}

const PENDING_STATUSES = ["PENDING", "ASSIGNED", "DISPATCHED"];
const ACTIVE_STATUSES = ["EN_ROUTE", "ARRIVED"];
const TERMINAL_STATUSES = ["DELIVERED", "FAILED", "CANCELLED", "CANCELED"];

function greeting(now: Date = new Date()): string {
  const hour = now.getHours();
  if (hour < 12) return "Bom dia";
  if (hour < 18) return "Boa tarde";
  return "Boa noite";
}

function firstName(name: string | null | undefined): string | null {
  const trimmed = (name ?? "").trim();
  if (!trimmed) return null;
  return trimmed.split(/\s+/)[0];
}

function initials(name: string | null | undefined): string {
  const parts = (name ?? "").trim().split(/\s+/).filter(Boolean);
  if (parts.length === 0) return "GF";
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return `${parts[0][0]}${parts[parts.length - 1][0]}`.toUpperCase();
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
  driverName,
  connectionMode = "checking",
  locationState = null,
  onNavigateDelivery,
  onOpenDeliveries,
  onOpenHistory,
  onOpenProfile,
  loading = false,
  dataError = false,
  lastUpdatedAt = null,
  onRetry,
}: Props) {
  const responsive = useResponsive();

  const total = deliveries.length;
  const done = deliveries.filter((d) => d.status === "DELIVERED").length;
  const failed = deliveries.filter((d) => d.status === "FAILED").length;
  const active = deliveries.filter((d) => ACTIVE_STATUSES.includes(d.status)).length;
  const waiting = deliveries.filter((d) => PENDING_STATUSES.includes(d.status)).length;
  const open = deliveries.filter((d) => !TERMINAL_STATUSES.includes(d.status)).length;
  const percent = total > 0 ? Math.round((done / total) * 100) : 0;
  const complete = total > 0 && done === total;
  const allFinished = total > 0 && open === 0;
  const started = active > 0 || done > 0;
  const next = deliveries.find((d) => !TERMINAL_STATUSES.includes(d.status)) ?? null;
  const nextIndex = next ? deliveries.indexOf(next) + 1 : 0;

  const currentFix =
    locationState && (locationState.kind === "valid" || locationState.kind === "imprecise")
      ? locationState.fix
      : null;
  const nextDistance = next
    ? straightLineDistance(currentFix, {
        latitude: next.latitude ?? undefined,
        longitude: next.longitude ?? undefined,
      })
    : null;

  const name = firstName(driverName);
  const paused = isPaused(availability);

  // Estado de dados real: nada de "0 de 0" enquanto carrega ou sem resposta.
  const view = resolveRouteView({
    loading,
    hasSnapshot: lastUpdatedAt !== null,
    lastFetchFailed: dataError,
    lastUpdatedAt,
    count: total,
    connectionMode,
  });

  // Grade de métricas: 1 coluna em telas muito estreitas/fonte grande, 2 no
  // celular e 4 no tablet — nunca 4 colunas espremidas em 320 dp.
  const metricColumns = responsive.isTablet ? 4 : responsive.compact ? 1 : 2;
  const contentWidth =
    Math.min(
      responsive.width - responsive.gutter * 2 - responsive.sidebarInset,
      responsive.contentMaxWidth ?? Number.MAX_SAFE_INTEGER,
    ) || responsive.width - responsive.gutter * 2;
  const metricWidth = gridItemWidth(contentWidth, metricColumns, 0, spacing.sm);
  const stackActions = responsive.compact || contentWidth < 340;

  const routeActionLabel = allFinished
    ? "Rota concluída"
    : started
      ? "Continuar rota"
      : "Iniciar rota";
  const routeActionIcon = allFinished ? "check" : started ? "navigation" : "play";

  const goTab = (tab: TabKey) => {
    if (tab === "deliveries") onOpenDeliveries?.();
    else if (tab === "history") onOpenHistory?.();
    else if (tab === "profile") onOpenProfile?.();
  };

  return (
    <Screen
      topInset
      nav={
        <AppNav
          active="today"
          onNavigate={goTab}
          driverName={driverName}
          connectionMode={connectionMode}
          locationState={locationState}
          availability={availability}
        />
      }
    >
      <FlatList
        data={deliveries}
        keyExtractor={(d) => d.delivery_id}
        style={styles.list}
        showsVerticalScrollIndicator={false}
        contentContainerStyle={styles.listContent}
        ListHeaderComponent={
          <View>
            <View style={styles.header}>
              <View style={styles.headerText}>
                <Text style={styles.greeting} allowFontScaling maxFontSizeMultiplier={1.2}>
                  {greeting()}
                  {name ? `, ${name}` : ""}
                </Text>
                <Text style={styles.greetingSub}>Sua operação de hoje</Text>
              </View>
              <PressableScale
                onPress={() => onOpenProfile?.()}
                accessibilityLabel="Abrir perfil"
                testID="open-profile"
                style={styles.avatar}
              >
                <Text style={styles.avatarText} numberOfLines={1}>
                  {initials(driverName)}
                </Text>
              </PressableScale>
            </View>

            <View style={styles.chipRow}>
              <ConnectionIndicator mode={connectionMode} small />
              <GpsIndicator state={locationState} small />
            </View>

            {view.freshness ? (
              <View style={styles.freshnessRow}>
                <Glyph
                  name="clock"
                  size={13}
                  color={view.status === "stale" ? colors.gold : colors.faint}
                />
                <Text style={styles.freshnessText} numberOfLines={1}>
                  {view.freshness}
                </Text>
              </View>
            ) : null}

            {view.status === "loading" ? (
              <GlassCard style={styles.hero}>
                <LoadingState
                  label="Carregando rota do dia…"
                  message={view.detail ?? undefined}
                  skeleton={2}
                />
              </GlassCard>
            ) : view.status === "error" ? (
              <GlassCard style={styles.hero}>
                <ErrorState
                  title={view.headline}
                  message={view.detail ?? "Não foi possível carregar a rota."}
                  onRetry={view.canRetry ? onRetry : undefined}
                />
              </GlassCard>
            ) : (
              <GlassCard
                strong
                accent={!paused && view.showCounters}
                tone={paused ? "muted" : "brand"}
                style={styles.hero}
              >
                <View style={styles.heroTop}>
                  <View style={styles.heroText}>
                    <Text style={styles.heroLabel}>
                      {view.showCounters ? "Progresso de hoje" : "Aguardando a operação"}
                    </Text>
                    {view.showCounters ? (
                      <Text style={styles.heroValue} allowFontScaling maxFontSizeMultiplier={1.15}>
                        {done}
                        <Text style={styles.heroTotal}> de {total}</Text>
                      </Text>
                    ) : (
                      <Text style={styles.heroHeadline} allowFontScaling maxFontSizeMultiplier={1.15}>
                        {view.headline}
                      </Text>
                    )}
                  </View>
                  {view.showCounters ? (
                    <View
                      style={[styles.percentBadge, complete && styles.percentBadgeDone]}
                      accessible
                      accessibilityLabel={`${percent}% das entregas concluídas`}
                    >
                      <Text style={[styles.percentText, complete && styles.percentTextDone]}>
                        {percent}%
                      </Text>
                    </View>
                  ) : null}
                </View>

                {view.showCounters ? (
                  <View
                    style={styles.track}
                    accessible
                    accessibilityRole="progressbar"
                    accessibilityLabel="Progresso das entregas de hoje"
                    accessibilityValue={{ min: 0, max: 100, now: percent, text: `${percent}%` }}
                  >
                    <View
                      style={[
                        styles.trackFill,
                        { width: `${percent}%` },
                        complete && styles.trackFillDone,
                      ]}
                    />
                  </View>
                ) : view.detail ? (
                  <Text style={styles.heroDetail}>{view.detail}</Text>
                ) : null}

                <View style={styles.availabilityRow}>
                  <View style={[styles.availabilityDot, paused ? styles.dotPaused : styles.dotOnline]} />
                  <Text style={styles.availabilityText} numberOfLines={1}>
                    {availabilityLabel(availability)}
                  </Text>
                  <PressableScale
                    onPress={onToggleAvailability}
                    disabled={availabilityBusy}
                    testID="toggle-availability"
                    accessibilityLabel={availabilityActionLabel(availability)}
                    accessibilityState={{ disabled: availabilityBusy, busy: availabilityBusy }}
                    style={[styles.availabilityButton, availabilityBusy && styles.busy]}
                  >
                    <Glyph
                      name={paused ? "play" : "pause"}
                      size={13}
                      color={colors.foreground}
                    />
                    <Text style={styles.availabilityButtonText}>
                      {availabilityActionLabel(availability)}
                    </Text>
                  </PressableScale>
                </View>

                {failed > 0 ? (
                  <View style={styles.alertRow}>
                    <Glyph name="alert" size={14} color={colors.warning} />
                    <Text style={styles.alertText}>
                      {failed} entrega{failed > 1 ? "s" : ""} com problema. Abra a entrega para ver o motivo.
                    </Text>
                  </View>
                ) : null}

                <View style={styles.heroAction}>
                  {view.status === "empty" ? (
                    onRetry ? (
                      <Button
                        title="Atualizar rota"
                        icon="refresh"
                        onPress={onRetry}
                        testID="refresh-route"
                        accessibilityLabel="Consultar novamente as entregas do dia"
                      />
                    ) : null
                  ) : (
                    <>
                      <Button
                        title={routeActionLabel}
                        icon={routeActionIcon}
                        onPress={onStartRoute}
                        disabled={allFinished}
                        variant={allFinished ? "secondary" : "primary"}
                        testID="start-route"
                        accessibilityLabel={
                          allFinished
                            ? "Rota de hoje concluída"
                            : "Iniciar ou continuar a rota do dia e ativar o rastreamento"
                        }
                      />
                      {onRetry ? (
                        <Button
                          title="Atualizar rota"
                          icon="refresh"
                          variant="glass"
                          size="sm"
                          onPress={onRetry}
                          testID="refresh-route"
                          accessibilityLabel="Consultar novamente as entregas do dia"
                        />
                      ) : null}
                    </>
                  )}
                  {onOpenAssistant ? (
                    <Button
                      title="Assistente"
                      icon="bot"
                      variant="ghost"
                      size="sm"
                      onPress={onOpenAssistant}
                      testID="open-assistant"
                      accessibilityLabel="Abrir assistente de IA"
                    />
                  ) : null}
                </View>
              </GlassCard>
            )}

            {onOpenAssistant && (view.status === "loading" || view.status === "error") ? (
              <Button
                title="Abrir assistente"
                icon="bot"
                variant="secondary"
                size="sm"
                onPress={onOpenAssistant}
                testID="open-assistant"
                style={styles.outsideAssistant}
              />
            ) : null}

            <View style={styles.metricsGrid}>
              <MetricCard
                label="A sair"
                value={view.showCounters ? waiting : "—"}
                glyph="route"
                style={{ width: metricWidth }}
              />
              <MetricCard
                label="Em rota"
                value={view.showCounters ? active : "—"}
                tone="brand"
                glyph="navigation"
                style={{ width: metricWidth }}
              />
              <MetricCard
                label="Concluídas"
                value={view.showCounters ? done : "—"}
                tone="success"
                glyph="check"
                style={{ width: metricWidth }}
              />
              <MetricCard
                label="Falhas"
                value={view.showCounters ? failed : "—"}
                tone={view.showCounters && failed > 0 ? "danger" : "default"}
                glyph="alert"
                style={{ width: metricWidth }}
              />
            </View>

            {typeof todayDistanceKm === "number" ? (
              <View style={styles.distanceRow}>
                <Glyph name="pin" size={14} color={colors.info} />
                <Text style={styles.distanceText}>
                  Hoje: <Text style={styles.distanceValue}>{todayDistanceKm.toFixed(1)} km</Text>{" "}
                  percorridos
                </Text>
              </View>
            ) : null}

            {next ? (
              <GlassCard strong tone="brand" accent style={styles.nextCard}>
                <View style={styles.nextTop}>
                  <Text style={styles.nextLabel} numberOfLines={2}>
                    Próxima entrega · parada {nextIndex} de {total}
                  </Text>
                  <StatusChip status={next.status} small />
                </View>
                <Text style={styles.nextName} numberOfLines={2}>
                  {next.customer_name}
                </Text>
                <View style={styles.nextAddressRow}>
                  <Glyph name="pin" size={14} color={colors.mutedForeground} />
                  <Text style={styles.nextAddress} numberOfLines={3}>
                    {next.address || "Endereço não informado"}
                  </Text>
                </View>
                {nextDistance ? <Text style={styles.nextDistance}>{nextDistance.label} do seu GPS</Text> : null}
                <View style={[styles.nextActions, stackActions && styles.nextActionsStacked]}>
                  <Button
                    title={active > 0 && next.status === "EN_ROUTE" ? "Continuar" : "Abrir entrega"}
                    icon="arrow-right"
                    onPress={() => onOpenDelivery(next.delivery_id)}
                    variant="secondary"
                    size="sm"
                    style={styles.nextButton}
                    accessibilityLabel={`Abrir entrega de ${next.customer_name}`}
                  />
                  {onNavigateDelivery ? (
                    <Button
                      title="Navegar"
                      icon="navigation"
                      onPress={() => onNavigateDelivery(next)}
                      size="sm"
                      style={styles.nextButton}
                      accessibilityLabel={`Navegar até ${next.customer_name}`}
                    />
                  ) : null}
                </View>
              </GlassCard>
            ) : null}

            <View style={styles.sectionRow}>
              <Text style={styles.sectionTitle}>Entregas</Text>
              {view.showCounters ? <Text style={styles.sectionCount}>{total}</Text> : null}
              {onOpenDeliveries ? (
                <PressableScale
                  onPress={onOpenDeliveries}
                  accessibilityLabel="Abrir todas as entregas com filtros"
                  testID="open-deliveries"
                  style={styles.sectionLink}
                >
                  <Text style={styles.sectionLinkText}>Ver todas</Text>
                  <Glyph name="chevron" size={13} color={colors.brand} />
                </PressableScale>
              ) : null}
            </View>
          </View>
        }
        ListEmptyComponent={
          view.status === "loading" ? null : (
            <EmptyState
              glyph="route"
              tone="brand"
              title={
                view.status === "empty"
                  ? "Aguardando atribuição da operação"
                  : "Nenhuma entrega por aqui"
              }
              message={
                view.status === "empty"
                  ? "Quando a operação atribuir entregas, elas aparecem nesta lista na ordem da rota."
                  : "Quando a base atribuir entregas, elas aparecem nesta lista na ordem da rota."
              }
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
              highlighted={next?.delivery_id === item.delivery_id}
            />
          </View>
        )}
      />
    </Screen>
  );
}

const styles = StyleSheet.create({
  list: { flex: 1 },
  listContent: { paddingBottom: spacing.xxl, flexGrow: 1 },
  header: { flexDirection: "row", alignItems: "center", gap: spacing.md, marginBottom: spacing.md },
  headerText: { flex: 1 },
  greeting: {
    fontFamily: fonts.display,
    color: colors.foreground,
    fontSize: typography.h1,
    fontWeight: "800",
    letterSpacing: -0.5,
  },
  greetingSub: { color: colors.mutedForeground, fontSize: typography.label, marginTop: 3 },
  avatar: {
    width: 44,
    height: 44,
    borderRadius: radius.control,
    borderWidth: 1,
    borderColor: colors.brandBorder,
    backgroundColor: colors.brandSoft,
    alignItems: "center",
    justifyContent: "center",
  },
  avatarText: {
    fontFamily: fonts.display,
    color: colors.brand,
    fontSize: typography.label,
    fontWeight: "800",
  },
  chipRow: { flexDirection: "row", flexWrap: "wrap", gap: spacing.sm, marginBottom: spacing.sm },
  freshnessRow: { flexDirection: "row", alignItems: "center", gap: 6, marginBottom: spacing.md },
  freshnessText: { color: colors.mutedForeground, fontSize: typography.caption, flexShrink: 1 },
  hero: { padding: spacing.lg },
  outsideAssistant: { marginBottom: spacing.md },
  heroTop: { flexDirection: "row", alignItems: "flex-start", justifyContent: "space-between", gap: spacing.md },
  heroText: { flex: 1 },
  heroLabel: {
    color: colors.mutedForeground,
    fontSize: typography.caption,
    fontWeight: "600",
  },
  heroValue: {
    fontFamily: fonts.display,
    color: colors.foreground,
    fontSize: 36,
    fontWeight: "800",
    marginTop: spacing.xs,
    fontVariant: ["tabular-nums"],
    letterSpacing: -0.6,
  },
  heroTotal: { fontFamily: fonts.text, color: colors.mutedForeground, fontSize: typography.h3, fontWeight: "500" },
  heroHeadline: {
    fontFamily: fonts.display,
    color: colors.foreground,
    fontSize: typography.h2,
    fontWeight: "700",
    marginTop: spacing.xs,
    lineHeight: 26,
  },
  heroDetail: { color: colors.mutedForeground, fontSize: typography.bodySm, lineHeight: 20, marginTop: spacing.md },
  percentBadge: {
    backgroundColor: colors.surfaceInset,
    borderRadius: radius.full,
    paddingHorizontal: spacing.md,
    paddingVertical: spacing.xs + 2,
    borderWidth: 1,
    borderColor: colors.border,
  },
  percentBadgeDone: { backgroundColor: colors.successSoft, borderColor: colors.successBorder },
  percentText: {
    color: colors.foreground,
    fontSize: typography.label,
    fontWeight: "800",
    fontVariant: ["tabular-nums"],
  },
  percentTextDone: { color: colors.success },
  track: {
    height: 8,
    borderRadius: radius.full,
    backgroundColor: colors.surfaceMuted,
    overflow: "hidden",
    marginTop: spacing.lg,
  },
  trackFill: { height: "100%", borderRadius: radius.full, backgroundColor: colors.brand },
  trackFillDone: { backgroundColor: colors.success },
  availabilityRow: { flexDirection: "row", alignItems: "center", marginTop: spacing.md, gap: spacing.sm },
  availabilityDot: { width: 8, height: 8, borderRadius: 4 },
  dotOnline: { backgroundColor: colors.success },
  dotPaused: { backgroundColor: colors.warning },
  availabilityText: { flex: 1, color: colors.foreground, fontSize: typography.bodySm, fontWeight: "600" },
  availabilityButton: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    gap: 6,
    borderWidth: 1,
    borderColor: colors.borderStrong,
    backgroundColor: colors.surface,
    borderRadius: radius.full,
    paddingHorizontal: spacing.md,
    minHeight: 44,
  },
  busy: { opacity: 0.5 },
  availabilityButtonText: { color: colors.foreground, fontSize: typography.label, fontWeight: "700" },
  alertRow: { flexDirection: "row", gap: spacing.sm, alignItems: "flex-start", marginTop: spacing.md },
  alertText: { flex: 1, color: colors.warning, fontSize: typography.caption, lineHeight: 17 },
  heroAction: { marginTop: spacing.lg, gap: spacing.sm },
  metricsGrid: {
    flexDirection: "row",
    flexWrap: "wrap",
    gap: spacing.sm,
    marginTop: spacing.md,
  },
  distanceRow: { flexDirection: "row", alignItems: "center", gap: spacing.sm, marginTop: spacing.md },
  distanceText: { color: colors.mutedForeground, fontSize: typography.caption },
  distanceValue: { color: colors.foreground, fontWeight: "700" },
  nextCard: { marginTop: spacing.lg, padding: spacing.lg },
  nextTop: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    flexWrap: "wrap",
    gap: spacing.sm,
  },
  nextLabel: {
    flexShrink: 1,
    color: colors.brand,
    fontSize: typography.caption,
    fontWeight: "700",
  },
  nextName: {
    fontFamily: fonts.display,
    color: colors.foreground,
    fontSize: typography.h3,
    fontWeight: "700",
    marginTop: spacing.sm,
  },
  nextAddressRow: { flexDirection: "row", gap: 6, alignItems: "flex-start", marginTop: spacing.xs },
  nextAddress: { flex: 1, color: colors.mutedForeground, fontSize: typography.bodySm, lineHeight: 20 },
  nextDistance: { color: colors.info, fontSize: typography.caption, fontWeight: "600", marginTop: spacing.sm },
  nextActions: { flexDirection: "row", gap: spacing.sm, marginTop: spacing.md },
  nextActionsStacked: { flexDirection: "column" },
  nextButton: { flex: 1 },
  sectionRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: spacing.sm,
    marginTop: spacing.xl,
    marginBottom: spacing.md,
  },
  sectionLink: {
    flexDirection: "row",
    alignItems: "center",
    gap: 4,
    marginLeft: "auto",
    minHeight: 44,
    paddingLeft: spacing.sm,
  },
  sectionLinkText: { color: colors.brand, fontSize: typography.label, fontWeight: "700" },
  sectionTitle: { fontFamily: fonts.display, color: colors.foreground, fontSize: typography.h3, fontWeight: "700" },
  sectionCount: {
    color: colors.mutedForeground,
    fontSize: typography.caption,
    fontWeight: "700",
    backgroundColor: colors.surface,
    borderRadius: radius.full,
    paddingHorizontal: spacing.sm,
    paddingVertical: 2,
    overflow: "hidden",
  },
  cardGap: { marginBottom: spacing.sm },
});
