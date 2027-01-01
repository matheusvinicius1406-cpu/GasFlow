/**
 * updateService — orquestra a checagem de atualização.
 *
 * A fonte é o servidor próprio do GasFlow: manifesto em
 * `/updates/mobile/{channel}.json` e APK em `/updates/releases/...`.
 * A consulta é não bloqueante: timeout por tentativa, retry com backoff
 * exponencial e cache do último manifesto válido. Cache NUNCA é aceito sem
 * revalidação (schema + assinatura + anti-replay).
 *
 * Módulo puro (fetch e storage injetados) para rodar em `node --test` e no app.
 */

import type {
  CurrentAppInfo,
  UpdateEvaluation,
  UpdateManifest,
} from "./updateManifest.ts";
import {
  manifestUrlForChannel,
  parseUpdateManifest,
  evaluateUpdate,
} from "./updateManifest.ts";
import type { ManifestStorage } from "./updateCache.ts";
import {
  canonicalManifestPayload,
  evaluateManifestSignature,
  type ManifestSignatureConfig,
  type ManifestSignatureStatus,
  type ManifestSignatureVerifier,
} from "./manifestSignature.ts";
import { readCachedManifest, writeCachedManifest } from "./updateCache.ts";

export type UpdateCheckStatus = "update" | "none" | "offline" | "error";
type ManifestReplayDecision = "accept" | "older" | "divergent";
export type UpdateCheckSource = "network" | "cache" | null;

export interface UpdateCheckOutcome {
  /** Resultado da política de assinatura do manifesto aceito (ou do recusado). */
  signatureStatus?: ManifestSignatureStatus | null;
  status: UpdateCheckStatus;
  manifest: UpdateManifest | null;
  evaluation: UpdateEvaluation | null;
  source: UpdateCheckSource;
  error: string | null;
  checkedAt: number;
}

export interface UpdateServiceDeps {
  fetchFn: typeof fetch;
  storage: ManifestStorage;
  now?: () => number;
  urlForChannel?: (channel: CurrentAppInfo["channel"]) => string;
  timeoutMs?: number;
  androidSdk?: number;
  /** Tentativas totais da consulta (backoff exponencial entre elas). */
  maxAttempts?: number;
  /** Atraso base do backoff; tentativa N espera base * 2^(N-1). */
  retryBaseDelayMs?: number;
  sleep?: (ms: number) => Promise<void>;
  /** Verificador ECDSA (nativo no app; Node crypto nos testes). */
  verifyManifestSignature?: ManifestSignatureVerifier | null;
  /** Override de config p/ testes; produção usa a constante embutida. */
  manifestSignatureConfig?: ManifestSignatureConfig;
}

const DEFAULT_TIMEOUT_MS = 8_000;
const DEFAULT_MAX_ATTEMPTS = 3;
const DEFAULT_RETRY_BASE_DELAY_MS = 150;

function defaultSleep(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

async function fetchJsonOnce(
  url: string,
  fetchFn: typeof fetch,
  timeoutMs: number,
): Promise<unknown> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const response = await fetchFn(url, {
      method: "GET",
      headers: { Accept: "application/json", "Cache-Control": "no-cache" },
      signal: controller.signal,
    });
    if (!response.ok) {
      const error = new Error(`HTTP ${response.status}`) as Error & { httpStatus?: number };
      error.httpStatus = response.status;
      throw error;
    }
    return (await response.json()) as unknown;
  } finally {
    clearTimeout(timer);
  }
}

function shouldRetry(error: unknown): boolean {
  const status = (error as { httpStatus?: number } | null)?.httpStatus;
  if (typeof status === "number") {
    // 4xx (exceto timeout/rate limit) é resposta definitiva: não répete.
    return !(status >= 400 && status < 500 && status !== 408 && status !== 429);
  }
  return true;
}

async function fetchJson(
  url: string,
  fetchFn: typeof fetch,
  timeoutMs: number,
  maxAttempts: number,
  retryBaseDelayMs: number,
  sleep: (ms: number) => Promise<void>,
): Promise<unknown> {
  const attempts = Math.max(1, maxAttempts);
  let lastError: unknown = new Error("falha de rede");
  for (let attempt = 1; attempt <= attempts; attempt += 1) {
    try {
      return await fetchJsonOnce(url, fetchFn, timeoutMs);
    } catch (error) {
      lastError = error;
      if (attempt >= attempts || !shouldRetry(error)) break;
      const delay = Math.max(0, retryBaseDelayMs) * 2 ** (attempt - 1);
      if (delay > 0) await sleep(delay);
    }
  }
  throw lastError;
}

function buildOutcome(
  status: UpdateCheckStatus,
  manifest: UpdateManifest | null,
  evaluation: UpdateEvaluation | null,
  source: UpdateCheckSource,
  error: string | null,
  checkedAt: number,
  signatureStatus: ManifestSignatureStatus | null = null,
): UpdateCheckOutcome {
  return { status, manifest, evaluation, source, error, checkedAt, signatureStatus };
}

/**
 * Consulta o manifesto do canal, valida e decide.
 *
 * - rede OK + manifesto válido → `update` ou `none`
 * - rede OK + manifesto inválido → tenta cache; senão `error`
 * - rede falhou → tenta cache; senão `offline`
 */
export async function checkForAppUpdate(
  current: CurrentAppInfo,
  deps: UpdateServiceDeps,
): Promise<UpdateCheckOutcome> {
  const checkedAt = deps.now ? deps.now() : Date.now();
  const url = (deps.urlForChannel ?? manifestUrlForChannel)(current.channel);
  const timeoutMs = deps.timeoutMs ?? DEFAULT_TIMEOUT_MS;
  const maxAttempts = deps.maxAttempts ?? DEFAULT_MAX_ATTEMPTS;
  const retryBaseDelayMs = deps.retryBaseDelayMs ?? DEFAULT_RETRY_BASE_DELAY_MS;
  const sleep = deps.sleep ?? defaultSleep;

  let networkError: string | null = null;
  let invalidManifest = false;
  let replay: ManifestReplayDecision = "accept";

  try {
    const raw = await fetchJson(url, deps.fetchFn, timeoutMs, maxAttempts, retryBaseDelayMs, sleep);
    const parsed = parseUpdateManifest(raw, {
      expectedApplicationId: currentApplicationId(),
    });
    if (parsed.ok && parsed.manifest) {
      // Assinatura (Onda 2): assinado inválido/não verificável é recusado
      // ANTES de cachear/avaliar — nunca vira "legado". Sem assinatura
      // segue o legado enquanto REQUIRE_MANIFEST_SIGNATURE for false.
      const sig = await evaluateManifestSignature(
        parsed.manifest,
        deps.verifyManifestSignature,
        deps.manifestSignatureConfig,
      );
      if (!sig.ok) {
        invalidManifest = true;
        networkError = `manifesto recusado: ${sig.status}`;
      } else if ((replay = await evaluateManifestReplay(deps, current, parsed.manifest)) !== "accept") {
        // Anti-replay: manifesto válido (mesmo assinado) com version_code
        // MENOR que o maior já aceito neste canal, ou MESMO version_code com
        // conteúdo diferente (ou perda de assinatura), é recusado — não
        // substitui o cache nem é oferecido. Republicar correção = subir
        // version_code; o mesmo manifesto repetido é idempotente.
        invalidManifest = true;
        networkError =
          replay === "older"
            ? "manifesto recusado: replay de versão anterior à já vista"
            : "manifesto recusado: mesmo version_code com conteúdo diferente do já aceito";
      } else {
        await writeCachedManifest(deps.storage, parsed.manifest);
        const evaluation = evaluateUpdate(parsed.manifest, current, deps.androidSdk ?? 0);
        return buildOutcome(
          evaluation.available ? "update" : "none",
          parsed.manifest,
          evaluation,
          "network",
          null,
          checkedAt,
          sig.status,
        );
      }
    } else {
      invalidManifest = true;
      networkError = `manifesto inválido: ${parsed.errors.join(", ")}`;
    }
  } catch (error) {
    networkError = error instanceof Error ? error.message : "falha de rede";
  }

  const cachedRaw = await readCachedManifest(deps.storage, current.channel);
  if (cachedRaw !== null) {
    const cached = parseUpdateManifest(cachedRaw, {
      expectedApplicationId: currentApplicationId(),
    });
    if (cached.ok && cached.manifest) {
      // Cache também reverifica a assinatura: storage local não é confiança.
      const sig = await evaluateManifestSignature(
        cached.manifest,
        deps.verifyManifestSignature,
        deps.manifestSignatureConfig,
      );
      if (sig.ok) {
        const evaluation = evaluateUpdate(cached.manifest, current, deps.androidSdk ?? 0);
        return buildOutcome(
          evaluation.available ? "update" : "offline",
          cached.manifest,
          evaluation,
          "cache",
          networkError,
          checkedAt,
          sig.status,
        );
      }
      networkError = `manifesto em cache recusado: ${sig.status}`;
    }
  }

  return buildOutcome(
    invalidManifest ? "error" : "offline",
    null,
    null,
    null,
    networkError,
    checkedAt,
  );
}

/**
 * Política anti-replay do manifesto por canal, comparada ao cache revalidado
 * (parse + assinatura) do canal atual:
 *
 * - version_code MAIOR que o do cache: aceito (upgrade);
 * - version_code MENOR: `older` — replay de versão anterior;
 * - version_code IGUAL: aceito só se o payload canônico for idêntico
 *   (repetição idempotente do mesmo manifesto/artefato). Conteúdo diferente
 *   (`divergent`) ou perda de assinatura de um manifesto que era assinado
 *   são recusados — corrigir a mesma versão exige subir version_code;
 * - sem cache válido não há referência: a primeira instalação depende de
 *   HTTPS/pinagem + (quando assinado) da assinatura verificada antes.
 *
 * Reinstalação da mesma versão instalada e retomada de instalação
 * interrompida continuam bloqueadas/tratadas por `evaluateUpdate`,
 * `verifyDownloadedApk` e pelo estado do `useAppUpdate` (resume reverifica
 * assinatura, hash, tamanho e signer do APK antes de instalar).
 */
async function evaluateManifestReplay(
  deps: UpdateServiceDeps,
  current: CurrentAppInfo,
  networkManifest: UpdateManifest,
): Promise<ManifestReplayDecision> {
  const cachedRaw = await readCachedManifest(deps.storage, current.channel);
  if (cachedRaw === null) return "accept";
  const cached = parseUpdateManifest(cachedRaw, {
    expectedApplicationId: currentApplicationId(),
  });
  if (!cached.ok || !cached.manifest) return "accept";
  if (cached.manifest.channel !== networkManifest.channel) return "accept";
  const sig = await evaluateManifestSignature(
    cached.manifest,
    deps.verifyManifestSignature,
    deps.manifestSignatureConfig,
  );
  if (!sig.ok) return "accept";
  if (networkManifest.version_code < cached.manifest.version_code) return "older";
  if (networkManifest.version_code === cached.manifest.version_code) {
    const sameFields =
      canonicalManifestPayload(networkManifest) === canonicalManifestPayload(cached.manifest);
    const signatureDowngrade =
      Boolean(cached.manifest.manifest_signature) && !networkManifest.manifest_signature;
    if (!sameFields || signatureDowngrade) return "divergent";
  }
  return "accept";
}

/** Nome de arquivo estável para o APK baixado (sem path do usuário). */
export function updateFileName(manifest: UpdateManifest): string {
  return `GasFlowDriver-${manifest.version_name}-${manifest.version_code}.apk`;
}

/**
 * Mantido em um único lugar para o app e os testes usarem o mesmo app id.
 * (Import indireto evita ciclo com o módulo de manifesto.)
 */
function currentApplicationId(): string {
  return "com.gasflowdriver";
}
