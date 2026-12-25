import { fireEvent, screen, waitFor } from '@testing-library/react'
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { renderWithProviders } from '@/test/utils'

vi.mock('@/lib/api/client', () => ({
  apiClient: { get: vi.fn(), post: vi.fn(), put: vi.fn() },
}))

import { apiClient } from '@/lib/api/client'
import { SiteSalesPage } from './SiteSalesPage'

const overview = {
  schema_version: 'site-integration/v1',
  generated_at: '2026-12-25T12:00:00+00:00',
  catalog: {
    active_products: 0,
    public_products: 0,
    out_of_stock_public: 0,
    blocked_mention_products: 0,
    is_empty: true,
    version: 'abc123',
    ordering_enabled: false,
    ordering_block_reason: 'Catálogo vazio',
    missing_config: ['minimum_order'],
  },
  orders: {
    total_web_orders: 0,
    by_status: {},
    last_order_at: null,
  },
  integration: {
    public_base_url: null,
    configured: false,
    enabled: false,
    status: 'not_configured',
    last_test_at: null,
    last_test_status: null,
    last_test_message: null,
    last_test_latency_ms: null,
  },
  last_sync_at: null,
  last_sync_version: null,
}

describe('SiteSalesPage', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    vi.mocked(apiClient.get).mockResolvedValue({ data: overview })
  })

  it('mostra estado vazio honesto quando o catálogo público está vazio', async () => {
    renderWithProviders(<SiteSalesPage />, { route: '/app/site' })
    await waitFor(() => {
      expect(screen.getByText('Nenhum produto publicado no site')).toBeInTheDocument()
    })
    expect(screen.getByText(/Nenhum produto, preço ou estoque é preenchido automaticamente/)).toBeInTheDocument()
    expect(screen.getByText('Nenhum pedido online registrado.')).toBeInTheDocument()
    expect(screen.getAllByText('Não configurada').length).toBeGreaterThan(0)
    expect(screen.getByText('Pendências para abrir a venda online')).toBeInTheDocument()
  })

  it('reprocessa o catálogo e recarrega a visão', async () => {
    vi.mocked(apiClient.post).mockResolvedValue({
      data: { ok: true, version: 'abc123', changed: false, synced_at: '2026-12-25T12:05:00+00:00' },
    })
    renderWithProviders(<SiteSalesPage />, { route: '/app/site' })
    await waitFor(() => {
      expect(screen.getByText('Nenhum produto publicado no site')).toBeInTheDocument()
    })
    fireEvent.click(screen.getByRole('button', { name: /Reprocessar catálogo/ }))
    await waitFor(() => {
      expect(apiClient.post).toHaveBeenCalledWith('/site/operations/reprocess')
    })
    expect(await screen.findByText(/Catálogo já estava sincronizado/)).toBeInTheDocument()
    expect(vi.mocked(apiClient.get).mock.calls.length).toBeGreaterThanOrEqual(2)
  })

  it('mostra erro com opção de tentar novamente', async () => {
    vi.mocked(apiClient.get).mockRejectedValueOnce(new Error('offline'))
    renderWithProviders(<SiteSalesPage />, { route: '/app/site' })
    await waitFor(() => {
      expect(screen.getByText('Não foi possível carregar Site e Vendas Online')).toBeInTheDocument()
    })
  })
})
