/**
 * updateService — orquestra a checagem de atualização.
 *
 * Independente do Home Server: o manifesto vive no GitHub Pages e o APK nas
 * Releases. Se a rede falhar, o último manifesto válido em cache ainda permite
 * avisar o entregador — mas cache NUNCA é aceito sem revalidação.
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
  evaluateManifestSignature,
  type ManifestSignatureConfig,
  type ManifestSignatureStatus,
  type ManifestSignatureVerifier,
} from "./manifestSignature.ts";
import { readCachedManifest, writeCachedManifest } from "./updateCache.ts";

export type UpdateCheckStatus = "update" | "none" | "offline" | "error";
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
  /** Verificador ECDSA (nativo no app; Node crypto nos testes). */
  verifyManifestSignature?: ManifestSignatureVerifier | null;
  /** Override de config p/ testes; produção usa a constante embutida. */
  manifestSignatureConfig?: ManifestSignatureConfig;
}

const DEFAULT_TIMEOUT_MS = 8_000;

async function fetchJson(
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
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    return (await response.json()) as unknown;
  } finally {
    clearTimeout(timer);
  }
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

  let networkError: string | null = null;
  let invalidManifest = false;

  try {
    const raw = await fetchJson(url, deps.fetchFn, timeoutMs);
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
      } else if (await isReplayOfOlderManifest(deps, current, parsed.manifest)) {
        // Anti-replay: manifesto válido (mesmo assinado) com version_code
        // MENOR que o maior já visto/cacheado neste canal não substitui o
        // cache nem é oferecido — replay de manifesto antigo (ex.: versão
        // vulnerável com mandatory) cai para o cache mais novo abaixo.
        // Rollback legítimo do dono = publicar version_code MAIOR.
        invalidManifest = true;
        networkError = "manifesto recusado: replay de versão anterior à já vista";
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
 * O manifesto da rede é replay de uma versão anterior à maior já aceita
 * neste canal? Compara com o cache revalidado (parse + assinatura) do
 * canal atual. Sem cache válido não há referência — primeira instalação
 * continua dependendo de HTTPS/assinatura (risco residual documentado).
 */
async function isReplayOfOlderManifest(
  deps: UpdateServiceDeps,
  current: CurrentAppInfo,
  networkManifest: UpdateManifest,
): Promise<boolean> {
  const cachedRaw = await readCachedManifest(deps.storage, current.channel);
  if (cachedRaw === null) return false;
  const cached = parseUpdateManifest(cachedRaw, {
    expectedApplicationId: currentApplicationId(),
  });
  if (!cached.ok || !cached.manifest) return false;
  if (cached.manifest.channel !== networkManifest.channel) return false;
  if (networkManifest.version_code >= cached.manifest.version_code) return false;
  const sig = await evaluateManifestSignature(
    cached.manifest,
    deps.verifyManifestSignature,
    deps.manifestSignatureConfig,
  );
  return sig.ok;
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
