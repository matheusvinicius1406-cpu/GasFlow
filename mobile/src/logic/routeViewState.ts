/**
 * Estados de dados do dashboard do entregador.
 *
 * Regra do briefing (§5.2): nunca mostrar "0 de 0" enquanto o app carrega ou
 * quando a consulta ao servidor falhou. Cada situação tem um estado próprio:
 *
 *   loading · primeira carga em andamento (nada confirmado ainda)
 *   empty   · servidor respondeu e não há entrega atribuída
 *   ready   · servidor respondeu com entregas
 *   stale   · há snapshot local, mas a última consulta falhou ou está velha
 *   error   · nenhuma consulta deu certo e não há snapshot
 *
 * A função é pura (relógio injetado) para rodar em teste sem RN.
 */

export type RouteViewStatus = "loading" | "empty" | "ready" | "stale" | "error";

export interface RouteViewInput {
  /** Primeira consulta ainda em andamento. */
  loading: boolean;
  /** Existe snapshot para exibir (memória local ou servidor). */
  hasSnapshot: boolean;
  /** Última consulta terminou em erro. */
  lastFetchFailed: boolean;
  /** Última consulta bem-sucedida (epoch ms). */
  lastUpdatedAt: number | null;
  /** Total de entregas do snapshot. */
  count: number;
  /** Modo de conexão resolvido (`offline`, `lan`, `cloud`, `checking`…). */
  connectionMode: string;
  now?: number;
  /** A partir daqui o snapshot é tratado como velho. */
  staleAfterMs?: number;
}

export interface RouteViewState {
  status: RouteViewStatus;
  /** Contadores só podem aparecer quando há dado confirmado. */
  showCounters: boolean;
  /** Título curto do estado (usado no hero). */
  headline: string;
  /** Detalhe em uma linha (o que o entregador deve saber). */
  detail: string | null;
  /** Linha de procedência do dado ("Atualizado às 14:32"). */
  freshness: string | null;
  /** Ação de recuperação disponível (erro/sem conexão). */
  canRetry: boolean;
}

export const STALE_AFTER_MS = 10 * 60 * 1000;

function clockLabel(ms: number): string {
  const date = new Date(ms);
  const hh = String(date.getHours()).padStart(2, "0");
  const mm = String(date.getMinutes()).padStart(2, "0");
  return `${hh}:${mm}`;
}

export function resolveRouteView(input: RouteViewInput): RouteViewState {
  const now = input.now ?? Date.now();
  const staleAfter = input.staleAfterMs ?? STALE_AFTER_MS;
  const offline = input.connectionMode === "offline";
  const age = input.lastUpdatedAt === null ? null : Math.max(0, now - input.lastUpdatedAt);
  const old = age !== null && age > staleAfter;

  // 1. Primeira carga: nenhum contador é verdade ainda.
  if (input.loading && !input.hasSnapshot) {
    return {
      status: "loading",
      showCounters: false,
      headline: "Carregando sua operação",
      detail: "Consultando as entregas do dia no depósito.",
      freshness: null,
      canRetry: false,
    };
  }

  // 2. Sem snapshot e a consulta falhou: erro explícito, nunca "0 de 0".
  if (!input.hasSnapshot && (input.lastFetchFailed || offline)) {
    return {
      status: "error",
      showCounters: false,
      headline: offline ? "Sem conexão com o depósito" : "Não foi possível carregar a rota",
      detail: offline
        ? "As ações continuam salvas no aparelho e sincronizam quando a rede voltar."
        : "Confira o Wi-Fi do depósito e tente de novo.",
      freshness: null,
      canRetry: !offline,
    };
  }

  // 3. Snapshot presente, mas proveniente de consulta falha/velha/offline.
  if (input.hasSnapshot && (offline || input.lastFetchFailed || old)) {
    const reason = offline
      ? "Sem conexão"
      : input.lastFetchFailed
        ? "Sem atualização do servidor"
        : "Dados antigos";
    return {
      status: "stale",
      showCounters: true,
      headline: reason,
      detail: "Mostrando a última rota sincronizada neste aparelho.",
      freshness: age !== null && input.lastUpdatedAt !== null
        ? `Dados de ${clockLabel(input.lastUpdatedAt)}`
        : null,
      canRetry: !offline,
    };
  }

  // 4. Consulta boa e sem entregas: é "aguardando atribuição", não "0 de 0".
  if (input.count === 0) {
    return {
      status: "empty",
      showCounters: false,
      headline: "Sem entregas atribuídas",
      detail: "A operação ainda não enviou entregas para você. Puxe para atualizar.",
      freshness: input.lastUpdatedAt !== null ? `Atualizado às ${clockLabel(input.lastUpdatedAt)}` : null,
      canRetry: true,
    };
  }

  // 5. Operação disponível.
  return {
    status: "ready",
    showCounters: true,
    headline: "Operação disponível",
    detail: null,
    freshness: input.lastUpdatedAt !== null ? `Atualizado às ${clockLabel(input.lastUpdatedAt)}` : null,
    canRetry: true,
  };
}
