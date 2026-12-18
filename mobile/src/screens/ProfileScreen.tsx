/**
 * ProfileScreen — conta do entregador, operação e aplicativo.
 *
 * Novidade desta fase: a tela não existia. Ela NÃO inventa dado nenhum — tudo
 * vem do que o app já tinha: `/driver/me` (nome, telefone, tenant, janela LGPD,
 * intervalo de rastreio, km do dia), store de conexão, `LocationState`, última
 * disponibilidade confirmada e a fila offline.
 *
 * A tela é apresentacional: logout e alternância de disponibilidade chegam por
 * callback do contêiner (mesma política e mesmos endpoints de antes).
 */

import React from "react";
import { StyleSheet, Text, View } from "react-native";

import AppNav from "../components/layout/AppNav";
import type { TabKey } from "../components/layout/GlassTabBar";
import Button from "../components/ui/Button";
import ConnectionIndicator, { type ConnectionMode } from "../components/ui/ConnectionIndicator";
import Divider from "../components/ui/Divider";
import GlassCard from "../components/ui/GlassCard";
import Glyph from "../components/ui/Glyph";
import GpsIndicator from "../components/ui/GpsIndicator";
import PressableScale from "../components/ui/PressableScale";
import Screen from "../components/ui/Screen";
import {
  availabilityActionLabel,
  availabilityLabel,
  isPaused,
  type DriverAvailability,
} from "../logic/availability";
import type { LocationState } from "../logic/location/provider";
import { colors, fonts, radius, spacing, typography } from "../theme";

interface Props {
  driverName?: string | null;
  driverId?: string | null;
  phone?: string | null;
  tenantId?: string | null;
  workHours?: string | null;
  trackingIntervalSeconds?: number | null;
  todayDistanceKm?: number | null;
  availability?: DriverAvailability;
  onToggleAvailability?: () => void;
  availabilityBusy?: boolean;
  connectionMode?: ConnectionMode;
  locationState?: LocationState | null;
  serverHost?: string | null;
  pendingQueue?: number;
  appVersion: string;
  versionCode?: number;
  consentVersion?: string | null;
  consentAcceptedAt?: string | null;
  consentDeclinedAt?: string | null;
  onOpenToday?: () => void;
  onOpenDeliveries?: () => void;
  onOpenHistory?: () => void;
  onLogout: () => void;
}

function initials(name: string | null | undefined): string {
  const parts = (name ?? "").trim().split(/\s+/).filter(Boolean);
  if (parts.length === 0) return "GF";
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return `${parts[0][0]}${parts[parts.length - 1][0]}`.toUpperCase();
}

function formatConsentDate(value: string | null | undefined): string {
  if (!value) return "Não registrado";
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return "Não registrado";
  return parsed.toLocaleDateString("pt-BR");
}

function Row({
  label,
  value,
  glyph,
  tone = "default",
}: {
  label: string;
  value: string;
  glyph?: React.ComponentProps<typeof Glyph>["name"];
  tone?: "default" | "danger" | "warning" | "success";
}) {
  const color =
    tone === "danger"
      ? colors.danger
      : tone === "warning"
        ? colors.gold
        : tone === "success"
          ? colors.success
          : colors.foreground;
  return (
    <View style={styles.row}>
      <View style={styles.rowLabelWrap}>
        {glyph ? <Glyph name={glyph} size={14} color={colors.mutedForeground} /> : null}
        <Text style={styles.rowLabel}>{label}</Text>
      </View>
      <Text style={[styles.rowValue, { color }]} numberOfLines={2}>
        {value}
      </Text>
    </View>
  );
}

export default function ProfileScreen({
  driverName,
  driverId,
  phone,
  tenantId,
  workHours,
  trackingIntervalSeconds,
  todayDistanceKm,
  availability = "AVAILABLE",
  onToggleAvailability,
  availabilityBusy = false,
  connectionMode = "checking",
  locationState = null,
  serverHost,
  pendingQueue = 0,
  appVersion,
  versionCode,
  consentVersion,
  consentAcceptedAt,
  consentDeclinedAt,
  onOpenToday,
  onOpenDeliveries,
  onOpenHistory,
  onLogout,
}: Props) {
  const paused = isPaused(availability);
  const name = (driverName ?? "").trim() || "Entregador";

  const goTab = (tab: TabKey) => {
    if (tab === "today") onOpenToday?.();
    else if (tab === "deliveries") onOpenDeliveries?.();
    else if (tab === "history") onOpenHistory?.();
  };

  return (
    <Screen
      nav={
        <AppNav
          active="profile"
          onNavigate={goTab}
          driverName={driverName}
          connectionMode={connectionMode}
          locationState={locationState}
          availability={availability}
          onLogout={onLogout}
        />
      }
      scroll
    >
      <GlassCard strong style={styles.hero}>
        <View style={styles.heroRow}>
          <View style={styles.avatar}>
            <Text style={styles.avatarText} numberOfLines={1}>
              {initials(driverName)}
            </Text>
          </View>
          <View style={styles.heroText}>
            <Text style={styles.name} numberOfLines={2}>
              {name}
            </Text>
            <View style={styles.badgeRow}>
              <View style={styles.idBadge}>
                <Text style={styles.idText} numberOfLines={1}>
                  {driverId ? `ID ${driverId.slice(0, 8)}` : "ID não informado"}
                </Text>
              </View>
              <View style={[styles.availBadge, paused ? styles.availPaused : styles.availOnline]}>
                <View style={[styles.availDot, paused ? styles.dotPaused : styles.dotOnline]} />
                <Text style={styles.availText} numberOfLines={1}>
                  {availabilityLabel(availability)}
                </Text>
              </View>
            </View>
          </View>
        </View>

        {onToggleAvailability ? (
          <Button
            title={availabilityActionLabel(availability)}
            variant="glass"
            size="sm"
            onPress={onToggleAvailability}
            loading={availabilityBusy}
            disabled={availabilityBusy}
            testID="profile-toggle-availability"
          />
        ) : null}
      </GlassCard>

      <Text style={styles.sectionTitle}>Operação</Text>
      <GlassCard style={styles.card}>
        <View style={styles.statusRow}>
          <ConnectionIndicator mode={connectionMode} small />
          <GpsIndicator state={locationState} small />
        </View>
        <Divider spaced />
        <Row label="Km hoje" value={typeof todayDistanceKm === "number" ? `${todayDistanceKm.toFixed(1)} km` : "Não informado"} glyph="pin" />
        <Row
          label="Janela de trabalho"
          value={workHours && workHours.trim() ? workHours : "Sem restrição informada"}
          glyph="history"
        />
        <Row
          label="Intervalo de GPS"
          value={trackingIntervalSeconds ? `${trackingIntervalSeconds}s` : "Padrão do servidor"}
          glyph="signal"
        />
        <Row
          label="Fila offline"
          value={pendingQueue > 0 ? `${pendingQueue} ação(ões) aguardando envio` : "Tudo sincronizado"}
          glyph="route"
          tone={pendingQueue > 0 ? "warning" : "success"}
        />
      </GlassCard>

      <Text style={styles.sectionTitle}>Conta</Text>
      <GlassCard style={styles.card}>
        <Row label="Telefone" value={phone && phone.trim() ? phone : "Não informado"} glyph="profile" />
        <Row label="Base (tenant)" value={tenantId && tenantId.trim() ? tenantId : "Não informada"} glyph="home" />
        <Row label="Servidor" value={serverHost && serverHost.trim() ? serverHost : "Não configurado"} glyph="signal" />
      </GlassCard>

      <Text style={styles.sectionTitle}>Aplicativo</Text>
      <GlassCard style={styles.card}>
        <Row
          label="Versão"
          value={versionCode ? `${appVersion} (${versionCode})` : appVersion}
          glyph="check"
        />
        <Row
          label="Consentimento de localização"
          value={
            consentDeclinedAt
              ? `v${consentVersion} · recusado em ${formatConsentDate(consentDeclinedAt)} (GPS desligado)`
              : consentVersion && consentAcceptedAt
                ? `v${consentVersion} · aceito em ${formatConsentDate(consentAcceptedAt)}`
                : "Não registrado neste aparelho"
          }
          glyph="alert"
          tone={consentVersion ? (consentDeclinedAt ? "danger" : "success") : "danger"}
        />
        <Divider spaced />
        <Text style={styles.privacy}>
          A localização é enviada apenas durante a rota, dentro da sua janela de trabalho, com
          notificação visível. Você pode desligar o rastreamento a qualquer momento na tela inicial.
        </Text>
      </GlassCard>

      {onOpenHistory ? (
        <PressableScale
          onPress={onOpenHistory}
          accessibilityLabel="Abrir histórico de entregas"
          style={styles.linkRow}
        >
          <View style={styles.linkInner}>
            <Glyph name="history" size={18} color={colors.foreground} />
            <Text style={styles.linkText}>Histórico de entregas</Text>
            <Glyph name="chevron" size={14} color={colors.mutedForeground} />
          </View>
        </PressableScale>
      ) : null}

      <Button title="Sair da conta" variant="danger" onPress={onLogout} testID="profile-logout" />

      <Text style={styles.footer}>GasFlow Driver PRO · sessão protegida pelo Keystore do Android</Text>
    </Screen>
  );
}

const styles = StyleSheet.create({
  hero: { padding: spacing.lg, marginBottom: spacing.lg },
  heroRow: { flexDirection: "row", alignItems: "center", gap: spacing.md, marginBottom: spacing.md },
  avatar: {
    width: 56,
    height: 56,
    borderRadius: radius.lg,
    borderWidth: 1,
    borderColor: colors.brand,
    backgroundColor: colors.brand,
    alignItems: "center",
    justifyContent: "center",
  },
  avatarText: {
    fontFamily: fonts.display,
    color: colors.background,
    fontSize: typography.h3,
    fontWeight: "800",
  },
  heroText: { flex: 1, gap: spacing.xs },
  name: { fontFamily: fonts.display, color: colors.foreground, fontSize: typography.h2, fontWeight: "800" },
  badgeRow: { flexDirection: "row", flexWrap: "wrap", gap: spacing.xs + 2 },
  idBadge: {
    backgroundColor: colors.surface,
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: radius.full,
    paddingHorizontal: spacing.sm + 2,
    paddingVertical: 2,
  },
  idText: { color: colors.mutedForeground, fontSize: typography.micro, fontWeight: "700" },
  availBadge: {
    flexDirection: "row",
    alignItems: "center",
    gap: 5,
    borderRadius: radius.full,
    paddingHorizontal: spacing.sm + 2,
    paddingVertical: 2,
    borderWidth: 1,
  },
  availOnline: { backgroundColor: colors.successSoft, borderColor: colors.successBorder },
  availPaused: { backgroundColor: colors.warningSoft, borderColor: colors.warningBorder },
  availDot: { width: 6, height: 6, borderRadius: 3 },
  dotOnline: { backgroundColor: colors.success },
  dotPaused: { backgroundColor: colors.warning },
  availText: { color: colors.foreground, fontSize: typography.micro, fontWeight: "700" },
  sectionTitle: {
    fontFamily: fonts.display,
    color: colors.foreground,
    fontSize: typography.body,
    fontWeight: "700",
    marginBottom: spacing.sm,
    marginTop: spacing.lg,
  },
  card: { padding: spacing.lg, marginBottom: spacing.sm },
  statusRow: { flexDirection: "row", flexWrap: "wrap", gap: spacing.sm },
  row: {
    flexDirection: "row",
    alignItems: "flex-start",
    justifyContent: "space-between",
    gap: spacing.md,
    paddingVertical: spacing.sm,
  },
  rowLabelWrap: { flexDirection: "row", alignItems: "center", gap: spacing.sm, flexShrink: 1 },
  rowLabel: { color: colors.mutedForeground, fontSize: typography.bodySm },
  rowValue: { fontSize: typography.bodySm, fontWeight: "600", flexShrink: 1, textAlign: "right", maxWidth: "60%" },
  privacy: { color: colors.mutedForeground, fontSize: typography.caption, lineHeight: 18 },
  linkRow: {
    marginVertical: spacing.sm,
    borderRadius: radius.md,
    borderWidth: 1,
    borderColor: colors.border,
    backgroundColor: colors.surfaceCard,
  },
  linkInner: {
    flexDirection: "row",
    alignItems: "center",
    gap: spacing.md,
    paddingHorizontal: spacing.lg,
    minHeight: 52,
  },
  linkText: { flex: 1, color: colors.foreground, fontSize: typography.bodySm, fontWeight: "600" },
  footer: {
    color: colors.mutedForeground,
    fontSize: typography.micro,
    textAlign: "center",
    marginTop: spacing.lg,
    lineHeight: 16,
  },
});
