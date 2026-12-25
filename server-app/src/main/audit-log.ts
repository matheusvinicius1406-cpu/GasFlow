import fs from 'node:fs'
import path from 'node:path'

/**
 * Trilha de auditoria local do GasFlow Server (append-only).
 *
 * Módulo puro (sem Electron) para ser testável com `node --test`. Registra
 * apenas eventos de segurança/configuração do processo principal; nunca grava
 * tokens, senhas, headers ou corpos de resposta. A redação é defensiva mesmo
 * que um chamador tente passar um objeto com segredo.
 */
export type AuditOutcome = 'ok' | 'denied' | 'error'

export interface AuditEntry {
  timestamp: string
  action: string
  outcome: AuditOutcome
  actor: string
  /** Detalhe já redigido e curto. */
  detail: string
}

const SENSITIVE_KEY = /token|password|passwd|senha|secret|authorization|cookie|credential|api[_-]?key/i
const SENSITIVE_TEXT =
  /\b(password|passwd|senha|secret|token|api[_-]?key|authorization|bearer|cookie|credential)\b\s*[:=]?\s*\S*/gi
const AUTH_SCHEME = /\b(Bearer|Basic)\s+[A-Za-z0-9._~+/=-]+/gi
const JWT = /\beyJ[A-Za-z0-9_-]*\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\b/g
const URL_CREDENTIAL = /([a-z][a-z0-9+.-]*:\/\/)\S+@/gi
const MAX_DETAIL = 240

export function redactAuditDetail(detail: unknown): string {
  if (detail === null || detail === undefined) return ''
  let text: string
  if (typeof detail === 'string') {
    text = detail
  } else {
    try {
      text = JSON.stringify(detail, (key, value: unknown) => {
        if (key && SENSITIVE_KEY.test(key)) return '<redacted>'
        if (typeof value === 'string') {
          return value.length > 120 ? `${value.slice(0, 120)}…` : value
        }
        return value
      })
    } catch {
      text = '[detalhe não serializável]'
    }
  }
  text = text
    .replace(URL_CREDENTIAL, '$1<redacted>@')
    .replace(AUTH_SCHEME, '<redacted>')
    .replace(JWT, '<redacted>')
    .replace(SENSITIVE_TEXT, '<redacted>')
    .replace(/[\r\n\t]+/g, ' ')
    .trim()
  if (text.length > MAX_DETAIL) text = `${text.slice(0, MAX_DETAIL - 1)}…`
  return text
}

function sanitizeEntry(input: {
  action: string
  outcome: AuditOutcome
  actor?: string
  detail?: unknown
  timestamp?: string
}): AuditEntry {
  const timestamp =
    typeof input.timestamp === 'string' && input.timestamp.trim() !== ''
      ? input.timestamp
      : new Date().toISOString()
  const action = String(input.action || 'unknown').replace(/[^a-zA-Z0-9_.:-]/g, '_').slice(0, 80)
  const actor = String(input.actor || 'local-operator').slice(0, 80)
  return {
    timestamp,
    action,
    outcome: input.outcome === 'ok' || input.outcome === 'denied' ? input.outcome : 'error',
    actor,
    detail: redactAuditDetail(input.detail),
  }
}

export class LocalAuditLog {
  private readonly filePath: string

  constructor(filePath: string) {
    this.filePath = filePath
  }

  /** Anexa uma linha JSON. Falhas de disco não podem derrubar a operação. */
  append(input: {
    action: string
    outcome: AuditOutcome
    actor?: string
    detail?: unknown
    timestamp?: string
  }): AuditEntry {
    const entry = sanitizeEntry(input)
    try {
      fs.mkdirSync(path.dirname(this.filePath), { recursive: true })
      fs.appendFileSync(this.filePath, `${JSON.stringify(entry)}\n`, {
        encoding: 'utf8',
        mode: 0o600,
      })
    } catch {
      // Auditar nunca pode quebrar o fluxo principal; o chamador decide a ação.
    }
    return entry
  }

  /** Últimas entradas, mais antigas primeiro. */
  tail(limit = 50): AuditEntry[] {
    const safeLimit = Math.max(1, Math.min(Math.trunc(limit) || 50, 200))
    try {
      const raw = fs.readFileSync(this.filePath, 'utf8')
      const lines = raw.split(/\r?\n/).filter((line) => line.trim() !== '')
      const result: AuditEntry[] = []
      for (const line of lines.slice(-safeLimit)) {
        try {
          const parsed = JSON.parse(line) as Record<string, unknown>
          if (typeof parsed.timestamp === 'string' && typeof parsed.action === 'string') {
            result.push({
              timestamp: parsed.timestamp,
              action: parsed.action,
              outcome:
                parsed.outcome === 'ok' || parsed.outcome === 'denied' ? parsed.outcome : 'error',
              actor: typeof parsed.actor === 'string' ? parsed.actor : 'local-operator',
              detail: typeof parsed.detail === 'string' ? parsed.detail : '',
            })
          }
        } catch {
          // Linha corrompida é ignorada.
        }
      }
      return result
    } catch {
      return []
    }
  }
}
