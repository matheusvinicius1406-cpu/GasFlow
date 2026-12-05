/**
 * connection — fallback de conexão do App do Entregador (prompt 2.2):
 *   1. LAN (WiFi do depósito)  → http://{ip}:{port}
 *   2. Nuvem (relay Fly.io)    → https://relay
 *   3. Offline                 → fila local
 *
 * Módulo puro: fetch injetado. Decisão baseada em health check (3s timeout).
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
/** Uma falha isolada não deve derrubar o app para offline: tenta 2x. */
const PROBE_ATTEMPTS = 2;
const PROBE_RETRY_DELAY_MS = 400;

async function probeHealthOnce(baseUrl: string, fetchFn: typeof fetch): Promise<boolean> {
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
 * Sonda `/health` de um endereço, com nova tentativa em caso de falha.
 *
 * Uma única falha (timeout de 3s ou oscilação de rede) não deve colocar o app
 * em offline; só desiste depois de `PROBE_ATTEMPTS` tentativas.
 * Exportado para o monitor de conexão.
 */
export async function probeHealth(baseUrl: string, fetchFn: typeof fetch): Promise<boolean> {
  for (let attempt = 1; attempt <= PROBE_ATTEMPTS; attempt++) {
    if (await probeHealthOnce(baseUrl, fetchFn)) return true;
    if (attempt < PROBE_ATTEMPTS) {
      await new Promise((resolve) => setTimeout(resolve, PROBE_RETRY_DELAY_MS));
    }
  }
  return false;
}

/**
 * Resolve o alvo ativo: tenta LAN → nuvem → offline.
 * `prefer` permite re-tentar LAN periodicamente sem degradar a UX.
 */
export async function resolveConnection(
  targets: ConnectionTargets,
  fetchFn: typeof fetch,
): Promise<ResolvedConnection> {
  if (targets.lan?.baseUrl && (await probeHealth(targets.lan.baseUrl, fetchFn))) {
    return { mode: "lan", baseUrl: targets.lan.baseUrl };
  }
  if (targets.cloud?.baseUrl && (await probeHealth(targets.cloud.baseUrl, fetchFn))) {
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
      ok: await probeHealth(candidate.baseUrl, fetchFn),
    })),
  );

  const winner = results.find((r) => r.ok);
  if (!winner) return { mode: "offline", baseUrl: null };
  return { mode: winner.candidate.mode, baseUrl: winner.candidate.baseUrl };
}
