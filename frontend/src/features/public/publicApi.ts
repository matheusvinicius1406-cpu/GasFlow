/**
 * Cliente HTTP da superfície pública (site institucional).
 *
 * Usa `fetch` cru de propósito: os endpoints `/public/*` não exigem sessão e
 * não devem passar pelo `apiClient` (que anexa token, renova sessão e
 * redireciona para o login em 401). Aqui nada de credenciais do operador é
 * enviado.
 */

const API_BASE_URL = import.meta.env?.VITE_API_URL || '/api'

export class PublicApiError extends Error {
  status: number
  detail?: string

  constructor(message: string, status: number, detail?: string) {
    super(message)
    this.name = 'PublicApiError'
    this.status = status
    this.detail = detail
  }
}

export interface PublicProduct {
  codigo: string
  nome: string
  tipo: string
  preco: number
  disponivel: boolean
  cartao_habilitado: boolean
  preco_cartao_1x: number | null
  preco_cartao_2x: number | null
  descricao?: string | null
  unidade?: string | null
  imagem_url?: string | null
}

export interface PublicPaymentMethodOption {
  code: string
  name: string
}

export interface PublicOpeningHours {
  start: string
  end: string
}

export interface PublicCommerceConfig {
  ordering_enabled: boolean
  message: string | null
  delivery_fee: number | null
  minimum_order: number | null
  opening_hours: PublicOpeningHours
  working_days: number[]
  delivery_neighborhoods: string[]
  payment_methods: PublicPaymentMethodOption[]
  cancellation_policy: string
}

export interface PublicOrderCustomer {
  nome: string
  telefone: string
  rua: string
  numero: string
  bairro: string
  complemento?: string
  referencia?: string
}

export interface PublicOrderItemInput {
  productCodigo: string
  quantity: number
}

export interface PublicPaymentAllocation {
  method: 'PIX' | 'CASH' | 'CARD' | string
  amount: number
  installments: number
  installment_amount?: number
  status?: string
}

export interface PublicPaymentQuotePayload {
  customer: PublicOrderCustomer
  items: PublicOrderItemInput[]
  pricingPlan: string
  pixAmount?: number
  paymentTiming?: string
  website: string
}

export interface PublicPaymentQuote {
  pricing_plan: string
  payment_method: string
  payment_timing: string
  installment_count: number
  subtotal: number
  delivery_fee: number
  discount: number
  base_total: number
  total_due: number
  currency: string
  allocations: PublicPaymentAllocation[]
  minimum_order: number | null
  requires_manual_review: boolean
  warnings: string[]
}

export interface PublicPlanSummary {
  pricing_plan: string
  status: string
  installment_count: number
  total_due: number
  received_total: number
  remaining_balance: number
  fully_paid: boolean
  allocations: PublicPaymentAllocation[]
}

export interface PublicPixInfo {
  amount: number
  status: string
  copy_paste: string
  qr_code?: string
  manual_review_required: boolean
  declaration_endpoint: string
  notice: string
}

export interface PublicPixDeclarationPayload {
  trackingToken: string
  declaredSenderName: string
  declaredOriginBank?: string
  declaredAmount?: number
  declaredReference?: string
  website?: string
}

export interface PublicPixDeclarationResult {
  success: boolean
  order_codigo: string
  review_status: string
  manual_review_required: boolean
  message: string
}

export interface PublicOrderCreatePayload {
  customer: PublicOrderCustomer
  items: PublicOrderItemInput[]
  paymentMethod?: string
  paymentTiming?: string
  pricingPlan?: string
  pixAmount?: number
  notes?: string
  lgpdConsent: boolean
  website: string
}

export interface PublicOrderCreated {
  order_codigo: string
  status: string
  payment_status: string
  subtotal: number
  delivery_fee: number
  discount: number
  total: number
  payment_method: string | null
  payment_timing?: string | null
  installments?: number
  installments_amount?: number | null
  created_at: string | null
  tracking_token: string
  tracking_expires_in: number
  pricing_plan?: string | null
  payment_plan?: PublicPlanSummary | null
  pix?: PublicPixInfo | null
}

export interface PublicOrderStatus {
  order_codigo: string
  status: string
  payment_status: string
  total: number
  created_at: string | null
  updated_at: string | null
}

export interface PublicOrderTracked extends PublicOrderStatus {
  tracking_token: string
  tracking_expires_in: number
}

export interface PublicContactInfo {
  whatsapp_url: string | null
  privacy_notice_version: string
}

export interface PublicContactPayload {
  name: string
  email: string
  phone?: string
  message: string
  lgpdConsent: boolean
  website: string
}

export interface PublicContactResult {
  success: boolean
  message: string
}

interface ApiErrorBody {
  detail?: unknown
}

function extractDetail(data: unknown): string | undefined {
  if (typeof data !== 'object' || data === null) return undefined
  const detail = (data as ApiErrorBody).detail
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) {
    // Erro de validação do FastAPI (lista de campos): não vaza estrutura
    // interna; o usuário recebe uma orientação única.
    return 'Dados inválidos. Revise os campos e tente novamente.'
  }
  return undefined
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      ...init,
      headers: {
        Accept: 'application/json',
        ...(init?.body ? { 'Content-Type': 'application/json' } : {}),
        ...(init?.headers ?? {}),
      },
    })
  } catch (err) {
    if (err instanceof DOMException && err.name === 'AbortError') throw err
    throw new PublicApiError(
      'Não foi possível conectar. Verifique sua internet e tente novamente.',
      0,
    )
  }

  let body: unknown = null
  try {
    const text = await response.text()
    if (text) body = JSON.parse(text)
  } catch {
    body = null
  }

  if (!response.ok) {
    const detail = extractDetail(body)
    throw new PublicApiError(
      detail || 'Não foi possível concluir a solicitação. Tente novamente.',
      response.status,
      detail,
    )
  }

  return body as T
}

export function fetchPublicCatalog(): Promise<PublicProduct[]> {
  return request<PublicProduct[]>('/public/catalog/products')
}

export function fetchPublicCatalogConfig(): Promise<PublicCommerceConfig> {
  return request<PublicCommerceConfig>('/public/catalog/config')
}

export function createPublicOrder(
  payload: PublicOrderCreatePayload,
  idempotencyKey: string,
): Promise<PublicOrderCreated> {
  return request<PublicOrderCreated>('/public/orders', {
    method: 'POST',
    headers: { 'Idempotency-Key': idempotencyKey },
    body: JSON.stringify(payload),
  })
}

export function fetchPublicPaymentQuote(
  payload: PublicPaymentQuotePayload,
): Promise<PublicPaymentQuote> {
  return request<PublicPaymentQuote>('/public/orders/payment-quote', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function declarePublicPix(
  orderCodigo: string,
  payload: PublicPixDeclarationPayload,
): Promise<PublicPixDeclarationResult> {
  return request<PublicPixDeclarationResult>(
    `/public/orders/${encodeURIComponent(orderCodigo)}/pix-declaration`,
    {
      method: 'POST',
      body: JSON.stringify(payload),
    },
  )
}

export function trackPublicOrderByCredentials(
  orderCodigo: string,
  telefone: string,
): Promise<PublicOrderTracked> {
  return request<PublicOrderTracked>('/public/orders/track', {
    method: 'POST',
    body: JSON.stringify({ orderCodigo, telefone }),
  })
}

export function trackPublicOrderByToken(token: string): Promise<PublicOrderStatus> {
  return request<PublicOrderStatus>('/public/orders/track-by-token', {
    method: 'POST',
    body: JSON.stringify({ token }),
  })
}

export function fetchPublicContactInfo(): Promise<PublicContactInfo> {
  return request<PublicContactInfo>('/public/contact/info')
}

export function submitPublicContact(payload: PublicContactPayload): Promise<PublicContactResult> {
  return request<PublicContactResult>('/public/contact', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}
