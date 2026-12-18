/**
 * DeliveryCard — card de entrega (lista da rota, entregas e histórico).
 *
 * Estrutura: índice/desfecho · cliente · endereço · status · ação.
 * O endereço quebra em até 3 linhas e nunca sobrepõe o selo de status. A
 * próxima parada usa o índice em laranja; entregas encerradas ficam mais
 * discretas sem perder contraste. A navegação continua disponível em um botão
 * compacto; tocar no card abre o detalhe.
 */

import React from "react";
import { StyleSheet, Text, View } from "react-native";

import { colors, fonts, radius, spacing, statusTheme, typography } from "../../theme";
import Button from "./Button";
import Glyph from "./Glyph";
import PressableScale from "./PressableScale";
import StatusChip from "./StatusChip";

export interface DeliveryCardData {
  delivery_id: string;
  customer_name: string;
  address: string;
  status: string;
}

interface Props {
  delivery: DeliveryCardData;
  index?: number;
  onPress: () => void;
  onNavigate?: () => void;
  /** Reduz o padding interno em telas compactas. */
  compact?: boolean;
  /** Destaque (próxima entrega). */
  highlighted?: boolean;
  /**
   * Existe ação desta entrega salva na fila offline aguardando envio.
   * Vem do conjunto de pendências (`logic/deliveryList.ts`), nunca inferido
   * do status — o status do servidor não sabe o que ainda não subiu.
   */
  pendingSync?: boolean;
}

function DeliveryCard({
  delivery,
  index,
  onPress,
  onNavigate,
  compact = false,
  highlighted = false,
  pendingSync = false,
}: Props) {
  const statusLabel = statusTheme[delivery.status]?.label ?? delivery.status;
  const isDone = delivery.status === "DELIVERED";
  const isFailed = delivery.status === "FAILED";
  const isCancelled = delivery.status === "CANCELLED" || delivery.status === "CANCELED";
  const terminal = isDone || isFailed || isCancelled;

  return (
    <PressableScale
      onPress={onPress}
      accessibilityLabel={`Entrega de ${delivery.customer_name}, ${statusLabel}.${
        pendingSync ? " Aguardando sincronização." : ""
      } Abrir detalhes.`}
      testID={`delivery-card-${delivery.delivery_id}`}
      style={[
        styles.card,
        highlighted && !terminal && styles.highlighted,
        terminal && styles.terminal,
        compact && styles.cardCompact,
      ]}
    >
      <View style={styles.row}>
        {typeof index === "number" ? (
          <View
            style={[
              styles.index,
              highlighted && !terminal && styles.indexNext,
              isDone && styles.indexDone,
              (isFailed || isCancelled) && styles.indexFailed,
            ]}
          >
            {isDone ? (
              <Glyph name="check" size={16} color={colors.success} />
            ) : isFailed ? (
              <Glyph name="alert" size={16} color={colors.danger} />
            ) : isCancelled ? (
              <Glyph name="close" size={15} color={colors.mutedForeground} />
            ) : (
              <Text style={[styles.indexText, highlighted && styles.indexTextNext]}>{index}</Text>
            )}
          </View>
        ) : null}

        <View style={styles.body}>
          <Text style={[styles.name, terminal && styles.nameTerminal]} numberOfLines={2}>
            {delivery.customer_name}
          </Text>
          <View style={styles.addressRow}>
            <Glyph name="pin" size={13} color={colors.faint} />
            <Text style={styles.address} numberOfLines={3}>
              {delivery.address || "Endereço não informado"}
            </Text>
          </View>
          <View style={styles.statusRow}>
            <StatusChip status={delivery.status} small />
            {highlighted && !terminal ? (
              <View style={styles.nextPill}>
                <Text style={styles.nextText}>Próxima</Text>
              </View>
            ) : null}
            {pendingSync ? (
              <View style={styles.syncPill} accessible accessibilityLabel="Aguardando sincronização">
                <View style={styles.syncDot} />
                <Text style={styles.syncText} numberOfLines={1} allowFontScaling>
                  Aguardando sync
                </Text>
              </View>
            ) : null}
          </View>
        </View>

        <View style={styles.chevron}>
          <Glyph name="chevron" size={16} color={colors.faint} />
        </View>
      </View>

      {onNavigate ? (
        <View style={styles.actions}>
          <Button
            title="Navegar até o cliente"
            icon="navigation"
            variant="secondary"
            size="sm"
            onPress={onNavigate}
            accessibilityLabel={`Navegar até ${delivery.customer_name}`}
            style={styles.action}
          />
        </View>
      ) : null}
    </PressableScale>
  );
}

export default React.memo(DeliveryCard);

const styles = StyleSheet.create({
  card: {
    backgroundColor: colors.surfaceCard,
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: radius.xl,
    padding: spacing.lg,
  },
  cardCompact: { padding: spacing.md },
  highlighted: {
    borderColor: colors.brandBorder,
    backgroundColor: colors.surfaceCardStrong,
  },
  terminal: {
    backgroundColor: colors.surfaceInset,
    borderColor: colors.border,
  },
  row: { flexDirection: "row", alignItems: "flex-start", gap: spacing.md },
  index: {
    width: 36,
    height: 36,
    borderRadius: radius.md,
    backgroundColor: colors.surface,
    borderWidth: 1,
    borderColor: colors.border,
    alignItems: "center",
    justifyContent: "center",
  },
  indexNext: { backgroundColor: colors.brand, borderColor: colors.brand },
  indexDone: { backgroundColor: colors.successSoft, borderColor: colors.successBorder },
  indexFailed: { backgroundColor: colors.dangerSoft, borderColor: colors.dangerBorder },
  indexText: {
    fontFamily: fonts.display,
    color: colors.foreground,
    fontSize: typography.bodySm,
    fontWeight: "800",
    fontVariant: ["tabular-nums"],
  },
  indexTextNext: { color: colors.background },
  body: { flex: 1, gap: 3, minWidth: 0 },
  name: {
    fontFamily: fonts.display,
    color: colors.foreground,
    fontSize: typography.body,
    fontWeight: "700",
    lineHeight: 20,
  },
  nameTerminal: { color: colors.mutedForeground },
  addressRow: { flexDirection: "row", alignItems: "flex-start", gap: 6 },
  address: { flex: 1, color: colors.mutedForeground, fontSize: typography.label, lineHeight: 18 },
  statusRow: { flexDirection: "row", flexWrap: "wrap", alignItems: "center", gap: 6, marginTop: 5 },
  nextPill: {
    borderRadius: radius.full,
    borderWidth: 1,
    borderColor: colors.brandBorder,
    backgroundColor: colors.brandSoft,
    paddingHorizontal: spacing.sm + 1,
    paddingVertical: 3,
  },
  nextText: { color: colors.brand, fontSize: typography.micro, fontWeight: "700" },
  syncPill: {
    flexDirection: "row",
    alignItems: "center",
    gap: 5,
    borderRadius: radius.full,
    borderWidth: 1,
    borderColor: colors.goldBorder,
    backgroundColor: colors.goldSoft,
    paddingHorizontal: spacing.sm + 1,
    paddingVertical: 3,
  },
  syncDot: { width: 6, height: 6, borderRadius: 3, backgroundColor: colors.gold },
  syncText: { color: colors.gold, fontSize: typography.micro, fontWeight: "700" },
  chevron: { paddingTop: spacing.sm },
  actions: { flexDirection: "row", gap: spacing.sm, marginTop: spacing.md },
  action: { flex: 1 },
});
