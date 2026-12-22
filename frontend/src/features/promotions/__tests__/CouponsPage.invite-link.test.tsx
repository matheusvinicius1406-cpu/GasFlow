import { screen, fireEvent } from '@testing-library/react'
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { renderWithProviders } from '@/test/utils'

const mockPost = vi.fn()
const mockGet = vi.fn()
vi.mock('@/lib/api/client', () => ({
  apiClient: {
    post: (...args: unknown[]) => mockPost(...args),
    get: (...args: unknown[]) => mockGet(...args),
  },
}))

import { CouponsPage } from '../CouponsPage'

describe('CouponsPage invite link', () => {
  beforeEach(() => {
    mockPost.mockReset()
    mockGet.mockReset()
    mockGet.mockResolvedValue({ data: { coupons: [], total: 0 } })
  })

  it('renders generate invite button', async () => {
    renderWithProviders(<CouponsPage />)
    expect(await screen.findByText('Gerar link de convite')).toBeInTheDocument()
  })

  it('opens modal and generates token', async () => {
    mockPost.mockResolvedValue({ data: { invite_token: 'GF-INV-test123' } })

    renderWithProviders(<CouponsPage />)
    fireEvent.click(await screen.findByText('Gerar link de convite'))

    const codigoInput = await screen.findByPlaceholderText(/código do cliente/i)
    fireEvent.change(codigoInput, { target: { value: '000001' } })

    const gerarBtn = screen.getByText('Gerar token')
    expect(gerarBtn).not.toBeDisabled()
    fireEvent.click(gerarBtn)

    expect(
      await screen.findByText('GF-INV-test123')
    ).toBeInTheDocument()
    expect(mockPost).toHaveBeenCalledWith('/coupons/generate-invite-token', {
      client_codigo: '000001',
    })
  })

  it('calls API on failed token generation', async () => {
    mockPost.mockRejectedValue(new Error('fail'))

    renderWithProviders(<CouponsPage />)
    fireEvent.click(await screen.findByText('Gerar link de convite'))

    fireEvent.change(await screen.findByPlaceholderText(/código do cliente/i), {
      target: { value: '999999' },
    })

    fireEvent.click(screen.getByText('Gerar token'))

    expect(
      await screen.findByText('Falha ao gerar token de convite.')
    ).toBeInTheDocument()
    expect(mockPost).toHaveBeenCalledWith('/coupons/generate-invite-token', {
      client_codigo: '999999',
    })
    expect(screen.getByText('Gerar token')).not.toBeDisabled()
  })
})
