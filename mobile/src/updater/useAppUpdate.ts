/**
 * useAppUpdate — estado do auto-update de APK.
 *
 * Regras de UX/segurança:
 * - a checagem roda em segundo plano, depois do boot; nunca bloqueia login;
 * - só existe UI quando há atualização de fato (falha de rede é silenciosa);
 * - atualização opcional pode ser adiada e não reaparece para o mesmo
 *   versionCode; obrigatória não pode ser dispensada;
 * - o APK só chega ao Android depois de tamanho, SHA-256, applicationId,
 *   versionCode/Name e certificado conferirem.
 */

import { useCallback, useEffect, useRef, useState } from "react";
import { Platform } from "react-native";
import AsyncStorage from "@react-native-async-storage/async-storage";

import { APP_VERSION } from "../generated/version.ts";
import type { UpdateManifest } from "../logic/updateManifest.ts";
import { formatBytes } from "../logic/updateManifest.ts";
import { checkForAppUpdate } from "../logic/updateService.ts";
import { updateFileName } from "../logic/updateService.ts";
import {
  dismissUpdate,
  isUpdateDismissed,
  type ManifestStorage,
} from "../logic/updateCache.ts";
import {
  describeApkError,
  verifyDownloadedApk,
} from "../logic/apkVerification.ts";
import {
  canRequestPackageInstalls,
  cancelDownload,
  consumeUpdateLaunchIntent,
  downloadApk,
  getInstalledSignerSha256,
  installApk,
  isApkUpdaterAvailable,
  notifyUpdateAvailable,
  onInstallResult,
  openInstallPermissionSettings,
  verifyApkFile,
  verifyManifestSignatureNative,
} from "../native/ApkUpdater.ts";
import { evaluateManifestSignature } from "../logic/manifestSignature.ts";

export type UpdatePhase =
  | "idle"
  | "checking"
  | "available"
  | "downloading"
  | "verifying"
  | "preparing"
  | "permission"
  | "awaiting_install"
  | "done"
  | "check_failed"
  | "error";

export interface AppUpdateState {
  phase: UpdatePhase;
  manifest: UpdateManifest | null;
  required: boolean;
  /** 0..1; -1 quando o servidor não informou Content-Length. */
  progress: number;
  bytesWritten: number;
  bytesTotal: number;
  error: string | null;
  currentVersion: string;
  sizeLabel: string;
  /** ISO da última verificação concluída (null antes da primeira). */
  lastCheckedAt: string | null;
}

const storage: ManifestStorage = AsyncStorage;

const INITIAL: AppUpdateState = {
  phase: "idle",
  manifest: null,
  required: false,
  progress: 0,
  bytesWritten: 0,
  bytesTotal: 0,
  error: null,
  currentVersion: APP_VERSION.versionName,
  sizeLabel: "",
  lastCheckedAt: null,
};

export interface UseAppUpdate {
  state: AppUpdateState;
  /** Força uma nova checagem (botão "Verificar atualização"). */
  checkNow: () => Promise<void>;
  start: () => Promise<void>;
  cancel: () => Promise<void>;
  retry: () => Promise<void>;
  dismiss: () => Promise<void>;
  openSettings: () => Promise<void>;
  /** Depois de autorizar "instalar apps desconhecidos", retoma sem baixar de novo. */
  resumeInstall: () => Promise<void>;
}

export function useAppUpdate(): UseAppUpdate {
  const [state, setState] = useState<AppUpdateState>(INITIAL);
  const dismissedRef = useRef(false);
  const mounted = useRef(true);
  const lastPathRef = useRef<string | null>(null);

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);

  const check = useCallback(async (manual = false) => {
    const outcome = await checkForAppUpdate(
      {
        versionName: APP_VERSION.versionName,
        versionCode: APP_VERSION.versionCode,
        runtimeVersion: APP_VERSION.runtimeVersion,
        channel: APP_VERSION.releaseChannel,
      },
      {
        fetchFn: fetch,
        storage,
        // API do Android (24+) impede instalar em aparelho abaixo do mínimo
        // declarado no manifesto. Fora do Android, 0 desativa a checagem.
        androidSdk:
          Platform.OS === "android" && typeof Platform.Version === "number"
            ? Platform.Version
            : 0,
        // Onda 2: manifesto assinado só é aceito com verificação nativa.
        verifyManifestSignature: verifyManifestSignatureNative,
      },
    );

    if (!mounted.current || dismissedRef.current) return;
    const checkedAt = new Date().toISOString();

    const manifest = outcome.manifest;
    const evaluation = outcome.evaluation;
    if (outcome.status !== "update" || !manifest || !evaluation?.available) {
      if (manual && (outcome.status === "offline" || outcome.status === "error")) {
        // Checagem manual: mostra estado claro sem bloquear o app.
        setState((prev) => ({
          ...prev,
          phase: "check_failed",
          error: "Não foi possível verificar atualizações agora. Tente novamente mais tarde.",
          manifest: null,
          lastCheckedAt: checkedAt,
        }));
        return;
      }
      // Sem atualização (ou offline/erro no boot): não cobre a tela.
      setState((prev) => ({ ...prev, phase: "idle", lastCheckedAt: checkedAt }));
      return;
    }

    const optional = !evaluation.required;
    if (optional && (await isUpdateDismissed(storage, manifest.version_code))) {
      if (mounted.current) setState((prev) => ({ ...prev, phase: "idle", lastCheckedAt: checkedAt }));
      return;
    }

    // Notificação Android (não repetitiva — o nativo guarda o versionCode).
    void notifyUpdateAvailable(
      manifest.version_name,
      manifest.version_code,
      evaluation.required,
    );

    if (!mounted.current) return;
    setState({
      ...INITIAL,
      phase: "available",
      manifest,
      required: evaluation.required,
      sizeLabel: formatBytes(manifest.apk_size_bytes),
      lastCheckedAt: checkedAt,
    });
  }, []);

  useEffect(() => {
    let timer: ReturnType<typeof setTimeout> | null = null;
    // Toque na notificação de atualização abre direto a tela (sem esperar 1,5 s).
    void consumeUpdateLaunchIntent().then((openNow) => {
      if (openNow) {
        void check();
      } else {
        // 1,5 s depois do boot: não compete com splash/login.
        timer = setTimeout(() => void check(), 1_500);
      }
    });
    return () => {
      if (timer) clearTimeout(timer);
    };
  }, [check]);

  useEffect(() => {
    return onInstallResult((event) => {
      if (!mounted.current) return;
      if (event.status === "success") {
        setState((prev) => ({ ...prev, phase: "done", error: null }));
      } else {
        setState((prev) => ({
          ...prev,
          phase: "error",
          error: event.message
            ? `Instalação não concluída: ${event.message}`
            : "Instalação cancelada ou recusada pelo Android.",
        }));
      }
    }).remove;
  }, []);

  const start = useCallback(async () => {
    const manifest = state.manifest;
    if (!manifest) return;

    // Anti-downgrade também na hora de baixar (o manifesto em estado pode
    // ter ficado velho entre a checagem e o toque): igual/menor nunca baixa.
    if (manifest.version_code <= APP_VERSION.versionCode) {
      setState((prev) => ({
        ...prev,
        phase: "error",
        error: "Esta versão não é mais nova que a instalada.",
      }));
      return;
    }

    // Defesa em profundidade: reverifica a assinatura do manifesto em
    // estado antes de baixar (ele pode ter vindo de um cache antigo).
    const sig = await evaluateManifestSignature(manifest, verifyManifestSignatureNative);
    if (!sig.ok) {
      setState((prev) => ({
        ...prev,
        phase: "error",
        error: "Não foi possível confirmar a autenticidade da atualização.",
      }));
      return;
    }

    if (!isApkUpdaterAvailable()) {
      setState((prev) => ({
        ...prev,
        phase: "error",
        error: "Este aparelho não suporta a instalação pelo app. Baixe o APK manualmente.",
      }));
      return;
    }

    try {
      setState((prev) => ({
        ...prev,
        phase: "downloading",
        progress: 0,
        bytesWritten: 0,
        bytesTotal: manifest.apk_size_bytes,
        error: null,
      }));

      const path = await downloadApk(
        manifest.apk_url,
        updateFileName(manifest),
        ({ bytes, totalBytes }) => {
          if (!mounted.current) return;
          setState((prev) => ({
            ...prev,
            bytesWritten: bytes,
            bytesTotal: totalBytes > 0 ? totalBytes : manifest.apk_size_bytes,
            progress: totalBytes > 0 ? Math.min(1, bytes / totalBytes) : -1,
          }));
        },
      );

      lastPathRef.current = path;
      if (!mounted.current) return;
      setState((prev) => ({ ...prev, phase: "verifying", progress: 1 }));

      const inspection = await verifyApkFile(path);
      const installedSigner = await getInstalledSignerSha256();
      const verification = verifyDownloadedApk(manifest, inspection, installedSigner, APP_VERSION.versionCode);
      if (!verification.ok) {
        // Arquivo reprovado nunca é retomado pelo resumeInstall.
        lastPathRef.current = null;
        setState((prev) => ({
          ...prev,
          phase: "error",
          error: describeApkError(verification.errors[0]),
        }));
        return;
      }

      if (!mounted.current) return;
      setState((prev) => ({ ...prev, phase: "preparing" }));

      const allowed = await canRequestPackageInstalls();
      if (!allowed) {
        if (mounted.current) setState((prev) => ({ ...prev, phase: "permission" }));
        return;
      }

      const outcome = await installApk(path);
      if (!mounted.current) return;
      setState((prev) => ({
        ...prev,
        phase: outcome.status === "permission_required" ? "permission" : "awaiting_install",
      }));
    } catch (error) {
      const message = error instanceof Error ? error.message : "Falha na atualização.";
      if (/cancelad/i.test(message)) {
        setState((prev) => ({ ...prev, phase: "available", progress: 0, error: null }));
        return;
      }
      setState((prev) => ({ ...prev, phase: "error", error: message }));
    }
  }, [state.manifest]);

  const cancel = useCallback(async () => {
    try {
      await cancelDownload();
    } finally {
      if (mounted.current) {
        setState((prev) => ({
          ...prev,
          phase: prev.required ? "error" : "available",
          error: prev.required ? "Atualização obrigatória — baixe para continuar." : null,
          progress: 0,
          bytesWritten: 0,
        }));
      }
    }
  }, []);

  const retry = useCallback(async () => {
    await start();
  }, [start]);

  const dismiss = useCallback(async () => {
    if (state.phase === "check_failed") {
      if (mounted.current) {
        setState((prev) => ({ ...prev, phase: "idle", manifest: null, error: null }));
      }
      return;
    }
    // Só a atualização opcional pode ser adiada — exceto depois de instalar,
    // quando "Fechar" precisa sempre funcionar (mesmo em release obrigatória).
    if (!state.manifest || (state.required && state.phase !== "done")) return;
    dismissedRef.current = true;
    await dismissUpdate(storage, state.manifest.version_code);
    if (mounted.current) setState((prev) => ({ ...prev, phase: "idle" }));
  }, [state.manifest, state.required, state.phase]);

  const openSettings = useCallback(async () => {
    await openInstallPermissionSettings();
  }, []);

  const resumeInstall = useCallback(async () => {
    const path = lastPathRef.current;
    const manifest = state.manifest;
    if (!path || !manifest) {
      await start();
      return;
    }
    const allowed = await canRequestPackageInstalls();
    if (!allowed) {
      if (mounted.current) setState((prev) => ({ ...prev, phase: "permission" }));
      return;
    }
    // Assinatura do manifesto em estado também reverificada aqui (não só
    // no start): instalar é o ato irreversível, não o download.
    const sig = await evaluateManifestSignature(manifest, verifyManifestSignatureNative);
    if (!sig.ok) {
      setState((prev) => ({
        ...prev,
        phase: "error",
        error: "Não foi possível confirmar a autenticidade da atualização.",
      }));
      return;
    }
    try {
      // Reverifica DEPOIS do desvio para as configurações do Android: entre
      // a verificação original e agora o arquivo pode ter sido truncado,
      // substituído ou corrompido. Hash/tamanho/assinatura/downgrade de
      // novo — instalar direto do lastPath era o furo.
      const inspection = await verifyApkFile(path);
      const installedSigner = await getInstalledSignerSha256();
      const verification = verifyDownloadedApk(
        manifest,
        inspection,
        installedSigner,
        APP_VERSION.versionCode,
      );
      if (!verification.ok) {
        lastPathRef.current = null;
        if (mounted.current) {
          setState((prev) => ({
            ...prev,
            phase: "error",
            error: describeApkError(verification.errors[0]),
          }));
        }
        return;
      }
      const outcome = await installApk(path);
      if (mounted.current) {
        setState((prev) => ({
          ...prev,
          phase: outcome.status === "permission_required" ? "permission" : "awaiting_install",
        }));
      }
    } catch (error) {
      const message = error instanceof Error ? error.message : "Falha ao instalar.";
      if (mounted.current) setState((prev) => ({ ...prev, phase: "error", error: message }));
    }
  }, [start, state.manifest]);

  const checkNow = useCallback(async () => {
    await check(true);
  }, [check]);

  return { state, checkNow, start, cancel, retry, dismiss, openSettings, resumeInstall };
}
