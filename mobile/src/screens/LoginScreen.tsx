/**
 * LoginScreen — porta de entrada do entregador.
 *
 * Regras de produto:
 *  - NÃO existe campo de servidor: o app resolve o Home Server sozinho.
 *  - O estado da conexão é real (vem do probe), nunca presumido.
 *  - Falha de conexão tem recuperação explícita ("Tentar novamente").
 *  - Autenticação é a mesma de sempre: `doLogin` → /auth/login.
 */

import React, { useMemo, useState } from "react";
import {
  KeyboardAvoidingView,
  Platform,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  View,
} from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import Button from "../components/ui/Button";
import Card from "../components/ui/Card";
import ConnectionPill from "../components/ui/ConnectionPill";
import Input from "../components/ui/Input";
import Logo from "../components/ui/Logo";
import PairingScreen from "./PairingScreen";
import { APP_VERSION } from "../generated/version.ts";
import { connectionDisplay } from "../logic/connectionManager";
import {
  hasLoginErrors,
  validateLoginForm,
  type LoginFormErrors,
} from "../logic/loginValidation.ts";
import { colors, radius, spacing, typography } from "../theme";

interface Props {
  doLogin: (
    username: string,
    password: string,
  ) => Promise<{ access_token: string; refresh_token: string; driver_id: string }>;
  /** Estado real da conexão (LAN/nuvem/offline), vindo do store. */
  connectionMode?: "lan" | "cloud" | "offline" | "checking";
  /** Probe inicial ainda em andamento. */
  checking?: boolean;
  /** Revalidação em andamento com estado anterior conhecido. */
  reconnecting?: boolean;
  /** Base URL ativa (para exibir apenas o host, sem caminho). */
  baseUrl?: string | null;
  /** Refaz o probe do Home Server. */
  onRetryConnection?: () => void;
  /**
   * Vinculação por QR Code (D2). Sem este callback a tela não oferece o atalho.
   */
  doPairQr?: (payload: string) => Promise<void>;
}

export default function LoginScreen({
  doLogin,
  connectionMode = "checking",
  checking = true,
  reconnecting = false,
  baseUrl = null,
  onRetryConnection,
  doPairQr,
}: Props) {
  const insets = useSafeAreaInsets();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [fieldErrors, setFieldErrors] = useState<LoginFormErrors>({});
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [attempted, setAttempted] = useState(false);
  const [pairingOpen, setPairingOpen] = useState(false);

  const isChecking = connectionMode === "checking" || checking;
  const actualMode = connectionMode === "checking" ? "offline" : connectionMode;
  const display = useMemo(
    () => connectionDisplay(actualMode, isChecking, reconnecting, baseUrl),
    [actualMode, isChecking, reconnecting, baseUrl],
  );

  const submit = async () => {
    setAttempted(true);
    setError(null);
    const validation = validateLoginForm({ username, password });
    setFieldErrors(validation);
    if (hasLoginErrors(validation)) return;

    setLoading(true);
    try {
      await doLogin(username.trim(), password);
    } catch (err) {
      const message = err instanceof Error && err.message ? err.message : "";
      if (/senha incorreta|credenciais|usuário ou senha|invalid/i.test(message)) {
        setError("Usuário ou senha inválidos.");
      } else if (/rede|conex|inacess|timeout|timed out|network|home server/i.test(message)) {
        setError(
          "Não foi possível falar com o Home Server. Verifique o Wi-Fi do depósito ou toque em “Tentar novamente”.",
        );
      } else {
        setError(message || "Não foi possível entrar. Tente novamente.");
      }
    } finally {
      setLoading(false);
    }
  };

  const disabled =
    loading || username.trim().length === 0 || password.length === 0;

  return (
    <KeyboardAvoidingView
      style={styles.screen}
      behavior={Platform.OS === "ios" ? "padding" : undefined}
    >
      {/* Brilho decorativo da marca (não interfere no toque). */}
      <View pointerEvents="none" style={styles.glowTop} />
      <View pointerEvents="none" style={styles.glowBottom} />

      <ScrollView
        contentContainerStyle={[
          styles.scroll,
          {
            paddingTop: insets.top + spacing.xl,
            paddingBottom: insets.bottom + spacing.xxl,
          },
        ]}
        keyboardShouldPersistTaps="handled"
        showsVerticalScrollIndicator={false}
      >
        <View style={styles.topBar}>
          <Text style={styles.topBrand}>GasFlow</Text>
          <View style={styles.versionPill}>
            <Text style={styles.versionText}>v{APP_VERSION.versionName}</Text>
          </View>
        </View>

        <View style={styles.hero}>
          <View style={styles.markRing}>
            <View style={styles.markInner}>
              <Logo size={54} />
            </View>
          </View>
          <Text style={styles.eyebrow}>Driver Pro</Text>
          <Text style={styles.title}>Seu dia começa aqui.</Text>
          <Text style={styles.subtitle}>
            Rota, entregas e sincronização em um só lugar.
          </Text>
        </View>

        <Card style={styles.connectionCard}>
          <ConnectionPill display={display} onRetry={onRetryConnection} />
          <Text style={styles.connectionNote}>
            Conexão com o Home Server configurada automaticamente.
          </Text>
        </Card>

        {pairingOpen && doPairQr ? (
          <PairingScreen
            onSubmit={(payload) => doPairQr(payload)}
            onCancel={() => setPairingOpen(false)}
          />
        ) : (
          <Card style={styles.formCard}>
            <Text style={styles.formTitle}>Entrar na sua conta</Text>
            <Text style={styles.formSubtitle}>
              Use o usuário e a senha fornecidos pela sua base.
            </Text>

            <Input
              label="Usuário"
              placeholder="seu usuário"
              autoCapitalize="none"
              autoCorrect={false}
              autoComplete="username"
              textContentType="username"
              returnKeyType="next"
              value={username}
              onChangeText={(value) => {
                setUsername(value);
                if (attempted) {
                  setFieldErrors((prev) => ({ ...prev, username: undefined }));
                }
              }}
              error={fieldErrors.username}
            />

            <Input
              label="Senha"
              placeholder="sua senha"
              secureTextEntry
              autoCapitalize="none"
              autoCorrect={false}
              autoComplete="password"
              textContentType="password"
              returnKeyType="go"
              value={password}
              onChangeText={(value) => {
                setPassword(value);
                if (attempted) {
                  setFieldErrors((prev) => ({ ...prev, password: undefined }));
                }
              }}
              onSubmitEditing={() => void submit()}
              error={fieldErrors.password}
            />

            {error ? (
              <View
                style={styles.errorBox}
                accessibilityLiveRegion="polite"
                accessibilityRole="alert"
              >
                <Text style={styles.errorText}>{error}</Text>
              </View>
            ) : null}

            <Button
              title={loading ? "Entrando…" : "Entrar"}
              onPress={() => void submit()}
              loading={loading}
              disabled={disabled}
              accessibilityLabel="Entrar na Área do Entregador"
            />

            {doPairQr ? (
              <>
                <View style={styles.divider}>
                  <View style={styles.dividerLine} />
                  <Text style={styles.dividerText}>ou</Text>
                  <View style={styles.dividerLine} />
                </View>
                <Pressable
                  onPress={() => setPairingOpen(true)}
                  disabled={loading}
                  accessibilityRole="button"
                  accessibilityLabel="Vincular este aparelho com QR Code"
                  style={styles.qrLink}
                >
                  <Text style={styles.qrLinkText}>Vincular aparelho com QR Code</Text>
                </Pressable>
              </>
            ) : null}
          </Card>
        )}

        <Text style={styles.footer}>
          Sessão protegida pelo Keystore do Android
        </Text>
        <Text style={styles.footerHint}>
          GasFlow Driver PRO · {APP_VERSION.versionName} ({APP_VERSION.versionCode})
        </Text>
      </ScrollView>
    </KeyboardAvoidingView>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.background },
  glowTop: {
    position: "absolute",
    top: -140,
    left: -90,
    width: 300,
    height: 300,
    borderRadius: 150,
    backgroundColor: "rgba(255, 107, 26, 0.12)",
  },
  glowBottom: {
    position: "absolute",
    bottom: -160,
    right: -100,
    width: 320,
    height: 320,
    borderRadius: 160,
    backgroundColor: "rgba(255, 107, 26, 0.05)",
  },
  scroll: {
    flexGrow: 1,
    justifyContent: "center",
    paddingHorizontal: spacing.xl,
  },
  topBar: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    marginBottom: spacing.xxl,
  },
  topBrand: {
    color: colors.foreground,
    fontSize: typography.h3,
    fontWeight: "800",
    letterSpacing: -0.3,
  },
  versionPill: {
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: radius.full,
    paddingHorizontal: spacing.md,
    paddingVertical: 4,
    backgroundColor: colors.backgroundSecondary,
  },
  versionText: { color: colors.textSubtle, fontSize: typography.caption, fontWeight: "700" },
  hero: { alignItems: "center", marginBottom: spacing.xl },
  markRing: {
    width: 96,
    height: 96,
    borderRadius: 30,
    backgroundColor: "rgba(255, 107, 26, 0.10)",
    borderWidth: 1,
    borderColor: "rgba(255, 107, 26, 0.35)",
    alignItems: "center",
    justifyContent: "center",
    marginBottom: spacing.lg,
  },
  markInner: {
    width: 76,
    height: 76,
    borderRadius: 22,
    backgroundColor: colors.backgroundSecondary,
    alignItems: "center",
    justifyContent: "center",
  },
  eyebrow: {
    color: colors.brand,
    fontSize: typography.caption,
    fontWeight: "900",
    letterSpacing: 3,
    textTransform: "uppercase",
    marginBottom: spacing.sm,
  },
  title: {
    color: colors.foreground,
    fontSize: 30,
    fontWeight: "900",
    letterSpacing: -0.8,
    textAlign: "center",
  },
  subtitle: {
    color: colors.mutedForeground,
    fontSize: typography.bodySm,
    textAlign: "center",
    lineHeight: 20,
    marginTop: spacing.sm,
    maxWidth: 300,
  },
  connectionCard: {
    paddingVertical: spacing.md,
    paddingHorizontal: spacing.lg,
    marginBottom: spacing.lg,
    alignItems: "center",
  },
  connectionNote: {
    color: colors.textSubtle,
    fontSize: 11,
    textAlign: "center",
    marginTop: spacing.sm,
    letterSpacing: 0.2,
  },
  formCard: { padding: spacing.xl },
  formTitle: { color: colors.foreground, fontSize: typography.h2, fontWeight: "800", letterSpacing: -0.3 },
  formSubtitle: {
    color: colors.textSubtle,
    fontSize: typography.caption,
    lineHeight: 17,
    marginTop: spacing.xs,
    marginBottom: spacing.xl,
  },
  errorBox: {
    backgroundColor: colors.dangerSoft,
    borderRadius: radius.md,
    borderWidth: 1,
    borderColor: "rgba(255, 90, 95, 0.5)",
    paddingHorizontal: spacing.md,
    paddingVertical: spacing.sm,
    marginBottom: spacing.lg,
  },
  errorText: { color: colors.danger, fontSize: typography.label, lineHeight: 18, fontWeight: "600" },
  divider: {
    flexDirection: "row",
    alignItems: "center",
    gap: spacing.md,
    marginTop: spacing.lg,
    marginBottom: spacing.md,
  },
  dividerLine: { flex: 1, height: 1, backgroundColor: colors.hairline },
  dividerText: { color: colors.textSubtle, fontSize: 11, fontWeight: "700", letterSpacing: 1 },
  qrLink: { alignItems: "center", paddingVertical: spacing.sm, minHeight: 44, justifyContent: "center" },
  qrLinkText: { color: colors.mutedForeground, fontSize: typography.label, fontWeight: "700" },
  footer: {
    color: colors.textSubtle,
    fontSize: 11,
    textAlign: "center",
    marginTop: spacing.xl,
    letterSpacing: 0.3,
  },
  footerHint: {
    color: colors.surfaceMuted,
    fontSize: 10,
    textAlign: "center",
    marginTop: spacing.xs,
    letterSpacing: 0.4,
  },
});
