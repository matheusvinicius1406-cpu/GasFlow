import path from 'node:path'
import { fileURLToPath } from 'node:url'

export interface NavigationPolicy {
  /** URL do Vite, apenas quando definida explicitamente para desenvolvimento. */
  devServerUrl?: string
  /** Caminho absoluto do index.html compilado do renderer. */
  rendererFile: string
}

function normalizeFilePath(filePath: string): string {
  const resolved = path.resolve(filePath)
  // Windows compara caminhos sem diferenciar maiúsculas de minúsculas.
  return process.platform === 'win32' ? resolved.toLowerCase() : resolved
}

/**
 * Decide se uma navegação pode ocorrer na janela principal.
 *
 * Produção: somente o arquivo exato do renderer compilado (hash/query não
 * mudam o caminho). Desenvolvimento: somente a origem do servidor Vite
 * passado explicitamente em `GASFLOW_SERVER_DEV_URL`. Qualquer outro
 * `file://`, host, esquema ou URL malformada é bloqueado.
 */
export function isAllowedNavigation(rawUrl: string, policy: NavigationPolicy): boolean {
  let url: URL
  try {
    url = new URL(rawUrl)
  } catch {
    return false
  }

  if (policy.devServerUrl) {
    try {
      const dev = new URL(policy.devServerUrl)
      const isHttp = url.protocol === 'http:' || url.protocol === 'https:'
      if (isHttp && url.origin === dev.origin) return true
    } catch {
      // URL de desenvolvimento inválida não habilita nada.
    }
  }

  if (url.protocol !== 'file:') return false
  // Bloqueia hosts remotos/UNC; o renderer é sempre local.
  if (url.host !== '' && url.host !== 'localhost') return false

  try {
    const target = normalizeFilePath(fileURLToPath(url))
    return target === normalizeFilePath(policy.rendererFile)
  } catch {
    return false
  }
}
