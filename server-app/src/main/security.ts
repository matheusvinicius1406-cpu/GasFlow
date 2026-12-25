import fs from 'node:fs'
import tls from 'node:tls'

/**
 * Política única de TLS do processo principal.
 *
 * `rejectUnauthorized: true` valida cadeia e hostname em toda requisição
 * HTTPS. Não existe configuração, variável de ambiente ou argumento capaz de
 * alterar este valor. Confiar na CA interna do Caddy é feito ACRESCENTANDO o
 * certificado raiz da CA ao conjunto de raízes confiáveis
 * (`GASFLOW_SERVER_CA_PATH`), nunca desligando a verificação.
 */
export const STRICT_TLS_OPTIONS = Object.freeze({
  rejectUnauthorized: true as const,
})

export const CA_PATH_ENV = 'GASFLOW_SERVER_CA_PATH'

export interface TrustedCaState {
  /** PEM da CA interna, quando configurada e válida. */
  pem: string | null
  source: 'environment' | 'none'
  path: string | null
  /** Mensagem segura quando a variável aponta para um arquivo inválido. */
  error: string | null
}

/**
 * Lê a CA interna opcional do caminho definido pelo operador no ambiente.
 * Nunca lança: arquivo ausente/inválido vira `error` e o TLS continua
 * estritamente validado apenas contra as raízes do sistema/Node.
 */
export function loadTrustedCa(env: NodeJS.ProcessEnv = process.env): TrustedCaState {
  const rawPath = env[CA_PATH_ENV]?.trim()
  if (!rawPath) {
    return { pem: null, source: 'none', path: null, error: null }
  }
  try {
    const pem = fs.readFileSync(rawPath, 'utf8')
    if (!pem.includes('-----BEGIN CERTIFICATE-----') || !pem.includes('-----END CERTIFICATE-----')) {
      return {
        pem: null,
        source: 'environment',
        path: rawPath,
        error: 'Arquivo de CA interna não contém um certificado PEM válido.',
      }
    }
    return { pem, source: 'environment', path: rawPath, error: null }
  } catch {
    return {
      pem: null,
      source: 'environment',
      path: rawPath,
      error: 'Arquivo de CA interna configurado não pôde ser lido.',
    }
  }
}

/**
 * Opções TLS para reqüisições e diagnósticos. Sempre `rejectUnauthorized: true`;
 * quando há CA interna confiável, ela é somada às raízes padrão (nunca as
 * substitui por "aceitar qualquer coisa").
 */
export function buildStrictTlsOptions(extraCaPem: string | null | undefined): {
  rejectUnauthorized: true
  ca?: string[]
} {
  if (extraCaPem) {
    return {
      ...STRICT_TLS_OPTIONS,
      ca: [...tls.rootCertificates, extraCaPem],
    }
  }
  return { ...STRICT_TLS_OPTIONS }
}

/**
 * Nesta fase o renderer não precisa de câmera, microfone, geolocalização,
 * notificações nem qualquer outra permissão. O padrão é negar.
 */
export const DENY_RENDERER_PERMISSION = false as const
