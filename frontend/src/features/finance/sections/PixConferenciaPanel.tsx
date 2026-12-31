import { useCallback, useEffect, useState } from 'react'
import { RefreshCw } from 'lucide-react'
import { Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/Card'
import { Input } from '@/components/ui/Input'
import { apiClient } from '@/lib/api/client'
import { formatCurrency } from '@/lib/utils'
import { METHOD_LABELS } from '../financeLabels'

interface PaymentReportItem {
  id: string
  payment_id: string
  order_codigo: string
  declared_sender_name: string
  declared_origin_bank: string
  declared_amount_cents: number
  declared_reference: string
  submitted_at: string
  review_status: string
}

interface AllocationItem {
  id: string
  method: string
  amount_cents: number
  installments: number
  installment_amount: number
  status: string
}

interface PlanState {
  plan: {
    pricing_plan: string
    status: string
    total_due_cents: number
  }
  allocations: AllocationItem[]
  total_due: number
  received_total: number
  remaining_balance: number
  fully_paid: boolean
}

const ALLOCATION_LABELS: Record<string, string> = {
  PIX: 'PIX',
  CASH: 'Dinheiro',
  CARD: 'Cartão',
}

function num(value: unknown): number {
  const parsed = Number(value)
  return Number.isFinite(parsed) ? parsed : 0
}

/**
 * Conferência manual de PIX e visualização do plano dividido (Desktop/web).
 * A confirmação continua sendo humana e o backend valida permissão, valor e
 * idempotência. A tela nunca calcula preço: lê o plano oficial do backend.
 */
export function PixConferenciaPanel() {
  const [reports, setReports] = useState<PaymentReportItem[]>([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [busyId, setBusyId] = useState('')
  const [orderCodigo, setOrderCodigo] = useState('')
  const [planState, setPlanState] = useState<PlanState | null>(null)
  const [planError, setPlanError] = useState('')
  const [verifiedAmount, setVerifiedAmount] = useState<Record<string, string>>({})
  const [verifiedSender, setVerifiedSender] = useState<Record<string, string>>({})
  const [verifiedReference, setVerifiedReference] = useState<Record<string, string>>({})
  const [verifiedAccount, setVerifiedAccount] = useState<Record<string, string>>({})
  const [rejectReason, setRejectReason] = useState<Record<string, string>>({})

  const loadReports = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      const { data } = await apiClient.get('/payments/reports', { params: { status: 'PENDING', limit: 50 } })
      setReports(Array.isArray(data?.items) ? data.items : [])
    } catch {
      setError('Não foi possível carregar a fila de PIX pendentes.')
      setReports([])
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void loadReports()
  }, [loadReports])

  const loadPlan = async () => {
    const codigo = orderCodigo.trim()
    if (!codigo) return
    setPlanError('')
    setPlanState(null)
    try {
      const { data } = await apiClient.get(`/payments/orders/${encodeURIComponent(codigo)}/plan`)
      setPlanState(data as PlanState)
    } catch {
      setPlanError('Plano de pagamento não encontrado para este pedido.')
    }
  }

  const confirmReport = async (report: PaymentReportItem) => {
    const amount = verifiedAmount[report.id] ?? String(num(report.declared_amount_cents))
    setBusyId(report.id)
    setError('')
    try {
      await apiClient.post(`/payments/${report.payment_id}/reports/${report.id}/confirm`, {
        verified_destination_account_id: verifiedAccount[report.id] || '',
        verified_amount: num(amount),
        verified_sender_name: verifiedSender[report.id] || report.declared_sender_name,
        verified_reference: verifiedReference[report.id] || report.declared_reference || '',
        notes: '',
      })
      await loadReports()
    } catch {
      setError('Não foi possível confirmar a declaração. Verifique os dados bancários.')
    } finally {
      setBusyId('')
    }
  }

  const rejectReport = async (report: PaymentReportItem) => {
    const reason = (rejectReason[report.id] || '').trim()
    if (!reason) {
      setError('Informe o motivo da rejeição.')
      return
    }
    setBusyId(report.id)
    setError('')
    try {
      await apiClient.post(`/payments/${report.payment_id}/reports/${report.id}/reject`, {
        rejection_reason: reason,
      })
      await loadReports()
    } catch {
      setError('Não foi possível rejeitar a declaração.')
    } finally {
      setBusyId('')
    }
  }

  return (
    <div className="space-y-6" data-testid="pix-conferencia-panel">
      <Card data-testid="pix-fila-card">
        <CardHeader className="flex flex-row items-center justify-between gap-2">
          <CardTitle className="text-base">Fila de PIX pendentes</CardTitle>
          <Button variant="outline" size="sm" onClick={() => void loadReports()} disabled={loading}>
            <RefreshCw className={loading ? 'h-4 w-4 animate-spin' : 'h-4 w-4'} />
            Atualizar
          </Button>
        </CardHeader>
        <CardContent className="space-y-4">
          {error ? <p className="text-sm text-destructive">{error}</p> : null}
          {reports.length === 0 && !loading ? (
            <p className="py-4 text-center text-sm text-muted-foreground">
              Nenhuma declaração PIX pendente de conferência.
            </p>
          ) : null}
          {reports.map((report) => (
            <div key={report.id} className="space-y-3 rounded-md border p-3 text-sm">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-medium">Pedido #{report.order_codigo}</span>
                <Badge variant="warning">{report.review_status}</Badge>
              </div>
              <dl className="grid gap-2 sm:grid-cols-2">
                <div>
                  <dt className="text-xs text-muted-foreground">Valor declarado</dt>
                  <dd>{formatCurrency(num(report.declared_amount_cents))}</dd>
                </div>
                <div>
                  <dt className="text-xs text-muted-foreground">Nome declarado</dt>
                  <dd>{report.declared_sender_name || '—'}</dd>
                </div>
                <div>
                  <dt className="text-xs text-muted-foreground">Banco declarado</dt>
                  <dd>{report.declared_origin_bank || '—'}</dd>
                </div>
                <div>
                  <dt className="text-xs text-muted-foreground">Referência declarada</dt>
                  <dd>{report.declared_reference || '—'}</dd>
                </div>
              </dl>
              <div className="grid gap-2 sm:grid-cols-2">
                <Input
                  aria-label={`Valor verificado do pedido ${report.order_codigo}`}
                  placeholder="Valor verificado no banco"
                  value={verifiedAmount[report.id] ?? String(num(report.declared_amount_cents))}
                  onChange={(e) => setVerifiedAmount((prev) => ({ ...prev, [report.id]: e.target.value }))}
                />
                <Input
                  aria-label={`Nome observado do pedido ${report.order_codigo}`}
                  placeholder="Nome observado no extrato"
                  value={verifiedSender[report.id] ?? ''}
                  onChange={(e) => setVerifiedSender((prev) => ({ ...prev, [report.id]: e.target.value }))}
                />
                <Input
                  aria-label={`Conta recebedora do pedido ${report.order_codigo}`}
                  placeholder="Conta onde caiu"
                  value={verifiedAccount[report.id] ?? ''}
                  onChange={(e) => setVerifiedAccount((prev) => ({ ...prev, [report.id]: e.target.value }))}
                />
                <Input
                  aria-label={`Referência bancária do pedido ${report.order_codigo}`}
                  placeholder="Referência bancária"
                  value={verifiedReference[report.id] ?? report.declared_reference ?? ''}
                  onChange={(e) => setVerifiedReference((prev) => ({ ...prev, [report.id]: e.target.value }))}
                />
              </div>
              <div className="flex flex-wrap items-end gap-2">
                <Input
                  aria-label={`Motivo de rejeição do pedido ${report.order_codigo}`}
                  placeholder="Motivo da rejeição"
                  value={rejectReason[report.id] ?? ''}
                  onChange={(e) => setRejectReason((prev) => ({ ...prev, [report.id]: e.target.value }))}
                  className="max-w-xs"
                />
                <Button
                  size="sm"
                  onClick={() => void confirmReport(report)}
                  disabled={busyId === report.id}
                >
                  Confirmar PIX
                </Button>
                <Button
                  size="sm"
                  variant="destructive"
                  onClick={() => void rejectReport(report)}
                  disabled={busyId === report.id}
                >
                  Rejeitar
                </Button>
              </div>
            </div>
          ))}
        </CardContent>
      </Card>

      <Card data-testid="plano-pagamento-card">
        <CardHeader>
          <CardTitle className="text-base">Plano de pagamento do pedido</CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="flex flex-wrap items-end gap-2">
            <Input
              aria-label="Código do pedido"
              placeholder="Código do pedido"
              value={orderCodigo}
              onChange={(e) => setOrderCodigo(e.target.value)}
              className="max-w-xs"
            />
            <Button size="sm" variant="outline" onClick={() => void loadPlan()}>
              Ver divisão
            </Button>
          </div>
          {planError ? <p className="text-sm text-destructive">{planError}</p> : null}
          {planState ? (
            <div className="space-y-3 text-sm" data-testid="plano-detalhe">
              <div className="flex flex-wrap gap-4">
                <span>
                  <span className="text-muted-foreground">Modalidade: </span>
                  {planState.plan.pricing_plan}
                </span>
                <span>
                  <span className="text-muted-foreground">Total do plano: </span>
                  {formatCurrency(num(planState.total_due))}
                </span>
                <span>
                  <span className="text-muted-foreground">Recebido: </span>
                  {formatCurrency(num(planState.received_total))}
                </span>
                <span>
                  <span className="text-muted-foreground">Saldo: </span>
                  {formatCurrency(num(planState.remaining_balance))}
                </span>
                <Badge variant={planState.fully_paid ? 'success' : 'warning'}>
                  {planState.fully_paid ? 'Quitado' : 'Parcial'}
                </Badge>
              </div>
              <ul className="space-y-2">
                {(planState.allocations ?? []).map((alloc) => (
                  <li
                    key={alloc.id}
                    className="flex flex-wrap items-center justify-between gap-2 rounded-md border px-3 py-2"
                  >
                    <span>
                      {ALLOCATION_LABELS[alloc.method] ?? METHOD_LABELS[alloc.method] ?? alloc.method}
                      {alloc.installments > 1
                        ? ` — ${alloc.installments}x de ${formatCurrency(num(alloc.installment_amount))}`
                        : ''}
                    </span>
                    <span>
                      {formatCurrency(num(alloc.amount_cents))} · {alloc.status}
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
        </CardContent>
      </Card>
    </div>
  )
}
