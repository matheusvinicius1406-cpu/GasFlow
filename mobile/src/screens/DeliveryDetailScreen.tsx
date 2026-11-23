/**
 * DeliveryDetailScreen — dados do cliente, ações rápidas (Navegar/Ligar) e as
 * ações do fluxo start/arrive/complete/fail (todas passam pela fila offline —
 * src/logic/offlineQueue.ts).
 *
 * Cada ação só habilita no status em que ela é válida — a mesma matriz de
 * validação do backend (driver_api.can_*) via src/logic/deliveryFlow.ts —, e o
 * rodapé explica que sem sinal a ação é salva e sincroniza sozinha.
 */

import React, { useState } from "react";
import { Linking, ScrollView, StyleSheet, Text, View } from "react-native";

import Button from "../components/ui/Button";
import Card from "../components/ui/Card";
import EmptyState from "../components/ui/EmptyState";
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

  return (
    <ScrollView
      style={styles.screen}
      contentContainerStyle={styles.content}
      showsVerticalScrollIndicator={false}
    >
      {notice ? (
        <Card style={styles.card}>
          <Text style={styles.notice}>{notice}</Text>
        </Card>
      ) : null}
      <Card style={styles.card}>
        <View style={styles.cardHead}>
          <Text style={styles.name}>{delivery.customer_name}</Text>
          <StatusChip status={delivery.status} />
        </View>

        <View style={styles.infoRow}>
          <View style={styles.infoBadge}>
            <Text style={styles.infoGlyph}>⌖</Text>
          </View>
          <Text style={styles.infoText}>{delivery.address}</Text>
        </View>

        {delivery.phone ? (
          <View style={styles.infoRow}>
            <View style={styles.infoBadge}>
              <Text style={styles.infoGlyph}>☎</Text>
            </View>
            <Text style={styles.infoText}>{delivery.phone}</Text>
          </View>
        ) : null}

        <View style={styles.quickActions}>
          <Button
            title="Navegar"
            variant="secondary"
            fullWidth={false}
            style={styles.quickButton}
            onPress={() => void Linking.openURL(mapsUrl)}
            accessibilityLabel="Abrir rota no Waze"
          />
          <Button
            title="Ligar"
            variant="secondary"
            fullWidth={false}
            style={styles.quickButton}
            onPress={() => void Linking.openURL(callUrl)}
            accessibilityLabel="Ligar para o cliente"
          />
        </View>
      </Card>

      <Text style={styles.sectionTitle}>Andamento da entrega</Text>
      <Card style={styles.card}>
        <Button
          title="Iniciar entrega"
          onPress={onStart}
          disabled={!isActionEnabled(delivery.status, "start") || pendingAction !== null}
          testID="delivery-start"
        />
        <View style={styles.gap} />
        <Button
          title="Cheguei ao destino"
          variant="secondary"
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
        <Button
          title="Reportar problema"
          variant="danger"
          onPress={() => setPickingReason((open) => !open)}
          disabled={!canFail}
          testID="delivery-fail"
        />
        {pickingReason && canFail ? (
          <View style={styles.reasonBox} testID="delivery-fail-reasons">
            <Text style={styles.reasonTitle}>Qual foi o impedimento?</Text>
            {FAILURE_REASONS.map((reason) => (
              <View key={reason.value} style={styles.gap}>
                <Button
                  title={reason.label}
                  variant="secondary"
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
  /** Aviso de falha de gravação — precisa saltar aos olhos, não sumir. */
  notice: {
    color: colors.danger,
    fontSize: typography.body,
    lineHeight: 21,
    fontWeight: "600",
  },
  cardHead: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    gap: spacing.md,
    marginBottom: spacing.lg,
  },
  name: { flex: 1, color: colors.foreground, fontSize: typography.h2, fontWeight: "800" },
  infoRow: { flexDirection: "row", gap: spacing.md, marginBottom: spacing.md, alignItems: "flex-start" },
  infoBadge: {
    width: 32,
    height: 32,
    borderRadius: radius.md,
    backgroundColor: colors.surfaceMuted,
    alignItems: "center",
    justifyContent: "center",
  },
  infoGlyph: { color: colors.brand, fontSize: 15, fontWeight: "700" },
  infoText: {
    flex: 1,
    color: colors.foreground,
    fontSize: typography.body,
    lineHeight: 21,
    paddingTop: 5,
  },
  quickActions: { flexDirection: "row", gap: spacing.md, marginTop: spacing.sm },
  quickButton: { flex: 1 },
  sectionTitle: {
    color: colors.foreground,
    fontSize: typography.h3,
    fontWeight: "700",
    marginTop: spacing.xl,
    marginBottom: spacing.md,
  },
  /** Lista de motivos de falha: só aparece depois de "Reportar problema". */
  reasonBox: {
    marginTop: spacing.md,
    paddingTop: spacing.md,
    borderTopWidth: 1,
    borderTopColor: colors.surfaceMuted,
  },
  reasonTitle: {
    color: colors.foreground,
    fontSize: typography.body,
    fontWeight: "700",
    marginBottom: spacing.sm,
  },
  gap: { height: spacing.sm },
  footnote: {
    color: colors.mutedForeground,
    fontSize: typography.caption,
    textAlign: "center",
    lineHeight: 17,
    marginTop: spacing.xl,
  },
  loading: { flex: 1, backgroundColor: colors.background, justifyContent: "center" },
});
