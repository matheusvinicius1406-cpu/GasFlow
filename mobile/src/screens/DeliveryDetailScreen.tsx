/**
 * DeliveryDetailScreen — dados do cliente, linha do tempo e ações do fluxo.
 *
 * Visual: a linha do tempo reflete APENAS a cadeia do backend
 * (ASSIGNED/DISPATCHED → EN_ROUTE → ARRIVED → DELIVERED; FAILED é estado final
 * próprio). Nenhuma etapa é marcada por conta própria.
 *
 * Navegação: Waze/Google Maps/mapa do aparelho via `openNavigation` — o estado
 * da entrega continua intacto ao voltar. Endereço sem coordenada usa o texto;
 * distância/ETA não são exibidos (não há fonte confiável).
 *
 * Todas as ações continuam passando pela fila offline (`logic/offlineQueue.ts`).
 */

import React, { useState } from "react";
import { Linking, StyleSheet, Text, View } from "react-native";

import Banner from "../components/ui/Banner";
import Button from "../components/ui/Button";
import GlassCard from "../components/ui/GlassCard";
import Glyph from "../components/ui/Glyph";
import LoadingState from "../components/ui/LoadingState";
import PressableScale from "../components/ui/PressableScale";
import Screen from "../components/ui/Screen";
import StatusChip from "../components/ui/StatusChip";
import {
  FAILURE_REASONS,
  isActionEnabled,
  type FailureReason,
  type DeliveryFlowAction,
} from "../logic/deliveryFlow";
import {
  openNavigation,
  type NavigationProvider,
  type NavigationResult,
} from "../logic/location/navigation";
import { canAttachProof } from "../logic/proofs";
import { useResponsive } from "../hooks/useResponsive";
import { colors, fonts, glass, radius, spacing, typography } from "../theme";

export interface DeliveryDetail {
  delivery_id: string;
  customer_name: string;
  address: string;
  phone: string;
  status: string;
  /** Coordenada do endereço quando o backend a possui (senão null). */
  latitude?: number | null;
  longitude?: number | null;
}

interface Props {
  delivery: DeliveryDetail;
  onStart: () => void;
  onArrive: () => void;
  onComplete: () => void;
  onFail: (reason: FailureReason) => void;
  /** Abre a captura de comprovante (foto/assinatura). */
  onOpenProof?: () => void;
  /** Ação em voo (fila/flush) — desabilita os botões para não duplicar toque. */
  pendingAction?: DeliveryFlowAction | null;
  /** Aviso operacional (gravação durável falhou): não pode passar despercebido. */
  notice?: string | null;
}

type StepKey = "assigned" | "en_route" | "arrived" | "delivered";

const STEPS: Array<{ key: StepKey; label: string; statuses: string[] }> = [
  { key: "assigned", label: "Entrega atribuída", statuses: ["PENDING", "ASSIGNED", "DISPATCHED"] },
  { key: "en_route", label: "A caminho do cliente", statuses: ["EN_ROUTE"] },
  { key: "arrived", label: "Chegou ao endereço", statuses: ["ARRIVED"] },
  { key: "delivered", label: "Entrega confirmada", statuses: ["DELIVERED"] },
];

/** Índice da etapa atual; -1 para FAILED (estado final fora da cadeia). */
export function currentStepIndex(status: string): number {
  return STEPS.findIndex((step) => step.statuses.includes(status));
}

export function stepState(
  index: number,
  currentIndex: number,
  failed: boolean,
): "done" | "current" | "todo" {
  if (failed) return index === 0 ? "done" : "todo";
  if (index < currentIndex) return "done";
  if (index === currentIndex) return "current";
  return "todo";
}

function Timeline({ status }: { status: string }) {
  const failed = status === "FAILED";
  const current = currentStepIndex(status);

  return (
    <View style={styles.timeline} testID="delivery-timeline">
      {failed ? (
        <View style={styles.timelineFailed}>
          <Glyph name="alert" size={15} color={colors.danger} />
          <Text style={styles.timelineFailedText}>
            Entrega encerrada com problema. O motivo foi registrado no servidor.
          </Text>
        </View>
      ) : null}

      {STEPS.map((step, index) => {
        const state = stepState(index, current, failed);
        const isLast = index === STEPS.length - 1;
        return (
          <View key={step.key} style={styles.timelineRow}>
            <View style={styles.timelineRail}>
              <View
                style={[
                  styles.timelineDot,
                  state === "done" ? styles.timelineDotDone : null,
                  state === "current" ? styles.timelineDotCurrent : null,
                ]}
              >
                {state === "done" ? <Glyph name="check" size={10} color={colors.background} /> : null}
              </View>
              {!isLast ? (
                <View style={[styles.timelineLine, state === "done" ? styles.timelineLineDone : null]} />
              ) : null}
            </View>
            <Text
              style={[
                styles.timelineLabel,
                state === "done" ? styles.timelineLabelDone : null,
                state === "current" ? styles.timelineLabelCurrent : null,
              ]}
            >
              {step.label}
            </Text>
          </View>
        );
      })}
    </View>
  );
}

export default function DeliveryDetailScreen({
  delivery,
  onStart,
  onArrive,
  onComplete,
  onFail,
  onOpenProof,
  pendingAction = null,
  notice = null,
}: Props) {
  const responsive = useResponsive();
  const [pickingReason, setPickingReason] = useState(false);
  const [navNotice, setNavNotice] = useState<string | null>(null);
  const canFail = isActionEnabled(delivery.status, "fail") && pendingAction === null;
  const callUrl = `tel:${delivery.phone.replace(/[^\d+]/g, "")}`;
  const stacked = responsive.compact;

  const navigate = async (preferred?: NavigationProvider) => {
    setNavNotice(null);
    const result: NavigationResult = await openNavigation(
      {
        address: delivery.address,
        latitude: delivery.latitude ?? null,
        longitude: delivery.longitude ?? null,
      },
      {
        canOpenUrl: (url) => Linking.canOpenURL(url),
        openUrl: (url) => Linking.openURL(url),
      },
      preferred,
    );
    if (!result.opened) setNavNotice(result.reason ?? "Não foi possível abrir a navegação.");
  };

  return (
    <Screen scroll reserveNav={false}>
      {notice ? (
        <View style={styles.bannerWrap}>
          <Banner tone="danger">{notice}</Banner>
        </View>
      ) : null}

      <GlassCard strong style={styles.card}>
        <View style={styles.cardHead}>
          <View style={styles.headText}>
            <Text style={styles.orderId} numberOfLines={1}>
              Pedido {delivery.delivery_id}
            </Text>
            <Text style={styles.name} numberOfLines={2}>
              {delivery.customer_name}
            </Text>
          </View>
          <StatusChip status={delivery.status} />
        </View>

        <View style={styles.infoRow}>
          <View style={styles.infoBadge}>
            <Glyph name="pin" size={16} color={colors.info} />
          </View>
          <Text style={styles.infoText}>{delivery.address || "Endereço não informado"}</Text>
        </View>

        {delivery.phone ? (
          <View style={styles.infoRow}>
            <View style={styles.infoBadge}>
              <Glyph name="profile" size={16} color={colors.mutedForeground} />
            </View>
            <Text style={styles.infoText}>{delivery.phone}</Text>
          </View>
        ) : null}

        <View style={[styles.navRow, stacked && styles.navRowStacked]}>
          <Button
            title="Waze"
            variant="glass"
            size="sm"
            style={styles.navButton}
            onPress={() => void navigate("waze")}
            disabled={!delivery.address}
            testID="navigate-waze"
            accessibilityLabel="Abrir o destino no Waze"
          />
          <Button
            title="Google Maps"
            variant="glass"
            size="sm"
            style={styles.navButton}
            onPress={() => void navigate("google-maps")}
            disabled={!delivery.address}
            testID="navigate-google"
            accessibilityLabel="Abrir o destino no Google Maps"
          />
          <Button
            title="Ligar"
            variant="secondary"
            size="sm"
            style={styles.navButton}
            onPress={() => void Linking.openURL(callUrl)}
            disabled={!delivery.phone}
            accessibilityLabel="Ligar para o cliente"
          />
        </View>

        {navNotice ? (
          <Text style={styles.navNotice} accessibilityLiveRegion="polite">
            {navNotice}
          </Text>
        ) : null}
        {!delivery.address ? (
          <Text style={styles.navNotice}>
            Sem endereço não é possível navegar. Peça o complemento à operação.
          </Text>
        ) : null}
      </GlassCard>

      <Text style={styles.sectionTitle}>Andamento da entrega</Text>
      <GlassCard style={styles.card}>
        <Timeline status={delivery.status} />
      </GlassCard>

      {onOpenProof && canAttachProof(delivery.status) ? (
        <GlassCard tone="info" style={styles.card}>
          <View style={styles.proofHead}>
            <View style={styles.infoBadge}>
              <Glyph name="camera" size={16} color={colors.info} />
            </View>
            <View style={styles.proofTextWrap}>
              <Text style={styles.proofTitle}>Comprovante</Text>
              <Text style={styles.proofHint}>
                Foto do produto e assinatura do cliente. O envio é confirmado pelo servidor.
              </Text>
            </View>
          </View>
          <Button
            title="Anexar comprovante"
            variant="glass"
            onPress={onOpenProof}
            disabled={pendingAction !== null}
            testID="delivery-proof"
          />
        </GlassCard>
      ) : null}

      <GlassCard style={styles.card}>
        <Button
          title="Iniciar entrega"
          onPress={onStart}
          disabled={!isActionEnabled(delivery.status, "start") || pendingAction !== null}
          testID="delivery-start"
        />
        <View style={styles.gap} />
        <Button
          title="Cheguei ao destino"
          variant="glass"
          onPress={onArrive}
          disabled={!isActionEnabled(delivery.status, "arrive") || pendingAction !== null}
          testID="delivery-arrive"
        />
        <View style={styles.gap} />
        <Button
          title="Concluir entrega"
          variant="success"
          onPress={onComplete}
          disabled={!isActionEnabled(delivery.status, "complete") || pendingAction !== null}
          testID="delivery-complete"
        />
        <View style={styles.gap} />
        <PressableScale
          onPress={() => setPickingReason((open) => !open)}
          disabled={!canFail}
          accessibilityLabel="Reportar problema com a entrega"
          accessibilityState={{ disabled: !canFail, expanded: pickingReason }}
          testID="delivery-fail"
          style={[styles.failToggle, !canFail && styles.failToggleDisabled]}
        >
          <View style={styles.failRow}>
            <Glyph name="alert" size={16} color={colors.danger} />
            <Text style={styles.failToggleText}>Reportar problema</Text>
            <Glyph name="chevron" size={14} color={colors.mutedForeground} />
          </View>
        </PressableScale>

        {pickingReason && canFail ? (
          <View style={styles.reasonBox} testID="delivery-fail-reasons">
            <Text style={styles.reasonTitle}>Qual foi o impedimento?</Text>
            {FAILURE_REASONS.map((reason) => (
              <View key={reason.value} style={styles.gap}>
                <Button
                  title={reason.label}
                  variant="secondary"
                  size="sm"
                  onPress={() => {
                    setPickingReason(false);
                    onFail(reason.value);
                  }}
                  testID={`delivery-fail-${reason.value}`}
                />
              </View>
            ))}
          </View>
        ) : null}
      </GlassCard>

      <Text style={styles.footnote}>
        Sem sinal? A ação fica salva no celular e é enviada assim que a conexão voltar.
      </Text>
    </Screen>
  );
}

/** Tela de carregamento antes do dado chegar (usada pelo contêiner wired). */
export function DeliveryLoading() {
  return (
    <Screen reserveNav={false}>
      <LoadingState label="Carregando entrega…" message="Buscando os dados no servidor." skeleton={2} />
    </Screen>
  );
}

const styles = StyleSheet.create({
  card: { padding: spacing.lg, marginBottom: spacing.md },
  bannerWrap: { marginHorizontal: -spacing.lg, marginBottom: spacing.sm },
  cardHead: {
    flexDirection: "row",
    alignItems: "flex-start",
    justifyContent: "space-between",
    gap: spacing.md,
    marginBottom: spacing.lg,
  },
  headText: { flex: 1 },
  orderId: {
    color: colors.mutedForeground,
    fontSize: typography.micro,
    fontWeight: "700",
    letterSpacing: 0.6,
    textTransform: "uppercase",
  },
  name: { fontFamily: fonts.display, color: colors.foreground, fontSize: typography.h2, fontWeight: "700", marginTop: 2 },
  infoRow: { flexDirection: "row", gap: spacing.md, marginBottom: spacing.md, alignItems: "flex-start" },
  infoBadge: {
    width: 34,
    height: 34,
    borderRadius: radius.sm,
    backgroundColor: glass.surfaceSoft,
    borderWidth: 1,
    borderColor: glass.border,
    alignItems: "center",
    justifyContent: "center",
  },
  infoText: { flex: 1, color: colors.foreground, fontSize: typography.bodySm, lineHeight: 21, paddingTop: 6 },
  navRow: { flexDirection: "row", gap: spacing.sm, marginTop: spacing.xs },
  navRowStacked: { flexDirection: "column" },
  navButton: { flex: 1 },
  navNotice: {
    color: colors.warning,
    fontSize: typography.caption,
    lineHeight: 17,
    marginTop: spacing.md,
  },
  sectionTitle: {
    fontFamily: fonts.display,
    color: colors.foreground,
    fontSize: typography.h3,
    fontWeight: "700",
    marginTop: spacing.sm,
    marginBottom: spacing.sm,
  },
  timeline: { gap: spacing.xs },
  timelineFailed: { flexDirection: "row", gap: spacing.sm, alignItems: "flex-start", marginBottom: spacing.md },
  timelineFailedText: { flex: 1, color: colors.danger, fontSize: typography.caption, lineHeight: 18 },
  timelineRow: { flexDirection: "row", alignItems: "flex-start", gap: spacing.md },
  timelineRail: { alignItems: "center", width: 22 },
  timelineDot: {
    width: 18,
    height: 18,
    borderRadius: 9,
    borderWidth: 2,
    borderColor: "rgba(255,255,255,0.16)",
    backgroundColor: "transparent",
    alignItems: "center",
    justifyContent: "center",
    marginTop: 1,
  },
  timelineDotDone: { backgroundColor: colors.success, borderColor: colors.success },
  timelineDotCurrent: { borderColor: colors.brand, backgroundColor: "rgba(255, 107, 0,0.18)" },
  timelineLine: { width: 2, flex: 1, minHeight: 22, backgroundColor: "rgba(255,255,255,0.10)" },
  timelineLineDone: { backgroundColor: "rgba(52, 211, 153, 0.45)" },
  timelineLabel: { flex: 1, color: colors.mutedForeground, fontSize: typography.bodySm, paddingTop: 1, lineHeight: 20 },
  timelineLabelDone: { color: colors.foreground },
  timelineLabelCurrent: { color: colors.brand, fontWeight: "800" },
  proofHead: { flexDirection: "row", gap: spacing.md, marginBottom: spacing.md, alignItems: "flex-start" },
  proofTextWrap: { flex: 1 },
  proofTitle: { color: colors.foreground, fontSize: typography.body, fontWeight: "700" },
  proofHint: { color: colors.mutedForeground, fontSize: typography.caption, lineHeight: 17, marginTop: 2 },
  gap: { height: spacing.sm },
  failToggle: {
    minHeight: 48,
    borderRadius: radius.md,
    borderWidth: 1,
    borderColor: "rgba(248, 113, 113, 0.3)",
    backgroundColor: colors.dangerSoft,
    justifyContent: "center",
    paddingHorizontal: spacing.lg,
  },
  failToggleDisabled: { opacity: 0.5 },
  failRow: { flexDirection: "row", alignItems: "center", gap: spacing.sm },
  failToggleText: { flex: 1, color: colors.danger, fontSize: typography.bodySm, fontWeight: "700" },
  reasonBox: {
    marginTop: spacing.md,
    borderTopWidth: 1,
    borderTopColor: glass.border,
    paddingTop: spacing.md,
  },
  reasonTitle: { color: colors.mutedForeground, fontSize: typography.label, marginBottom: spacing.sm },
  footnote: {
    color: colors.mutedForeground,
    fontSize: typography.caption,
    lineHeight: 18,
    textAlign: "center",
    marginTop: spacing.sm,
  },
});
