/**
 * DeliveryDetailScreen — dados do cliente, linha do tempo e ações do fluxo.
 *
 * Visual: a linha do tempo reflete APENAS a cadeia do backend
 * (ASSIGNED/DISPATCHED → EN_ROUTE → ARRIVED → DELIVERED; FAILED é estado final
 * próprio). Nenhuma etapa é marcada por conta própria.
 *
 * Operação: só aparece a próxima ação habilitada pelo backend. "Concluir
 * entrega" pede confirmação explícita (ação crítica e irreversível pelo app).
 * Quando existe ação salva na fila offline, a tela avisa que ela ainda aguarda
 * o servidor — nunca apresenta gravação local como confirmação remota.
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
  DELIVERY_STEPS,
  FAILURE_REASONS,
  currentStepIndex,
  isActionEnabled,
  stepState,
  type DeliveryFlowAction,
  type FailureReason,
} from "../logic/deliveryFlow";
import {
  openNavigation,
  type NavigationProvider,
  type NavigationResult,
} from "../logic/location/navigation";
import { canAttachProof } from "../logic/proofs";
import { useResponsive } from "../hooks/useResponsive";
import { colors, fonts, radius, spacing, typography } from "../theme";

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
  /** Existe ação desta entrega salva no aparelho aguardando o servidor. */
  pendingSync?: boolean;
}

function Timeline({ status, pendingSync }: { status: string; pendingSync: boolean }) {
  const failed = status === "FAILED";
  const pending = status === "PENDING";
  const current = currentStepIndex(status);

  return (
    <View style={styles.timeline} testID="delivery-timeline">
      {pending ? (
        <Text style={styles.timelinePendingText}>
          Aguardando atribuição pela operação. As etapas liberam quando a entrega
          for atribuída a você.
        </Text>
      ) : null}

      {failed ? (
        <View style={styles.timelineFailed}>
          <Glyph name="alert" size={15} color={colors.danger} />
          <Text style={styles.timelineFailedText}>
            {pendingSync
              ? "Entrega encerrada com problema. O motivo foi salvo neste aparelho e aguarda envio ao servidor."
              : "Entrega encerrada com problema. O motivo foi registrado no servidor."}
          </Text>
        </View>
      ) : null}

      {DELIVERY_STEPS.map((step, index) => {
        const state = stepState(index, current, failed);
        const isLast = index === DELIVERY_STEPS.length - 1;
        const stateLabel =
          state === "done" ? "concluída" : state === "current" ? "etapa atual" : "pendente";
        return (
          <View
            key={step.key}
            style={styles.timelineRow}
            accessible
            accessibilityLabel={`${step.label}: ${stateLabel}`}
          >
            <View style={styles.timelineRail}>
              <View
                style={[
                  styles.timelineDot,
                  state === "done" ? styles.timelineDotDone : null,
                  state === "current" ? styles.timelineDotCurrent : null,
                ]}
              >
                {state === "done" ? <Glyph name="check" size={11} color={colors.background} /> : null}
                {state === "current" ? <View style={styles.timelineDotCore} /> : null}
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
  pendingSync = false,
}: Props) {
  const responsive = useResponsive();
  const [pickingReason, setPickingReason] = useState(false);
  const [confirmComplete, setConfirmComplete] = useState(false);
  const [navNotice, setNavNotice] = useState<string | null>(null);

  const busy = pendingAction !== null;
  const enabledStart = isActionEnabled(delivery.status, "start");
  const enabledArrive = isActionEnabled(delivery.status, "arrive");
  const enabledComplete = isActionEnabled(delivery.status, "complete");
  const enabledFail = isActionEnabled(delivery.status, "fail");
  const hasAnyAction = enabledStart || enabledArrive || enabledComplete || enabledFail;
  const finalized = delivery.status === "DELIVERED" || delivery.status === "FAILED";
  const canFail = enabledFail && !busy;
  const stacked = responsive.compact;

  const callUrl = `tel:${delivery.phone.replace(/[^\d+]/g, "")}`;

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
          <View style={styles.headBadges}>
            <StatusChip status={delivery.status} />
            {pendingSync ? (
              <View style={styles.pendingPill} accessible accessibilityLabel="Aguardando sincronização com o servidor">
                <Glyph name="sync" size={12} color={colors.gold} />
                <Text style={styles.pendingPillText}>Aguardando sync</Text>
              </View>
            ) : null}
          </View>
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

        <View style={styles.navRow}>
          <Button
            title="Waze"
            icon="navigation"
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
            icon="navigation"
            variant="glass"
            size="sm"
            style={styles.navButton}
            onPress={() => void navigate("google-maps")}
            disabled={!delivery.address}
            testID="navigate-google"
            accessibilityLabel="Abrir o destino no Google Maps"
          />
        </View>
        {delivery.phone ? (
          <Button
            title="Ligar para o cliente"
            variant="secondary"
            size="sm"
            onPress={() => void Linking.openURL(callUrl)}
            accessibilityLabel="Ligar para o cliente"
            style={styles.callButton}
          />
        ) : null}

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
        <Timeline status={delivery.status} pendingSync={pendingSync} />
      </GlassCard>

      {onOpenProof && canAttachProof(delivery.status) ? (
        <GlassCard style={styles.card}>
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
            icon="camera"
            variant="glass"
            onPress={onOpenProof}
            disabled={busy}
            testID="delivery-proof"
          />
        </GlassCard>
      ) : null}

      {finalized ? (
        <GlassCard
          tone={delivery.status === "DELIVERED" ? "success" : "danger"}
          accent
          style={styles.card}
        >
          <View style={styles.resultRow} accessibilityLiveRegion="polite">
            <View
              style={[
                styles.resultIcon,
                {
                  backgroundColor:
                    delivery.status === "DELIVERED" ? colors.successSoft : colors.dangerSoft,
                  borderColor:
                    delivery.status === "DELIVERED" ? colors.successBorder : colors.dangerBorder,
                },
              ]}
            >
              <Glyph
                name={delivery.status === "DELIVERED" ? "check" : "alert"}
                size={20}
                color={delivery.status === "DELIVERED" ? colors.success : colors.danger}
              />
            </View>
            <View style={styles.resultText}>
              <Text
                style={[
                  styles.resultTitle,
                  { color: delivery.status === "DELIVERED" ? colors.success : colors.danger },
                ]}
              >
                {delivery.status === "DELIVERED" ? "Entrega concluída" : "Problema registrado"}
              </Text>
              <Text style={styles.resultHint}>
                {pendingSync
                  ? "Salva neste aparelho e aguardando envio ao servidor. Não feche o app antes de sincronizar."
                  : delivery.status === "DELIVERED"
                    ? "Conclusão confirmada pelo servidor."
                    : "Falha confirmada pelo servidor. O motivo fica registrado na operação."}
              </Text>
            </View>
          </View>
        </GlassCard>
      ) : hasAnyAction ? (
        <GlassCard style={styles.card}>
          {pendingSync ? (
            <View style={styles.pendingNotice} accessibilityLiveRegion="polite">
              <Glyph name="sync" size={15} color={colors.gold} />
              <Text style={styles.pendingNoticeText}>
                Há uma ação salva neste aparelho aguardando confirmação do servidor.
              </Text>
            </View>
          ) : null}

          {enabledStart ? (
            <>
              <Button
                title="Iniciar entrega"
                icon="navigation"
                onPress={onStart}
                loading={pendingAction === "start"}
                disabled={busy}
                testID="delivery-start"
              />
              <Text style={styles.actionHint}>Confirme a saída para o cliente. O rastreio acompanha a rota.</Text>
            </>
          ) : null}

          {enabledArrive ? (
            <>
              <Button
                title="Cheguei ao destino"
                icon="pin"
                variant="glass"
                onPress={onArrive}
                loading={pendingAction === "arrive"}
                disabled={busy}
                testID="delivery-arrive"
              />
              <Text style={styles.actionHint}>Marque a chegada ao endereço antes de concluir a entrega.</Text>
            </>
          ) : null}

          {enabledComplete ? (
            confirmComplete ? (
              <View style={styles.confirmBox} accessibilityLiveRegion="polite">
                <Text style={styles.confirmTitle}>Confirmar entrega?</Text>
                <Text style={styles.confirmText}>
                  A entrega de {delivery.customer_name} será encerrada como concluída. Confira se o
                  comprovante necessário já foi anexado.
                </Text>
                <View style={[styles.confirmActions, stacked && styles.confirmActionsStacked]}>
                  <Button
                    title="Cancelar"
                    variant="secondary"
                    size="sm"
                    onPress={() => setConfirmComplete(false)}
                    disabled={busy}
                    style={styles.confirmButton}
                    testID="delivery-complete-cancel"
                  />
                  <Button
                    title="Confirmar entrega"
                    icon="check"
                    variant="success"
                    size="sm"
                    onPress={() => {
                      setConfirmComplete(false);
                      onComplete();
                    }}
                    loading={pendingAction === "complete"}
                    disabled={busy}
                    style={styles.confirmButton}
                    testID="delivery-complete-confirm"
                  />
                </View>
              </View>
            ) : (
              <>
                <Button
                  title="Concluir entrega"
                  icon="check"
                  variant="success"
                  onPress={() => setConfirmComplete(true)}
                  loading={pendingAction === "complete"}
                  disabled={busy}
                  testID="delivery-complete"
                />
                <Text style={styles.actionHint}>Você verá uma confirmação antes de encerrar a entrega.</Text>
              </>
            )
          ) : null}

          {enabledFail ? (
            <>
              <View style={styles.sectionGap} />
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
                        disabled={busy}
                        testID={`delivery-fail-${reason.value}`}
                      />
                    </View>
                  ))}
                </View>
              ) : null}
            </>
          ) : null}
        </GlassCard>
      ) : null}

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
  headText: { flex: 1, minWidth: 0 },
  headBadges: { alignItems: "flex-end", gap: spacing.xs },
  orderId: {
    color: colors.mutedForeground,
    fontSize: typography.caption,
    fontWeight: "600",
  },
  name: {
    fontFamily: fonts.display,
    color: colors.foreground,
    fontSize: typography.h2,
    fontWeight: "700",
    marginTop: spacing.xs,
    lineHeight: 26,
  },
  pendingPill: {
    flexDirection: "row",
    alignItems: "center",
    gap: 5,
    borderRadius: radius.full,
    borderWidth: 1,
    borderColor: colors.goldBorder,
    backgroundColor: colors.goldSoft,
    paddingHorizontal: spacing.sm,
    paddingVertical: 3,
  },
  pendingPillText: { color: colors.gold, fontSize: typography.micro, fontWeight: "700" },
  infoRow: { flexDirection: "row", gap: spacing.md, marginBottom: spacing.md, alignItems: "flex-start" },
  infoBadge: {
    width: 34,
    height: 34,
    borderRadius: radius.sm,
    backgroundColor: colors.surface,
    borderWidth: 1,
    borderColor: colors.border,
    alignItems: "center",
    justifyContent: "center",
  },
  infoText: { flex: 1, color: colors.foreground, fontSize: typography.bodySm, lineHeight: 21, paddingTop: 6 },
  navRow: { flexDirection: "row", gap: spacing.sm },
  navButton: { flex: 1 },
  callButton: { marginTop: spacing.sm },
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
  timelinePendingText: {
    color: colors.mutedForeground,
    fontSize: typography.caption,
    lineHeight: 18,
    marginBottom: spacing.md,
  },
  timelineFailed: { flexDirection: "row", gap: spacing.sm, alignItems: "flex-start", marginBottom: spacing.md },
  timelineFailedText: { flex: 1, color: colors.danger, fontSize: typography.caption, lineHeight: 18 },
  timelineRow: { flexDirection: "row", alignItems: "flex-start", gap: spacing.md },
  timelineRail: { alignItems: "center", width: 22 },
  timelineDot: {
    width: 20,
    height: 20,
    borderRadius: 10,
    borderWidth: 2,
    borderColor: colors.borderStrong,
    backgroundColor: "transparent",
    alignItems: "center",
    justifyContent: "center",
  },
  timelineDotDone: { backgroundColor: colors.success, borderColor: colors.success },
  timelineDotCurrent: { borderColor: colors.brand, backgroundColor: colors.brandSoft },
  timelineDotCore: { width: 6, height: 6, borderRadius: 3, backgroundColor: colors.brand },
  timelineLine: { width: 2, flex: 1, minHeight: 24, backgroundColor: colors.border },
  timelineLineDone: { backgroundColor: colors.successBorder },
  timelineLabel: {
    flex: 1,
    color: colors.mutedForeground,
    fontSize: typography.bodySm,
    paddingTop: 1,
    lineHeight: 20,
  },
  timelineLabelDone: { color: colors.foreground },
  timelineLabelCurrent: { color: colors.brand, fontWeight: "700" },
  proofHead: { flexDirection: "row", gap: spacing.md, marginBottom: spacing.md, alignItems: "flex-start" },
  proofTextWrap: { flex: 1 },
  proofTitle: { color: colors.foreground, fontSize: typography.body, fontWeight: "700" },
  proofHint: { color: colors.mutedForeground, fontSize: typography.caption, lineHeight: 17, marginTop: 2 },
  gap: { height: spacing.sm },
  sectionGap: { height: spacing.lg },
  actionHint: {
    color: colors.mutedForeground,
    fontSize: typography.caption,
    lineHeight: 17,
    marginTop: spacing.sm,
  },
  confirmBox: {
    borderWidth: 1,
    borderColor: colors.successBorder,
    backgroundColor: colors.successSoft,
    borderRadius: radius.lg,
    padding: spacing.md,
  },
  confirmTitle: {
    fontFamily: fonts.display,
    color: colors.foreground,
    fontSize: typography.body,
    fontWeight: "700",
  },
  confirmText: {
    color: colors.mutedForeground,
    fontSize: typography.label,
    lineHeight: 19,
    marginTop: spacing.xs,
  },
  confirmActions: { flexDirection: "row", gap: spacing.sm, marginTop: spacing.md },
  confirmActionsStacked: { flexDirection: "column" },
  confirmButton: { flex: 1 },
  resultRow: { flexDirection: "row", alignItems: "flex-start", gap: spacing.md },
  resultIcon: {
    width: 42,
    height: 42,
    borderRadius: radius.md,
    borderWidth: 1,
    alignItems: "center",
    justifyContent: "center",
  },
  resultText: { flex: 1 },
  resultTitle: {
    fontFamily: fonts.display,
    fontSize: typography.body,
    fontWeight: "700",
  },
  resultHint: {
    color: colors.mutedForeground,
    fontSize: typography.caption,
    lineHeight: 18,
    marginTop: spacing.xs,
  },
  pendingNotice: {
    flexDirection: "row",
    alignItems: "flex-start",
    gap: spacing.sm,
    borderRadius: radius.md,
    borderWidth: 1,
    borderColor: colors.goldBorder,
    backgroundColor: colors.goldSoft,
    padding: spacing.md,
    marginBottom: spacing.md,
  },
  pendingNoticeText: {
    flex: 1,
    color: colors.gold,
    fontSize: typography.caption,
    lineHeight: 18,
  },
  failToggle: {
    minHeight: 48,
    borderRadius: radius.control,
    borderWidth: 1,
    borderColor: colors.dangerBorder,
    backgroundColor: colors.dangerSoft,
    justifyContent: "center",
    paddingHorizontal: spacing.lg,
  },
  failToggleDisabled: { opacity: 0.48 },
  failRow: { flexDirection: "row", alignItems: "center", gap: spacing.sm },
  failToggleText: { flex: 1, color: colors.danger, fontSize: typography.bodySm, fontWeight: "700" },
  reasonBox: {
    marginTop: spacing.md,
    borderTopWidth: 1,
    borderTopColor: colors.border,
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
