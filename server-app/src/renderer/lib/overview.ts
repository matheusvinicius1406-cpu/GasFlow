/**
 * Acesso compartilhado ao estado discriminado `OverviewState`.
 *
 * A lógica nasceu em `pages/Sections.tsx` (`readyOf`/`reasonOf`) e foi movida
 * para cá para que nenhuma página duplique o narrowing. `loading` não possui
 * `reason` no contrato (`lib/types.ts`), por isso recebe um texto próprio.
 */
import type { HealthState, OverviewState, ServerOverview } from './types'

/** Dados da visão consolidada quando o endpoint respondeu 2xx. */
export function readyOf(overview: OverviewState): ServerOverview | null {
  return overview.kind === 'ready' ? overview.data : null
}

/** Motivo legível para a ausência de dados. Vazio quando há dados. */
export function reasonOf(overview: OverviewState): string {
  if (overview.kind === 'loading') return 'Consultando o servidor…'
  if (overview.kind === 'ready') return ''
  return overview.reason
}

/**
 * Pior estado entre os informados, para resumir vários serviços.
 *
 * `unknown` nunca é promovido a `healthy`: se algum estado é desconhecido e
 * nenhum está em falha, o resultado continua desconhecido. Só devolve
 * `healthy` quando todos os estados presentes são saudáveis.
 */
export function worstHealth(states: ReadonlyArray<HealthState | null | undefined>): HealthState {
  const present = states.filter(
    (state): state is HealthState =>
      state === 'healthy' || state === 'degraded' || state === 'down' || state === 'unknown',
  )
  if (present.length === 0) return 'unknown'
  if (present.includes('down')) return 'down'
  if (present.includes('degraded')) return 'degraded'
  if (present.includes('unknown')) return 'unknown'
  return 'healthy'
}
