/**
 * updateManifest — schema, validação e decisão do auto-update de APK.
 *
 * Módulo PUR0 (sem react-native): usado pelo app, pelos scripts de CI e pelos
 * testes `node --test`. Nada aqui confia no que veio da rede: todo campo é
 * validado antes de virar decisão de instalação.
 *
 * Regras que não podem regredir:
 * - `versionCode` é a autoridade (nunca semver sozinho);
 * - `version_code` menor ou igual ao instalado NUNCA vira atualização;
 * - canal `stable` só aceita manifesto `stable`;
 * - `apk_url` precisa ser HTTPS em host autorizado;
 * - SHA-256 e tamanho são obrigatórios e plausíveis.
 */

import { APP_VERSION } from "../generated/version.ts";

export const UPDATER_APPLICATION_ID = "com.gasflowdriver";
export const UPDATE_SCHEMA_VERSION = 1;

/**
 * Servidor próprio de atualizações do GasFlow (o mesmo `publicBaseUrl` do
 * build). Não há dependência de GitHub Releases/Pages: manifestos ficam em
 * `/updates/mobile/{channel}.json` e APKs em `/updates/releases/...`.
 */
const DEFAULT_PUBLIC_BASE_URL = "https://gasflow-server.shares.zrok.io";
export const UPDATE_PUBLIC_BASE_URL = (
  APP_VERSION.publicBaseUrl || DEFAULT_PUBLIC_BASE_URL
).replace(/\/+$/, "");

/** Manifesto estável servido pelo servidor próprio do GasFlow. */
export const STABLE_MANIFEST_URL = `${UPDATE_PUBLIC_BASE_URL}/updates/mobile/stable.json`;
/** Canal beta — manifesto separado para não contaminar a produção. */
export const BETA_MANIFEST_URL = `${UPDATE_PUBLIC_BASE_URL}/updates/mobile/beta.json`;

function hostFromUrl(value: string | undefined): string | null {
  if (!value) return null;
  try {
    return new URL(value).hostname.toLowerCase();
  } catch {
    return null;
  }
}

/**
 * Hosts aceitos para o APK: somente o servidor próprio configurado no build
 * (e o fallback LAN opcional, quando existir). GitHub e hosts genéricos são
 * recusados.
 */
export const ALLOWED_APK_HOSTS: readonly string[] = Array.from(
  new Set(
    [
      hostFromUrl(UPDATE_PUBLIC_BASE_URL),
      hostFromUrl(APP_VERSION.lanFallbackBaseUrl),
    ].filter((host): host is string => Boolean(host)),
  ),
);

export const MIN_APK_BYTES = 5 * 1024 * 1024; // 5 MiB — APK real tem ~50 MiB
export const MAX_APK_BYTES = 300 * 1024 * 1024; // 300 MiB — teto de sanidade

export type UpdateChannel = "stable" | "beta";

/**
 * Assinatura do manifesto (Onda 2) — forma validada aqui, criptografia e
 * política em `manifestSignature.ts`. Ausente = manifesto legado.
 */
export interface ManifestSignatureField {
  alg: "ECDSA-P256-SHA256";
  key_id: string;
  signature: string;
}

export interface UpdateManifest {
  schema_version: number;
  application_id: string;
  channel: UpdateChannel;
  version_name: string;
  version_code: number;
  minimum_supported_version_code: number;
  runtime_version: string;
  apk_url: string;
  apk_sha256: string;
  apk_size_bytes: number;
  release_date: string;
  changelog: string[];
  mandatory: boolean;
  minimum_supported_android?: number;
  manifest_signature?: ManifestSignatureField;
}

export interface CurrentAppInfo {
  versionName: string;
  versionCode: number;
  runtimeVersion: string;
  channel: UpdateChannel;
}

export interface ManifestParseResult {
  ok: boolean;
  manifest: UpdateManifest | null;
  errors: string[];
}

export interface UpdateEvaluation {
  /** Existe versão mais nova compatível e instalável. */
  available: boolean;
  /** A versão instalada está abaixo do mínimo suportado. */
  required: boolean;
  /** O manifesto é de outro runtime nativo (relevante para OTA, não bloqueia APK). */
  runtimeCompatible: boolean;
  /** O manifesto tenta rebaixar/reexecutar o versionCode instalado. */
  downgradeBlocked: boolean;
  reason:
    | "update_available"
    | "already_current"
    | "downgrade_blocked"
    | "channel_mismatch"
    | "android_unsupported";
}

export interface ParseOptions {
  expectedApplicationId?: string;
  allowedHosts?: readonly string[];
  minApkBytes?: number;
  maxApkBytes?: number;
}

const SEMVER = /^\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?$/;
const RUNTIME = /^[A-Za-z0-9._-]+$/;
const SHA256 = /^[0-9a-f]{64}$/;
const ISO_DATE = /^\d{4}-\d{2}-\d{2}$/;

function isPlainObject(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isInt(value: unknown): value is number {
  return typeof value === "number" && Number.isInteger(value);
}

export function manifestUrlForChannel(channel: UpdateChannel): string {
  return channel === "beta" ? BETA_MANIFEST_URL : STABLE_MANIFEST_URL;
}

/** SHA-256 em minúsculo, só dígitos hexadecimais (aceita separadores). */
export function normalizeSha256(value: string): string {
  return value.replace(/[^0-9a-fA-F]/g, "").toLowerCase();
}

export function isValidSha256(value: string): boolean {
  return SHA256.test(normalizeSha256(value));
}

function validateHttpsUrl(
  value: string,
  allowedHosts: readonly string[],
): string | null {
  let url: URL;
  try {
    url = new URL(value);
  } catch {
    return "apk_url_invalid";
  }
  if (url.protocol !== "https:") return "apk_url_not_https";
  if (url.username || url.password) return "apk_url_has_credentials";
  if (url.port && url.port !== "443") return "apk_url_unexpected_port";
  const host = url.hostname.toLowerCase();
  if (!allowedHosts.includes(host)) return "apk_url_untrusted_host";
  return null;
}

/**
 * Valida e normaliza um manifesto recebido da rede (ou do cache).
 * Nunca lança: devolve a lista de erros para o chamador decidir.
 */
export function parseUpdateManifest(
  raw: unknown,
  options: ParseOptions = {},
): ManifestParseResult {
  const expectedAppId = options.expectedApplicationId ?? UPDATER_APPLICATION_ID;
  const allowedHosts = options.allowedHosts ?? ALLOWED_APK_HOSTS;
  const minBytes = options.minApkBytes ?? MIN_APK_BYTES;
  const maxBytes = options.maxApkBytes ?? MAX_APK_BYTES;
  const errors: string[] = [];

  if (!isPlainObject(raw)) {
    return { ok: false, manifest: null, errors: ["manifest_not_object"] };
  }

  const get = (key: string): unknown => raw[key];

  if (get("schema_version") !== UPDATE_SCHEMA_VERSION) errors.push("schema_version_unsupported");
  if (get("application_id") !== expectedAppId) errors.push("application_id_mismatch");

  const channel = get("channel");
  if (channel !== "stable" && channel !== "beta") errors.push("channel_invalid");

  const versionName = get("version_name");
  if (typeof versionName !== "string" || !SEMVER.test(versionName)) {
    errors.push("version_name_invalid");
  }

  const versionCode = get("version_code");
  if (!isInt(versionCode) || versionCode <= 0) errors.push("version_code_invalid");

  const minSupported = get("minimum_supported_version_code");
  if (!isInt(minSupported) || minSupported < 0) {
    errors.push("minimum_supported_version_code_invalid");
  } else if (isInt(versionCode) && minSupported > versionCode) {
    errors.push("minimum_supported_version_code_above_version_code");
  }

  const runtimeVersion = get("runtime_version");
  if (typeof runtimeVersion !== "string" || !RUNTIME.test(runtimeVersion)) {
    errors.push("runtime_version_invalid");
  }

  const apkUrl = get("apk_url");
  if (typeof apkUrl !== "string" || apkUrl.length === 0) {
    errors.push("apk_url_missing");
  } else {
    const urlError = validateHttpsUrl(apkUrl, allowedHosts);
    if (urlError) errors.push(urlError);
  }

  const sha256 = get("apk_sha256");
  if (typeof sha256 !== "string" || !SHA256.test(normalizeSha256(sha256))) {
    errors.push("apk_sha256_invalid");
  }

  const size = get("apk_size_bytes");
  if (!isInt(size) || size < minBytes || size > maxBytes) {
    errors.push("apk_size_bytes_invalid");
  }

  const releaseDate = get("release_date");
  if (typeof releaseDate !== "string" || !ISO_DATE.test(releaseDate)) {
    errors.push("release_date_invalid");
  }

  const changelog = get("changelog");
  if (
    !Array.isArray(changelog) ||
    changelog.length === 0 ||
    changelog.length > 20 ||
    changelog.some((item) => typeof item !== "string" || item.trim().length === 0)
  ) {
    errors.push("changelog_invalid");
  }

  const mandatory = get("mandatory");
  if (typeof mandatory !== "boolean") errors.push("mandatory_invalid");

  // Assinatura é aditiva: ausente mantém o legado; presente com forma
  // inválida invalida o manifesto inteiro (nunca "ignora e segue").
  const rawSignature = get("manifest_signature");
  let signature: ManifestSignatureField | undefined;
  if (rawSignature !== undefined) {
    const sig = rawSignature as Record<string, unknown> | null;
    if (
      typeof sig !== "object" || sig === null || Array.isArray(sig) ||
      sig.alg !== "ECDSA-P256-SHA256" ||
      typeof sig.key_id !== "string" || sig.key_id.length === 0 || sig.key_id.length > 64 ||
      typeof sig.signature !== "string" || sig.signature.length < 40 ||
      sig.signature.length > 512 || !/^[A-Za-z0-9+/]+={0,2}$/.test(sig.signature)
    ) {
      errors.push("manifest_signature_invalid");
    } else {
      signature = {
        alg: "ECDSA-P256-SHA256",
        key_id: sig.key_id as string,
        signature: sig.signature as string,
      };
    }
  }

  const minAndroid = get("minimum_supported_android");
  if (minAndroid !== undefined) {
    if (!isInt(minAndroid) || minAndroid < 21 || minAndroid > 50) {
      errors.push("minimum_supported_android_invalid");
    }
  }

  if (errors.length > 0) {
    return { ok: false, manifest: null, errors };
  }

  const manifest: UpdateManifest = {
    schema_version: UPDATE_SCHEMA_VERSION,
    application_id: expectedAppId,
    channel: channel as UpdateChannel,
    version_name: versionName as string,
    version_code: versionCode as number,
    minimum_supported_version_code: minSupported as number,
    runtime_version: runtimeVersion as string,
    apk_url: apkUrl as string,
    apk_sha256: normalizeSha256(sha256 as string),
    apk_size_bytes: size as number,
    release_date: releaseDate as string,
    changelog: (changelog as string[]).map((item) => item.trim()),
    mandatory: mandatory as boolean,
    ...(minAndroid !== undefined ? { minimum_supported_android: minAndroid as number } : {}),
    ...(signature !== undefined ? { manifest_signature: signature } : {}),
  };

  return { ok: true, manifest, errors: [] };
}

/**
 * Decide o que fazer com o manifesto.
 *
 * `versionCode` igual ou menor nunca é "atualização" — isso protege contra
 * downgrade e contra reexecução do mesmo APK. Atualização obrigatória é
 * derivada de `minimum_supported_version_code`, não de `mandatory`.
 */
export function evaluateUpdate(
  manifest: UpdateManifest,
  current: CurrentAppInfo,
  androidSdk: number = 0,
): UpdateEvaluation {
  const runtimeCompatible = manifest.runtime_version === current.runtimeVersion;
  const downgradeBlocked = manifest.version_code < current.versionCode;

  if (current.channel === "stable" && manifest.channel !== "stable") {
    return {
      available: false,
      required: false,
      runtimeCompatible,
      downgradeBlocked,
      reason: "channel_mismatch",
    };
  }

  if (downgradeBlocked) {
    return {
      available: false,
      required: false,
      runtimeCompatible,
      downgradeBlocked: true,
      reason: "downgrade_blocked",
    };
  }

  if (
    androidSdk > 0 &&
    manifest.minimum_supported_android !== undefined &&
    androidSdk < manifest.minimum_supported_android
  ) {
    return {
      available: false,
      required: false,
      runtimeCompatible,
      downgradeBlocked: false,
      reason: "android_unsupported",
    };
  }

  if (manifest.version_code === current.versionCode) {
    return {
      available: false,
      required: false,
      runtimeCompatible,
      downgradeBlocked: false,
      reason: "already_current",
    };
  }

  return {
    available: true,
    // `mandatory` é uma ordem editorial da release; minimum_supported_version_code
    // é o piso técnico. Qualquer um dos dois torna a atualização obrigatória.
    required:
      manifest.mandatory || current.versionCode < manifest.minimum_supported_version_code,
    runtimeCompatible,
    downgradeBlocked: false,
    reason: "update_available",
  };
}

/** Formata bytes para a UI (sem dependência de Intl). */
export function formatBytes(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes <= 0) return "0 MB";
  const mb = bytes / (1024 * 1024);
  return `${mb.toFixed(mb >= 10 ? 0 : 1).replace(".", ",")} MB`;
}
