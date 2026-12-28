/**
 * ApkUpdater — ponte tipada para o módulo nativo Kotlin.
 *
 * O módulo nativo (`com.gasflowdriver.updater.ApkUpdaterModule`) faz o trabalho
 * que JS não consegue: baixar em streaming com progresso, calcular SHA-256 e
 * abrir a sessão oficial do `PackageInstaller`.
 *
 * Fora do Android (testes/Jest) o módulo não existe: todas as funções devolvem
 * `null`/erro controlado em vez de derrubar o app.
 */

import { NativeEventEmitter, NativeModules, Platform } from "react-native";

import type { ApkInspection } from "../logic/apkVerification.ts";

export interface DownloadProgress {
  bytes: number;
  totalBytes: number;
}

export interface InstallOutcome {
  status: "pending" | "permission_required";
}

export interface InstallResultEvent {
  status: "success" | "failed";
  code?: number;
  message?: string;
}

interface ApkUpdaterNative {
  download(url: string, fileName: string): Promise<string>;
  cancelDownload(): Promise<boolean>;
  verify(path: string): Promise<ApkInspection>;
  install(path: string): Promise<InstallOutcome>;
  getInstalledSignerSha256(): Promise<string>;
  verifyManifestSignature(
    canonicalPayload: string,
    signatureBase64: string,
    publicKeySpkiBase64: string,
  ): Promise<boolean>;
  canRequestPackageInstalls(): Promise<boolean>;
  openInstallPermissionSettings(): Promise<boolean>;
  notifyUpdateAvailable(
    versionName: string,
    versionCode: number,
    required: boolean,
  ): Promise<boolean>;
  consumeUpdateLaunchIntent(): Promise<boolean>;
  addListener(eventName: string): void;
  removeListeners(count: number): void;
}

const nativeModule = (NativeModules as Record<string, unknown>).ApkUpdater as
  | ApkUpdaterNative
  | undefined;

export function isApkUpdaterAvailable(): boolean {
  return Platform.OS === "android" && nativeModule !== undefined;
}

function requireModule(): ApkUpdaterNative {
  if (!nativeModule) {
    throw new Error("Atualizador nativo indisponível nesta plataforma.");
  }
  return nativeModule;
}

function emitter(): NativeEventEmitter | null {
  if (!nativeModule) return null;
  return new NativeEventEmitter(nativeModule as unknown as never);
}

export async function downloadApk(
  url: string,
  fileName: string,
  onProgress?: (progress: DownloadProgress) => void,
): Promise<string> {
  const module = requireModule();
  const eventEmitter = emitter();
  const subscription = eventEmitter
    ? eventEmitter.addListener("ApkUpdaterProgress", (event: DownloadProgress) => {
        onProgress?.({ bytes: event.bytes, totalBytes: event.totalBytes });
      })
    : null;
  try {
    return await module.download(url, fileName);
  } finally {
    subscription?.remove();
  }
}

export async function cancelDownload(): Promise<void> {
  if (!nativeModule) return;
  await nativeModule.cancelDownload();
}

export async function verifyApkFile(path: string): Promise<ApkInspection> {
  return requireModule().verify(path);
}

export async function installApk(path: string): Promise<InstallOutcome> {
  return requireModule().install(path);
}

export async function getInstalledSignerSha256(): Promise<string> {
  return requireModule().getInstalledSignerSha256();
}

/**
 * Verifica a assinatura ECDSA P-256 do manifesto OTA no módulo nativo
 * (`java.security` — Hermes não garante WebCrypto). Sem módulo nativo
 * devolve false: manifesto assinado sem verificador é recusado pela
 * política em `manifestSignature.ts` (fail-closed), nunca aceito.
 */
export async function verifyManifestSignatureNative(
  canonicalPayload: string,
  signatureBase64: string,
  publicKeySpkiBase64: string,
): Promise<boolean> {
  if (!nativeModule || typeof nativeModule.verifyManifestSignature !== "function") {
    return false;
  }
  try {
    return await nativeModule.verifyManifestSignature(
      canonicalPayload,
      signatureBase64,
      publicKeySpkiBase64,
    );
  } catch {
    return false;
  }
}

export async function canRequestPackageInstalls(): Promise<boolean> {
  if (!nativeModule) return false;
  return nativeModule.canRequestPackageInstalls();
}

export async function openInstallPermissionSettings(): Promise<void> {
  if (!nativeModule) return;
  await nativeModule.openInstallPermissionSettings();
}

/**
 * Publica a notificação Android de atualização disponível (não repetitiva:
 * o módulo nativo guarda o último versionCode notificado e ignora repetição).
 * Fora do Android ou sem permissão de notificação devolve false, sem erro.
 */
export async function notifyUpdateAvailable(
  versionName: string,
  versionCode: number,
  required: boolean,
): Promise<boolean> {
  if (!nativeModule || typeof nativeModule.notifyUpdateAvailable !== "function") {
    return false;
  }
  try {
    return await nativeModule.notifyUpdateAvailable(versionName, versionCode, required);
  } catch {
    return false;
  }
}

/** True quando o app foi aberto tocando na notificação de atualização. */
export async function consumeUpdateLaunchIntent(): Promise<boolean> {
  if (!nativeModule || typeof nativeModule.consumeUpdateLaunchIntent !== "function") {
    return false;
  }
  try {
    return await nativeModule.consumeUpdateLaunchIntent();
  } catch {
    return false;
  }
}

/** Assina o resultado final do PackageInstaller (sucesso/cancelamento/falha). */
export function onInstallResult(
  listener: (event: InstallResultEvent) => void,
): { remove: () => void } {
  const eventEmitter = emitter();
  if (!eventEmitter) return { remove: () => undefined };
  const subscription = eventEmitter.addListener("ApkUpdaterInstallResult", listener);
  return { remove: () => subscription.remove() };
}

/** Só para testes: permite simular ausência do módulo nativo. */
export function __apkUpdaterAvailableForTests(): boolean {
  return nativeModule !== undefined;
}
