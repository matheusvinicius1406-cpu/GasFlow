import { render, screen, fireEvent } from '@testing-library/react'
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'
import { CampaignWizardPage } from './CampaignWizardPage'

// Mock useNavigate
const mockNavigate = vi.fn()
vi.mock('react-router-dom', async () => {
  const actual = await vi.importActual('react-router-dom')
  return {
    ...actual,
    useNavigate: () => mockNavigate,
  }
})

// Mock API
vi.mock('@/lib/api/client', () => ({
  apiClient: {
    get: vi.fn().mockResolvedValue({ data: { lists: [] } }),
    post: vi.fn().mockResolvedValue({ data: { id: 1, status: 'DRAFT' } }),
  },
}))

function renderWithProviders(ui: React.ReactElement) {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  })
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter>{ui}</MemoryRouter>
    </QueryClientProvider>
  )
}

async function goToStep2() {
  fireEvent.change(await screen.findByPlaceholderText(/Promoção/), {
    target: { value: 'Teste' },
  })
  fireEvent.click(screen.getByText('Próximo'))
  await screen.findByText('Mensagem da Campanha')
}

async function goToStep3() {
  await goToStep2()
  fireEvent.change(screen.getByPlaceholderText(/Digite a mensagem/), {
    target: { value: 'Mensagem de teste' },
  })
  fireEvent.click(screen.getByText('Próximo'))
  await screen.findByText('Nenhuma lista disponível')
}

describe('CampaignWizardPage', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('renders wizard header and step 1', async () => {
    renderWithProviders(<CampaignWizardPage />)
    expect(await screen.findByText('Nova Campanha')).toBeInTheDocument()
    expect(screen.getByText('Detalhes da Campanha')).toBeInTheDocument()
    expect(screen.getByText(/Nome da Campanha/)).toBeInTheDocument()
  })

  it('shows step indicator with all steps', async () => {
    renderWithProviders(<CampaignWizardPage />)
    expect(await screen.findByText('Detalhes')).toBeInTheDocument()
    expect(screen.getByText('Mensagem')).toBeInTheDocument()
    expect(screen.getByText('Público')).toBeInTheDocument()
    expect(screen.getByText('Revisão')).toBeInTheDocument()
    expect(screen.getByText('Resultados')).toBeInTheDocument()
  })

  it('validates name required on next', async () => {
    renderWithProviders(<CampaignWizardPage />)
    const next = await screen.findByText('Próximo')

    // Click next without filling name
    fireEvent.click(next)
    expect(await screen.findByText('Nome é obrigatório.')).toBeInTheDocument()
  })

  it('navigates to step 2 with valid name', async () => {
    renderWithProviders(<CampaignWizardPage />)
    await screen.findByText('Próximo')

    // Fill name
    fireEvent.change(screen.getByPlaceholderText(/Promoção/), {
      target: { value: 'Campanha Teste' },
    })

    fireEvent.click(screen.getByText('Próximo'))
    expect(await screen.findByText('Mensagem da Campanha')).toBeInTheDocument()
  })

  it('validates message required on step 2', async () => {
    renderWithProviders(<CampaignWizardPage />)
    await goToStep2()

    // Click next without message
    fireEvent.click(screen.getByText('Próximo'))
    expect(await screen.findByText('Mensagem é obrigatória.')).toBeInTheDocument()
  })

  it('shows back button on step 2', async () => {
    renderWithProviders(<CampaignWizardPage />)
    await goToStep2()

    expect(screen.getByText('Voltar')).toBeInTheDocument()
  })

  it('navigates back to step 1 from step 2', async () => {
    renderWithProviders(<CampaignWizardPage />)
    await goToStep2()

    fireEvent.click(screen.getByText('Voltar'))
    expect(await screen.findByText('Detalhes da Campanha')).toBeInTheDocument()
  })

  it('shows empty state when no lists available', async () => {
    renderWithProviders(<CampaignWizardPage />)
    await goToStep3()

    expect(await screen.findByText('Nenhuma lista disponível')).toBeInTheDocument()
  })

  it('shows WhatsApp message preview in template step', async () => {
    renderWithProviders(<CampaignWizardPage />)
    await goToStep2()

    expect(await screen.findByText('Pré-visualização')).toBeInTheDocument()
  })

  it('displays character count in template step', async () => {
    renderWithProviders(<CampaignWizardPage />)
    await goToStep2()

    expect(await screen.findByText(/\/4096 caracteres/)).toBeInTheDocument()
  })
})
