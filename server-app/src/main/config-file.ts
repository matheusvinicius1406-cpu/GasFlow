import { normalizeBaseUrl } from './net'

/**
 * Configuração persistida do GasFlow Server.
 *
 * O único dado é a URL base. Não existe propriedade capaz de afetar a
 * política de TLS: configurações antigas com `allowSelfSigned` são lidas e
 * descartadas, nunca interpretadas como autorização para ignorar certificados.
 */
export interface ServerConfig {
  /** Base do Home Server, sem barra final. Ex.: https://gasflow.home */
  baseUrl: string
}

export const DEFAULT_CONFIG: ServerConfig = Object.freeze({
  // Hostname coberto pelo certificado da CA interna do Caddy (Caddyfile:
  // `gasflow.home, {$GASFLOW_LAN_IP}`). `127.0.0.1` fica fora do SAN.
  baseUrl: 'https://gasflow.home',
})

/**
 * Lê uma configuração já parseada de forma tolerante (usada no boot).
 * Nunca lança: campo inválido ou ausente cai no padrão, preservando o
 * restante da configuração válida.
 */
export function sanitizeStoredConfig(input: unknown): ServerConfig {
  if (typeof input !== 'object' || input === null) {
    return { ...DEFAULT_CONFIG }
  }
  const candidate = input as Record<string, unknown>
  let baseUrl = DEFAULT_CONFIG.baseUrl
  if (typeof candidate.baseUrl === 'string') {
    try {
      baseUrl = normalizeBaseUrl(candidate.baseUrl)
    } catch {
      baseUrl = DEFAULT_CONFIG.baseUrl
    }
  }
  // Propriedades desconhecidas (incluindo allowSelfSigned) são descartadas.
  return { baseUrl }
}

/** Parse tolerante do arquivo persistido. JSON inválido cai no padrão. */
export function parseConfigJson(raw: string): ServerConfig {
  try {
    return sanitizeStoredConfig(JSON.parse(raw))
  } catch {
    return { ...DEFAULT_CONFIG }
  }
}

/**
 * Valida uma gravação vinda do renderer. URL inválida lança; propriedades
 * extras são descartadas. Não há como gravar opções de TLS por aqui.
 */
export function buildConfig(input: unknown): ServerConfig {
  if (typeof input !== 'object' || input === null) {
    throw new Error('Configuração inválida')
  }
  const candidate = input as Record<string, unknown>
  return { baseUrl: normalizeBaseUrl(candidate.baseUrl) }
}

/** Serializa apenas o contrato atual; nunca reintroduz campos legados. */
export function serializeConfig(config: ServerConfig): string {
  return JSON.stringify({ baseUrl: config.baseUrl }, null, 2)
}
