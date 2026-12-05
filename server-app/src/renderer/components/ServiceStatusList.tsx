import { cx, StatusBadge } from './ui'
import type { DiagnosticsView } from '../lib/diagnostics'
import type { HealthState } from '../lib/types'

/** Linha de serviço derivada de /health + checks de /ready. */
export interface ServiceRow {
  id: string
  name: string
  state: HealthState
  detail: string | null
}

/**
 * Constrói as linhas de serviço sem inventar itens: o backend vem de
 * GET /health e cada demais linha é um item de `checks` em GET /ready.
 */
export function serviceRowsFromDiagnostics(diagnostics: DiagnosticsView | null): ServiceRow[] {
  if (!diagnostics) return []
  const rows: ServiceRow[] = [
    {
      id: 'backend',
      name: 'Backend',
      state: diagnostics.backend.state,
      detail:
        diagnostics.backend.state === 'healthy' ? 'HTTP 200' : (diagnostics.reason ?? 'Sem resposta'),
    },
  ]
  for (const check of diagnostics.checks) {
    rows.push({ id: check.id, name: check.name, state: check.state, detail: check.detail })
  }
  return rows
}

/** Lista de serviços observados. Sem linhas, o chamador decide o estado vazio. */
export function ServiceStatusList({ rows }: { rows: ServiceRow[] }) {
  return (
    <ul className="service-list">
      {rows.map((row) => (
        <li className="service-row" key={row.id}>
          <span className={cx('service-dot', `service-dot--${row.state}`)} aria-hidden="true" />
          <span className="service-name">{row.name}</span>
          <span className="service-detail">{row.detail ?? '—'}</span>
          <StatusBadge state={row.state} />
        </li>
      ))}
    </ul>
  )
}
