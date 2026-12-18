/**
 * ConsentScreen — consentimento LGPD de rastreamento (decisão B3).
 *
 * Decisão livre: aceitar registra data + versão e liga o GPS; recusar também
 * registra data + versão e deixa o entregador usar o app sem rastreamento.
 * O aceite chama `acceptConsent()`; a recusa chama `declineConsent()`.
 *
 * Visual: texto curto e escaneável (o quê / quando / por quanto tempo / quem vê),
 * checkbox com área de toque real e botão de ação único.
 */

import React, { useState } from "react";
import { StyleSheet, Text, View } from "react-native";

import Button from "../components/ui/Button";
import GlassCard from "../components/ui/GlassCard";
import Glyph from "../components/ui/Glyph";
import Logo from "../components/ui/Logo";
import PressableScale from "../components/ui/PressableScale";
import Screen from "../components/ui/Screen";
import { colors, fonts, radius, spacing, typography } from "../theme";
import { useSessionStore } from "../logic/session";

const BULLETS: { label: string; text: string; glyph: "pin" | "history" | "check" | "profile" }[] = [
  { label: "O quê", text: "sua posição GPS (latitude/longitude, precisão e velocidade).", glyph: "pin" },
  { label: "Quando", text: "só enquanto o rastreamento estiver ligado pela rota, dentro do seu horário de trabalho, com notificação visível. Não inicia sozinho.", glyph: "history" },
  { label: "Por quanto tempo", text: "guardamos as posições por 90 dias e depois apagamos.", glyph: "check" },
  { label: "Quem vê", text: "apenas a base (admin/operador autorizado), para acompanhar as entregas.", glyph: "profile" },
];

export default function ConsentScreen() {
  const [checked, setChecked] = useState(false);
  const acceptConsent = useSessionStore((s) => s.acceptConsent);
  const declineConsent = useSessionStore((s) => s.declineConsent);

  return (
    <Screen scroll topInset reserveNav={false} contentStyle={styles.centerContent}>
      <View style={styles.header}>
        <View style={styles.logoBadge}>
          <Logo size={40} />
        </View>
        <Text style={styles.title} allowFontScaling maxFontSizeMultiplier={1.2}>
          Rastreamento durante o trabalho
        </Text>
        <Text style={styles.subtitle}>
          Para organizar as entregas, o GasFlow usa a{" "}
          <Text style={styles.bold}>localização do seu celular</Text> enquanto você está em rota.
        </Text>
      </View>

      <GlassCard strong style={styles.card}>
        {BULLETS.map((bullet) => (
          <View key={bullet.label} style={styles.bulletRow}>
            <View style={styles.bulletGlyph}>
              <Glyph name={bullet.glyph} size={15} color={colors.brand} />
            </View>
            <Text style={styles.bulletText}>
              <Text style={styles.bulletLabel}>{bullet.label}: </Text>
              {bullet.text}
            </Text>
          </View>
        ))}
        <View style={styles.noteRow}>
          <Glyph name="alert" size={14} color={colors.mutedForeground} />
          <Text style={styles.note}>
            Você pode recusar. Sem o rastreamento, o app continua funcionando para registrar as
            entregas, mas a base não acompanha sua rota no mapa.
          </Text>
        </View>
      </GlassCard>

      <PressableScale
        onPress={() => setChecked((v) => !v)}
        style={styles.checkboxRow}
        accessibilityRole="checkbox"
        accessibilityLabel="Concordo com a coleta de localização durante meu horário de trabalho"
        accessibilityState={{ checked }}
        testID="consent-checkbox"
      >
        <View style={[styles.checkbox, checked && styles.checkboxOn]}>
          {checked ? <Glyph name="check" size={13} color={colors.background} /> : null}
        </View>
        <Text style={styles.checkboxLabel}>
          Li e concordo com a coleta de localização durante meu horário de trabalho.
        </Text>
      </PressableScale>

      <Button
        title="Aceitar e continuar"
        disabled={!checked}
        onPress={() => acceptConsent()}
        testID="consent-accept"
      />
      <Button
        title="Continuar sem rastreamento"
        variant="secondary"
        onPress={() => declineConsent()}
        testID="consent-decline"
      />
    </Screen>
  );
}

const styles = StyleSheet.create({
  centerContent: { justifyContent: "center", paddingVertical: spacing.xxl },
  header: { alignItems: "center", marginBottom: spacing.xl },
  logoBadge: {
    width: 68,
    height: 68,
    borderRadius: radius.xl,
    backgroundColor: colors.surfaceCard,
    borderWidth: 1,
    borderColor: colors.brandBorder,
    alignItems: "center",
    justifyContent: "center",
    marginBottom: spacing.md,
  },
  title: {
    fontFamily: fonts.display,
    color: colors.foreground,
    fontSize: typography.h2,
    fontWeight: "800",
    textAlign: "center",
    letterSpacing: -0.3,
  },
  subtitle: {
    color: colors.mutedForeground,
    fontSize: typography.bodySm,
    textAlign: "center",
    lineHeight: 20,
    marginTop: spacing.sm,
    paddingHorizontal: spacing.sm,
  },
  bold: { color: colors.foreground, fontWeight: "700" },
  card: { padding: spacing.lg, marginBottom: spacing.lg, gap: spacing.md },
  bulletRow: { flexDirection: "row", gap: spacing.md, alignItems: "flex-start" },
  bulletGlyph: {
    width: 28,
    height: 28,
    borderRadius: radius.sm,
    backgroundColor: colors.brandSoft,
    alignItems: "center",
    justifyContent: "center",
  },
  bulletText: { flex: 1, color: colors.mutedForeground, fontSize: typography.bodySm, lineHeight: 21 },
  bulletLabel: { color: colors.foreground, fontWeight: "800" },
  noteRow: {
    flexDirection: "row",
    gap: spacing.sm,
    alignItems: "flex-start",
    borderTopWidth: 1,
    borderTopColor: colors.border,
    paddingTop: spacing.md,
  },
  note: {
    flex: 1,
    color: colors.mutedForeground,
    fontSize: typography.caption,
    lineHeight: 18,
    fontStyle: "italic",
  },
  checkboxRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: spacing.md,
    marginBottom: spacing.lg,
    paddingVertical: spacing.sm,
    minHeight: 48,
  },
  checkbox: {
    width: 26,
    height: 26,
    borderRadius: radius.sm,
    borderWidth: 2,
    borderColor: colors.borderStrong,
    backgroundColor: colors.surfaceInset,
    alignItems: "center",
    justifyContent: "center",
  },
  checkboxOn: { backgroundColor: colors.brand, borderColor: colors.brand },
  checkboxLabel: { flex: 1, color: colors.foreground, fontSize: typography.label, lineHeight: 19 },
});
