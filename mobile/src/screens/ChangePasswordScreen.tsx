/**
 * ChangePasswordScreen — troca obrigatória no primeiro acesso.
 *
 * Gate P0 (3.8): reset do admin seta `must_change_password`; o app bloqueia aqui
 * até `POST /auth/change-password` limpar a flag no backend. Espelha a política
 * mínima do backend (8+ chars, 1 maiúscula, 1 minúscula, 1 dígito).
 */

import React, { useState } from "react";
import { StyleSheet, Text, View } from "react-native";

import Button from "../components/ui/Button";
import GlassCard from "../components/ui/GlassCard";
import Glyph from "../components/ui/Glyph";
import Input from "../components/ui/Input";
import Logo from "../components/ui/Logo";
import Screen from "../components/ui/Screen";
import { colors, fonts, radius, spacing, typography } from "../theme";

interface Props {
  username?: string | null;
  onSubmit: (currentPassword: string, newPassword: string) => Promise<void>;
  onLogout: () => void;
}

const PASSWORD_PATTERN = /^(?=.*[a-z])(?=.*[A-Z])(?=.*\d).+$/;

export function validateNewPassword(currentPassword: string, newPassword: string, confirm: string): string {
  if (newPassword.length < 8) return "A nova senha deve ter pelo menos 8 caracteres";
  if (!PASSWORD_PATTERN.test(newPassword)) {
    return "A nova senha deve conter letra maiúscula, minúscula e número";
  }
  if (newPassword === currentPassword) return "A nova senha deve ser diferente da atual";
  if (newPassword !== confirm) return "As senhas não coincidem";
  return "";
}

/** Regras exibidas na tela — mesma política do backend. */
export function passwordRules(newPassword: string, confirm: string): { label: string; ok: boolean }[] {
  return [
    { label: "Pelo menos 8 caracteres", ok: newPassword.length >= 8 },
    { label: "Letra maiúscula e minúscula", ok: /[a-z]/.test(newPassword) && /[A-Z]/.test(newPassword) },
    { label: "Ao menos um número", ok: /\d/.test(newPassword) },
    { label: "Confirmação idêntica", ok: newPassword.length > 0 && newPassword === confirm },
  ];
}

export default function ChangePasswordScreen({ username, onSubmit, onLogout }: Props) {
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const submit = async () => {
    const validation = validateNewPassword(currentPassword, newPassword, confirmPassword);
    if (validation) {
      setError(validation);
      return;
    }
    setError(null);
    setLoading(true);
    try {
      await onSubmit(currentPassword, newPassword);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Não foi possível alterar a senha");
    } finally {
      setLoading(false);
    }
  };

  const rules = passwordRules(newPassword, confirmPassword);

  return (
    <Screen scroll topInset reserveNav={false} contentStyle={styles.centerContent}>
      <View style={styles.brand}>
        <View style={styles.logoBadge}>
          <Logo size={40} />
        </View>
        <Text style={styles.title} allowFontScaling maxFontSizeMultiplier={1.2}>
          Crie sua nova senha
        </Text>
        <Text style={styles.hint}>
          {username ? `${username}, sua` : "Sua"} senha temporária expirou. Defina uma nova para
          continuar.
        </Text>
      </View>

      <GlassCard strong style={styles.card}>
        <Input
          label="Senha atual (temporária)"
          placeholder="Senha que você recebeu"
          secureTextEntry
          autoCapitalize="none"
          value={currentPassword}
          onChangeText={setCurrentPassword}
        />
        <Input
          label="Nova senha"
          placeholder="Digite a nova senha"
          secureTextEntry
          autoCapitalize="none"
          value={newPassword}
          onChangeText={setNewPassword}
        />
        <Input
          label="Confirmar nova senha"
          placeholder="Repita a nova senha"
          secureTextEntry
          autoCapitalize="none"
          value={confirmPassword}
          onChangeText={setConfirmPassword}
        />

        <View style={styles.rules}>
          {rules.map((rule) => (
            <View key={rule.label} style={styles.ruleRow}>
              <View style={[styles.ruleDot, rule.ok && styles.ruleDotOk]}>
                {rule.ok ? (
                  <Glyph name="check" size={11} color={colors.success} />
                ) : (
                  <View style={styles.ruleBullet} />
                )}
              </View>
              <Text style={[styles.ruleLabel, rule.ok && styles.ruleLabelOk]}>{rule.label}</Text>
            </View>
          ))}
        </View>

        {error ? (
          <View style={styles.errorBox} accessibilityLiveRegion="polite">
            <Glyph name="alert" size={15} color={colors.danger} />
            <Text style={styles.errorText}>{error}</Text>
          </View>
        ) : null}

        <Button
          title={loading ? "Salvando…" : "Definir nova senha"}
          onPress={() => void submit()}
          loading={loading}
          disabled={loading || !currentPassword || !newPassword}
        />
      </GlassCard>

      <View style={styles.logout}>
        <Button title="Sair do app" variant="ghost" onPress={onLogout} />
      </View>
    </Screen>
  );
}

const styles = StyleSheet.create({
  centerContent: { justifyContent: "center", paddingVertical: spacing.xxl },
  brand: { alignItems: "center", marginBottom: spacing.xl },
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
    fontSize: typography.h1,
    fontWeight: "800",
    textAlign: "center",
    letterSpacing: -0.3,
  },
  hint: {
    color: colors.mutedForeground,
    fontSize: typography.bodySm,
    textAlign: "center",
    marginTop: spacing.sm,
    lineHeight: 20,
  },
  card: { padding: spacing.xl },
  rules: {
    backgroundColor: colors.surfaceInset,
    borderRadius: radius.md,
    borderWidth: 1,
    borderColor: colors.border,
    padding: spacing.md,
    marginBottom: spacing.lg,
    gap: spacing.sm,
  },
  ruleRow: { flexDirection: "row", alignItems: "center", gap: spacing.sm },
  ruleDot: {
    width: 18,
    height: 18,
    borderRadius: 9,
    backgroundColor: colors.surfaceInset,
    alignItems: "center",
    justifyContent: "center",
  },
  ruleDotOk: { backgroundColor: colors.successSoft },
  ruleBullet: { width: 4, height: 4, borderRadius: 2, backgroundColor: colors.mutedForeground },
  ruleLabel: { color: colors.mutedForeground, fontSize: typography.label, flexShrink: 1 },
  ruleLabelOk: { color: colors.foreground },
  errorBox: {
    flexDirection: "row",
    alignItems: "flex-start",
    gap: spacing.sm,
    backgroundColor: colors.dangerSoft,
    borderRadius: radius.md,
    borderWidth: 1,
    borderColor: colors.dangerBorder,
    paddingHorizontal: spacing.md,
    paddingVertical: spacing.sm + 2,
    marginBottom: spacing.lg,
  },
  errorText: { flex: 1, color: colors.danger, fontSize: typography.label, lineHeight: 18 },
  logout: { marginTop: spacing.lg },
});
