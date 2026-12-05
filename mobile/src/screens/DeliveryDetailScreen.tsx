/**
 * DeliveryDetailScreen — dados do cliente, ações rápidas e o fluxo da entrega.
 *
 * Toda ação passa pela fila offline (src/logic/offlineQueue.ts) e só habilita
 * no status correto (matriz de deliveryFlow.ts). O rodapé deixa explícito que
 * sem sinal a ação é salva e sincronizada depois.
 */

import React, { useMemo, useState } from "react";
import { Linking, ScrollView, StyleSheet, Text, View } from "react-native";

import Button from "../components/ui/Button";
import Card from "../components/ui/Card";
import EmptyState from "../components/ui/EmptyState";
import SectionLabel from "../components/ui/SectionLabel";
import StatusChip from "../components/ui/StatusChip";
import {
  FAILURE_REASONS,
  isActionEnabled,
  type FailureReason,
  type DeliveryFlowAction,
} from "../logic/deliveryFlow";
import { colors, radius, spacing, typography } from "../theme";

export interface DeliveryDetail {
  delivery_id: string;
  customer_name: string;
  address: string;
  phone: string;
  status: string;
}

interface Props {
  delivery: DeliveryDetail;
  onStart: () => void;
  onArrive: () => void;
  onComplete: () => void;
  onFail: (reason: FailureReason) => void;
  /** Ação em voo (fila/flush) — desabilita os botões para não duplicar toque. */
  pendingAction?: DeliveryFlowAction | null;
  /**
   * Aviso operacional (ex.: gravação durável da fila falhou). Precisa ficar
   * visível: a tela não pode parecer que a ação está salva se não está.
   */
  notice?: string | null;
}

function initials(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  if (parts.length === 0) return "?";
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase();
}

function activeStep(status: string): number {
  if (status === "DELIVERED" || status === "FAILED") return 3;
  if (status === "ARRIVED") return 2;
  if (status === "EN_ROUTE") return 1;
  return 0;
}

interface StepProps {
  index: number;
  title: string;
  description: string;
  state: "done" | "current" | "todo";
  last?: boolean;
  action: React.ReactNode;
}

function Step({ index, title, description, state, last = false, action }: StepProps) {
  const circleStyle =
    state === "done" ? styles.stepCircleDone : state === "current" ? styles.stepCircleCurrent : styles.stepCircleTodo;
  return (
    <View style={styles.stepRow}>
      <View style={styles.stepRail}>
        <View style={[styles.stepCircle, circleStyle]}>
          <Text
            style={[
              styles.stepNumber,
              state === "todo" ? styles.stepNumberTodo : null,
            ]}
          >
            {state === "done" ? "✓" : index + 1}
          </Text>
        </View>
        {!last ? <View style={[styles.stepLine, state === "done" ? styles.stepLineDone : null]} /> : null}
      </View>
      <View style={styles.stepBody}>
        <Text style={[styles.stepTitle, state === "todo" ? styles.stepTitleTodo : null]}>{title}</Text>
        <Text style={styles.stepDescription}>{description}</Text>
        <View style={styles.stepAction}>{action}</View>
      </View>
    </View>
  );
}

export default function DeliveryDetailScreen({
  delivery,
  onStart,
  onArrive,
  onComplete,
  onFail,
  pendingAction = null,
  notice = null,
}: Props) {
  const [pickingReason, setPickingReason] = useState(false);
  const canFail = isActionEnabled(delivery.status, "fail") && pendingAction === null;
  const mapsUrl = `https://waze.com/ul?q=${encodeURIComponent(delivery.address)}`;
  const callUrl = `tel:${delivery.phone.replace(/[^\d+]/g, "")}`;
  const step = useMemo(() => activeStep(delivery.status), [delivery.status]);
  const busy = pendingAction !== null;

  return (
    <ScrollView
      style={styles.screen}
      contentContainerStyle={styles.content}
      showsVerticalScrollIndicator={false}
    >
      {notice ? (
        <Card style={[styles.card, styles.noticeCard]}>
          <Text style={styles.notice}>{notice}</Text>
        </Card>
      ) : null}

      <Card style={styles.card}>
        <View style={styles.cardHead}>
          <View style={styles.avatar}>
            <Text style={styles.avatarText}>{initials(delivery.customer_name)}</Text>
          </View>
          <View style={styles.headText}>
            <Text style={styles.name} numberOfLines={2}>
              {delivery.customer_name}
            </Text>
            <Text style={styles.deliveryId}>#{delivery.delivery_id}</Text>
          </View>
          <StatusChip status={delivery.status} />
        </View>

        <View style={styles.divider} />

        <View style={styles.infoRow}>
          <View style={styles.infoBadge}>
            <Text style={styles.infoGlyph}>⌖</Text>
          </View>
          <View style={styles.infoTextWrap}>
            <Text style={styles.infoLabel}>Endereço de entrega</Text>
            <Text style={styles.infoText}>{delivery.address}</Text>
          </View>
        </View>

        {delivery.phone ? (
          <View style={styles.infoRow}>
            <View style={styles.infoBadge}>
              <Text style={styles.infoGlyph}>☎</Text>
            </View>
            <View style={styles.infoTextWrap}>
              <Text style={styles.infoLabel}>Contato</Text>
              <Text style={styles.infoText}>{delivery.phone}</Text>
            </View>
          </View>
        ) : null}

        <View style={styles.quickActions}>
          <View style={styles.quickItem}>
            <Button
              title="Navegar"
              variant="secondary"
              compact
              onPress={() => void Linking.openURL(mapsUrl)}
              accessibilityLabel="Abrir rota no Waze"
            />
          </View>
          <View style={styles.quickItem}>
            <Button
              title="Ligar"
              variant="secondary"
              compact
              onPress={() => void Linking.openURL(callUrl)}
              accessibilityLabel="Ligar para o cliente"
              disabled={!delivery.phone}
            />
          </View>
        </View>
      </Card>

      <SectionLabel title="Andamento da entrega" style={styles.section} />

      <Card style={styles.card}>
        <Step
          index={0}
          title="Iniciar entrega"
          description="Avisa a base que você saiu para o destino."
          state={step > 0 ? "done" : "current"}
          action={
            <Button
              title={pendingAction === "start" ? "Enviando…" : "Iniciar"}
              compact
              onPress={onStart}
              disabled={!isActionEnabled(delivery.status, "start") || busy}
              testID="delivery-start"
            />
          }
        />
        <Step
          index={1}
          title="Cheguei ao destino"
          description="Marca a chegada no endereço do cliente."
          state={step > 1 ? "done" : step === 1 ? "current" : "todo"}
          action={
            <Button
              title={pendingAction === "arrive" ? "Enviando…" : "Cheguei"}
              variant="secondary"
              compact
              onPress={onArrive}
              disabled={!isActionEnabled(delivery.status, "arrive") || busy}
              testID="delivery-arrive"
            />
          }
        />
        <Step
          index={2}
          title="Concluir entrega"
          description="Confirma a entrega e libera o comprovante."
          state={step > 2 ? "done" : step === 2 ? "current" : "todo"}
          last
          action={
            <Button
              title={pendingAction === "complete" ? "Enviando…" : "Concluir"}
              variant="success"
              compact
              onPress={onComplete}
              disabled={!isActionEnabled(delivery.status, "complete") || busy}
              testID="delivery-complete"
            />
          }
        />
      </Card>

      <Card style={[styles.card, styles.problemCard]}>
        <View style={styles.problemHead}>
          <View style={styles.problemText}>
            <Text style={styles.problemTitle}>Problema na entrega?</Text>
            <Text style={styles.problemSub}>Registre o motivo para a base reagir.</Text>
          </View>
          <Button
            title={pickingReason ? "Fechar" : "Reportar"}
            variant="danger"
            compact
            onPress={() => setPickingReason((open) => !open)}
            disabled={!canFail}
            testID="delivery-fail"
          />
        </View>

        {pickingReason && canFail ? (
          <View style={styles.reasonBox} testID="delivery-fail-reasons">
            <Text style={styles.reasonTitle}>Qual foi o impedimento?</Text>
            {FAILURE_REASONS.map((reason) => (
              <View key={reason.value} style={styles.reasonItem}>
                <Button
                  title={reason.label}
                  variant="secondary"
                  compact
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
      </Card>

      <Text style={styles.footnote}>
        Sem sinal? A ação fica salva no celular e é enviada assim que a conexão voltar.
      </Text>
    </ScrollView>
  );
}

/** Tela de carregamento antes do dado chegar (usada pelo contêiner wired). */
export function DeliveryLoading() {
  return (
    <View style={styles.loading}>
      <EmptyState glyph="◌" title="Carregando entrega…" message="Buscando os dados no servidor." />
    </View>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.background },
  content: { padding: spacing.lg, paddingBottom: spacing.xxxl },
  card: { padding: spacing.lg },
  noticeCard: { borderColor: "rgba(255, 90, 95, 0.5)", marginBottom: spacing.md },
  notice: {
    color: colors.danger,
    fontSize: typography.body,
    lineHeight: 21,
    fontWeight: "700",
  },
  cardHead: { flexDirection: "row", alignItems: "center", gap: spacing.md },
  avatar: {
    width: 46,
    height: 46,
    borderRadius: 23,
    backgroundColor: colors.brandSoft,
    borderWidth: 1,
    borderColor: "rgba(255, 107, 26, 0.4)",
    alignItems: "center",
    justifyContent: "center",
  },
  avatarText: { color: colors.brand, fontSize: typography.body, fontWeight: "900", letterSpacing: 0.5 },
  headText: { flex: 1 },
  name: { color: colors.foreground, fontSize: typography.h2, fontWeight: "900", letterSpacing: -0.4 },
  deliveryId: { color: colors.textSubtle, fontSize: 11, fontWeight: "700", marginTop: 2, letterSpacing: 0.4 },
  divider: { height: 1, backgroundColor: colors.hairline, marginVertical: spacing.lg },
  infoRow: { flexDirection: "row", gap: spacing.md, marginBottom: spacing.md, alignItems: "flex-start" },
  infoBadge: {
    width: 34,
    height: 34,
    borderRadius: radius.md,
    backgroundColor: colors.backgroundSecondary,
    borderWidth: 1,
    borderColor: colors.border,
    alignItems: "center",
    justifyContent: "center",
  },
  infoGlyph: { color: colors.brand, fontSize: 15, fontWeight: "700" },
  infoTextWrap: { flex: 1, paddingTop: 1 },
  infoLabel: {
    color: colors.textSubtle,
    fontSize: 10,
    fontWeight: "800",
    letterSpacing: 0.8,
    textTransform: "uppercase",
  },
  infoText: { color: colors.foreground, fontSize: typography.bodySm, lineHeight: 20, marginTop: 2 },
  quickActions: { flexDirection: "row", gap: spacing.md, marginTop: spacing.sm },
  quickItem: { flex: 1 },
  section: { marginTop: spacing.xxl },
  stepRow: { flexDirection: "row", gap: spacing.md },
  stepRail: { alignItems: "center", width: 30 },
  stepCircle: {
    width: 30,
    height: 30,
    borderRadius: 15,
    alignItems: "center",
    justifyContent: "center",
    borderWidth: 1,
  },
  stepCircleDone: { backgroundColor: colors.successSoft, borderColor: colors.success },
  stepCircleCurrent: { backgroundColor: colors.brandSoft, borderColor: colors.brand },
  stepCircleTodo: { backgroundColor: colors.backgroundSecondary, borderColor: colors.border },
  stepNumber: { color: colors.foreground, fontSize: typography.caption, fontWeight: "900" },
  stepNumberTodo: { color: colors.textSubtle },
  stepLine: { width: 2, flex: 1, backgroundColor: colors.hairline, marginVertical: 4 },
  stepLineDone: { backgroundColor: "rgba(46, 213, 115, 0.35)" },
  stepBody: { flex: 1, paddingBottom: spacing.xl },
  stepTitle: { color: colors.foreground, fontSize: typography.body, fontWeight: "800" },
  stepTitleTodo: { color: colors.mutedForeground },
  stepDescription: { color: colors.textSubtle, fontSize: typography.caption, lineHeight: 16, marginTop: 2 },
  stepAction: { marginTop: spacing.sm, alignItems: "flex-start" },
  problemCard: { marginTop: spacing.lg, borderColor: "rgba(255, 90, 95, 0.25)" },
  problemHead: { flexDirection: "row", alignItems: "center", gap: spacing.md },
  problemText: { flex: 1 },
  problemTitle: { color: colors.foreground, fontSize: typography.body, fontWeight: "800" },
  problemSub: { color: colors.textSubtle, fontSize: typography.caption, marginTop: 2 },
  reasonBox: { marginTop: spacing.lg, paddingTop: spacing.md, borderTopWidth: 1, borderTopColor: colors.hairline },
  reasonTitle: {
    color: colors.foreground,
    fontSize: typography.label,
    fontWeight: "800",
    marginBottom: spacing.sm,
  },
  reasonItem: { marginBottom: spacing.sm },
  footnote: {
    color: colors.textSubtle,
    fontSize: typography.caption,
    textAlign: "center",
    lineHeight: 17,
    marginTop: spacing.xxl,
    paddingHorizontal: spacing.lg,
  },
  loading: { flex: 1, backgroundColor: colors.background, justifyContent: "center" },
});
