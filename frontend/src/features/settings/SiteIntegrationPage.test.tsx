import { fireEvent, screen, waitFor } from '@testing-library/react'
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { renderWithProviders } from '@/test/utils'

vi.mock('@/lib/api/client', () => ({
  apiClient: { get: vi.fn(), post: vi.fn(), put: vi.fn() },
}))

import { apiClient } from '@/lib/api/client'
import { SiteIntegrationPage } from './SiteIntegrationPage'

const integration = {
  public_base_url: null,
  configured: false,
  enabled: false,
  status: 'not_configured',
  last_test_at: null,
  last_test_status: null,
  last_test_message: null,
  last_test_latency_ms: null,
}

describe('SiteIntegrationPage', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    vi.mocked(apiClient.get).mockResolvedValue({ data: integration })
  })

  it('salva URL pública e marca integração como habilitada', async () => {
    vi.mocked(apiClient.put).mockResolvedValue({
      data: {
        ...integration,
        public_base_url: 'https://gasflow.home',
        configured: true,
        enabled: true,
        status: 'unverified',
      },
    })
    renderWithProviders(<SiteIntegrationPage />, { route: '/app/settings/integrations/site' })
    await waitFor(() => {
      expect(screen.getByLabelText(/URL pública do site/)).toBeInTheDocument()
    })
    fireEvent.change(screen.getByLabelText(/URL pública do site/), {
      target: { value: 'https://gasflow.home' },
    })
    fireEvent.click(screen.getByLabelText(/Marcar integração como habilitada/))
    fireEvent.click(screen.getByRole('button', { name: /Salvar/ }))
    await waitFor(() => {
      expect(apiClient.put).toHaveBeenCalledWith('/site/operations/integration', {
        public_base_url: 'https://gasflow.home',
        enabled: true,
      })
    })
    expect(await screen.findByText(/Configuração salva/)).toBeInTheDocument()
  })

  it('executa teste de conexão e exibe resultado', async () => {
    vi.mocked(apiClient.get).mockResolvedValue({
      data: { ...integration, public_base_url: 'https://gasflow.home', configured: true },
    })
    vi.mocked(apiClient.post).mockResolvedValue({
      data: {
        ok: true,
        status_code: 200,
        latency_ms: 42,
        message: 'Site público respondeu com o contrato do catálogo.',
        tested_url: 'https://gasflow.home/api/v1/public/catalog/config',
        checked_at: '2026-12-25T12:00:00+00:00',
      },
    })
    renderWithProviders(<SiteIntegrationPage />, { route: '/app/settings/integrations/site' })
    await waitFor(() => {
      expect(screen.getByRole('button', { name: /Testar conexão/ })).not.toBeDisabled()
    })
    fireEvent.click(screen.getByRole('button', { name: /Testar conexão/ }))
    await waitFor(() => {
      expect(apiClient.post).toHaveBeenCalledWith('/site/operations/test-connection')
    })
    expect(await screen.findByText('Conexão validada')).toBeInTheDocument()
    expect(screen.getByText(/HTTP 200 · 42 ms/)).toBeInTheDocument()
  })

  it('exibe erro de validação devolvido pelo backend', async () => {
    vi.mocked(apiClient.get).mockResolvedValue({
      data: { ...integration, public_base_url: 'https://gasflow.home', configured: true },
    })
    vi.mocked(apiClient.put).mockRejectedValue({
      response: { data: { detail: 'Use uma URL http:// ou https://.' } },
    })
    renderWithProviders(<SiteIntegrationPage />, { route: '/app/settings/integrations/site' })
    await waitFor(() => {
      expect(screen.getByLabelText(/URL pública do site/)).toBeInTheDocument()
    })
    fireEvent.click(screen.getByRole('button', { name: /Salvar/ }))
    expect(await screen.findByText('Use uma URL http:// ou https://.')).toBeInTheDocument()
  })
})
