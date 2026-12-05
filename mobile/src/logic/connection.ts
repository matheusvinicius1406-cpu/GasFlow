/**
 * connection — resolução do canal ativo do App do Entregador.
 *
 * Ordem de produto: endpoint público (HTTPS) → fallback LAN comprovado →
 * offline (fila local). O probe tem timeout curto e roda em paralelo, para o
 * boot não ficar refém de um host fora do ar.
 *
 * Módulo puro: fetch injetado, testável via node --test.
 */

export interface ConnectionTargets {
  lan?: { baseUrl: string } | null;
  /** relayToken: token compartilhado do relay (X-Relay-Token) p/ o rastreamento na nuvem (F2.5). */
  cloud?: { baseUrl: string; relayToken?: string } | null;
}

export type ConnectionMode = "lan" | "cloud" | "offline";

export interface ResolvedConnection {
  mode: ConnectionMode;
  baseUrl: string | null;
}

/** Um endpoint candidato já com o modo que ele representa. */
export interface ConnectionCandidate {
  baseUrl: string;
  mode: Exclude<ConnectionMode, "offline">;
  relayToken?: string;
}

const PROBE_TIMEOUT_MS = 3_000;

async function probe(baseUrl: string, fetchFn: typeof fetch): Promise<boolean> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), PROBE_TIMEOUT_MS);
  try {
    const res = await fetchFn(`${baseUrl.replace(/\/+$/, "")}/health`, { signal: controller.signal });
    return res.ok;
  } catch {
    return false;
  } finally {
    clearTimeout(timer);
  }
}

/**
 * Resolve o alvo ativo tentando LAN → nuvem (compatibilidade com chamadas
 * antigas). Prefira `resolveCandidates` para a ordem pública → LAN.
 */
export async function resolveConnection(
  targets: ConnectionTargets,
  fetchFn: typeof fetch,
): Promise<ResolvedConnection> {
  if (targets.lan?.baseUrl && (await probe(targets.lan.baseUrl, fetchFn))) {
    return { mode: "lan", baseUrl: targets.lan.baseUrl };
  }
  if (targets.cloud?.baseUrl && (await probe(targets.cloud.baseUrl, fetchFn))) {
    return { mode: "cloud", baseUrl: targets.cloud.baseUrl };
  }
  return { mode: "offline", baseUrl: null };
}

/**
 * Sonda todos os candidatos em paralelo e devolve o primeiro que responder
 * `health` 200, respeitando a ordem de preferência da lista. O tempo total é
 * limitado a um único timeout (não soma por candidato).
 */
export async function resolveCandidates(
  candidates: ConnectionCandidate[],
  fetchFn: typeof fetch,
): Promise<ResolvedConnection> {
  if (candidates.length === 0) return { mode: "offline", baseUrl: null };

  const results = await Promise.all(
    candidates.map(async (candidate) => ({
      candidate,
      ok: await probe(candidate.baseUrl, fetchFn),
    })),
  );

  const winner = results.find((r) => r.ok);
  if (!winner) return { mode: "offline", baseUrl: null };
  return { mode: winner.candidate.mode, baseUrl: winner.candidate.baseUrl };
}
