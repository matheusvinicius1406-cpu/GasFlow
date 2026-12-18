/**
 * LoginScreen — Área do Entregador.
 *
 * Identidade preservada: marca GasFlow, selo DRIVER PRO, formulário em card,
 * estado real de conexão com o Home Server e acesso opcional por QR Code.
 *
 * Regras de produto:
 *  - NÃO existe campo de servidor: o app resolve o Home Server sozinho.
 *  - O estado da conexão é real (vem do probe), nunca presumido.
 *  - Falha de conexão tem recuperação explícita ("Tentar novamente").
 *  - Autenticação é a mesma de sempre: `doLogin` → /auth/login.
 *  - O botão só bloqueia durante o envio; campos vazios mostram a validação
 *    ao toque em "Entrar" (nunca um botão desabilitado sem explicação).
 */

import React, { useMemo, useRef, useState } from "react";
import {
  KeyboardAvoidingView,
  Platform,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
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
import PairingScreen from "./PairingScreen";
import { APP_VERSION } from "../generated/version.ts";
import { useResponsive } from "../hooks/useResponsive";
import { endpointHost } from "../logic/endpoints";
import {
  hasLoginErrors,
  validateLoginForm,
  type LoginFormErrors,
} from "../logic/loginValidation.ts";
import { colors, fonts, radius, spacing, typography } from "../theme";

interface Props {
  onLogin: (tokens: { access_token: string; refresh_token: string; driver_id: string }) => void;
  doLogin: (
    username: string,
    password: string,
  ) => Promise<{ access_token: string; refresh_token: string; driver_id: string }>;
  /** Estado real da conexão (LAN/nuvem/offline), vindo do store. */
  connectionMode?: ConnectionMode;
  /** Probe inicial ainda em andamento. */
  checking?: boolean;
  /** Revalidação em andamento com estado anterior conhecido. */
  reconnecting?: boolean;
  /** Base URL ativa (para exibir apenas o host, sem caminho). */
  baseUrl?: string | null;
  /** Refaz o probe do Home Server. */
  onRetryConnection?: () => void;
  /**
   * Vinculação por QR Code (D2). Sem este callback a tela não oferece o atalho —
   * mantém a tela de login utilizável em ambientes sem backend de desafios.
   */
  doPairQr?: (payload: string) => Promise<void>;
}

export default function LoginScreen({
  onLogin,
  doLogin,
  connectionMode = "checking",
  checking = true,
  reconnecting = false,
  baseUrl = null,
  onRetryConnection,
  doPairQr,
}: Props) {
  const insets = useSafeAreaInsets();
  const responsive = useResponsive();
  const passwordRef = useRef<TextInput>(null);

  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [fieldErrors, setFieldErrors] = useState<LoginFormErrors>({});
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [attempted, setAttempted] = useState(false);
  const [pairingOpen, setPairingOpen] = useState(false);

  const isChecking = connectionMode === "checking" || checking;
  const actualMode = connectionMode === "checking" ? "offline" : connectionMode;
  const connectionHint = useMemo(() => {
    if (isChecking) return "Verificando disponibilidade do Home Server…";
    if (reconnecting) return "Tentando restabelecer o canal com o servidor.";
    if (actualMode === "offline") {
      return "As ações ficam salvas e sincronizam quando o servidor voltar.";
    }
    return endpointHost(baseUrl) || "Home Server";
  }, [isChecking, reconnecting, actualMode, baseUrl]);

  const submit = async () => {
    if (loading) return; // impede envio duplicado (toque duplo/Enter repetido)
    setAttempted(true);
    setError(null);
    const validation = validateLoginForm({ username, password });
    setFieldErrors(validation);
    if (hasLoginErrors(validation)) return;

    setLoading(true);
    try {
      const tokens = await doLogin(username.trim(), password);
      onLogin(tokens);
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

  const cardWidth = responsive.isTablet ? 460 : undefined;

  return (
    <KeyboardAvoidingView
      style={styles.screen}
      behavior={Platform.OS === "ios" ? "padding" : undefined}
    >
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
              <Logo size={44} />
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
              <ConnectionIndicator
                mode={isChecking ? "checking" : actualMode}
                small
                reconnecting={reconnecting}
                hint={connectionHint}
                onRetry={onRetryConnection}
              />
            </View>
          </View>

          {pairingOpen && doPairQr ? (
            <PairingScreen
              onSubmit={(payload) => {
                if (!doPairQr) return Promise.resolve();
                return doPairQr(payload);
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
                onSubmitEditing={() => passwordRef.current?.focus()}
                onChangeText={(value) => {
                  setUsername(value);
                  if (error) setError(null);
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
                inputRef={passwordRef}
                value={password}
                onChangeText={(value) => {
                  setPassword(value);
                  if (error) setError(null);
                  if (attempted) setFieldErrors((prev) => ({ ...prev, password: undefined }));
                }}
                onSubmitEditing={() => void submit()}
                error={fieldErrors.password}
                leading={<Glyph name="lock" size={17} color={colors.mutedForeground} />}
              />

              {error ? (
                <View style={styles.errorBox} accessibilityRole="alert" accessibilityLiveRegion="polite">
                  <Glyph name="alert" size={16} color={colors.danger} />
                  <Text style={styles.errorText}>{error}</Text>
                </View>
              ) : null}

              <Button
                title="Entrar"
                onPress={() => void submit()}
                loading={loading}
                disabled={loading}
                accessibilityLabel="Entrar na Área do Entregador"
                testID="login-submit"
              />

              {doPairQr ? (
                <View style={styles.secondaryAction}>
                  <Button
                    title="Vincular este aparelho com QR Code"
                    variant="ghost"
                    size="sm"
                    onPress={() => setPairingOpen(true)}
                    disabled={loading}
                    accessibilityLabel="Vincular este aparelho com QR Code"
                  />
                </View>
              ) : null}
            </GlassCard>
          )}

          <View style={styles.footer}>
            <Text style={styles.footerText}>GasFlow Driver PRO · v{APP_VERSION.versionName}</Text>
            <Text style={styles.footerHint}>
              Conexão configurada automaticamente · sessão protegida pelo Keystore do Android
            </Text>
          </View>
        </View>
      </ScrollView>
    </KeyboardAvoidingView>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.background },
  scroll: { flexGrow: 1, justifyContent: "center", alignItems: "center" },
  column: { width: "100%", maxWidth: 460, alignSelf: "center" },
  brand: { alignItems: "center", marginBottom: spacing.xl },
  brandBadge: {
    width: 72,
    height: 72,
    borderRadius: radius.xl,
    backgroundColor: colors.surfaceCard,
    borderWidth: 1,
    borderColor: colors.brandBorder,
    alignItems: "center",
    justifyContent: "center",
    marginBottom: spacing.md,
  },
  wordmark: {
    fontFamily: fonts.display,
    color: colors.foreground,
    fontSize: 30,
    fontWeight: "800",
    letterSpacing: -0.8,
  },
  proRow: { flexDirection: "row", alignItems: "center", gap: spacing.sm, marginTop: spacing.xs },
  proLine: { width: 22, height: StyleSheet.hairlineWidth, backgroundColor: colors.brandBorder },
  proText: {
    color: colors.brand,
    fontSize: typography.micro,
    fontWeight: "800",
    letterSpacing: 2.2,
  },
  tagline: {
    color: colors.mutedForeground,
    fontSize: typography.bodySm,
    textAlign: "center",
    marginTop: spacing.sm,
    lineHeight: 20,
    paddingHorizontal: spacing.lg,
  },
  connectionRow: { marginTop: spacing.md, alignItems: "center" },
  card: { padding: spacing.xl },
  cardHeader: { marginBottom: spacing.lg },
  cardTitle: {
    fontFamily: fonts.display,
    color: colors.foreground,
    fontSize: typography.h2,
    fontWeight: "800",
  },
  cardSubtitle: { color: colors.mutedForeground, fontSize: typography.label, marginTop: 3 },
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
  secondaryAction: { marginTop: spacing.sm, alignItems: "center" },
  footer: { alignItems: "center", marginTop: spacing.xxl, gap: 3 },
  footerText: { color: colors.mutedForeground, fontSize: typography.caption },
  footerHint: {
    color: colors.faint,
    fontSize: typography.micro,
    textAlign: "center",
    paddingHorizontal: spacing.lg,
    lineHeight: 16,
  },
});
