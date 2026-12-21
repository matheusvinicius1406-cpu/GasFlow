import { PublicApiError } from './publicApi'

const ORDER_STATUS_LABELS: Record<string, string> = {
  PENDING: 'Pendente',
  CONFIRMED: 'Confirmado',
  PREPARING: 'Em preparação',
  DELIVERING: 'Em entrega',
  DELIVERED: 'Entregue',
  CANCELLED: 'Cancelado',
}

const PAYMENT_STATUS_LABELS: Record<string, string> = {
  PENDING: 'Pagamento pendente',
  AUTHORIZED: 'Pagamento autorizado',
  PAID: 'Pago',
  FAILED: 'Pagamento não aprovado',
  REFUNDED: 'Pagamento estornado',
  PARTIAL: 'Pagamento parcial',
}

export function orderStatusLabel(status: string): string {
  return ORDER_STATUS_LABELS[status] ?? status
}

export function paymentStatusLabel(status: string): string {
  return PAYMENT_STATUS_LABELS[status] ?? status
}

export function formatDateTime(value: string | null | undefined): string {
  if (!value) return '—'
  const parsed = new Date(value)
  if (Number.isNaN(parsed.getTime())) return value
  return parsed.toLocaleString('pt-BR')
}

/** Traduz falhas da API pública sem expor detalhes internos do servidor. */
export function publicErrorMessage(error: unknown, fallback: string): string {
  if (!(error instanceof PublicApiError)) return fallback
  if (error.status === 0) {
    return error.message || 'Não foi possível conectar. Verifique sua internet e tente novamente.'
  }
  if (error.status === 429) {
    return error.detail || 'Muitas tentativas. Aguarde alguns minutos e tente novamente.'
  }
  if (error.status >= 500) {
    return 'O serviço está temporariamente indisponível. Tente novamente em instantes.'
  }
  if (error.detail) return error.detail
  if (error.status === 422) return 'Dados inválidos. Revise os campos e tente novamente.'
  if (error.status === 409) return 'Não foi possível concluir agora. Aguarde e tente novamente.'
  return fallback
}
