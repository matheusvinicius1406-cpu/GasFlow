/**
 * UpdateScreen — atualização de APK não bloqueante.
 *
 * A checagem acontece em segundo plano (`useAppUpdate`). Esta tela só aparece
 * quando existe atualização de verdade; durante "verificando" ela não cobre o
 * app. Atualização opcional pode ser adiada; obrigatória não desaparece.
 *
 * O download, a validação de SHA-256 e a instalação são feitos pelo módulo
 * nativo (PackageInstaller). O Android sempre pede confirmação do usuário.
 */

import React from "react";
import {
  ActivityIndicator,
  Modal,
  StyleSheet,
  Text,
  TouchableOpacity,
  View,
} from "react-native";

import Logo from "../components/ui/Logo";
import { colors, fonts, radius, shadows, spacing, typography } from "../theme";
import { formatBytes } from "../logic/updateManifest.ts";
import { useAppUpdate } from "../updater/useAppUpdate";

export default function UpdateScreen() {
  const { state, checkNow, start, cancel, retry, dismiss, openSettings, resumeInstall } =
    useAppUpdate();

  if (state.phase === "idle" || state.phase === "checking") {
    return null;
  }

  if (state.phase === "check_failed" || !state.manifest) {
    return (
      <Modal
        transparent
        visible
        animationType="fade"
        onRequestClose={() => void dismiss()}
        statusBarTranslucent
      >
        <View style={styles.overlay}>
          <View style={styles.card} accessibilityViewIsModal>
            <View style={styles.centerBlock}>
              <Text style={styles.title} accessibilityRole="header">
                Não foi possível verificar
              </Text>
              <Text style={styles.bodyText}>
                {state.error ??
                  "Não foi possível verificar atualizações agora. Tente novamente mais tarde."}
              </Text>
              <TouchableOpacity
                style={styles.primaryButton}
                onPress={() => void checkNow()}
                accessibilityRole="button"
              >
                <Text style={styles.primaryButtonText}>Tentar novamente</Text>
              </TouchableOpacity>
              <TouchableOpacity
                style={styles.secondaryButton}
                onPress={() => void dismiss()}
                accessibilityRole="button"
              >
                <Text style={styles.secondaryButtonText}>Fechar</Text>
              </TouchableOpacity>
            </View>
          </View>
        </View>
      </Modal>
    );
  }

  const manifest = state.manifest;
  const percent = state.progress >= 0 ? Math.round(state.progress * 100) : null;
  const width = `${percent ?? 0}%` as `${number}%`;
  const dismissible =
    state.phase === "done" ||
    (!state.required &&
      state.phase !== "downloading" &&
      state.phase !== "verifying" &&
      state.phase !== "preparing");

  const close = () => {
    if (dismissible) void dismiss();
  };

  return (
    <Modal
      transparent
      visible
      animationType="fade"
      onRequestClose={close}
      statusBarTranslucent
    >
      <View style={styles.overlay}>
        <View style={styles.card} accessibilityViewIsModal>
          <View style={styles.header}>
            <View style={styles.updateIcon}>
              <Logo size={34} />
            </View>
            <Text style={styles.title} accessibilityRole="header">
              Atualização disponível
            </Text>
            <Text style={styles.version}>
              v{state.currentVersion} → v{manifest.version_name}
            </Text>
          </View>

          {state.required ? (
            <View style={styles.requiredBadge}>
              <Text style={styles.requiredText}>Atualização obrigatória</Text>
            </View>
          ) : (
            <View style={styles.optionalBadge}>
              <Text style={styles.optionalText}>Atualização opcional</Text>
            </View>
          )}

          {state.lastCheckedAt ? (
            <Text style={styles.lastChecked}>
              Última verificação: {new Date(state.lastCheckedAt).toLocaleString("pt-BR")}
            </Text>
          ) : null}

          {state.phase === "available" || state.phase === "error" ? (
            <View style={styles.changelogContainer}>
              <Text style={styles.changelogLabel}>Novidades</Text>
              {manifest.changelog.map((item, index) => (
                <Text key={`${index}-${item}`} style={styles.changelogItem}>
                  • {item}
                </Text>
              ))}
            </View>
          ) : null}

          {state.phase === "available" ? (
            <>
              <Text style={styles.meta}>
                {state.sizeLabel} · publicada em {manifest.release_date}
              </Text>
              <View style={styles.actions}>
                <TouchableOpacity
                  style={styles.primaryButton}
                  onPress={() => void start()}
                  accessibilityRole="button"
                  accessibilityLabel="Baixar e instalar atualização"
                >
                  <Text style={styles.primaryButtonText}>Baixar e instalar</Text>
                </TouchableOpacity>
                {!state.required ? (
                  <TouchableOpacity
                    style={styles.secondaryButton}
                    onPress={() => void dismiss()}
                    accessibilityRole="button"
                  >
                    <Text style={styles.secondaryButtonText}>Depois</Text>
                  </TouchableOpacity>
                ) : null}
                <TouchableOpacity
                  style={styles.secondaryButton}
                  onPress={() => void checkNow()}
                  accessibilityRole="button"
                >
                  <Text style={styles.secondaryButtonText}>Verificar novamente</Text>
                </TouchableOpacity>
              </View>
            </>
          ) : null}

          {state.phase === "downloading" ? (
            <View style={styles.progressBlock}>
              <View
                style={styles.progressTrack}
                accessibilityRole="progressbar"
                accessibilityLabel="Progresso do download da atualização"
                accessibilityValue={
                  percent !== null
                    ? { min: 0, max: 100, now: percent, text: `${percent}%` }
                    : undefined
                }
              >
                <View style={[styles.progressFill, { width }]} />
              </View>
              <Text style={styles.progressText} accessibilityLiveRegion="polite">
                {percent !== null
                  ? `Baixando… ${percent}%`
                  : `Baixando… ${formatBytes(state.bytesWritten)}`}
              </Text>
              <Text style={styles.progressSubtext}>
                {formatBytes(state.bytesWritten)} de {formatBytes(state.bytesTotal)}
              </Text>
              {/* Cancelar é sempre seguro: o download pode ser refeito. Numa
                  atualização obrigatória o modal continua, mas o usuário não
                  fica preso a uma conexão travada. */}
              <TouchableOpacity
                style={styles.secondaryButton}
                onPress={() => void cancel()}
                accessibilityRole="button"
              >
                <Text style={styles.secondaryButtonText}>Cancelar download</Text>
              </TouchableOpacity>
            </View>
          ) : null}

          {state.phase === "verifying" ? (
            <View style={styles.centerBlock}>
              <ActivityIndicator size="large" color={colors.brand} />
              <Text style={styles.progressText}>Validando o pacote…</Text>
              <Text style={styles.progressSubtext}>
                Conferindo tamanho, SHA-256, versão e assinatura.
              </Text>
            </View>
          ) : null}

          {state.phase === "preparing" ? (
            <View style={styles.centerBlock}>
              <ActivityIndicator size="large" color={colors.brand} />
              <Text style={styles.progressText}>Preparando instalação…</Text>
              <Text style={styles.progressSubtext}>
                Conferindo permissões do Android para abrir o instalador.
              </Text>
            </View>
          ) : null}

          {state.phase === "permission" ? (
            <View style={styles.centerBlock}>
              <Text style={styles.bodyText}>
                O Android precisa da sua autorização para instalar apps por esta
                origem. O download já foi validado e está pronto.
              </Text>
              <TouchableOpacity
                style={styles.primaryButton}
                onPress={() => void openSettings()}
                accessibilityRole="button"
              >
                <Text style={styles.primaryButtonText}>Abrir configurações</Text>
              </TouchableOpacity>
              <TouchableOpacity
                style={styles.secondaryButton}
                onPress={() => void resumeInstall()}
                accessibilityRole="button"
              >
                <Text style={styles.secondaryButtonText}>Já autorizei, instalar</Text>
              </TouchableOpacity>
            </View>
          ) : null}

          {state.phase === "awaiting_install" ? (
            <View style={styles.centerBlock}>
              <ActivityIndicator size="large" color={colors.brand} />
              <Text style={styles.progressText}>Confirme no instalador do Android</Text>
              <Text style={styles.progressSubtext}>
                O Android pode pedir uma confirmação final. Seus dados, sessão e
                configuração de servidor são preservados.
              </Text>
            </View>
          ) : null}

          {state.phase === "done" ? (
            <View style={styles.centerBlock}>
              <Text style={styles.successText}>Atualização concluída.</Text>
              <Text style={styles.progressSubtext}>
                Reabra o app se ele não reiniciar sozinho.
              </Text>
              <TouchableOpacity
                style={styles.secondaryButton}
                onPress={() => void dismiss()}
                accessibilityRole="button"
              >
                <Text style={styles.secondaryButtonText}>Fechar</Text>
              </TouchableOpacity>
            </View>
          ) : null}

          {state.phase === "error" ? (
            <View style={styles.centerBlock}>
              <Text style={styles.errorText}>
                {state.error ?? "Não foi possível concluir a atualização."}
              </Text>
              <TouchableOpacity
                style={styles.primaryButton}
                onPress={() => void retry()}
                accessibilityRole="button"
              >
                <Text style={styles.primaryButtonText}>Tentar de novo</Text>
              </TouchableOpacity>
              {!state.required ? (
                <TouchableOpacity
                  style={styles.secondaryButton}
                  onPress={() => void dismiss()}
                  accessibilityRole="button"
                >
                  <Text style={styles.secondaryButtonText}>Agora não</Text>
                </TouchableOpacity>
              ) : null}
            </View>
          ) : null}
        </View>
      </View>
    </Modal>
  );
}

const styles = StyleSheet.create({
  overlay: {
    flex: 1,
    backgroundColor: colors.overlay,
    alignItems: "center",
    justifyContent: "center",
    paddingHorizontal: spacing.xl,
  },
  card: {
    width: "100%",
    maxWidth: 440,
    backgroundColor: colors.surfaceCard,
    borderWidth: 1,
    borderColor: colors.borderStrong,
    borderRadius: radius.xxl,
    padding: spacing.xl,
    ...shadows.floating,
  },
  header: { alignItems: "center", marginBottom: spacing.lg },
  updateIcon: {
    width: 56,
    height: 56,
    borderRadius: 28,
    backgroundColor: colors.backgroundSecondary,
    borderWidth: 1,
    borderColor: colors.border,
    alignItems: "center",
    justifyContent: "center",
    marginBottom: spacing.md,
  },
  title: {
    fontFamily: fonts.display,
    fontSize: typography.h2,
    fontWeight: "800",
    color: colors.foreground,
    marginBottom: spacing.xs,
    textAlign: "center",
  },
  version: {
    fontSize: typography.label,
    color: colors.mutedForeground,
    fontVariant: ["tabular-nums"],
  },
  requiredBadge: {
    backgroundColor: colors.warningSoft,
    borderRadius: radius.full,
    borderWidth: 1,
    borderColor: colors.warningBorder,
    paddingHorizontal: spacing.md,
    paddingVertical: spacing.xs,
    marginBottom: spacing.lg,
    alignSelf: "center",
  },
  requiredText: { fontSize: typography.caption, fontWeight: "700", color: colors.warning },
  optionalBadge: {
    backgroundColor: colors.surfaceCardStrong,
    borderRadius: radius.full,
    borderWidth: 1,
    borderColor: colors.borderStrong,
    paddingHorizontal: spacing.md,
    paddingVertical: spacing.xs,
    marginBottom: spacing.md,
    alignSelf: "center",
  },
  optionalText: { fontSize: typography.caption, fontWeight: "700", color: colors.mutedForeground },
  lastChecked: {
    fontSize: typography.micro,
    color: colors.mutedForeground,
    textAlign: "center",
    marginBottom: spacing.sm,
  },
  changelogContainer: {
    width: "100%",
    backgroundColor: colors.surfaceInset,
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: radius.lg,
    padding: spacing.md,
    marginBottom: spacing.md,
  },
  changelogLabel: {
    fontSize: typography.caption,
    fontWeight: "700",
    color: colors.mutedForeground,
    marginBottom: spacing.xs,
    textTransform: "uppercase",
    letterSpacing: 0.5,
  },
  changelogItem: {
    fontSize: typography.label,
    color: colors.foreground,
    lineHeight: 19,
  },
  meta: {
    fontSize: typography.caption,
    color: colors.mutedForeground,
    textAlign: "center",
    marginBottom: spacing.md,
  },
  actions: { width: "100%", gap: spacing.sm },
  primaryButton: {
    backgroundColor: colors.brand,
    borderRadius: radius.lg,
    paddingVertical: spacing.md + 4,
    alignItems: "center",
    justifyContent: "center",
    minHeight: 48,
    width: "100%",
  },
  primaryButtonText: { color: colors.background, fontSize: typography.body, fontWeight: "800" },
  secondaryButton: {
    borderRadius: radius.lg,
    borderWidth: 1,
    borderColor: colors.borderStrong,
    backgroundColor: colors.surfaceCardStrong,
    paddingVertical: spacing.md,
    alignItems: "center",
    justifyContent: "center",
    minHeight: 44,
    width: "100%",
  },
  secondaryButtonText: {
    color: colors.mutedForeground,
    fontSize: typography.bodySm,
    fontWeight: "600",
  },
  progressBlock: { width: "100%", alignItems: "center" },
  progressTrack: {
    width: "100%",
    height: 10,
    borderRadius: radius.full,
    backgroundColor: colors.surfaceMuted,
    overflow: "hidden",
    marginBottom: spacing.sm,
  },
  progressFill: { height: "100%", backgroundColor: colors.brand, borderRadius: radius.full },
  progressText: {
    fontSize: typography.body,
    fontWeight: "700",
    color: colors.foreground,
    textAlign: "center",
    marginTop: spacing.xs,
  },
  progressSubtext: {
    fontSize: typography.caption,
    color: colors.mutedForeground,
    textAlign: "center",
    marginTop: spacing.xs,
    marginBottom: spacing.md,
    lineHeight: 17,
  },
  centerBlock: { width: "100%", alignItems: "center", gap: spacing.sm },
  bodyText: {
    fontSize: typography.bodySm,
    color: colors.foreground,
    textAlign: "center",
    lineHeight: 20,
    marginBottom: spacing.sm,
  },
  successText: {
    fontSize: typography.h3,
    fontWeight: "800",
    color: colors.success,
    textAlign: "center",
  },
  errorText: {
    fontSize: typography.bodySm,
    color: colors.danger,
    textAlign: "center",
    lineHeight: 20,
    marginBottom: spacing.sm,
  },
});
