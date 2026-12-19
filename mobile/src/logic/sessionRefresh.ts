/**
 * sessionRefresh — renovação segura de sessão no app do entregador.
 *
 * O backend já implementa `POST /auth/refresh` com rotação e detecção de
 * reuso (refresh reapresentado revoga a família). Este módulo é o lado cliente:
 *
 * - **proativo**: renova quando o `exp` do access token está a menos de 2 min;
 * - **reativo**: um 401 renova e repete a requisição UMA vez;
 * - **single-flight**: N chamadas concorrentes geram UMA renovação;
 * - **sem regressão offline**: erro de rede na renovação NÃO encerra a sessão;
 *   só o 401 do refresh (token inválido/expirado/reusado) chama `onExpired`;
 * - **sem log**: nenhum token é registrado.
 *
 * Módulo puro: fetch, relógio, storage e callbacks são injetados.
 * A troca de tokens é persistida pelo chamador (Keystore) via `saveTokens`.
 */

import { RefreshRejectedError, refreshSession } from "./api.ts";
import { needsRefresh } from "./jwt.ts";

export interface SessionTokens {
  accessToken: string | null;
  refreshToken: string | null;
}

export interface SessionFetchDeps {
  /** fetch cru (sem autenticação) usado na renovação. */
  fetchFn: typeof fetch;
  getBaseUrl: () => string | null;
  getTokens: () => SessionTokens;
  /** Persiste o par novo no Keystore e no store — nunca em log. */
  saveTokens: (tokens: {
    accessToken: string;
    refreshToken: string;
    relayDriverToken?: string;
  }) => Promise<void> | void;
  /** Refresh recusado (401): voltar ao login, preservando a fila offline. */
  onExpired: () => void;
  now?: () => number;
  /** Margem de renovação proativa (default 2 min). */
  skewMs?: number;
  /**
   * Destino pode receber o access token? Default: sempre.
   * O app restringe ao Home Server: o relay tem token próprio
   * (`X-Relay-Token`) e nunca deve ver o JWT do entregador.
   */
  shouldAttachAuth?: (url: string) => boolean;
}

export interface SessionFetch {
  /** `fetch` autenticado, com renovação proativa e retry único no 401. */
  fetchFn: typeof fetch;
  /** Renovação explícita (mesma trava single-flight). */
  refreshNow: () => Promise<boolean>;
}

function urlOf(input: RequestInfo | URL): string {
  if (typeof input === "string") return input;
  if (typeof URL !== "undefined" && input instanceof URL) return input.toString();
  return (input as Request).url ?? "";
}

/** Login/refresh não levam token antigo nem entram no retry. */
function isAuthEndpoint(url: string): boolean {
  return /\/auth\/(login|refresh)\b/.test(url);
}

function mergeHeaders(raw: RequestInit["headers"]): Record<string, string> {
  const headers: Record<string, string> = {};
  if (!raw) return headers;
  if (Array.isArray(raw)) {
    for (const [key, value] of raw) headers[key] = value;
    return headers;
  }
  if (typeof (raw as Headers).forEach === "function") {
    (raw as Headers).forEach((value: string, key: string) => {
      headers[key] = value;
    });
    return headers;
  }
  return { ...(raw as Record<string, string>) };
}

function withBearer(init: RequestInit | undefined, token: string | null): RequestInit {
  const headers = mergeHeaders(init?.headers);
  if (token) headers.Authorization = `Bearer ${token}`;
  else delete headers.Authorization;
  return { ...init, headers };
}

export function createSessionFetch(deps: SessionFetchDeps): SessionFetch {
  const now = deps.now ?? (() => Date.now());
  const skewMs = deps.skewMs ?? 120_000;
  let inflight: Promise<boolean> | null = null;

  const refreshNow = (): Promise<boolean> => {
    if (inflight) return inflight;

    const run = (async (): Promise<boolean> => {
      const { refreshToken } = deps.getTokens();
      const baseUrl = deps.getBaseUrl();
      if (!refreshToken || !baseUrl) return false;

      try {
        const pair = await refreshSession(deps.fetchFn, baseUrl, refreshToken);
        await deps.saveTokens({
          accessToken: pair.access_token,
          refreshToken: pair.refresh_token,
          ...(pair.relay_driver_token ? { relayDriverToken: pair.relay_driver_token } : {}),
        });
        return true;
      } catch (error) {
        // 401 = refresh inválido/expirado/reusado: sessão acabou.
        // Rede/timeout = sessão continua; a próxima tentativa decide.
        if (error instanceof RefreshRejectedError) deps.onExpired();
        return false;
      }
    })();

    inflight = run;
    void run.finally(() => {
      if (inflight === run) inflight = null;
    });
    return run;
  };

  const fetchFn = (async (input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
    const url = urlOf(input);
    if (isAuthEndpoint(url)) return deps.fetchFn(input, init);
    if (deps.shouldAttachAuth && !deps.shouldAttachAuth(url)) {
      // Relay/terceiros: sem JWT, sem renovação, sem retry.
      return deps.fetchFn(input, init);
    }

    let { accessToken, refreshToken } = deps.getTokens();

    // Renovação proativa: evita o 401 quando o token está perto de vencer.
    if (accessToken && refreshToken && needsRefresh(accessToken, now(), skewMs)) {
      if (await refreshNow()) accessToken = deps.getTokens().accessToken;
    }

    let response = await deps.fetchFn(input, withBearer(init, accessToken));

    if (response.status === 401 && deps.getTokens().refreshToken) {
      const renewed = await refreshNow();
      if (renewed) {
        response = await deps.fetchFn(input, withBearer(init, deps.getTokens().accessToken));
      }
    }

    return response;
  }) as typeof fetch;

  return { fetchFn, refreshNow };
}
