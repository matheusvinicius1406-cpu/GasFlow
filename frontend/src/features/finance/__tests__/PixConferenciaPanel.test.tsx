import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { PixConferenciaPanel } from '../sections/PixConferenciaPanel'

const h = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }))

vi.mock('@/lib/api/client', () => ({ apiClient: { get: h.get, post: h.post } }))

const report = {
  id: 'rep-1',
  payment_id: 'pay-1',
  order_codigo: '130001',
  declared_sender_name: 'Fulano',
  declared_origin_bank: 'Banco X',
  declared_amount_cents: 50,
  declared_reference: 'REF-1',
  submitted_at: '2026-12-31T10:00:00',
  review_status: 'PENDING',
}

const plan = {
  plan: { pricing_plan: 'PIX_CREDITO_2X', status: 'PENDING', total_due_cents: 130 },
  allocations: [
    { id: 'a1', method: 'PIX', amount_cents: 50, installments: 1, installment_amount: 50, status: 'AWAITING_MANUAL_REVIEW' },
    { id: 'a2', method: 'CARD', amount_cents: 80, installments: 2, installment_amount: 40, status: 'PENDING_EXTERNAL_COLLECTION' },
  ],
  total_due: 130,
  received_total: 0,
  remaining_balance: 130,
  fully_paid: false,
}

describe('PixConferenciaPanel', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    h.post.mockResolvedValue({ data: { success: true } })
    h.get.mockImplementation((url: string) => {
      if (url === '/payments/reports') return Promise.resolve({ data: { items: [report], count: 1 } })
      if (url === '/payments/orders/130001/plan') return Promise.resolve({ data: plan })
      return Promise.resolve({ data: {} })
    })
  })

  it('mostra a fila de PIX pendentes e confirma com dados verificados', async () => {
    render(<PixConferenciaPanel />)
    expect(await screen.findByText('Pedido #130001')).toBeInTheDocument()
    expect(screen.getByText('Fulano')).toBeInTheDocument()
    expect(screen.getByText('R$ 50,00')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: 'Confirmar PIX' }))
    await waitFor(() =>
      expect(h.post).toHaveBeenCalledWith(
        '/payments/pay-1/reports/rep-1/confirm',
        expect.objectContaining({
          verified_amount: 50,
          verified_sender_name: 'Fulano',
          verified_reference: 'REF-1',
        }),
      ),
    )
  })

  it('exige motivo para rejeitar', async () => {
    render(<PixConferenciaPanel />)
    await screen.findByText('Pedido #130001')
    fireEvent.click(screen.getByRole('button', { name: 'Rejeitar' }))
    expect(await screen.findByText('Informe o motivo da rejeição.')).toBeInTheDocument()
    expect(h.post).not.toHaveBeenCalled()
  })

  it('mostra a divisão do plano vinda do backend', async () => {
    render(<PixConferenciaPanel />)
    fireEvent.change(screen.getByLabelText('Código do pedido'), { target: { value: '130001' } })
    fireEvent.click(screen.getByRole('button', { name: 'Ver divisão' }))
    const detalhe = await screen.findByTestId('plano-detalhe')
    expect(detalhe).toHaveTextContent('PIX_CREDITO_2X')
    expect(detalhe).toHaveTextContent('2x de R$ 40,00')
    expect(detalhe).toHaveTextContent('Parcial')
    expect(h.get).toHaveBeenCalledWith('/payments/orders/130001/plan')
  })
})
