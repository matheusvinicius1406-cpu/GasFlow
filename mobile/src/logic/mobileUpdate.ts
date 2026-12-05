/**
 * mobileUpdate — contrato tipado do endpoint de versão servido pelo Home Server.
 *
 * O caminho principal de OTA do APK continua sendo o manifesto estático
 * (`updateManifest.ts`, GitHub Pages + Releases): não depende do servidor de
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
 *
 * Módulo puro (fetch e relógio injetados) — roda em `node --test` e no app.
 */

/** Mesma rota usada por `api.ts` para o backend (prefixo `/api` não é stripado). */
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
  mandatory?: boolean;
  apk_sha256?: string;
  apk_size_bytes?: number;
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
  if (value.startsWith("/")) return true; // servido pelo próprio backend/proxy
  try {
    const url = new URL(value);
    return url.protocol === "https:";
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
  if (runtimeVersion !== undefined) {
    if (typeof runtimeVersion !== "string" || !RUNTIME_VERSION.test(runtimeVersion)) {
      errors.push("runtime_version inválido");
    } else {
      integrity.runtime_version = runtimeVersion;
    }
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
