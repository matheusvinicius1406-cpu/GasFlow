import type { DispatchDelivery, DispatchPriority } from './types'

export const STATUS_LABEL: Record<string, string> = {
  PENDING: 'Aguardando despacho',
  ASSIGNED: 'Atribuída',
  DISPATCHED: 'Despachada',
  EN_ROUTE: 'Em rota',
  ARRIVED: 'No local',
  DELIVERED: 'Entregue',
  FAILED: 'Falhou',
  CANCELLED: 'Cancelada',
  RESCHEDULED: 'Reagendada',
}

export const DRIVER_STATUS_LABEL: Record<string, string> = {
  AVAILABLE: 'Disponível',
  BUSY: 'Em rota',
  PAUSED: 'Pausado',
  OFFLINE: 'Offline',
  DISABLED: 'Desativado',
  INACTIVE: 'Inativo',
}

export const PRIORITY_LABEL: Record<string, string> = {
  LOW: 'Baixa',
  NORMAL: 'Normal',
  HIGH: 'Alta',
  URGENT: 'Urgente',
}

export function statusLabel(status: string): string {
  return STATUS_LABEL[status] ?? status
}

export function driverStatusLabel(status: string): string {
  return DRIVER_STATUS_LABEL[status] ?? status
}

export function priorityLabel(priority: string): string {
  return PRIORITY_LABEL[priority] ?? priority
}

export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return '—'
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return '—'
  return date.toLocaleString('pt-BR', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' })
}

export function formatTime(iso: string | null | undefined): string {
  if (!iso) return '—'
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return '—'
  return date.toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit' })
}

export function formatShortDate(isoDate: string): string {
  const [y, m, d] = isoDate.split('-').map(Number)
  if (!y || !m || !d) return isoDate
  return `${String(d).padStart(2, '0')}/${String(m).padStart(2, '0')}`
}

export function formatNumber(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return '—'
  return new Intl.NumberFormat('pt-BR').format(value)
}

export function formatPercent(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return '—'
  return `${value.toLocaleString('pt-BR', { maximumFractionDigits: 1 })}%`
}

export function formatMinutes(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return '—'
  return `${Math.round(value)} min`
}

export function formatDelaySafe(minutes: number | null | undefined): string {
  if (minutes === null || minutes === undefined) return 'em atraso'
  return `${minutes} min de atraso`
}

export function formatSignedMinutes(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return '—'
  const rounded = Math.round(value)
  return `${rounded > 0 ? '+' : ''}${rounded} min`
}

export function formatDelta(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return 'sem base'
  return `${value > 0 ? '+' : ''}${value.toLocaleString('pt-BR', { maximumFractionDigits: 1 })}%`
}

/** Idade relativa de um timestamp (para status de GPS / atualização). */
export function ageLabel(iso: string | null | undefined, nowMs: number = Date.now()): string {
  if (!iso) return 'sem registro'
  const ts = new Date(iso).getTime()
  if (Number.isNaN(ts)) return 'sem registro'
  const seconds = Math.max(0, Math.floor((nowMs - ts) / 1000))
  if (seconds < 60) return `há ${seconds}s`
  const minutes = Math.floor(seconds / 60)
  if (minutes < 60) return `há ${minutes} min`
  const hours = Math.floor(minutes / 60)
  if (hours < 24) return `há ${hours}h`
  return `há ${Math.floor(hours / 24)}d`
}

/** Demanda real do pedido; sem itens, diz que não há produto registrado. */
export function demandLabel(delivery: Pick<DispatchDelivery, 'demand'>): string {
  if (!delivery.demand || delivery.demand.length === 0) return 'Sem itens de produto registrados'
  return delivery.demand
    .map((item) => `${item.quantity}× ${item.product_name || item.product_codigo}`)
    .join(' · ')
}

/** Converte ISO para valor de <input type="datetime-local"> no fuso local. */
export function toLocalInputValue(iso: string | null | undefined): string {
  if (!iso) return ''
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return ''
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`
}

/** Valor de datetime-local (hora local) → ISO UTC para o backend. */
export function fromLocalInputValue(value: string): string | null {
  if (!value) return null
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return null
  return date.toISOString()
}

export function nextSequences(stops: DispatchDelivery[]): Map<string, number> {
  const map = new Map<string, number>()
  stops.forEach((stop, idx) => map.set(stop.id, stop.sequence ?? idx + 1))
  return map
}

export const PRIORITY_OPTIONS: DispatchPriority[] = ['LOW', 'NORMAL', 'HIGH', 'URGENT']

export function isAxiosErrorLike(error: unknown): error is { response?: { status?: number; data?: { detail?: string; message?: string } }; message?: string } {
  return typeof error === 'object' && error !== null && 'response' in error
}

/** Mensagem legível de erro de API (detail FastAPI ou fallback). */
export function errorMessage(error: unknown, fallback: string): string {
  if (isAxiosErrorLike(error)) {
    const detail = error.response?.data?.detail ?? error.response?.data?.message
    if (typeof detail === 'string' && detail.trim()) return detail
    if (error.response?.status === 403) return 'Seu usuário não tem permissão para esta ação.'
    if (error.response?.status === 409) return 'Conflito: os dados mudaram ou existe uma restrição operacional.'
    if (!error.response) return 'Sem conexão com o servidor. Verifique a rede e tente novamente.'
  }
  if (error instanceof Error && error.message) return error.message
  return fallback
}

export function isForbidden(error: unknown): boolean {
  return isAxiosErrorLike(error) && error.response?.status === 403
}
