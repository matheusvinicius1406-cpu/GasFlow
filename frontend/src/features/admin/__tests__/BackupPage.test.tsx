import { render, screen, waitFor, fireEvent } from '@testing-library/react'
import { describe, it, expect, vi, beforeEach } from 'vitest'

const { mockGet, mockPost } = vi.hoisted(() => ({
  mockGet: vi.fn<(url: string, config?: { params?: Record<string, unknown> }) => Promise<{ data: unknown }>>(),
  mockPost: vi.fn<(url: string, body?: unknown) => Promise<{ data: unknown }>>(),
}))

vi.mock('@/lib/api/client', () => ({
  apiClient: { get: mockGet, post: mockPost },
}))

import { BackupPage } from '../BackupPage'

function payloads() {
  mockGet.mockImplementation((url: string) => {
    if (url === '/ops/backup/status') {
      return Promise.resolve({
        data: {
          available: true,
          storage_state: { directory: '/var/lib/gasflow/backup', exists: true, readable: true },
          status: {
            status: 'partial',
            reason: 'réplicas obrigatórias não concluídas: secondary:unavailable',
            finished_at: '2026-12-08T03:20:00+00:00',
            required_replicas: ['ssd', 'secondary'],
            local: { status: 'ok', whatsapp: 'ok', dump: 'gasflow_lab_1.dump', dump_bytes: 2048 },
            destinations: [
              { name: 'ssd', status: 'ok', detail: 'bundle=20261208_031500 arquivos=12' },
              {
                name: 'secondary',
                status: 'unavailable',
                detail: 'segunda cópia não montada em /mnt/e/GasFlow-Backups',
              },
            ],
          },
          integrity: { status: 'ok', problem_count: 0, checked_at: '2026-12-08T04:15:00+00:00' },
        },
      })
    }
    if (url === '/ops/backup/history') {
      return Promise.resolve({
        data: { available: true, count: 1, runs: [{ status: 'partial', finished_at: '2026-12-08T03:20:00+00:00' }] },
      })
    }
    if (url === '/ops/backup/retention-policy') {
      return Promise.resolve({
        data: {
          whatsapp_conversations: { days: 7, mode: 'arquivar-e-remover (reversível por lote)', requires_confirmation: true },
          local_backups: { daily_keep: 7, weekly_keep: 4, minimum_protected: 3 },
          external_bundles: { keep: 30 },
          replicas_required: ['ssd', 'secondary'],
        },
      })
    }
    if (url === '/ops/whatsapp/retention/preview') {
      return Promise.resolve({
        data: {
          policy: { days: 7, cutoff: '2026-12-01T00:00:00', mode: 'dry-run' },
          counts: { protected: 3, disposable: 2, keep: 1, total: 6, messages_disposable: 9 },
          disposable: [
            { conversation_id: 1, phone_masked: '****1234', status: 'CLOSED', messages: 5 },
            { conversation_id: 2, phone_masked: '****9876', status: 'ORDER_CREATED', messages: 4 },
          ],
        },
      })
    }
    return Promise.resolve({ data: {} })
  })
}

describe('BackupPage', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    payloads()
    mockPost.mockResolvedValue({ data: {} })
  })

  it('mostra o estado verdadeiro das réplicas e não esconde a segunda cópia indisponível', async () => {
    render(<BackupPage />)
    await waitFor(() => expect(screen.getByText(/Última execução/)).toBeInTheDocument())

    expect(screen.getAllByText('partial').length).toBeGreaterThan(0)
    expect(screen.getByText(/segunda cópia não montada/i)).toBeInTheDocument()
    expect(screen.getByText(/Conversas do WhatsApp/)).toBeInTheDocument()
    expect(screen.getByText(/2 conversa\(s\) descartável/is)).toBeInTheDocument()
  })

  it('verifica a integridade e executa a retenção somente após confirmação', async () => {
    render(<BackupPage />)
    await waitFor(() => expect(screen.getByText(/Verificar agora/)).toBeInTheDocument())

    fireEvent.click(screen.getByText(/Verificar agora/))
    await waitFor(() => expect(mockPost).toHaveBeenCalledWith('/ops/backup/verify'))

    fireEvent.click(screen.getByText(/Executar retenção/))
    expect(mockPost).not.toHaveBeenCalledWith('/ops/whatsapp/retention/run', expect.anything())

    fireEvent.click(screen.getByText(/Confirmar retenção/))
    await waitFor(() =>
      expect(mockPost).toHaveBeenCalledWith('/ops/whatsapp/retention/run', {
        confirm: 'PRUNE',
        reason: 'retenção manual pelo administrador',
      })
    )
  })
})
