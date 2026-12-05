/**
 * Regras puras da visão consolidada (F3.4) — testáveis sem React.
 *
 * - 401/403 e 404 são estados distintos: sem autorização não é "servidor
 *   fora do ar", e endpoint ausente não é dado inventado;
 * - "Operacional" só existe quando o backend respondeu healthy de verdade;
 * - métricas ausentes mantêm `null` + motivo, nunca zero/estimativa.
 */
import type { HealthState, OverviewState, ServerOverview } from './types'

export interface ProbeResultLike {
  ok: boolean
  status: number | null
  data: unknown
  error: string | null
}

export function classifyOverview(result: ProbeResultLike): OverviewState {
  if (result.ok && result.data && typeof result.data === 'object') {
    return { kind: 'ready', data: result.data as ServerOverview }
  }
  if (result.status === 401 || result.status === 403) {
    return {
      kind: 'forbidden',
      reason:
        result.status === 401
          ? 'A visão consolidada exige credencial administrativa (HTTP 401).'
          : 'Sem autorização administrativa para consultar a visão consolidada (HTTP 403).',
    }
  }
  if (result.status === 404) {
    return {
      kind: 'unavailable',
      reason: 'Endpoint de visão geral não implementado no backend (HTTP 404).',
    }
  }
  return { kind: 'error', reason: result.error ?? 'Falha ao consultar o servidor.' }
}

/** Só é "Operacional" com resposta real e backend healthy. */
export function overviewOperational(overview: OverviewState): boolean {
  return overview.kind === 'ready' && overview.data.backend?.status === 'healthy'
}

export function formatBytes(value: number | null | undefined): string | null {
  if (typeof value !== 'number' || !Number.isFinite(value) || value < 0) return null
  const units = ['B', 'KB', 'MB', 'GB', 'TB']
  let amount = value
  let index = 0
  while (amount >= 1024 && index < units.length - 1) {
    amount /= 1024
    index += 1
  }
  const digits = amount >= 100 || index === 0 ? 0 : 1
  return `${amount.toFixed(digits)} ${units[index]}`
}

export interface ResourceRow {
  id: 'cpu' | 'memory' | 'storage'
  label: string
  percent: number | null
  value: string
  /** Origem + momento da medição, quando reais. */
  origin: string
  reason: string | null
}

function stamp(iso: string | null | undefined): string | null {
  if (!iso) return null
  const date = new Date(iso)
  return Number.isNaN(date.getTime()) ? null : date.toLocaleTimeString('pt-BR')
}

function originOf(source: string | null | undefined, measuredAt: string | null | undefined): string {
  const time = stamp(measuredAt)
  if (!source) return 'origem não reportada'
  return time ? `${source} · ${time}` : source
}

/** Linhas de CPU/memória/disco da visão consolidada. */
export function resourceRows(overview: ServerOverview): ResourceRow[] {
  const monitoring = overview.monitoring
  const cpu = monitoring?.cpu
  const memory = monitoring?.memory
  const storage = monitoring?.storage

  return [
    {
      id: 'cpu',
      label: 'CPU',
      percent: cpu?.percent ?? null,
      value: cpu?.percent != null ? `${cpu.percent}%` : 'Sem medição',
      origin: cpu
        ? `${originOf(cpu.source, cpu.measured_at)}${cpu.cores ? ` · ${cpu.cores} núcleos` : ''}`
        : 'origem não reportada',
      reason: cpu?.reason ?? (cpu ? null : 'O servidor não reportou CPU.'),
    },
    {
      id: 'memory',
      label: 'Memória',
      percent: memory?.percent ?? null,
      value:
        memory?.percent != null
          ? `${memory.percent}%`
          : 'Sem medição',
      origin: memory
        ? `${originOf(memory.source, memory.measured_at)} · ${formatBytes(memory.used_bytes) ?? '—'} de ${
            formatBytes(memory.total_bytes) ?? '—'
          }`
        : 'origem não reportada',
      reason: memory?.reason ?? (memory ? null : 'O servidor não reportou memória.'),
    },
    {
      id: 'storage',
      label: 'Armazenamento',
      percent: storage?.percent ?? null,
      value: storage?.percent != null ? `${storage.percent}%` : 'Sem medição',
      origin: storage
        ? `${originOf(storage.source, storage.measured_at)} · ${
            formatBytes(storage.free_bytes) ?? '—'
          } livres${storage.volume ? ` · ${storage.volume}` : ''}`
        : 'origem não reportada',
      reason: storage?.reason ?? (storage ? null : 'O servidor não reportou armazenamento.'),
    },
  ]
}

export interface BackupsView {
  state: HealthState
  label: string
  detail: string
}

/** Situação de backups sem inventar execução quando não há metadado. */
export function backupsView(overview: ServerOverview): BackupsView {
  const backups = overview.backups
  if (!backups) {
    return { state: 'unknown', label: 'Não reportado', detail: 'O servidor não reportou backups.' }
  }
  if (!backups.last_run_at) {
    return {
      state: backups.status ?? 'unknown',
      label: 'Nenhum backup registrado',
      detail: backups.reason ?? 'Não há execução registrada para exibir.',
    }
  }
  const when = new Date(backups.last_run_at)
  const moment = Number.isNaN(when.getTime()) ? backups.last_run_at : when.toLocaleString('pt-BR')
  const result = backups.last_result === 'ok' ? 'sucesso' : backups.last_result === 'failed' ? 'falha' : 'resultado desconhecido'
  return {
    state: backups.status ?? 'unknown',
    label: `Último backup: ${result}`,
    detail: `${moment}${backups.last_success_at ? ` · último sucesso ${new Date(backups.last_success_at).toLocaleString('pt-BR')}` : ''}`,
  }
}
