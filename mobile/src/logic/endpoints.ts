/**
 * endpoints — fonte ÚNICA dos endereços de servidor do App do Entregador.
 *
 * Regras de produto:
 *  - O entregador NUNCA digita IP, porta ou localhost.
 *  - O endpoint público (HTTPS) é sempre o primeiro candidato.
 *  - Um fallback de LAN só existe quando o build define
 *    `lanFallbackBaseUrl` em `mobile/version.json` (Home Server local).
 *  - Nada aqui desativa validação de TLS nem ignora erros de certificado.
 */

import { APP_VERSION } from "../generated/version.ts";
import type { ConnectionCandidate } from "./connection";

/** Endpoint público oficial do Home Server (HTTPS + certificado válido). */
export const PUBLIC_BASE_URL = (APP_VERSION.publicBaseUrl ?? "").trim();

/**
 * Fallback LAN opcional (ex.: Home Server na mesma rede do depósito).
 * Vazio em produção. Definido no build via `version.json`.
 *
 * A URL precisa ter vindo de um build homologado — não é configurada pelo
 * entregador e nunca é `localhost`/`127.0.0.1`/`10.0.2.2`.
 */
export const LAN_FALLBACK_BASE_URL = (APP_VERSION.lanFallbackBaseUrl ?? "").trim();

function isLoopback(url: string): boolean {
  return /^https?:\/\/(localhost|127\.0\.0\.1|0\.0\.0\.0|10\.0\.2\.2)(:|\/|$)/i.test(url);
}

/**
 * Candidatos na ordem de preferência: público primeiro, LAN depois.
 * Endereços de loopback são descartados por política — mesmo que um build
 * antigo os tenha deixado no version.json.
 */
export function getConnectionCandidates(): ConnectionCandidate[] {
  const candidates: ConnectionCandidate[] = [];
  if (/^https:\/\/[^\s]+$/i.test(PUBLIC_BASE_URL)) {
    candidates.push({ baseUrl: PUBLIC_BASE_URL, mode: "cloud" });
  }

  const lan = LAN_FALLBACK_BASE_URL.replace(/\/+$/, "");
  if (lan && !isLoopback(lan) && lan !== PUBLIC_BASE_URL) {
    candidates.push({ baseUrl: lan, mode: "lan" });
  }
  return candidates;
}

/** Host legível para exibição (sem expor caminho/token). */
export function endpointHost(url: string | null | undefined): string {
  if (!url) return "";
  const match = /^https?:\/\/([^/?#\s]+)/i.exec(url.trim());
  return match ? match[1] : url;
}
