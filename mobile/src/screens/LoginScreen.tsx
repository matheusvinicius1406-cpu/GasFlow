/**
 * LoginScreen — Área do Entregador (Liquid Glass).
 *
 * A autenticação NÃO mudou: mesmos props (`doLogin`, `onLogin`,
 * `initialServerUrl`) e mesmo fluxo de `must_change_password` vindos de
 * `containers/wired.tsx`. O que mudou é a apresentação: card de vidro, marca
 * com presença, indicador de conexão real e adaptação ao teclado/largura.
 *
 * Regras que continuam valendo:
 * - nenhum login simulado: quem valida é o backend;
 * - erro nunca expõe detalhe interno (senha/token/URL de serviço);
 * - envio duplicado bloqueado enquanto a requisição está em voo.
 */

import React, { useMemo, useState } from "react";
import {
  ActivityIndicator,
  KeyboardAvoidingView,
  Platform,
  ScrollView,
  StyleSheet,
  Text,
  View,
} from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import Button from "../components/ui/Button";
import GlassCard from "../components/ui/GlassCard";
import Glyph from "../components/ui/Glyph";
import Input from "../components/ui/Input";
import Logo from "../components/ui/Logo";
import ConnectionIndicator, {
  type ConnectionMode,
} from "../components/ui/ConnectionIndicator";
import PressableScale from "../components/ui/PressableScale";
import PairingScreen from "./PairingScreen";
import { APP_VERSION } from "../generated/version.ts";
import { useResponsive } from "../hooks/useResponsive";
import {
  hasLoginErrors,
  serverHostname,
  validateLoginForm,
  type LoginFormErrors,
} from "../logic/loginValidation.ts";
import { colors, glass, radius, spacing, typography } from "../theme";

interface Props {
  onLogin: (tokens: { access_token: string; refresh_token: string; driver_id: string }) => void;
  doLogin: (
    username: string,
    password: string,
    serverUrl: string,
  ) => Promise<{ access_token: string; refresh_token: string; driver_id: string }>;
  initialServerUrl?: string;
  /** Estado real da conexão (LAN/nuvem/offline), vindo do store. */
  connectionMode?: ConnectionMode;
  /**
   * Vinculação por QR Code (D2). Sem este callback a tela não oferece o atalho —
   * mantém a tela de login utilizável em ambientes sem backend de desafios.
   */
  doPairQr?: (payload: string, serverUrl: string) => Promise<void>;
}

export default function LoginScreen({
  onLogin,
  doLogin,
  initialServerUrl,
  connectionMode = "checking",
  doPairQr,
}: Props) {
  const insets = useSafeAreaInsets();
  const responsive = useResponsive();

  const [server, setServer] = useState(initialServerUrl ?? "");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [serverOpen, setServerOpen] = useState(!(initialServerUrl ?? "").trim());
  const [fieldErrors, setFieldErrors] = useState<LoginFormErrors>({});
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [attempted, setAttempted] = useState(false);
  const [pairingOpen, setPairingOpen] = useState(false);

  const serverSummary = useMemo(() => {
    const value = server.trim();
    if (!value) return "Não configurado";
    // Sem `new URL`: no React Native `URL.host` não existe (lança).
    return serverHostname(value) ?? value;
  }, [server]);

  const submit = async () => {
    if (loading) return; // impede envio duplicado (toque duplo/Enter repetido)
    setAttempted(true);
    setError(null);
    const validation = validateLoginForm({ server, username, password });
    setFieldErrors(validation);
    if (hasLoginErrors(validation)) return;

    setLoading(true);
    try {
      const tokens = await doLogin(username.trim(), password, server.trim());
      onLogin(tokens);
    } catch (err) {
      const message = err instanceof Error && err.message ? err.message : "";
      if (/senha incorreta|credenciais|usuário ou senha|invalid/i.test(message)) {
        setError("Usuário ou senha inválidos.");
      } else if (/rede|conex|servidor inacess|timeout|timed out|network/i.test(message)) {
        setError(
          "Não foi possível falar com o servidor. Confira o endereço, o Wi-Fi e se o Home Server está ligado.",
        );
      } else {
        setError(message || "Não foi possível entrar. Tente novamente.");
      }
    } finally {
      setLoading(false);
    }
  };

  const disabled =
    loading ||
    username.trim().length === 0 ||
    password.length === 0 ||
    server.trim().length === 0;

  const cardWidth = responsive.isTablet ? 460 : undefined;

  return (
    <KeyboardAvoidingView
      style={styles.screen}
      behavior={Platform.OS === "ios" ? "padding" : undefined}
    >
      <View pointerEvents="none" style={[styles.glow, styles.glowTop]} />
      <View pointerEvents="none" style={[styles.glow, styles.glowBottom]} />
      <View pointerEvents="none" style={styles.gridLine} />

      <ScrollView
        contentContainerStyle={[
          styles.scroll,
          {
            paddingTop: insets.top + spacing.xxl,
            paddingBottom: insets.bottom + spacing.xxl,
            paddingHorizontal: responsive.gutter,
          },
        ]}
        keyboardShouldPersistTaps="handled"
        showsVerticalScrollIndicator={false}
      >
        <View style={[styles.column, cardWidth ? { maxWidth: cardWidth } : null]}>
          <View style={styles.brand}>
            <View style={styles.brandBadge}>
              <Logo size={46} />
            </View>
            <Text style={styles.wordmark} allowFontScaling maxFontSizeMultiplier={1.2}>
              GasFlow
            </Text>
            <View style={styles.proRow}>
              <View style={styles.proLine} />
              <Text style={styles.proText}>DRIVER PRO</Text>
              <View style={styles.proLine} />
            </View>
            <Text style={styles.tagline}>Sua rota, organizada e sob controle.</Text>
            <View style={styles.connectionRow}>
              <ConnectionIndicator mode={connectionMode} small />
            </View>
          </View>

          {pairingOpen && doPairQr ? (
            <PairingScreen
              onSubmit={(payload) => {
                if (!doPairQr) return Promise.resolve();
                return doPairQr(payload, server.trim());
              }}
              onCancel={() => setPairingOpen(false)}
            />
          ) : (
            <GlassCard strong style={styles.card}>
              <View style={styles.cardHeader}>
                <Text style={styles.cardTitle}>Entrar</Text>
                <Text style={styles.cardSubtitle}>Acesse com o usuário da operação</Text>
              </View>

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
                  if (attempted) setFieldErrors((prev) => ({ ...prev, username: undefined }));
                }}
                error={fieldErrors.username}
                leading={<Glyph name="profile" size={17} color={colors.mutedForeground} />}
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
                  if (attempted) setFieldErrors((prev) => ({ ...prev, password: undefined }));
                }}
                onSubmitEditing={() => void submit()}
                error={fieldErrors.password}
              />

              {error ? (
                <View style={styles.errorBox} accessibilityRole="alert" accessibilityLiveRegion="polite">
                  <Glyph name="alert" size={15} color={colors.danger} />
                  <Text style={styles.errorText}>{error}</Text>
                </View>
              ) : null}

              <Button
                title={loading ? "Entrando…" : "Entrar"}
                onPress={() => void submit()}
                loading={loading}
                disabled={disabled}
                accessibilityLabel="Entrar na Área do Entregador"
                testID="login-submit"
              />

              {doPairQr ? (
                <View style={styles.secondaryAction}>
                  <Button
                    title="Vincular este aparelho com QR Code"
                    variant="ghost"
                    onPress={() => setPairingOpen(true)}
                    disabled={loading}
                    accessibilityLabel="Vincular este aparelho com QR Code"
                  />
                </View>
              ) : null}

              <PressableScale
                onPress={() => setServerOpen((open) => !open)}
                style={styles.serverToggle}
                accessibilityLabel="Configurar servidor"
                accessibilityState={{ expanded: serverOpen }}
                testID="login-server-toggle"
              >
                <View style={styles.serverIcon}>
                  <Glyph name="signal" size={15} color={colors.brand} />
                </View>
                <View style={styles.serverToggleText}>
                  <Text style={styles.serverLabel}>Servidor</Text>
                  <Text style={styles.serverValue} numberOfLines={1}>
                    {serverSummary}
                  </Text>
                </View>
                <Text style={styles.serverAction}>{serverOpen ? "Ocultar" : "Alterar"}</Text>
              </PressableScale>

              {serverOpen ? (
                <View style={styles.serverPanel}>
                  <Input
                    label="Endereço do Home Server"
                    placeholder="http://IP_DO_SERVIDOR"
                    hint="Porta 80, sem :8000. Emulador: http://10.0.2.2:8000. HTTPS também é aceito."
                    keyboardType="url"
                    autoCapitalize="none"
                    autoCorrect={false}
                    value={server}
                    onChangeText={(value) => {
                      setServer(value);
                      if (attempted) setFieldErrors((prev) => ({ ...prev, server: undefined }));
                    }}
                    error={fieldErrors.server}
                  />
                </View>
              ) : null}
            </GlassCard>
          )}

          {loading ? (
            <View style={styles.loadingRow}>
              <ActivityIndicator size="small" color={colors.brand} />
              <Text style={styles.loadingText}>Conectando ao servidor…</Text>
            </View>
          ) : null}

          <View style={styles.footer}>
            <Text style={styles.footerText}>GasFlow Driver PRO · v{APP_VERSION.versionName}</Text>
            <Text style={styles.footerHint}>Sessão e servidor protegidos pelo Keystore do Android.</Text>
          </View>
        </View>
      </ScrollView>
    </KeyboardAvoidingView>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.background },
  glow: { position: "absolute", borderRadius: 999 },
  glowTop: {
    top: -140,
    left: -90,
    width: 300,
    height: 300,
    backgroundColor: "rgba(249, 115, 22, 0.12)",
  },
  glowBottom: {
    bottom: -160,
    right: -110,
    width: 340,
    height: 340,
    backgroundColor: "rgba(96, 165, 250, 0.07)",
  },
  gridLine: {
    position: "absolute",
    top: 0,
    bottom: 0,
    left: "50%",
    width: StyleSheet.hairlineWidth,
    backgroundColor: "rgba(255,255,255,0.03)",
  },
  scroll: { flexGrow: 1, justifyContent: "center", alignItems: "center" },
  column: { width: "100%", maxWidth: 460, alignSelf: "center" },
  brand: { alignItems: "center", marginBottom: spacing.xl },
  brandBadge: {
    width: 82,
    height: 82,
    borderRadius: radius.xxl,
    backgroundColor: glass.surface,
    borderWidth: 1,
    borderColor: "rgba(249, 115, 22, 0.35)",
    alignItems: "center",
    justifyContent: "center",
    marginBottom: spacing.md,
  },
  wordmark: {
    color: colors.foreground,
    fontSize: typography.display,
    fontWeight: "800",
    letterSpacing: -0.8,
  },
  proRow: { flexDirection: "row", alignItems: "center", gap: spacing.sm, marginTop: spacing.xs },
  proLine: { width: 22, height: StyleSheet.hairlineWidth, backgroundColor: "rgba(249,115,22,0.6)" },
  proText: { color: colors.brand, fontSize: typography.micro, fontWeight: "800", letterSpacing: 2.4 },
  tagline: {
    color: colors.mutedForeground,
    fontSize: typography.bodySm,
    textAlign: "center",
    marginTop: spacing.sm,
    lineHeight: 20,
    paddingHorizontal: spacing.lg,
  },
  connectionRow: { marginTop: spacing.md },
  card: { padding: spacing.xl },
  cardHeader: { marginBottom: spacing.lg },
  cardTitle: { color: colors.foreground, fontSize: typography.h2, fontWeight: "800" },
  cardSubtitle: { color: colors.mutedForeground, fontSize: typography.caption, marginTop: 2 },
  errorBox: {
    flexDirection: "row",
    alignItems: "flex-start",
    gap: spacing.sm,
    backgroundColor: colors.dangerSoft,
    borderRadius: radius.md,
    borderWidth: 1,
    borderColor: "rgba(248, 113, 113, 0.35)",
    paddingHorizontal: spacing.md,
    paddingVertical: spacing.sm + 2,
    marginBottom: spacing.lg,
  },
  errorText: { flex: 1, color: colors.danger, fontSize: typography.label, lineHeight: 18 },
  secondaryAction: { marginTop: spacing.sm },
  serverToggle: {
    flexDirection: "row",
    alignItems: "center",
    gap: spacing.sm,
    marginTop: spacing.lg,
    paddingTop: spacing.md,
    borderTopWidth: 1,
    borderTopColor: glass.border,
    minHeight: 48,
  },
  serverIcon: {
    width: 32,
    height: 32,
    borderRadius: radius.sm,
    backgroundColor: colors.brandSoft,
    alignItems: "center",
    justifyContent: "center",
  },
  serverToggleText: { flex: 1 },
  serverLabel: {
    color: colors.mutedForeground,
    fontSize: typography.micro,
    fontWeight: "800",
    letterSpacing: 0.8,
    textTransform: "uppercase",
  },
  serverValue: { color: colors.foreground, fontSize: typography.label, marginTop: 2 },
  serverAction: { color: colors.brand, fontSize: typography.label, fontWeight: "700" },
  serverPanel: { marginTop: spacing.md },
  loadingRow: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    gap: spacing.sm,
    marginTop: spacing.lg,
  },
  loadingText: { color: colors.mutedForeground, fontSize: typography.label },
  footer: { alignItems: "center", marginTop: spacing.xxl, gap: 2 },
  footerText: { color: colors.mutedForeground, fontSize: typography.caption, letterSpacing: 0.3 },
  footerHint: { color: "rgba(162,171,187,0.6)", fontSize: typography.micro, textAlign: "center" },
});
