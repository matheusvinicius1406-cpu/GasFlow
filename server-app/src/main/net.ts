/**
 * Normalização/validação da URL do Home Server.
 *
 * Módulo puro (sem Electron) para ser testável fora do processo principal.
 * Regras: apenas http/https, sem credenciais embutidas, sem query/fragmento,
 * host remoto exige HTTPS (HTTP só em loopback), sem barra final.
 */
export function normalizeBaseUrl(raw: unknown): string {
  if (typeof raw !== 'string' || raw.trim() === '') {
    throw new Error('URL do servidor vazia')
  }
  let url: URL
  try {
    url = new URL(raw.trim())
  } catch {
    throw new Error('URL do servidor inválida')
  }
  if (url.protocol !== 'http:' && url.protocol !== 'https:') {
    throw new Error('Apenas http ou https são aceitos')
  }
  if (url.username || url.password) {
    throw new Error('A URL não pode conter credenciais')
  }
  if (url.search || url.hash) {
    throw new Error('A URL não pode conter query string ou fragmento')
  }
  const loopback = ['localhost', '127.0.0.1', '::1', '[::1]'].includes(url.hostname)
  if (!loopback && url.protocol !== 'https:') {
    throw new Error('Host remoto exige HTTPS')
  }
  return `${url.origin}${url.pathname.replace(/\/+$/, '')}`
}
