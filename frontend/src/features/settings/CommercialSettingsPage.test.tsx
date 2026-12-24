import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { MemoryRouter } from 'react-router-dom'
import { CommercialSettingsPage } from './CommercialSettingsPage'
import { apiClient } from '@/lib/api/client'

const settingsPayload = {
  products: [
    {
      codigo: 'P13',
      nome: 'Gás P13',
      tipo: 'GAS',
      ativo: true,
      bloqueado: false,
      preco: 120,
      cartao_habilitado: true,
      preco_cartao_1x: 125,
      preco_cartao_2x: 130,
    },
    {
      codigo: 'P45',
      nome: 'Gás P45',
      tipo: 'GAS',
      ativo: false,
      bloqueado: true,
      preco: 250,
      cartao_habilitado: false,
      preco_cartao_1x: null,
      preco_cartao_2x: null,
    },
  ],
  schedule: {
    timezone: 'America/Belem',
    weekly_schedule: {
      '0': { label: 'Segunda-feira', enabled: true, start: '07:00', end: '20:00' },
      '6': { label: 'Domingo', enabled: true, start: '07:00', end: '13:00' },
    },
  },
  neighborhoods: ['Cruzeiro', 'Maracuera'],
  delivery: {
    free_delivery_max_km: 4,
    above_free_km_fee: 5,
    water_max_km: 2.8,
    delivery_fee_configured: null,
    minimum_order: null,
    minimum_order_defined: false,
    p13_max_distance_defined: false,
    depot: null,
    depot_configured: false,
    route_provider: 'OSRM (estrito, sem fallback Haversine)',
  },
  payments: {
    prepaid: ['PIX'],
    on_delivery: ['PIX', 'DINHEIRO', 'DEBITO', 'CREDITO'],
    max_installments: 2,
    installments_note: 'Crédito em até 2x',
    active_payment_methods: [{ code: 'PIX', name: 'PIX' }],
    debit_credit_price_defined: false,
    mixed_installments_defined: false,
  },
  cancellation_policy: '',
  blocked_product_terms: ['P45'],
  ordering: {
    orders_enabled_setting: false,
    block_reason: 'A loja ainda não está recebendo pedidos pelo site.',
    missing_config: ['commerce.orders_enabled', 'commerce.minimum_order'],
    is_open_now: false,
    timezone: 'America/Belem',
  },
  pending_decisions: [
    { key: 'depot_coordinates', title: 'Coordenadas oficiais do depósito', detail: 'Pendente' },
  ],
}

vi.mock('@/lib/api/client', () => ({
  apiClient: {
    get: vi.fn(),
    put: vi.fn(),
  },
}))

const mockedGet = vi.mocked(apiClient.get)
const mockedPut = vi.mocked(apiClient.put)

function renderPage() {
  return render(
    <MemoryRouter>
      <CommercialSettingsPage />
    </MemoryRouter>,
  )
}

describe('CommercialSettingsPage', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    mockedGet.mockImplementation((url: string) => {
      if (url.startsWith('/settings/commercial/history')) {
        return Promise.resolve({ data: { items: [] } })
      }
      return Promise.resolve({ data: settingsPayload })
    })
    vi.spyOn(window, 'confirm').mockReturnValue(true)
  })

  it('mostra produtos, bloqueio do P45 e pendências', async () => {
    renderPage()
    await waitFor(() => expect(screen.getByText(/Gás P13/)).toBeInTheDocument())
    expect(screen.getByText(/Gás P45/)).toBeInTheDocument()
    expect(screen.getByText('Bloqueado para novas vendas')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: 'Origem de roteamento' }))
    expect(screen.getByText(/Não configurada \(pendente\)/)).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: 'Status do recebimento' }))
    expect(screen.getByText(/A loja ainda não está recebendo pedidos/)).toBeInTheDocument()
    expect(screen.getByText(/Coordenadas oficiais do depósito/)).toBeInTheDocument()
  })

  it('salva preço via API somente após confirmação', async () => {
    mockedPut.mockResolvedValue({ data: settingsPayload })
    renderPage()
    await waitFor(() => expect(screen.getByText(/Gás P13/)).toBeInTheDocument())

    const firstSaveButton = screen.getAllByRole('button', { name: /Salvar preço/ })[0]
    if (!firstSaveButton) throw new Error('botão Salvar preço ausente')
    fireEvent.click(firstSaveButton)

    await waitFor(() => {
      expect(mockedPut).toHaveBeenCalledWith('/settings/commercial/products/P13', {
        preco: 120,
        cartao_habilitado: true,
        preco_cartao_1x: 125,
        preco_cartao_2x: 130,
      })
    })
  })

  it('mostra erro do backend quando a validação falha', async () => {
    mockedPut.mockRejectedValue({
      response: { data: { detail: 'Preço total 2x não pode ser menor que o preço 1x' } },
    })
    renderPage()
    await waitFor(() => expect(screen.getByText(/Gás P13/)).toBeInTheDocument())
    const firstSaveButton = screen.getAllByRole('button', { name: /Salvar preço/ })[0]
    if (!firstSaveButton) throw new Error('botão Salvar preço ausente')
    fireEvent.click(firstSaveButton)
    await waitFor(() => {
      expect(
        screen.getByText('Preço total 2x não pode ser menor que o preço 1x'),
      ).toBeInTheDocument()
    })
  })

  it('valida horário e envia weekly_schedule', async () => {
    mockedPut.mockResolvedValue({ data: settingsPayload })
    renderPage()
    await waitFor(() => expect(screen.getByText(/Gás P13/)).toBeInTheDocument())
    fireEvent.click(screen.getByRole('button', { name: 'Horários' }))
    fireEvent.click(screen.getByRole('button', { name: /Salvar horários/ }))
    await waitFor(() => {
      expect(mockedPut).toHaveBeenCalledWith(
        '/settings/commercial',
        expect.objectContaining({
          weekly_schedule: expect.objectContaining({
            '0': { start: '07:00', end: '20:00' },
            '6': { start: '07:00', end: '13:00' },
          }),
        }),
      )
    })
  })
})
