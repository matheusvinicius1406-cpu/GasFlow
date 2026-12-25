import net from 'node:net'
import tls from 'node:tls'
import {
  buildStrictTlsOptions,
  loadTrustedCa,
  type TrustedCaState,
} from './security'

/**
 * Diagnóstico TLS do endereço configurado.
 *
 * Módulo puro (sem Electron) para ser testável com `node --test`. Conecta com
 * `rejectUnauthorized: true` e, quando o operador configurou
 * `GASFLOW_SERVER_CA_PATH`, soma a CA interna às raízes do sistema. Nunca
 * desliga a verificação. Expõe apenas metadados públicos do certificado
 * (subject, issuer, SAN, validade, fingerprint) e mensagens curtas — nunca
 * headers, tokens ou o conteúdo bruto da exceção.
 */
export interface TlsCertificateInfo {
  subject: string | null
  issuer: string | null
  san: string[]
  validFrom: string | null
  validTo: string | null
  daysRemaining: number | null
  fingerprint256: string | null
}

export interface TlsProbeResult {
  checkedAt: string
  /** Origem http(s), sem caminho, query nem credenciais. */
  url: string
  host: string
  port: number
  applicable: boolean
  authorized: boolean
  status: 'valid' | 'invalid' | 'not_applicable'
  protocol: string | null
  cipher: string | null
  caSource: TrustedCaState['source']
  certificate: TlsCertificateInfo | null
  failure: string | null
}

function safeUrlOrigin(raw: string): string {
  try {
    const parsed = new URL(raw)
    if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') return ''
    if (parsed.username || parsed.password) return ''
    return parsed.origin
  } catch {
    return ''
  }
}

function formatDn(value: unknown): string | null {
  if (typeof value === 'string') {
    const trimmed = value.trim()
    return trimmed ? trimmed.slice(0, 240) : null
  }
  if (typeof value !== 'object' || value === null) return null
  const parts = Object.entries(value as Record<string, unknown>)
    .map(([key, entry]) => {
      const text = Array.isArray(entry) ? entry.join('+') : String(entry ?? '')
      return text ? `${key}=${text}` : ''
    })
    .filter(Boolean)
  if (parts.length === 0) return null
  return parts.join(', ').slice(0, 240)
}

function parseSan(value: unknown): string[] {
  if (typeof value !== 'string') return []
  return value
    .split(',')
    .map((item) => item.trim())
    .filter(Boolean)
    .slice(0, 32)
    .map((item) => item.slice(0, 160))
}

function isoDate(value: unknown): { iso: string | null; ms: number | null } {
  if (typeof value !== 'string' || value.trim() === '') return { iso: null, ms: null }
  const parsed = new Date(value)
  const ms = parsed.getTime()
  if (Number.isNaN(ms)) return { iso: null, ms: null }
  return { iso: parsed.toISOString(), ms }
}

export function describeCertificate(
  cert: unknown,
  now: number = Date.now(),
): TlsCertificateInfo | null {
  if (typeof cert !== 'object' || cert === null) return null
  const record = cert as Record<string, unknown>
  if (!record.raw) return null
  const validFrom = isoDate(record.valid_from)
  const validTo = isoDate(record.valid_to)
  const daysRemaining =
    validTo.ms === null ? null : Math.ceil((validTo.ms - now) / 86_400_000)
  return {
    subject: formatDn(record.subject),
    issuer: formatDn(record.issuer),
    san: parseSan(record.subjectaltname),
    validFrom: validFrom.iso,
    validTo: validTo.iso,
    daysRemaining,
    fingerprint256:
      typeof record.fingerprint256 === 'string'
        ? record.fingerprint256.slice(0, 200)
        : null,
  }
}

/** Mensagem curta e segura por código de erro TLS/rede. */
export function mapTlsFailure(err: unknown): string {
  const code =
    typeof err === 'object' && err !== null && 'code' in err
      ? String((err as { code?: unknown }).code ?? '')
      : ''
  if (code === 'ERR_TLS_CERT_ALTNAME_INVALID') {
    return 'Hostname fora do certificado — use o endereço coberto pela CA interna (ex.: gasflow.home).'
  }
  if (code === 'CERT_HAS_EXPIRED') return 'Certificado expirado.'
  if (
    code === 'DEPTH_ZERO_SELF_SIGNED_CERT' ||
    code === 'SELF_SIGNED_CERT_IN_CHAIN' ||
    code === 'UNABLE_TO_VERIFY_LEAF_SIGNATURE' ||
    code === 'UNABLE_TO_GET_ISSUER_CERT_LOCALLY' ||
    code === 'UNABLE_TO_GET_ISSUER_CERT'
  ) {
    return 'CA interna não confiável — configure GASFLOW_SERVER_CA_PATH ou instale a CA.'
  }
  if (code === 'ECONNREFUSED') return 'Conexão recusada pelo servidor.'
  if (code === 'ENOTFOUND') return 'Host não encontrado.'
  if (code === 'ETIMEDOUT') return 'Tempo esgotado ao negociar TLS.'
  return 'Falha ao validar TLS.'
}

export function probeTls(
  baseUrl: string,
  caState: TrustedCaState = loadTrustedCa(),
  options: { timeoutMs?: number; now?: () => number } = {},
): Promise<TlsProbeResult> {
  const now = options.now ? options.now() : Date.now()
  const checkedAt = new Date(now).toISOString()
  const timeoutMs = options.timeoutMs ?? 6000
  let target: URL
  try {
    target = new URL(baseUrl)
  } catch {
    return Promise.resolve({
      checkedAt,
      url: '',
      host: '',
      port: 0,
      applicable: false,
      authorized: false,
      status: 'invalid',
      protocol: null,
      cipher: null,
      caSource: caState.source,
      certificate: null,
      failure: 'URL do servidor inválida para diagnóstico TLS.',
    })
  }
  const host = target.hostname.replace(/^\[|\]$/g, '')
  const port = Number(target.port || (target.protocol === 'https:' ? 443 : 80))
  const base = {
    checkedAt,
    url: safeUrlOrigin(baseUrl),
    host,
    port,
    caSource: caState.source,
    protocol: null as string | null,
    cipher: null as string | null,
    certificate: null as TlsCertificateInfo | null,
  }

  if (target.protocol !== 'https:') {
    return Promise.resolve({
      ...base,
      applicable: false,
      authorized: false,
      status: 'not_applicable' as const,
      failure: 'Conexão HTTP em loopback — TLS não se aplica.',
    })
  }

  if (caState.error) {
    return Promise.resolve({
      ...base,
      applicable: true,
      authorized: false,
      status: 'invalid' as const,
      failure: `CA interna configurada não pôde ser usada: ${caState.error}`,
    })
  }

  return new Promise((resolve) => {
    let settled = false
    let socket: tls.TLSSocket | undefined
    const finish = (result: Partial<TlsProbeResult> & { failure: string | null }) => {
      if (settled) return
      settled = true
      try {
        socket?.destroy()
      } catch {
        // Ignora falha ao encerrar o socket de diagnóstico.
      }
      resolve({
        ...base,
        applicable: true,
        authorized: result.authorized ?? false,
        status: result.status ?? 'invalid',
        protocol: result.protocol ?? null,
        cipher: result.cipher ?? null,
        certificate: result.certificate ?? null,
        failure: result.failure,
      })
    }
    try {
      socket = tls.connect(
        {
          host,
          port,
          ...(net.isIP(host) ? {} : { servername: host }),
          ...buildStrictTlsOptions(caState.pem),
          timeout: timeoutMs,
        },
        () => {
          const current = socket as tls.TLSSocket
          const cipher = current.getCipher()
          const cert = describeCertificate(current.getPeerCertificate(), now)
          finish({
            authorized: true,
            status: 'valid',
            protocol: current.getProtocol() ?? null,
            cipher: cipher?.name ?? null,
            certificate: cert,
            failure: null,
          })
        },
      )
      socket.on('timeout', () => finish({ failure: 'Tempo esgotado ao negociar TLS.' }))
      socket.on('error', (error) => {
        let cert: TlsCertificateInfo | null = null
        try {
          cert = describeCertificate(socket?.getPeerCertificate(), now)
        } catch {
          cert = null
        }
        finish({ certificate: cert, failure: mapTlsFailure(error) })
      })
    } catch (error) {
      if (settled) return
      settled = true
      resolve({
        ...base,
        applicable: true,
        authorized: false,
        status: 'invalid',
        failure: mapTlsFailure(error),
      })
    }
  })
}
