import { render, screen, waitFor, fireEvent } from '@testing-library/react'
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { MemoryRouter } from 'react-router-dom'

const { mockStatus, mockSettings, mockUpdate, mockTest, mockProviders, mockUsage } = vi.hoisted(() => ({
  mockStatus: vi.fn<() => Promise<{ data: unknown }>>(),
  mockSettings: vi.fn<() => Promise<{ data: unknown }>>(),
  mockUpdate: vi.fn<(data: unknown) => Promise<{ data: unknown }>>(),
  mockTest: vi.fn<(prompt: string) => Promise<{ data: unknown }>>(),
  mockProviders: vi.fn<() => Promise<{ data: unknown }>>(),
  mockUsage: vi.fn<() => Promise<{ data: unknown }>>(),
}))

vi.mock('@/lib/api/client', () => ({
  api: {
    ai: {
      status: mockStatus,
      settings: mockSettings,
      updateSettings: mockUpdate,
      test: mockTest,
      providers: mockProviders,
      usage: mockUsage,
    },
  },
}))

import { AISettingsPage } from './AISettings'

function renderPage() {
  return render(
    <MemoryRouter>
      <AISettingsPage />
    </MemoryRouter>,
  )
}

const SETTINGS = {
  enabled: true,
  provider: 'multi',
  model: 'baidu/ernie-5.5-flash-preview:free',
  timeout_seconds: 60,
  last_health_check: null,
}

const PROVIDERS = {
  zero_cost_only: true,
  allow_paid_models: false,
  active_provider_mode: 'multi',
  summary: { total: 2, configured: 1, eligible: 1, blocked: 1, circuit_open: 0 },
  providers: [
    {
      provider: 'openrouter',
      model: 'nvidia/nemotron-3.5-lightning:free',
      eligible: true,
      block_reason: null,
      reason_message: null,
      configured: true,
      last_error: null,
      last_error_message: null,
      last_http_status: 200,
      last_latency_ms: 1234.5,
      last_success_at: '2026-12-24T20:00:00Z',
      cooldown_remaining_seconds: 0,
      circuit_open: false,
      daily_limit: 40,
      daily_used: 3,
      daily_remaining: 37,
    },
    {
      provider: 'groq',
      model: null,
      eligible: false,
      block_reason: 'PROVIDER_DISABLED',
      reason_message: 'Provedor desabilitado ou sem credencial/modelo configurado.',
      configured: false,
      last_error: null,
      last_error_message: null,
      last_http_status: null,
      last_latency_ms: null,
      last_success_at: null,
      cooldown_remaining_seconds: 0,
      circuit_open: false,
      daily_limit: 20,
      daily_used: null,
      daily_remaining: null,
    },
  ],
}

const USAGE = {
  date: '2026-12-24',
  total_attempts: 3,
  succeeded: 2,
  failed: 1,
  input_tokens: 120,
  output_tokens: 80,
  daily_used: 3,
  daily_limit: 40,
  daily_remaining: 37,
  global_used: 3,
  global_remaining: 37,
  circuit: { open: false, consecutive_failures: 0, cooldown_remaining_seconds: 0, last_error: null },
}

describe('AISettingsPage', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    mockStatus.mockResolvedValue({ data: { state: 'ready', message: 'IA pronta.', progress: null } })
    mockSettings.mockResolvedValue({ data: SETTINGS })
    mockUpdate.mockResolvedValue({ data: { ...SETTINGS, enabled: false } })
    mockTest.mockResolvedValue({
      data: { response: 'Resposta de teste da IA.', provider: 'local', error: null },
    })
    mockProviders.mockResolvedValue({ data: PROVIDERS })
    mockUsage.mockResolvedValue({ data: USAGE })
  })

  it('1. mostra status ready', async () => {
    renderPage()
    expect(await screen.findByText('IA pronta')).toBeInTheDocument()
    expect(screen.getByText('IA pronta.')).toBeInTheDocument()
  })

  it('2. mostra preparing com progresso', async () => {
    mockStatus.mockResolvedValue({
      data: { state: 'preparing', message: 'Preparando IA… 45%', progress: 45 },
    })
    renderPage()
    expect(await screen.findByText('Preparando IA…')).toBeInTheDocument()
    expect(screen.getByText('45%')).toBeInTheDocument()
  })

  it('3. toggle desativa a IA (PATCH enabled=false + reload)', async () => {
    renderPage()
    const toggle = await screen.findByRole('switch', { name: 'Ativar Inteligência' })
    fireEvent.click(toggle)
    await waitFor(() => {
      expect(mockUpdate).toHaveBeenCalledWith({ enabled: false })
    })
    // Após o toggle, a página recarrega status+settings
    await waitFor(() => {
      expect(mockStatus).toHaveBeenCalledTimes(2)
      expect(mockSettings).toHaveBeenCalledTimes(2)
    })
  })

  it('4. cenário B: sem toggle de serviço externo (fallback não existe)', async () => {
    renderPage()
    await screen.findByText('IA pronta')
    // Nenhum switch além do "Ativar Inteligência"
    const switches = screen.getAllByRole('switch')
    expect(switches).toHaveLength(1)
    // Aviso de privacidade: dados sanitizados antes do envio
    expect(screen.getByText(/sanitizados antes do envio/)).toBeInTheDocument()
  })

  it('5. teste rápido mostra resposta e marca provider local', async () => {
    renderPage()
    await screen.findByText('IA pronta')
    fireEvent.change(screen.getByLabelText('Pergunta de teste'), {
      target: { value: 'Olá, responda OK' },
    })
    fireEvent.click(screen.getByRole('button', { name: /testar/i }))
    const result = await screen.findByTestId('ai-test-result')
    expect(result).toHaveTextContent('Resposta de teste da IA.')
    expect(result).toHaveTextContent('Respondido pela IA.')
    expect(mockTest).toHaveBeenCalledWith('Olá, responda OK')
  })

  it('6. diagnóstico administrativo mostra política, resumo, HTTP/latência/cota e motivo sem segredos', async () => {
    renderPage()
    await screen.findByText('IA pronta')
    fireEvent.click(screen.getByRole('button', { name: /avançado/i }))
    const summary = await screen.findByTestId('ai-diagnostics-summary')
    expect(summary).toHaveTextContent('2 integrações')
    expect(summary).toHaveTextContent('1 elegíveis')
    const diagnostics = screen.getByTestId('ai-diagnostics')
    expect(diagnostics).toHaveTextContent('Política de custo zero: ativa')
    expect(diagnostics).toHaveTextContent('nvidia/nemotron-3.5-lightning:free')
    expect(diagnostics).toHaveTextContent('HTTP 200')
    expect(diagnostics).toHaveTextContent('1235 ms')
    expect(diagnostics).toHaveTextContent('cota 3/40 (restam 37)')
    expect(diagnostics).toHaveTextContent('Provedor desabilitado ou sem credencial/modelo configurado.')
    const usage = screen.getByTestId('ai-usage-diagnostics')
    expect(usage).toHaveTextContent('3 tentativas')
    expect(usage).toHaveTextContent('Cota global: 3 usadas · restam 37')
    expect(diagnostics.textContent?.toLowerCase()).not.toContain('api_key')
    expect(diagnostics.textContent?.toLowerCase()).not.toContain('bearer')
  })

  it('7. teste rápido com erro mostra mensagem padronizada e código', async () => {
    mockTest.mockResolvedValue({
      data: {
        response: '',
        provider: 'none',
        error: 'Limite gratuito do provedor atingido. Tente novamente em instantes.',
        error_code: 'AI_RATE_LIMITED',
      },
    })
    renderPage()
    await screen.findByText('IA pronta')
    fireEvent.change(screen.getByLabelText('Pergunta de teste'), {
      target: { value: 'ping' },
    })
    fireEvent.click(screen.getByRole('button', { name: /testar/i }))
    const result = await screen.findByTestId('ai-test-result')
    expect(result).toHaveTextContent('Limite gratuito do provedor atingido.')
    expect(result).toHaveTextContent('IA indisponível.')
    expect(result).toHaveTextContent('(AI_RATE_LIMITED)')
  })

  it('8. texto principal usa IA centralizada do servidor, não execução local', async () => {
    renderPage()
    await screen.findByText('IA pronta')
    expect(screen.getByText(/IA centralizada do servidor/)).toBeInTheDocument()
    expect(screen.queryByText(/funciona localmente/)).not.toBeInTheDocument()
  })

  it('9. resposta online de sucesso também exibe "Respondido pela IA."', async () => {
    mockTest.mockResolvedValue({
      data: { response: 'OK', provider: 'online', error: null, error_code: null },
    })
    renderPage()
    await screen.findByText('IA pronta')
    fireEvent.change(screen.getByLabelText('Pergunta de teste'), {
      target: { value: 'ping' },
    })
    fireEvent.click(screen.getByRole('button', { name: /testar/i }))
    const result = await screen.findByTestId('ai-test-result')
    expect(result).toHaveTextContent('Respondido pela IA.')
    expect(result).not.toHaveTextContent('IA indisponível.')
  })
})
