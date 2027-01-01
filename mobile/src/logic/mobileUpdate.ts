/**
 * mobileUpdate — contrato tipado do endpoint de versão servido pelo Home Server.
 *
 * O caminho principal de OTA do APK continua sendo o manifesto estático
 * (`updateManifest.ts`, store próprio do GasFlow em `/updates/`): não depende de GitHub Releases/Pages e usa o servidor de
 * campo estar no ar. Este módulo cobre a segunda fonte, `GET
 * /api/v1/mobile/version`, usada quando o app está apontado para um Home Server
 * e o operador publica `mobile_version.json` no deploy.
 *
 * Regras (as mesmas do manifesto — nada aqui confia na rede):
 * - o payload é validado campo a campo antes de virar decisão;
 * - `latest_version` e `min_required` precisam ser versões numéricas válidas;
 * - `download_url` só é aceito em HTTPS ou caminho relativo servido pelo
 *   próprio backend (`""` quando o operador ainda não publicou o APK);
 * - `min_required` acima da versão instalada significa atualização obrigatória.
 * - INSTALAR exige integridade completa (`evaluateMobileVersionUpdate`):
 *   `apk_sha256` válido + `apk_size_bytes` plausível + `version_code` maior
 *   que o instalado. Payload legado sem esses campos continua PARSEÁVEL
 *   (para avisar que há atualização / que ela é obrigatória — transição sem
 *   quebrar o parque instalado), mas nunca é instalável automaticamente:
 *   hash ausente = download bloqueado, não "download sem verificação".
 *
 * Módulo puro (fetch e relógio injetados) — roda em `node --test` e no app.
 */

/** Mesma rota usada por `api.ts` para o backend (prefixo `/api` não é stripado). */
import { ALLOWED_APK_HOSTS, MAX_APK_BYTES, MIN_APK_BYTES } from "./updateManifest.ts";

export const MOBILE_VERSION_PATH = "/api/v1/mobile/version";

/**
 * Payload de `GET /api/v1/mobile/version`
 * (`backend/app/presentation/api/mobile_version.py::MobileVersionResponse`).
 *
 * Todos os campos são `string`: o backend faz coerção para texto e devolve os
 * defaults quando `mobile_version.json` está ausente ou inválido.
 */
export interface MobileVersionInfo {
  latest_version: string;
  download_url: string;
  changelog: string;
  min_required: string;
  release_date: string;
  /**
   * Aditivo ao contrato legado: identidade numerica e integridade do APK.
   *
   * `versionCode` e a autoridade (semver sozinho nunca decide), do mesmo
   * jeito que em `updateManifest.ts`. Campos ausentes continuam aceitos para
   * que um backend antigo (so os cinco campos) nao vire "resposta invalida".
   */
  version_code?: number;
  minimum_supported_version_code?: number;
  channel?: "stable" | "beta";
  runtime_version?: string;
  application_id?: string;
  mandatory?: boolean;
  apk_sha256?: string | null;
  apk_size_bytes?: number | null;
}

export interface MobileVersionParseResult {
  ok: boolean;
  info: MobileVersionInfo | null;
  errors: string[];
}

/** Chaves do contrato legado (sempre string). O resto e aditivo. */
type LegacyField = "latest_version" | "download_url" | "changelog" | "min_required" | "release_date";

const FIELDS: readonly LegacyField[] = [
  "latest_version",
  "download_url",
  "changelog",
  "min_required",
  "release_date",
];

const RUNTIME_VERSION = /^[A-Za-z0-9._-]+$/;
const SHA256 = /^[0-9a-f]{64}$/;

/** `1.2.10` → `[1, 2, 10]`. */
function parseVersion(value: string): number[] | null {
  const match = /^(\d+)\.(\d+)\.(\d+)$/.exec(value.trim());
  if (!match) return null;
  return [Number(match[1]), Number(match[2]), Number(match[3])];
}

/** Compara duas versões `x.y.z`: negativo se `a < b`, 0 se iguais. */
export function compareVersions(a: string, b: string): number {
  const left = parseVersion(a);
  const right = parseVersion(b);
  if (!left || !right) return 0;
  for (let index = 0; index < 3; index += 1) {
    if (left[index] !== right[index]) return left[index] - right[index];
  }
  return 0;
}

function isAcceptableDownloadUrl(value: string): boolean {
  if (value === "") return true; // operador ainda não publicou o APK
  // Backslash nunca: "/\evil.example" e "https:\\evil.example" são
  // reinterpretados como host externo por parsers tolerantes.
  if (value.includes("\\")) return false;
  if (value.startsWith("/")) {
    // Caminho do próprio backend/proxy. Protocol-relative ("//host/..."),
    // porém, aponta para OUTRO host herdando o esquema — recusar.
    return !value.startsWith("//");
  }
  try {
    const url = new URL(value);
    if (url.protocol !== "https:") return false;
    if (url.username || url.password) return false;
    if (url.port && url.port !== "443") return false;
    // Mesma allowlist do manifesto estático (updateManifest.ts): HTTPS
    // genérico aceitaria APK de qualquer host que o servidor apontasse.
    return ALLOWED_APK_HOSTS.includes(url.hostname.toLowerCase());
  } catch {
    return false;
  }
}

/**
 * Valida o JSON devolvido pelo backend.
 *
 * Devolve `ok: false` com a lista de erros em vez de lançar: o chamador decide
 * entre mostrar "atualização indisponível" e cair no manifesto estático.
 */
export function parseMobileVersionInfo(raw: unknown): MobileVersionParseResult {
  const errors: string[] = [];
  if (typeof raw !== "object" || raw === null) {
    return { ok: false, info: null, errors: ["payload não é objeto"] };
  }
  const record = raw as Record<string, unknown>;
  const info: Partial<Record<LegacyField, string>> = {};

  for (const field of FIELDS) {
    const value = record[field];
    if (typeof value !== "string") {
      errors.push(`${field} ausente ou não textual`);
      continue;
    }
    info[field] = value;
  }

  if (info.latest_version && !parseVersion(info.latest_version)) {
    errors.push("latest_version não é x.y.z");
  }
  if (info.min_required && !parseVersion(info.min_required)) {
    errors.push("min_required não é x.y.z");
  }
  if (info.download_url !== undefined && !isAcceptableDownloadUrl(info.download_url)) {
    errors.push("download_url não é HTTPS nem caminho relativo");
  }

  // Aditivo: valida so quando o backend novo envia o campo. Nunca invalida
  // um payload legado so porque ele traz apenas os cinco campos.
  const integrity: Partial<MobileVersionInfo> = {};

  const readInt = (field: "version_code" | "minimum_supported_version_code"): void => {
    const value = record[field];
    if (value === undefined) return;
    if (typeof value !== "number" || !Number.isInteger(value) || value < 0) {
      errors.push(`${field} inválido`);
      return;
    }
    integrity[field] = value;
  };
  readInt("version_code");
  readInt("minimum_supported_version_code");
  if (
    integrity.version_code !== undefined &&
    integrity.minimum_supported_version_code !== undefined &&
    integrity.minimum_supported_version_code > integrity.version_code
  ) {
    errors.push("minimum_supported_version_code acima de version_code");
  }

  const channel = record["channel"];
  if (channel !== undefined) {
    if (channel !== "stable" && channel !== "beta") errors.push("channel inválido");
    else integrity.channel = channel;
  }

  const runtimeVersion = record["runtime_version"];
  // "" = ausente (backend que serializa campo vazio, como download_url ""):
  // não invalida o payload, só não entra na decisão.
  if (runtimeVersion !== undefined && runtimeVersion !== "") {
    if (typeof runtimeVersion !== "string" || !RUNTIME_VERSION.test(runtimeVersion)) {
      errors.push("runtime_version inválido");
    } else {
      integrity.runtime_version = runtimeVersion;
    }
  }

  const applicationId = record["application_id"];
  if (applicationId !== undefined && applicationId !== "") {
    if (typeof applicationId !== "string") errors.push("application_id inválido");
    else integrity.application_id = applicationId;
  }

  const mandatory = record["mandatory"];
  if (mandatory !== undefined) {
    if (typeof mandatory !== "boolean") errors.push("mandatory inválido");
    else integrity.mandatory = mandatory;
  }

  const sha256 = record["apk_sha256"];
  if (sha256 !== undefined && sha256 !== null) {
    const digest = typeof sha256 === "string" ? sha256.replace(/[^0-9a-fA-F]/g, "").toLowerCase() : "";
    if (!SHA256.test(digest)) errors.push("apk_sha256 inválido");
    else integrity.apk_sha256 = digest;
  }

  const size = record["apk_size_bytes"];
  if (size !== undefined && size !== null) {
    if (typeof size !== "number" || !Number.isInteger(size) || size <= 0) {
      errors.push("apk_size_bytes inválido");
    } else {
      integrity.apk_size_bytes = size;
    }
  }

  if (errors.length > 0) return { ok: false, info: null, errors };
  return {
    ok: true,
    info: { ...(info as MobileVersionInfo), ...integrity },
    errors: [],
  };
}


export type MobileUpdateBlocker =
  | "no_download_url"
  | "download_url_untrusted"
  | "channel_mismatch"
  | "application_id_mismatch"
  | "apk_sha256_missing"
  | "apk_sha256_invalid"
  | "apk_size_bytes_missing"
  | "apk_size_bytes_implausible"
  | "version_code_missing"
  | "downgrade_or_equal";

export interface MobileUpdateEvaluation {
  /** Há versão mais nova anunciada (mesmo que não instalável daqui). */
  available: boolean;
  /** Instalada abaixo de min_required / mandatory. */
  required: boolean;
  /**
   * Pode baixar+instalar automaticamente por esta fonte. Só é true com
   * SHA-256 válido, tamanho plausível, URL presente e version_code
   * estritamente maior que o instalado (anti-downgrade).
   */
  installable: boolean;
  /**
   * Runtime do APK anunciado vs instalado (null = um dos lados não
   * informou). Informativo, NÃO bloqueia: APK completo traz o runtime
   * novo junto — mesma semântica de evaluateUpdate no manifesto.
   */
  runtimeCompatible: boolean | null;
  blockers: MobileUpdateBlocker[];
  reason:
    | "already_current"
    | "downgrade_blocked"
    | "update_installable"
    | "update_blocked";
}

/**
 * Decisão de instalação para a fonte Home Server.
 *
 * Transição segura: servidor antigo que ainda não envia `apk_sha256`/
 * `apk_size_bytes`/`version_code` (o espelho `mobile_version.json` grava
 * `null` até o APK da release existir) NÃO quebra o app — `available` e
 * `required` continuam verdadeiros para a UI avisar — mas `installable`
 * fica false. O caminho de instalação continua sendo o manifesto estático
 * (`updateManifest.ts`, SHA-256 obrigatório desde o schema) ou a publicação
 * do hash pelo servidor. Nunca instalar APK sem hash conferido depois do
 * download (`verifyDownloadedApk`).
 */
export interface InstalledAppInfo {
  versionName: string;
  versionCode: number;
  /** Opcionais: sem eles, channel/runtime/application_id não são conferidos. */
  channel?: "stable" | "beta";
  runtimeVersion?: string;
  applicationId?: string;
}

export function evaluateMobileVersionUpdate(
  info: MobileVersionInfo,
  installed: InstalledAppInfo,
): MobileUpdateEvaluation {
  const required =
    Boolean(info.mandatory) ||
    isUpdateRequired(installed.versionName, info) ||
    // Piso técnico por versionCode, como no manifesto: instalado abaixo do
    // mínimo suportado = obrigatório, mesmo sem mandatory/min_required.
    (info.minimum_supported_version_code !== undefined &&
      installed.versionCode < info.minimum_supported_version_code);
  const runtimeCompatible =
    info.runtime_version !== undefined && installed.runtimeVersion !== undefined
      ? info.runtime_version === installed.runtimeVersion
      : null;
  const semverCmp = compareVersions(info.latest_version, installed.versionName);

  if (semverCmp < 0 || (info.version_code !== undefined && info.version_code < installed.versionCode)) {
    return { available: false, required: false, installable: false, runtimeCompatible, blockers: ["downgrade_or_equal"], reason: "downgrade_blocked" };
  }
  if (
    semverCmp === 0 &&
    (info.version_code === undefined || info.version_code === installed.versionCode) &&
    // Abaixo do mínimo suportado não é "já atual": cai no fluxo normal
    // para available/required/blockers refletirem a obrigação.
    !(info.minimum_supported_version_code !== undefined &&
      installed.versionCode < info.minimum_supported_version_code)
  ) {
    return { available: false, required: false, installable: false, runtimeCompatible, blockers: [], reason: "already_current" };
  }

  const blockers: MobileUpdateBlocker[] = [];
  if (!info.download_url) blockers.push("no_download_url");
  else if (!isAcceptableDownloadUrl(info.download_url)) {
    // Info montada sem passar pelo parse também não instala de host
    // qualquer / protocol-relative / backslash.
    blockers.push("download_url_untrusted");
  }
  // Canal stable nunca recebe build beta (beta pode receber stable) —
  // mesma regra de evaluateUpdate no manifesto.
  if (installed.channel === "stable" && info.channel !== undefined && info.channel !== "stable") {
    blockers.push("channel_mismatch");
  }
  if (
    info.application_id !== undefined &&
    installed.applicationId !== undefined &&
    info.application_id !== installed.applicationId
  ) {
    blockers.push("application_id_mismatch");
  }
  if (info.apk_sha256 === undefined || info.apk_sha256 === null || info.apk_sha256 === "") {
    blockers.push("apk_sha256_missing");
  } else if (!SHA256.test(info.apk_sha256)) {
    blockers.push("apk_sha256_invalid");
  }
  if (info.apk_size_bytes === undefined || info.apk_size_bytes === null) {
    blockers.push("apk_size_bytes_missing");
  } else if (info.apk_size_bytes < MIN_APK_BYTES || info.apk_size_bytes > MAX_APK_BYTES) {
    blockers.push("apk_size_bytes_implausible");
  }
  if (info.version_code === undefined) {
    // Sem version_code não dá para provar anti-downgrade (semver sozinho
    // nunca decide) — bloqueia a instalação automática.
    blockers.push("version_code_missing");
  } else if (info.version_code <= installed.versionCode) {
    blockers.push("downgrade_or_equal");
  }

  const installable = blockers.length === 0;
  return {
    available: true,
    required,
    installable,
    runtimeCompatible,
    blockers,
    reason: installable ? "update_installable" : "update_blocked",
  };
}

/** Verdadeiro quando a versão instalada está abaixo do mínimo exigido. */
export function isUpdateRequired(installedVersion: string, info: MobileVersionInfo): boolean {
  return compareVersions(installedVersion, info.min_required) < 0;
}

export interface MobileVersionDeps {
  fetchFn: typeof fetch;
  timeoutMs?: number;
}

const DEFAULT_TIMEOUT_MS = 8_000;

/**
 * Consulta `GET {baseUrl}/api/v1/mobile/version`.
 *
 * `baseUrl` é a raiz do backend (`https://gasflow.home`, sem `:8000`), como em
 * `config.ts`. Falha de rede ou payload inválido não lança: devolve o resultado
 * da validação com `ok: false`, para o app manter o manifesto em cache.
 */
export async function fetchMobileVersion(
  baseUrl: string,
  deps: MobileVersionDeps,
): Promise<MobileVersionParseResult> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), deps.timeoutMs ?? DEFAULT_TIMEOUT_MS);
  try {
    const response = await deps.fetchFn(`${baseUrl.replace(/\/+$/, "")}${MOBILE_VERSION_PATH}`, {
      method: "GET",
      headers: { Accept: "application/json", "Cache-Control": "no-cache" },
      signal: controller.signal,
    });
    if (!response.ok) {
      return { ok: false, info: null, errors: [`HTTP ${response.status}`] };
    }
    return parseMobileVersionInfo(await response.json());
  } catch (error) {
    const message = error instanceof Error ? error.message : "falha de rede";
    return { ok: false, info: null, errors: [message] };
  } finally {
    clearTimeout(timer);
  }
}
