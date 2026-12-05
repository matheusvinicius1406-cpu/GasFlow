/**
 * connectionManager — orquestra o probe do Home Server e publica o estado.
 *
 * O app não pergunta endereço ao entregador: tenta o endpoint público e, se o
 * build tiver fallback LAN homologado, tenta a LAN. Sem resposta, entra em
 * offline e a fila local assume.
 */

import { resolveCandidates, type ResolvedConnection } from "./connection";
import { useConnectionStore } from "./connectionStore";
import { getConnectionCandidates, endpointHost } from "./endpoints";

/** Sonda os candidatos e atualiza o store. Nunca lança. */
export async function refreshConnection(fetchFn: typeof fetch = fetch): Promise<ResolvedConnection> {
  const store = useConnectionStore.getState();
  store.beginCheck();

  try {
    const resolved = await resolveCandidates(getConnectionCandidates(), fetchFn);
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
