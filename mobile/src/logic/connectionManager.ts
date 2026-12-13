/**
 * connectionManager — orquestra o probe do Home Server e publica o estado.
 *
 * O app não pergunta endereço ao entregador: tenta o endpoint público e, se o
 * build tiver fallback LAN homologado, tenta a LAN. Sem resposta, entra em
 * offline e a fila local assume.
 */

import { resolveCandidates, type ConnectionCandidate, type ResolvedConnection } from "./connection";
import { useConnectionStore } from "./connectionStore";
import { getConnectionCandidates, endpointHost } from "./endpoints";
import { discoverServer, mergeCandidates } from "./serverDiscovery";

/**
 * Endpoints LAN que o servidor anunciou no último documento de descoberta.
 * Ficam em memória: se o DHCP trocar o IP, o próximo boot os atualiza pelo
 * endpoint público. O IP do build (`lanFallbackBaseUrl`) segue como último
 * recurso para quando não há internet nenhuma.
 */
let discoveredCandidates: ConnectionCandidate[] = [];

export function getDiscoveredCandidates(): ConnectionCandidate[] {
  return [...discoveredCandidates];
}

/** Reseta a lista descoberta (testes/`logout`). */
export function resetDiscoveredCandidates(): void {
  discoveredCandidates = [];
}

async function discoverEndpoints(
  fetchFn: typeof fetch,
  seeds: string[],
): Promise<ConnectionCandidate[]> {
  try {
    const result = await discoverServer(fetchFn, seeds);
    return result.candidates;
  } catch {
    return [];
  }
}

/** Sonda os candidatos e atualiza o store. Nunca lança. */
export async function refreshConnection(fetchFn: typeof fetch = fetch): Promise<ResolvedConnection> {
  const store = useConnectionStore.getState();
  store.beginCheck();

  try {
    const base = getConnectionCandidates();
    const seeds = base.map((candidate) => candidate.baseUrl);

    // Descoberta em paralelo: não atrasa o boot quando o servidor já responde.
    void discoverEndpoints(fetchFn, seeds).then((extra) => {
      if (extra.length) discoveredCandidates = extra;
    });

    let resolved = await resolveCandidates(mergeCandidates(base, discoveredCandidates), fetchFn);

    if (resolved.mode === "offline") {
      // Sem resposta nos candidatos conhecidos: o anúncio do servidor pode ter
      // o IP LAN novo. Vale a espera curta antes de declarar offline.
      const extra = await discoverEndpoints(fetchFn, seeds);
      if (extra.length) {
        discoveredCandidates = extra;
        resolved = await resolveCandidates(mergeCandidates(base, extra), fetchFn);
      }
    }

    useConnectionStore.getState().setConnection(resolved);
    return resolved;
  } catch {
    const offline: ResolvedConnection = { mode: "offline", baseUrl: null };
    useConnectionStore.getState().setConnection(offline);
    return offline;
  }
}

/** Base URL ativa (ou null quando offline). */
export function activeBaseUrl(): string | null {
  return useConnectionStore.getState().connection.baseUrl;
}

export interface ConnectionDisplay {
  /** Rótulo curto para pill/status. */
  label: string;
  /** Linha de apoio (host ou instrução). */
  hint: string;
  tone: "online" | "reconnecting" | "offline";
  canRetry: boolean;
}

export function connectionDisplay(
  mode: ResolvedConnection["mode"],
  checking: boolean,
  reconnecting: boolean,
  baseUrl?: string | null,
): ConnectionDisplay {
  if (checking) {
    return {
      label: "Conectando ao Home Server",
      hint: "Verificando disponibilidade…",
      tone: "reconnecting",
      canRetry: false,
    };
  }
  if (reconnecting) {
    return {
      label: "Reconectando…",
      hint: "Tentando restabelecer o canal com o servidor.",
      tone: "reconnecting",
      canRetry: false,
    };
  }
  if (mode === "offline" || !baseUrl) {
    return {
      label: "Sem conexão",
      hint: "As ações ficam salvas e sincronizam quando o servidor voltar.",
      tone: "offline",
      canRetry: true,
    };
  }
  return {
    label: "Conectado",
    hint: endpointHost(baseUrl) || "Home Server",
    tone: "online",
    canRetry: false,
  };
}
