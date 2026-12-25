/**
 * Tradução dos dados REAIS de `GET /health` e `GET /ready` para a tela.
 *
 * Regras que este módulo garante:
 * - nada é inferido além do que o servidor respondeu;
 * - campo ausente vira `unknown`, nunca `healthy`;
 * - texto de erro do servidor não é repassado cru para a interface (pode
 *   conter DSN, host ou credencial na mensagem do driver).
 */
import type { HealthState } from './types'

export interface DiagnosticsCheck {
  id: string
  name: string
  state: HealthState
  /** Texto curto e sanitizado. Nunca a mensagem crua da exceção. */
  detail: string | null
}

/**
 * Classe da falha de uma sondagem. Distingue indisponibilidade de rede de uma
 * resposta HTTP de erro: o servidor pode ter respondido 500, 401 ou 404, e
 * nesse caso não é correto dizer que ele "não respondeu".
 */
export type DiagnosticsFailureKind =
  | 'network'
  | 'gateway'
  | 'server'
  | 'auth'
  | 'endpoint'
  | 'invalid'
  | 'http'
  /** Falha local do aplicativo (ponte/canal), não do servidor. */
  | 'internal'

export interface DiagnosticsFailure {
  kind: DiagnosticsFailureKind
  /** Código HTTP recebido; `null` quando não houve resposta. */
  status: number | null
  /** Motivo curto e já sanitizado. Nunca a mensagem crua da exceção. */
  reason: string
}

export interface TlsCertificateView {
  subject: string | null
  issuer: string | null
  san: string[]
  validFrom: Date | null
  validTo: Date | null
  daysRemaining: number | null
  fingerprint256: string | null
}

export interface TlsView {
  /** Origem http(s) consultada, sem caminho nem credenciais. */
  url: string | null
  host: string | null
  port: number | null
  applicable: boolean
  authorized: boolean
  status: 'valid' | 'invalid' | 'not_applicable' | 'unknown'
  protocol: string | null
  cipher: string | null
  caSource: 'environment' | 'none' | 'unknown'
  certificate: TlsCertificateView | null
  failure: string | null
  checkedAt: Date | null
}

export interface DiagnosticsView {
  /** Relógio do processo principal no momento da sondagem. */
  checkedAt: Date
  /** Ida e volta da readiness em ms; null quando não houve resposta. */
  latencyMs: number | null
  /** `true` quando ao menos uma das duas sondagens respondeu HTTP. */
  reachable: boolean
  backend: {
    state: HealthState
    service: string | null
    uptimeSeconds: number | null
    /** Preenchido quando /health não devolveu um corpo de saúde válido. */
    failure: DiagnosticsFailure | null
  }
  /** `status` de /ready, quando presente. */
  readiness: 'ready' | 'degraded' | 'unknown'
  /** Preenchido quando /ready não devolveu um corpo de saúde válido. */
  readinessFailure: DiagnosticsFailure | null
  checks: DiagnosticsCheck[]
  uptimeSeconds: number | null
  /** Motivo curto da falha de /health, quando houver. */
  reason: string | null
  /** Diagnóstico TLS estrito; null quando a ponte antiga não o enviou. */
  tls: TlsView | null
}

export type DiagnosticsState =
  | { kind: 'loading' }
  | { kind: 'ready'; data: DiagnosticsView }
  | { kind: 'error'; failure: DiagnosticsFailure }

const CHECK_NAMES: Record<string, string> = {
  database: 'PostgreSQL',
  redis: 'Redis',
  whatsapp: 'Serviço WhatsApp',
  caddy: 'Caddy',
  tunnel: 'Túnel',
}

const HEALTH_PREFIX = /^\s*error\s*:\s*/i
const HTTP_ONLY = /^HTTP\s+(\d{3})\b/i

function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null
}

/**
 * Falha de gateway: o proxy respondeu, mas não alcançou a origem.
 * 502/503/504 são erros de gateway clássicos; 520–530 é a faixa usada pela
 * Cloudflare para origem indisponível/erro de proxy. A lista é explícita para
 * que um 500 interno do backend NUNCA seja tratado como "origem indisponível".
 */
const GATEWAY_UNAVAILABLE = new Set([502, 503, 504])
const GATEWAY_PROXY_ERROR = new Set([520, 521, 522, 523, 524, 525, 526, 527, 528, 529, 530])

function httpReason(status: number): string {
  return `HTTP ${status}`
}

/**
 * Classifica uma resposta HTTP de erro. A ordem importa: 502/503/504 e 52x
 * (gateway/proxy) vêm antes do 5xx genérico, e 2xx só chega aqui quando o
 * corpo não era um objeto de saúde válido — nesse caso é `invalid`.
 */
function classifyStatus(status: number | null, reason: string): DiagnosticsFailure {
  if (status === null) return { kind: 'network', status: null, reason }
  if (status === 401 || status === 403) return { kind: 'auth', status, reason }
  if (status === 404) return { kind: 'endpoint', status, reason }
  if (GATEWAY_UNAVAILABLE.has(status) || GATEWAY_PROXY_ERROR.has(status)) {
    return { kind: 'gateway', status, reason }
  }
  if (status >= 500) return { kind: 'server', status, reason }
  if (status >= 200 && status < 300) return { kind: 'invalid', status, reason }
  return { kind: 'http', status, reason }
}

/** Classificação de uma sondagem isolada. `null` = sondagem ausente. */
export function classifyFailure(probe: ProbeLike | null): DiagnosticsFailure {
  if (!probe) return { kind: 'invalid', status: null, reason: 'Sondagem ausente' }
  if (probe.status === null) {
    return {
      kind: 'network',
      status: null,
      reason: safeReason(probe.error) ?? 'Sem resposta',
    }
  }
  return classifyStatus(probe.status, httpReason(probe.status))
}

/**
 * Textos que nunca podem chegar à tela: o motivo de uma exceção pode carregar
 * DSN, credencial, token de autenticação ou caminho interno do servidor.
 */
const UNSAFE_REASON = [
  /[a-z][a-z0-9+.-]*:\/\/\S*@/i,
  /[a-z][a-z0-9+.-]*:\/\/\S+/i,
  /\b(password|passwd|senha|secret|token|api[_-]?key|authorization|bearer)\b/i,
  /[a-z]:\\/i,
  /(^|[\s'"(])\/(home|users|root|etc|var|opt|srv)\//i,
]

/** Motivo curto e seguro. `null` = não exibir nada do texto recebido. */
export function safeReason(value: unknown): string | null {
  if (typeof value !== 'string') return null
  const text = value.trim().replace(/\s+/g, ' ')
  if (text === '') return null
  if (UNSAFE_REASON.some((pattern) => pattern.test(text))) return null
  return text.length > 140 ? `${text.slice(0, 139)}…` : text
}

function numberOrNull(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) ? value : null
}

function stringOrNull(value: unknown): string | null {
  return typeof value === 'string' && value.trim() !== '' ? value : null
}

function dateOrNull(value: unknown): Date | null {
  const raw = stringOrNull(value)
  if (!raw) return null
  const parsed = new Date(raw)
  return Number.isNaN(parsed.getTime()) ? null : parsed
}

/** Origem http(s) validada, sem caminho, query nem credenciais. */
function safeOrigin(value: unknown): string | null {
  const raw = stringOrNull(value)
  if (!raw) return null
  try {
    const parsed = new URL(raw)
    if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') return null
    if (parsed.username || parsed.password) return null
    return parsed.origin
  } catch {
    return null
  }
}

function sanitizeText(value: unknown, max = 200): string | null {
  const raw = stringOrNull(value)
  if (!raw) return null
  const clean = raw.replace(/[\r\n\t]+/g, ' ').trim()
  return clean.length > max ? `${clean.slice(0, max - 1)}…` : clean
}

export function parseTls(raw: unknown): TlsView | null {
  if (!isObject(raw) || Array.isArray(raw)) return null
  const statusRaw = raw.status
  const status: TlsView['status'] =
    statusRaw === 'valid' || statusRaw === 'invalid' || statusRaw === 'not_applicable'
      ? statusRaw
      : 'unknown'
  const caSource: TlsView['caSource'] =
    raw.caSource === 'environment' || raw.caSource === 'none' ? raw.caSource : 'unknown'
  const certRaw = isObject(raw.certificate) ? raw.certificate : null
  const certificate: TlsCertificateView | null = certRaw
    ? {
        subject: sanitizeText(certRaw.subject),
        issuer: sanitizeText(certRaw.issuer),
        san: Array.isArray(certRaw.san)
          ? certRaw.san
              .filter((item): item is string => typeof item === 'string')
              .slice(0, 32)
              .map((item) => item.slice(0, 160))
          : [],
        validFrom: dateOrNull(certRaw.validFrom),
        validTo: dateOrNull(certRaw.validTo),
        daysRemaining: numberOrNull(certRaw.daysRemaining),
        fingerprint256: sanitizeText(certRaw.fingerprint256, 200),
      }
    : null
  return {
    url: safeOrigin(raw.url),
    host: sanitizeText(raw.host, 120),
    port: numberOrNull(raw.port),
    applicable: raw.applicable === true,
    authorized: raw.authorized === true,
    status,
    protocol: sanitizeText(raw.protocol, 40),
    cipher: sanitizeText(raw.cipher, 80),
    caSource,
    certificate,
    failure: safeReason(raw.failure),
    checkedAt: dateOrNull(raw.checkedAt),
  }
}

/**
 * Estado de um item de `checks`. `ok` é saudável; `unavailable` é degradado
 * (ex.: Redis fora com fallback em memória); qualquer `error: …` é falha.
 */
export function checkState(value: unknown): HealthState {
  if (typeof value !== 'string') return 'unknown'
  const normalized = value.trim().toLowerCase()
  if (normalized === 'ok') return 'healthy'
  if (normalized === 'unavailable') return 'degraded'
  if (HEALTH_PREFIX.test(normalized)) return 'down'
  return 'unknown'
}

/**
 * Mensagem segura para a interface. Só preserva o código HTTP — o restante da
 * mensagem do servidor é descartado, porque exceções de driver podem carregar
 * host, usuário ou string de conexão.
 */
export function safeCheckDetail(value: unknown): string | null {
  if (typeof value !== 'string') return null
  const normalized = value.trim()
  if (normalized.toLowerCase() === 'ok') return 'OK'
  if (normalized.toLowerCase() === 'unavailable') return 'Indisponível'
  // O backend costuma reportar `error: HTTP 502`; o código HTTP é seguro e
  // útil, então é preservado após remover o prefixo.
  const stripped = normalized.replace(HEALTH_PREFIX, '')
  const http = HTTP_ONLY.exec(stripped)
  if (http) return `HTTP ${http[1]}`
  if (HEALTH_PREFIX.test(normalized)) return 'Falha reportada'
  return null
}

function checkLabel(id: string): string {
  return CHECK_NAMES[id] ?? id
}

function parseCheckList(readyData: unknown): DiagnosticsCheck[] {
  if (!isObject(readyData) || !isObject(readyData.checks)) return []
  return Object.entries(readyData.checks).map(([id, value]) => ({
    id,
    name: checkLabel(id),
    state: checkState(value),
    detail: safeCheckDetail(value),
  }))
}

/**
 * Converte o payload do canal `server:diagnostics`.
 *
 * `health` e `ready` são respostas HTTP independentes: uma pode falhar e a
 * outra responder. Por isso cada bloco é lido isoladamente.
 */
export function parseDiagnostics(payload: unknown): DiagnosticsState {
  if (!isObject(payload)) {
    return {
      kind: 'error',
      failure: {
        kind: 'invalid',
        status: null,
        reason: 'Resposta inesperada do processo principal.',
      },
    }
  }

  const health = asProbe(payload.health)
  const ready = asProbe(payload.ready)
  if (!health && !ready) {
    return {
      kind: 'error',
      failure: {
        kind: 'invalid',
        status: null,
        reason: 'Processo principal não retornou sondagens.',
      },
    }
  }

  const healthData = isObject(health?.data) ? health.data : null
  const readyData = isObject(ready?.data) ? ready.data : null
  // 2xx só vale como resposta de saúde quando o corpo é um objeto JSON: um
  // 200 com HTML (SPA do frontend no lugar do backend) não é saúde.
  const healthValid = health?.ok === true && healthData !== null
  const readyValid = ready?.ok === true && readyData !== null

  if (!healthValid && !readyValid) {
    return { kind: 'error', failure: primaryFailure(health, ready) }
  }

  const checks = parseCheckList(readyData)
  // O backend responde `ready`/`degraded`; `ok`/`healthy` é aceito como
  // equivalente de "pronto" para não exibir "Não reportado" à toa.
  const readinessRaw = stringOrNull(readyData?.status)?.toLowerCase() ?? null
  const readiness: DiagnosticsView['readiness'] =
    readinessRaw === 'ready' || readinessRaw === 'ok' || readinessRaw === 'healthy'
      ? 'ready'
      : readinessRaw === 'degraded'
        ? 'degraded'
        : 'unknown'

  const healthUptime = numberOrNull(healthData?.uptime_seconds)
  const readyUptime = numberOrNull(readyData?.uptime_seconds)

  // /health inválido é falha do backend, mas não necessariamente queda de
  // rede: a classificação (500, 401, 404, HTML…) viaja junto com o estado.
  const backendFailure = healthValid ? null : classifyFailure(health)
  const readinessFailure = readyValid ? null : classifyFailure(ready)
  const backendState: HealthState = healthValid ? 'healthy' : 'down'

  const checkedAtRaw = stringOrNull(payload.checkedAt)
  const checkedAt = checkedAtRaw ? new Date(checkedAtRaw) : new Date()

  return {
    kind: 'ready',
    data: {
      checkedAt: Number.isNaN(checkedAt.getTime()) ? new Date() : checkedAt,
      latencyMs: numberOrNull(payload.latencyMs),
      reachable: true,
      backend: {
        state: backendState,
        service: stringOrNull(healthData?.service),
        uptimeSeconds: healthUptime,
        failure: backendFailure,
      },
      readiness,
      readinessFailure,
      checks,
      uptimeSeconds: readyUptime ?? healthUptime,
      reason: backendFailure?.reason ?? null,
      tls: parseTls(payload.tls),
    },
  }
}

/**
 * Quando nenhuma sondagem devolveu corpo de saúde válido, a primeira que
 * produziu status HTTP ou erro de rede descreve a falha. Assim 502/404/401/500
 * mantêm a classe correta em vez de virarem "sem conexão" por padrão.
 */
function primaryFailure(health: ProbeLike | null, ready: ProbeLike | null): DiagnosticsFailure {
  const primary =
    health && (health.status !== null || health.error !== null) ? health : (ready ?? health)
  return classifyFailure(primary)
}

interface ProbeLike {
  ok: boolean
  status: number | null
  data: unknown
  error: string | null
}

/** Normaliza o resultado de uma sondagem sem confiar no formato recebido. */
function asProbe(value: unknown): ProbeLike | null {
  if (!isObject(value)) return null
  return {
    ok: value.ok === true,
    status: numberOrNull(value.status),
    data: value.data,
    error: stringOrNull(value.error),
  }
}

/** Uptime legível. Devolve `null` quando não há medição. */
export function formatUptime(seconds: number | null | undefined): string | null {
  if (typeof seconds !== 'number' || !Number.isFinite(seconds) || seconds < 0) return null
  const total = Math.floor(seconds)
  const days = Math.floor(total / 86_400)
  const hours = Math.floor((total % 86_400) / 3600)
  const minutes = Math.floor((total % 3600) / 60)
  if (days > 0) return `${days}d ${hours}h`
  if (hours > 0) return `${hours}h ${minutes}m`
  if (minutes > 0) return `${minutes}m ${total % 60}s`
  return `${total}s`
}

/**
 * Pior estado entre os serviços observados. `unknown` nunca é promovido:
 * um serviço sem leitura mantém o conjunto como parcialmente desconhecido.
 */
export function aggregateHealth(states: ReadonlyArray<HealthState>): HealthState {
  if (states.length === 0) return 'unknown'
  if (states.includes('down')) return 'down'
  if (states.includes('degraded')) return 'degraded'
  if (states.includes('unknown')) return 'unknown'
  return 'healthy'
}
