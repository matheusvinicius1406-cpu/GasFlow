/**
 * LoginScreen — Área do Entregador.
 *
 * O visual foi reorganizado, mas a autenticação NÃO mudou: os mesmos props
 * (`doLogin`, `onLogin`, `initialServerUrl`) e o mesmo fluxo de
 * `must_change_password` continuam vindo de `containers/wired.tsx`.
 *
 * O endereço do servidor continua configurável e persistido no Keychain; ele
 * só deixou de ocupar o destaque principal (painel expansível).
 */

import React, { useMemo, useState } from "react";
import {
  ActivityIndicator,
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
import Input from "../components/ui/Input";
import Logo from "../components/ui/Logo";
import PairingScreen from "./PairingScreen";
import { APP_VERSION } from "../generated/version.ts";
import {
  connectionLabel,
  hasLoginErrors,
  serverHostname,
  validateLoginForm,
  type LoginFormErrors,
} from "../logic/loginValidation.ts";
import { colors, radius, spacing, typography } from "../theme";

interface Props {
  onLogin: (tokens: { access_token: string; refresh_token: string; driver_id: string }) => void;
  doLogin: (
    username: string,
    password: string,
    serverUrl: string,
  ) => Promise<{ access_token: string; refresh_token: string; driver_id: string }>;
  initialServerUrl?: string;
  /** Estado real da conexão (LAN/nuvem/offline), vindo do store. */
  connectionMode?: "lan" | "cloud" | "offline" | "checking";
  /**
   * Vinculação por QR Code (D2). Sem este callback a tela não oferece o atalho —
   * mantém a tela de login utilizável em ambientes sem backend de desafios.
   */
  doPairQr?: (payload: string, serverUrl: string) => Promise<void>;
}

const CONNECTION_TONE: Record<string, { fg: string; bg: string }> = {
  lan: { fg: colors.success, bg: colors.successSoft },
  cloud: { fg: colors.info, bg: colors.infoSoft },
  offline: { fg: colors.warning, bg: colors.warningSoft },
  checking: { fg: colors.mutedForeground, bg: colors.surfaceMuted },
};

export default function LoginScreen({
  onLogin,
  doLogin,
  initialServerUrl,
  connectionMode = "checking",
  doPairQr,
}: Props) {
  const insets = useSafeAreaInsets();
  const [server, setServer] = useState(initialServerUrl ?? "");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [serverOpen, setServerOpen] = useState(!(initialServerUrl ?? "").trim());
  const [fieldErrors, setFieldErrors] = useState<LoginFormErrors>({});
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [attempted, setAttempted] = useState(false);
  const [pairingOpen, setPairingOpen] = useState(false);

  const mode = connectionMode in CONNECTION_TONE ? connectionMode : "checking";
  const tone = CONNECTION_TONE[mode];
  const modeLabel = connectionLabel(mode);

  const serverSummary = useMemo(() => {
    const value = server.trim();
    if (!value) return "Não configurado";
    // Sem `new URL`: no React Native `URL.host` não existe (lança).
    return serverHostname(value) ?? value;
  }, [server]);

  const submit = async () => {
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
          { paddingTop: insets.top + spacing.xxl, paddingBottom: insets.bottom + spacing.xl },
        ]}
        keyboardShouldPersistTaps="handled"
        showsVerticalScrollIndicator={false}
      >
        <View style={styles.brand}>
          <View style={styles.brandBadge}>
            <Logo size={52} />
          </View>
          <Text style={styles.wordmark}>GasFlow</Text>
          <Text style={styles.role}>Área do Entregador</Text>
          <View style={[styles.statusChip, { backgroundColor: tone.bg, borderColor: tone.fg }]}>
            <View style={[styles.statusDot, { backgroundColor: tone.fg }]} />
            <Text style={[styles.statusText, { color: tone.fg }]}>{modeLabel}</Text>
          </View>
        </View>

        <Text style={styles.welcome}>Bem-vindo de volta. Entre para ver sua rota do dia.</Text>

        {pairingOpen && doPairQr ? (
          <PairingScreen
            onSubmit={(payload) => {
              if (!doPairQr) return Promise.resolve();
              return doPairQr(payload, server.trim());
            }}
            onCancel={() => setPairingOpen(false)}
          />
        ) : (
        <Card style={styles.card}>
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
            <Button
              title="Vincular este aparelho com QR Code"
              variant="ghost"
              onPress={() => setPairingOpen(true)}
              disabled={loading}
              accessibilityLabel="Vincular este aparelho com QR Code"
            />
          ) : null}

          {/* Servidor: configurável, mas fora do caminho principal. */}
          <Pressable
            onPress={() => setServerOpen((open) => !open)}
            style={styles.serverToggle}
            accessibilityRole="button"
            accessibilityState={{ expanded: serverOpen }}
            accessibilityLabel="Configurar servidor"
          >
            <View style={styles.serverToggleText}>
              <Text style={styles.serverLabel}>Servidor</Text>
              <Text style={styles.serverValue} numberOfLines={1}>
                {serverSummary}
              </Text>
            </View>
            <Text style={styles.serverAction}>{serverOpen ? "Ocultar" : "Alterar"}</Text>
          </Pressable>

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
                  if (attempted) {
                    setFieldErrors((prev) => ({ ...prev, server: undefined }));
                  }
                }}
                error={fieldErrors.server}
              />
            </View>
          ) : null}
        </Card>
        )}

        {loading ? (
          <View style={styles.loadingRow}>
            <ActivityIndicator size="small" color={colors.brand} />
            <Text style={styles.loadingText}>Conectando ao servidor…</Text>
          </View>
        ) : null}

        <Text style={styles.footer}>
          GasFlow · v{APP_VERSION.versionName}
        </Text>
        <Text style={styles.footerHint}>
          Sessão e servidor protegidos pelo Keystore do Android.
        </Text>
      </ScrollView>
    </KeyboardAvoidingView>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.background },
  glowTop: {
    position: "absolute",
    top: -120,
    left: -80,
    width: 260,
    height: 260,
    borderRadius: 130,
    backgroundColor: "rgba(249, 115, 22, 0.10)",
  },
  glowBottom: {
    position: "absolute",
    bottom: -140,
    right: -90,
    width: 300,
    height: 300,
    borderRadius: 150,
    backgroundColor: "rgba(249, 115, 22, 0.06)",
  },
  scroll: {
    flexGrow: 1,
    justifyContent: "center",
    paddingHorizontal: spacing.xl,
  },
  brand: { alignItems: "center", marginBottom: spacing.lg },
  brandBadge: {
    width: 84,
    height: 84,
    borderRadius: 24,
    backgroundColor: colors.backgroundSecondary,
    borderWidth: 1,
    borderColor: colors.border,
    alignItems: "center",
    justifyContent: "center",
    marginBottom: spacing.md,
  },
  wordmark: {
    color: colors.foreground,
    fontSize: typography.display,
    fontWeight: "800",
    letterSpacing: -0.6,
  },
  role: {
    color: colors.brand,
    fontSize: typography.label,
    fontWeight: "700",
    letterSpacing: 1.6,
    textTransform: "uppercase",
    marginTop: spacing.xs,
  },
  statusChip: {
    flexDirection: "row",
    alignItems: "center",
    gap: spacing.xs,
    borderWidth: 1,
    borderRadius: radius.full,
    paddingHorizontal: spacing.md,
    paddingVertical: 4,
    marginTop: spacing.md,
  },
  statusDot: { width: 7, height: 7, borderRadius: 4 },
  statusText: { fontSize: typography.caption, fontWeight: "700" },
  welcome: {
    color: colors.mutedForeground,
    fontSize: typography.bodySm,
    textAlign: "center",
    lineHeight: 20,
    marginBottom: spacing.lg,
  },
  card: { padding: spacing.xl },
  errorBox: {
    backgroundColor: colors.dangerSoft,
    borderRadius: radius.md,
    borderWidth: 1,
    borderColor: colors.danger,
    paddingHorizontal: spacing.md,
    paddingVertical: spacing.sm,
    marginBottom: spacing.lg,
  },
  errorText: { color: colors.danger, fontSize: typography.label, lineHeight: 18 },
  serverToggle: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    marginTop: spacing.lg,
    paddingTop: spacing.md,
    borderTopWidth: 1,
    borderTopColor: colors.border,
    minHeight: 44,
  },
  serverToggleText: { flex: 1, paddingRight: spacing.md },
  serverLabel: { color: colors.mutedForeground, fontSize: typography.caption, fontWeight: "700" },
  serverValue: {
    color: colors.foreground,
    fontSize: typography.label,
    marginTop: 2,
  },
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
  footer: {
    color: colors.mutedForeground,
    fontSize: typography.caption,
    textAlign: "center",
    marginTop: spacing.xl,
    letterSpacing: 0.3,
  },
  footerHint: {
    color: colors.surfaceMuted,
    fontSize: typography.caption,
    textAlign: "center",
    marginTop: spacing.xs,
  },
});
