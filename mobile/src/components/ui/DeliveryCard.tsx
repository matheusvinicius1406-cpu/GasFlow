/**
 * DeliveryCard — card de entrega (lista da rota e histórico).
 *
 * Estrutura: índice/numeroação · cliente · endereço · status · ação.
 * O endereço quebra em até 3 linhas e nunca sobrepõe o chip de status; os
 * botões ficam em linha própria quando a tela é estreita (`compact`).
 */

import React from "react";
import { StyleSheet, Text, View } from "react-native";

import { colors, fonts, radius, spacing, typography } from "../../theme";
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
  /** Empilha as ações (tela compacta / fonte ampliada). */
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

export default function DeliveryCard({
  delivery,
  index,
  onPress,
  onNavigate,
  compact = false,
  highlighted = false,
  pendingSync = false,
}: Props) {
  return (
    <PressableScale
      onPress={onPress}
      accessibilityLabel={`Entrega de ${delivery.customer_name}`}
      style={[
        styles.card,
        highlighted && styles.highlighted,
        compact && styles.cardCompact,
      ]}
    >
      <View style={styles.row}>
        {typeof index === "number" ? (
          <View style={styles.index}>
            <Text style={styles.indexText}>{index}</Text>
          </View>
        ) : null}

        <View style={styles.body}>
          <Text style={styles.name} numberOfLines={2}>
            {delivery.customer_name}
          </Text>
          <View style={styles.addressRow}>
            <Glyph name="pin" size={13} color={colors.mutedForeground} />
            <Text style={styles.address} numberOfLines={3}>
              {delivery.address || "Endereço não informado"}
            </Text>
          </View>
          <View style={styles.statusRow}>
            <StatusChip status={delivery.status} small />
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

        <Glyph name="chevron" size={16} color={colors.mutedForeground} />
      </View>

      {onNavigate ? (
        <View style={[styles.actions, compact && styles.actionsStacked]}>
          <Button
            title="Abrir entrega"
            variant="secondary"
            size="sm"
            onPress={onPress}
            accessibilityLabel={`Abrir entrega de ${delivery.customer_name}`}
            style={styles.action}
          />
          <Button
            title="Navegar"
            variant="glass"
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

const styles = StyleSheet.create({
  card: {
    backgroundColor: "rgba(255, 255, 255, 0.045)",
    borderWidth: 1,
    borderColor: "rgba(255, 255, 255, 0.08)",
    borderRadius: radius.xl,
    padding: spacing.lg,
  },
  cardCompact: { padding: spacing.md },
  highlighted: { borderColor: "rgba(255, 107, 0, 0.42)", backgroundColor: "rgba(255, 107, 0, 0.07)" },
  row: { flexDirection: "row", alignItems: "center", gap: spacing.md },
  index: {
    width: 34,
    height: 34,
    borderRadius: radius.full,
    backgroundColor: "rgba(255, 255, 255, 0.06)",
    borderWidth: 1,
    borderColor: "rgba(255, 255, 255, 0.10)",
    alignItems: "center",
    justifyContent: "center",
  },
  indexText: { color: colors.foreground, fontSize: typography.label, fontWeight: "800" },
  body: { flex: 1, gap: 4 },
  name: { fontFamily: fonts.display, color: colors.foreground, fontSize: typography.body, fontWeight: "700" },
  addressRow: { flexDirection: "row", alignItems: "flex-start", gap: 6 },
  address: { flex: 1, color: colors.mutedForeground, fontSize: typography.bodySm, lineHeight: 19 },
  statusRow: { flexDirection: "row", flexWrap: "wrap", alignItems: "center", gap: 6, marginTop: 2 },
  syncPill: {
    flexDirection: "row",
    alignItems: "center",
    gap: 5,
    borderRadius: radius.full,
    borderWidth: 1,
    borderColor: "rgba(245, 181, 46, 0.38)",
    backgroundColor: "rgba(245, 181, 46, 0.14)",
    paddingHorizontal: spacing.sm + 2,
    paddingVertical: 3,
  },
  syncDot: { width: 6, height: 6, borderRadius: 3, backgroundColor: "#F5B52E" },
  syncText: { color: colors.gold, fontSize: typography.micro, fontWeight: "700" },
  actions: { flexDirection: "row", gap: spacing.sm, marginTop: spacing.md },
  actionsStacked: { flexDirection: "column" },
  action: { flex: 1 },
});
