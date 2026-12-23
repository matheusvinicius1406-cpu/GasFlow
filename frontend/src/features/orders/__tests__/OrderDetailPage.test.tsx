import { screen, waitFor, fireEvent } from '@testing-library/react'
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { renderWithRoute } from '@/test/utils'

const { orderState, statusMock, registerPaymentMock, receivablesState, paymentsState, deliveryState, createDeliveryMock } = vi.hoisted(() => ({
  orderState: { data: undefined as unknown, isLoading: false, error: null as Error | null, refetch: vi.fn() },
  statusMock: vi.fn(),
  registerPaymentMock: vi.fn(),
  receivablesState: { data: { items: [] as unknown[] } },
  paymentsState: { data: { items: [] as unknown[] } },
  deliveryState: { data: null as unknown, isLoading: false },
  createDeliveryMock: vi.fn(),
}))

vi.mock('@/lib/api/hooks', () => ({
  useOrder: () => orderState,
  useUpdateOrderStatus: () => ({ mutateAsync: statusMock, isPending: false }),
  useRegisterPayment: () => ({ mutateAsync: registerPaymentMock, isPending: false }),
  useReceivables: () => receivablesState,
  useOrderPayments: () => paymentsState,
  useOrderDelivery: () => deliveryState,
  useCreateOrderDelivery: () => ({ mutateAsync: createDeliveryMock, isPending: false }),
}))

import { OrderDetailPage } from '../OrderDetailPage'

const order = {
  codigo: 'ORD-1',
  client_codigo: 'CLT-1',
  status: 'PENDING',
  payment_status: 'PENDING',
  total: 150.5,
  subtotal: 140.5,
  delivery_fee: 10,
  discount: 0,
  address_snapshot: 'Rua A, 10 - Centro',
  created_at: '2026-09-01T10:00:00',
  items: [{ id: 'i1', product_nome: 'Gás P13', quantity: 1, unit_price: 140.5, subtotal: 140.5 }],
}

function render() {
  return renderWithRoute(<OrderDetailPage />, '/orders/:codigo', '/orders/ORD-1')
}

describe('OrderDetailPage', () => {
  beforeEach(() => {
    orderState.data = undefined
    orderState.isLoading = false
    orderState.error = null
    receivablesState.data = { items: [] }
    paymentsState.data = { items: [] }
    deliveryState.data = null
    deliveryState.isLoading = false
    statusMock.mockReset().mockResolvedValue(undefined)
    registerPaymentMock.mockReset().mockResolvedValue(undefined)
    createDeliveryMock.mockReset().mockResolvedValue({ success: true, created: true, delivery: {} })
  })

  it('shows loading spinner while loading', () => {
    orderState.isLoading = true
    const { container } = render()
    expect(container.querySelector('.animate-spin')).toBeInTheDocument()
  })

  it('renders the order header, items and totals', async () => {
    orderState.data = order
    render()
    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'Pedido #ORD-1' })).toBeInTheDocument()
    })
    expect(screen.getByText('Código: CLT-1')).toBeInTheDocument()
    expect(screen.getByText('Gás P13')).toBeInTheDocument()
    expect(screen.getByText('Rua A, 10 - Centro')).toBeInTheDocument()
  })

  it('offers the status transitions for a PENDING order', async () => {
    orderState.data = order
    render()
    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'Confirmar' })).toBeInTheDocument()
    })
    expect(screen.getByRole('button', { name: 'Cancelar' })).toBeInTheDocument()
  })

  it('opens the payment form when registering a payment', async () => {
    orderState.data = order
    render()
    fireEvent.click(await screen.findByRole('button', { name: /Registrar Pagamento/i }))
    expect(screen.getByLabelText(/Valor \(R\$\)/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Confirmar Pagamento' })).toBeInTheDocument()
  })

  it('cria a entrega a partir do pedido quando ainda não existe', async () => {
    orderState.data = order
    const confirmSpy = vi.spyOn(window, 'confirm').mockReturnValue(true)
    render()
    fireEvent.click(await screen.findByRole('button', { name: /Criar entrega/i }))
    await waitFor(() => {
      expect(createDeliveryMock).toHaveBeenCalledWith({ order_codigo: 'ORD-1' })
    })
    confirmSpy.mockRestore()
  })

  it('exibe a entrega vinculada quando já existe', async () => {
    orderState.data = order
    deliveryState.data = {
      id: 'del-1',
      order_id: 'ORD-1',
      status: 'EN_ROUTE',
      driver_id: 'drv-1',
      notes: 'Portão azul',
    }
    render()
    expect(await screen.findByText('drv-1')).toBeInTheDocument()
    expect(screen.getByText('Portão azul')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Criar entrega/i })).not.toBeInTheDocument()
  })

  it('shows the error state when the order cannot be loaded', () => {
    orderState.error = new Error('boom')
    render()
    expect(
      screen.getByText('Não foi possível carregar os dados do pedido.')
    ).toBeInTheDocument()
  })
})
