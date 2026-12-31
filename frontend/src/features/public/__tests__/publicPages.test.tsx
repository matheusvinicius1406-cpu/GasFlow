import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom'
import { renderWithProviders } from '@/test/utils'
import { PublicLayout } from '../PublicLayout'
import { PublicHomePage } from '../PublicHomePage'
import { PublicCatalogPage } from '../PublicCatalogPage'
import { PublicOrderPage } from '../PublicOrderPage'
import { PublicTrackPage } from '../PublicTrackPage'
import { PublicContactPage } from '../PublicContactPage'
import { LegacyAppRedirect } from '../LegacyAppRedirect'

const fetchMock = vi.fn()

function jsonResponse(body: unknown, status = 200): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    text: async () => JSON.stringify(body),
  } as Response
}

const PRODUCTS = [
  {
    codigo: 'P1',
    nome: 'Gás P13',
    tipo: 'GLP',
    preco: 110,
    disponivel: true,
    cartao_habilitado: true,
    preco_cartao_1x: 115,
    preco_cartao_2x: 120,
    descricao: 'Botijão de 13kg para uso residencial.',
    unidade: 'UN',
    imagem_url: 'https://cdn.example.com/p13.jpg',
  },
  {
    codigo: 'P2',
    nome: 'Gás P45',
    tipo: 'GLP',
    preco: 290,
    disponivel: false,
    cartao_habilitado: false,
    preco_cartao_1x: null,
    preco_cartao_2x: null,
  },
]

const COMMERCE_CONFIG = {
  ordering_enabled: true,
  message: null,
  delivery_fee: 0,
  minimum_order: 0,
  opening_hours: { start: '08:00', end: '18:00' },
  working_days: [0, 1, 2, 3, 4, 5, 6],
  delivery_neighborhoods: ['Centro'],
  payment_methods: [{ code: 'PIX', name: 'PIX' }],
  cancellation_policy: '',
}

function postCalls(path: string) {
  return fetchMock.mock.calls.filter(([url, init]) => {
    if (!String(url).endsWith(path)) return false
    return (init as RequestInit | undefined)?.method === 'POST'
  })
}

function idempotencyKeys(path: string): string[] {
  return postCalls(path).map(([, init]) => {
    const headers = (init as RequestInit).headers as Record<string, string>
    return headers['Idempotency-Key'] ?? ''
  })
}

beforeEach(() => {
  fetchMock.mockReset()
  vi.stubGlobal('fetch', fetchMock)
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

describe('PublicLayout e página inicial', () => {
  it('mostra navegação pública e nunca o menu interno do painel', () => {
    renderWithProviders(
      <Routes>
        <Route element={<PublicLayout />}>
          <Route path="/" element={<PublicHomePage />} />
        </Route>
      </Routes>
    )

    const nav = screen.getByRole('navigation', { name: 'Navegação pública' })
    expect(nav).toBeInTheDocument()
    expect(within(nav).getByRole('link', { name: 'Início' })).toHaveAttribute('href', '/')
    expect(within(nav).getByRole('link', { name: 'Produtos' })).toHaveAttribute('href', '/produtos')
    expect(within(nav).getByRole('link', { name: 'Fazer pedido' })).toHaveAttribute(
      'href',
      '/pedir',
    )
    expect(within(nav).getByRole('link', { name: 'Acompanhar' })).toHaveAttribute(
      'href',
      '/acompanhar',
    )
    expect(within(nav).getByRole('link', { name: 'Atendimento' })).toHaveAttribute(
      'href',
      '/atendimento',
    )
    expect(screen.getByRole('link', { name: 'Acesso da equipe' })).toHaveAttribute(
      'href',
      '/app/login',
    )
    expect(screen.queryByText('Central de Despacho')).not.toBeInTheDocument()
    expect(screen.queryByText('Pedidos & Entregas')).not.toBeInTheDocument()
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent(
      'Peça seu gás de forma simples, do pedido à entrega',
    )
    expect(screen.getAllByText('Energia que move você.').length).toBeGreaterThan(0)
  })
})

describe('PublicCatalogPage', () => {
  it('lista produtos com disponibilidade, preço e link de pedido só para disponíveis', async () => {
    fetchMock.mockResolvedValue(jsonResponse(PRODUCTS))
    renderWithProviders(<PublicCatalogPage />, { route: '/produtos' })

    expect(await screen.findByText('Gás P13')).toBeInTheDocument()
    expect(screen.getByText('Gás P45')).toBeInTheDocument()
    expect(screen.getByText('Sem estoque no momento')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Pedir Gás P13' })).toHaveAttribute(
      'href',
      '/pedir?produto=P1',
    )
    expect(screen.queryByRole('link', { name: 'Pedir Gás P45' })).not.toBeInTheDocument()
    expect(fetchMock).toHaveBeenCalledWith(
      '/api/public/catalog/products',
      expect.objectContaining({ headers: expect.objectContaining({ Accept: 'application/json' }) }),
    )
  })

  it('mostra erro amigável e permite tentar novamente', async () => {
    fetchMock
      .mockRejectedValueOnce(new TypeError('Failed to fetch'))
      .mockResolvedValueOnce(jsonResponse([PRODUCTS[0]]))
    renderWithProviders(<PublicCatalogPage />, { route: '/produtos' })

    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('Não foi possível conectar')
    fireEvent.click(screen.getByRole('button', { name: /Tentar novamente/ }))

    expect(await screen.findByText('Gás P13')).toBeInTheDocument()
    expect(fetchMock).toHaveBeenCalledTimes(2)
  })

  it('exibe descrição, unidade e imagem quando o produto traz campos de vitrine', async () => {
    fetchMock.mockResolvedValue(jsonResponse(PRODUCTS))
    renderWithProviders(<PublicCatalogPage />, { route: '/produtos' })

    expect(await screen.findByText('Gás P13')).toBeInTheDocument()
    expect(screen.getByText('Botijão de 13kg para uso residencial.')).toBeInTheDocument()
    expect(screen.getByText('GLP · UN')).toBeInTheDocument()
    const image = screen.getByRole('img', { name: 'Gás P13' })
    expect(image).toHaveAttribute('src', 'https://cdn.example.com/p13.jpg')
  })

  it('mostra estado vazio quando não há produtos', async () => {
    fetchMock.mockResolvedValue(jsonResponse([]))
    renderWithProviders(<PublicCatalogPage />, { route: '/produtos' })

    expect(
      await screen.findByText(/Nenhum produto disponível no momento/),
    ).toBeInTheDocument()
  })
})

function fillOrderCustomer() {
  fireEvent.change(screen.getByLabelText('Nome completo'), { target: { value: 'Maria Silva' } })
  fireEvent.change(screen.getByLabelText('Telefone com DDD'), {
    target: { value: '(11) 99999-9999' },
  })
  fireEvent.change(screen.getByLabelText('Rua'), { target: { value: 'Rua A' } })
  fireEvent.change(screen.getByLabelText('Número'), { target: { value: '10' } })
  fireEvent.change(screen.getByLabelText('Bairro'), { target: { value: 'Centro' } })
  fireEvent.change(screen.getByLabelText('Produto do item 1'), { target: { value: 'P1' } })
}

const QUOTE_PIX = {
  pricing_plan: 'PIX',
  payment_method: 'PIX',
  payment_timing: 'ON_DELIVERY',
  installment_count: 1,
  subtotal: 110,
  delivery_fee: 0,
  discount: 0,
  base_total: 110,
  total_due: 110,
  currency: 'BRL',
  allocations: [{ method: 'PIX', amount: 110, installments: 1, status: 'PENDING' }],
  minimum_order: 0,
  requires_manual_review: true,
  warnings: [],
}

const CREATED_ORDER = {
  order_codigo: '654321',
  status: 'PENDING',
  payment_status: 'PENDING',
  subtotal: 110,
  delivery_fee: 0,
  discount: 0,
  total: 110,
  payment_method: 'PIX',
  payment_timing: 'ON_DELIVERY',
  installments: 1,
  created_at: '2026-12-20T10:00:00',
  tracking_token: 'token-publico',
  tracking_expires_in: 604800,
  pricing_plan: 'PIX',
  payment_plan: {
    pricing_plan: 'PIX',
    status: 'PENDING',
    installment_count: 1,
    total_due: 110,
    received_total: 0,
    remaining_balance: 110,
    fully_paid: false,
    allocations: [{ method: 'PIX', amount: 110, installments: 1, status: 'PENDING' }],
  },
  pix: {
    amount: 110,
    status: 'PENDING',
    copy_paste: '000201PIX-COPY-PASTE-HOMOLOG',
    qr_code: 'data:image/png;base64,QRDATA',
    manual_review_required: true,
    declaration_endpoint: '/public/orders/654321/pix-declaration',
    notice: 'O pagamento será conferido manualmente pelo administrador.',
  },
}

describe('PublicOrderPage', () => {
  it('envia pedido público com consentimento, honeypot vazio e Idempotency-Key', async () => {
    fetchMock.mockImplementation(async (url: string) => {
      if (url === '/api/public/catalog/products') return jsonResponse(PRODUCTS)
      if (url === '/api/public/catalog/config') return jsonResponse(COMMERCE_CONFIG)
      if (url === '/api/public/orders/payment-quote') return jsonResponse(QUOTE_PIX)
      if (url === '/api/public/orders') return jsonResponse(CREATED_ORDER, 201)
      throw new Error(`URL inesperada: ${url}`)
    })
    renderWithProviders(<PublicOrderPage />, { route: '/pedir?produto=P1' })

    await screen.findByRole('option', { name: /Gás P13/ })
    await waitFor(() => {
      expect(screen.getByLabelText('Produto do item 1')).toHaveValue('P1')
    })
    fillOrderCustomer()
    expect(document.getElementById('order-website')).toHaveAttribute('tabindex', '-1')
    fireEvent.click(screen.getByRole('checkbox'))
    fireEvent.click(screen.getByRole('button', { name: /Enviar pedido/ }))

    expect(await screen.findByText('Pedido recebido')).toBeInTheDocument()
    expect(screen.getByTestId('public-order-code')).toHaveTextContent('654321')
    const calls = postCalls('/public/orders')
    expect(calls).toHaveLength(1)
    const [url, init] = calls[0]!
    expect(url).toBe('/api/public/orders')
    const headers = (init as RequestInit).headers as Record<string, string>
    expect(headers['Idempotency-Key']).toMatch(/^web-.{8,}/)
    expect(JSON.parse(String((init as RequestInit).body))).toMatchObject({
      customer: {
        nome: 'Maria Silva',
        telefone: '(11) 99999-9999',
        rua: 'Rua A',
        numero: '10',
        bairro: 'Centro',
      },
      items: [{ productCodigo: 'P1', quantity: 1 }],
      pricingPlan: 'PIX',
      paymentTiming: 'ON_DELIVERY',
      lgpdConsent: true,
      website: '',
    })
    expect(JSON.parse(String((init as RequestInit).body))).not.toHaveProperty('paymentMethod')
    expect(JSON.parse(String((init as RequestInit).body))).not.toHaveProperty('unit_price')
  })

  it('não envia sem declarar ciência do Aviso de Privacidade', async () => {
    fetchMock.mockImplementation(async (url: string) => {
      if (url === '/api/public/catalog/products') return jsonResponse(PRODUCTS)
      if (url === '/api/public/catalog/config') return jsonResponse(COMMERCE_CONFIG)
      throw new Error(`URL inesperada: ${url}`)
    })
    renderWithProviders(<PublicOrderPage />, { route: '/pedir' })

    await screen.findByRole('option', { name: /Gás P13/ })
    fillOrderCustomer()
    fireEvent.click(screen.getByRole('button', { name: /Enviar pedido/ }))

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'É necessário declarar ciência do Aviso de Privacidade.',
    )
    expect(postCalls('/public/orders')).toHaveLength(0)
  })

  it('reaproveita a Idempotency-Key no retry do mesmo payload e troca quando o payload muda', async () => {
    let orderAttempts = 0
    fetchMock.mockImplementation(async (url: string) => {
      if (url === '/api/public/catalog/products') return jsonResponse(PRODUCTS)
      if (url === '/api/public/catalog/config') return jsonResponse(COMMERCE_CONFIG)
      if (url === '/api/public/orders/payment-quote') return jsonResponse(QUOTE_PIX)
      if (url === '/api/public/orders') {
        orderAttempts += 1
        if (orderAttempts < 3) return jsonResponse({ detail: 'Falha temporária' }, 500)
        return jsonResponse(CREATED_ORDER, 201)
      }
      throw new Error(`URL inesperada: ${url}`)
    })
    renderWithProviders(<PublicOrderPage />, { route: '/pedir' })

    await screen.findByRole('option', { name: /Gás P13/ })
    fillOrderCustomer()
    fireEvent.click(screen.getByRole('checkbox'))

    fireEvent.click(screen.getByRole('button', { name: /Enviar pedido/ }))
    await waitFor(() => expect(postCalls('/public/orders')).toHaveLength(1))
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'O serviço está temporariamente indisponível',
    )

    fireEvent.click(screen.getByRole('button', { name: /Enviar pedido/ }))
    await waitFor(() => expect(postCalls('/public/orders')).toHaveLength(2))

    fireEvent.change(screen.getByLabelText('Quantidade do item 1'), { target: { value: '2' } })
    fireEvent.click(screen.getByRole('button', { name: /Enviar pedido/ }))
    expect(await screen.findByText('Pedido recebido')).toBeInTheDocument()

    const keys = idempotencyKeys('/public/orders')
    expect(keys).toHaveLength(3)
    expect(keys[0]).toBe(keys[1])
    expect(keys[2]).not.toBe(keys[1])
  })

  it('exibe PIX com QR/copia-e-cola e envia declaração manual vinculada ao token', async () => {
    fetchMock.mockImplementation(async (url: string) => {
      if (url === '/api/public/catalog/products') return jsonResponse(PRODUCTS)
      if (url === '/api/public/catalog/config') return jsonResponse(COMMERCE_CONFIG)
      if (url === '/api/public/orders/payment-quote') return jsonResponse(QUOTE_PIX)
      if (url === '/api/public/orders') return jsonResponse(CREATED_ORDER, 201)
      if (url === '/api/public/orders/654321/pix-declaration') {
        return jsonResponse({
          success: true,
          order_codigo: '654321',
          review_status: 'PENDING',
          manual_review_required: true,
          message: 'Declaração recebida.',
        })
      }
      throw new Error(`URL inesperada: ${url}`)
    })
    renderWithProviders(<PublicOrderPage />, { route: '/pedir?produto=P1' })

    await screen.findByRole('option', { name: /Gás P13/ })
    await waitFor(() => expect(screen.getByLabelText('Produto do item 1')).toHaveValue('P1'))
    fillOrderCustomer()
    fireEvent.click(screen.getByRole('checkbox'))
    fireEvent.click(screen.getByRole('button', { name: /Enviar pedido/ }))

    expect(await screen.findByRole('heading', { name: 'Pagamento via PIX' })).toBeInTheDocument()
    expect(screen.getByRole('img', { name: 'QR Code para pagamento via PIX' })).toHaveAttribute(
      'src',
      'data:image/png;base64,QRDATA',
    )
    expect(screen.getByLabelText('PIX copia e cola')).toHaveValue('000201PIX-COPY-PASTE-HOMOLOG')
    expect(screen.getByText(/conferido manualmente/)).toBeInTheDocument()

    fireEvent.change(screen.getByLabelText('Nome de quem pagou o PIX'), {
      target: { value: 'Maria Silva' },
    })
    fireEvent.change(screen.getByLabelText('Banco de origem (opcional)'), {
      target: { value: 'Banco Teste' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Informar pagamento PIX' }))

    expect(await screen.findByText(/aguardando análise manual/)).toBeInTheDocument()
    const declarationCalls = postCalls('/pix-declaration')
    expect(declarationCalls).toHaveLength(1)
    const [url, init] = declarationCalls[0]!
    expect(url).toBe('/api/public/orders/654321/pix-declaration')
    expect(JSON.parse(String((init as RequestInit).body))).toMatchObject({
      trackingToken: 'token-publico',
      declaredSenderName: 'Maria Silva',
      declaredOriginBank: 'Banco Teste',
      declaredAmount: 110,
    })
  })

  it('cota plano dividido no backend e envia plano + valor PIX sem fixar preço', async () => {
    const configWithCash = {
      ...COMMERCE_CONFIG,
      payment_methods: [
        { code: 'PIX', name: 'PIX' },
        { code: 'DINHEIRO', name: 'Dinheiro' },
      ],
    }
    const splitQuote = {
      ...QUOTE_PIX,
      pricing_plan: 'PIX_DINHEIRO',
      payment_method: 'PIX',
      allocations: [
        { method: 'PIX', amount: 50, installments: 1, status: 'PENDING' },
        { method: 'CASH', amount: 60, installments: 1, status: 'PENDING_COLLECTION' },
      ],
    }
    fetchMock.mockImplementation(async (url: string) => {
      if (url === '/api/public/catalog/products') return jsonResponse(PRODUCTS)
      if (url === '/api/public/catalog/config') return jsonResponse(configWithCash)
      if (url === '/api/public/orders/payment-quote') return jsonResponse(splitQuote)
      if (url === '/api/public/orders') return jsonResponse(CREATED_ORDER, 201)
      throw new Error(`URL inesperada: ${url}`)
    })
    renderWithProviders(<PublicOrderPage />, { route: '/pedir?produto=P1' })

    await screen.findByRole('option', { name: /Gás P13/ })
    await waitFor(() => expect(screen.getByLabelText('Produto do item 1')).toHaveValue('P1'))
    fillOrderCustomer()
    fireEvent.change(screen.getByLabelText('Forma de pagamento'), {
      target: { value: 'PIX_DINHEIRO' },
    })
    fireEvent.change(screen.getByLabelText('Valor a pagar via PIX (R$)'), {
      target: { value: '50' },
    })
    await waitFor(() => {
      const bodies = postCalls('/payment-quote').map(([, init]) =>
        JSON.parse(String((init as RequestInit).body)),
      )
      expect(
        bodies.some(
          (body) =>
            body.pricingPlan === 'PIX_DINHEIRO' && body.pixAmount === 50,
        ),
      ).toBe(true)
    })
    expect(await screen.findByText(/Valor calculado pela loja/)).toBeInTheDocument()
    expect(screen.getByText('PIX + dinheiro na entrega')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('checkbox'))
    fireEvent.click(screen.getByRole('button', { name: /Enviar pedido/ }))
    expect(await screen.findByText('Pedido recebido')).toBeInTheDocument()
    const calls = postCalls('/public/orders')
    expect(calls).toHaveLength(1)
    expect(JSON.parse(String((calls[0]![1] as RequestInit).body))).toMatchObject({
      pricingPlan: 'PIX_DINHEIRO',
      pixAmount: 50,
      paymentTiming: 'ON_DELIVERY',
    })
  })

  it('bloqueia o pedido quando a cotação oficial é rejeitada pelo backend', async () => {
    fetchMock.mockImplementation(async (url: string) => {
      if (url === '/api/public/catalog/products') return jsonResponse(PRODUCTS)
      if (url === '/api/public/catalog/config') return jsonResponse(COMMERCE_CONFIG)
      if (url === '/api/public/orders/payment-quote') {
        return jsonResponse({ detail: 'Plano indisponível para este pedido.' }, 422)
      }
      if (url === '/api/public/orders') return jsonResponse(CREATED_ORDER, 201)
      throw new Error(`URL inesperada: ${url}`)
    })
    renderWithProviders(<PublicOrderPage />, { route: '/pedir' })

    await screen.findByRole('option', { name: /Gás P13/ })
    fillOrderCustomer()
    fireEvent.click(screen.getByRole('checkbox'))
    fireEvent.click(screen.getByRole('button', { name: /Enviar pedido/ }))

    const alerts = await screen.findAllByRole('alert')
    expect(alerts.some((el) => el.textContent?.includes('Plano indisponível'))).toBe(true)
    expect(postCalls('/public/orders')).toHaveLength(0)
  })
})

describe('PublicTrackPage', () => {
  it('consulta pelo token recebido no state sem pedir telefone e sem PII', async () => {
    fetchMock.mockResolvedValue(
      jsonResponse({
        order_codigo: '123456',
        status: 'DELIVERING',
        payment_status: 'PAID',
        total: 110,
        created_at: '2026-12-20T10:00:00',
        updated_at: '2026-12-20T11:00:00',
      }),
    )
    render(
      <MemoryRouter
        initialEntries={[
          { pathname: '/acompanhar', state: { token: 'tok-abc', orderCodigo: '123456' } },
        ]}
      >
        <Routes>
          <Route path="/acompanhar" element={<PublicTrackPage />} />
        </Routes>
      </MemoryRouter>,
    )

    expect(await screen.findByText('Em entrega')).toBeInTheDocument()
    expect(screen.getByText('123456')).toBeInTheDocument()
    const call = postCalls('/public/orders/track-by-token')
    expect(call).toHaveLength(1)
    expect(JSON.parse(String((call[0]![1] as RequestInit).body))).toEqual({ token: 'tok-abc' })
    expect(postCalls('/public/orders/track')).toHaveLength(0)
  })

  it('consulta por código e telefone e exibe o status retornado', async () => {
    fetchMock.mockResolvedValue(
      jsonResponse({
        order_codigo: '123456',
        status: 'CONFIRMED',
        payment_status: 'PENDING',
        total: 110,
        created_at: '2026-12-20T10:00:00',
        updated_at: '2026-12-20T10:30:00',
        tracking_token: 'tok-1',
        tracking_expires_in: 604800,
      }),
    )
    renderWithProviders(<PublicTrackPage />, { route: '/acompanhar' })

    fireEvent.change(screen.getByLabelText('Código do pedido'), {
      target: { value: '123456' },
    })
    fireEvent.change(screen.getByLabelText('Telefone usado no pedido'), {
      target: { value: '(11) 99999-9999' },
    })
    fireEvent.click(screen.getByRole('button', { name: /Consultar status/ }))

    expect(await screen.findByText('Confirmado')).toBeInTheDocument()
    const call = postCalls('/public/orders/track')[0]!
    expect(JSON.parse(String((call[1] as RequestInit).body))).toEqual({
      orderCodigo: '123456',
      telefone: '(11) 99999-9999',
    })
  })

  it('valida campos localmente e trata 404 sem expor detalhes internos', async () => {
    fetchMock.mockResolvedValue(jsonResponse({ detail: 'Pedido não encontrado.' }, 404))
    renderWithProviders(<PublicTrackPage />, { route: '/acompanhar' })

    fireEvent.change(screen.getByLabelText('Código do pedido'), { target: { value: '123' } })
    fireEvent.click(screen.getByRole('button', { name: /Consultar status/ }))
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Informe o código de 6 dígitos do pedido.',
    )
    expect(fetchMock).not.toHaveBeenCalled()

    fireEvent.change(screen.getByLabelText('Código do pedido'), {
      target: { value: '123456' },
    })
    fireEvent.change(screen.getByLabelText('Telefone usado no pedido'), {
      target: { value: '(11) 99999-9999' },
    })
    fireEvent.click(screen.getByRole('button', { name: /Consultar status/ }))

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Pedido não encontrado. Confira o código e o telefone informados.',
    )
  })
})

describe('PublicContactPage', () => {
  it('mostra o canal WhatsApp apenas quando o backend configura URL https', async () => {
    fetchMock.mockResolvedValue(
      jsonResponse({
        whatsapp_url: 'https://wa.me/5511999999999',
        privacy_notice_version: '1.0',
      }),
    )
    const { unmount } = renderWithProviders(<PublicContactPage />, { route: '/atendimento' })

    const link = await screen.findByRole('link', { name: /Falar pelo WhatsApp/ })
    expect(link).toHaveAttribute('href', 'https://wa.me/5511999999999')
    expect(screen.getByText(/Aviso de Privacidade \(versão 1\.0\)/)).toBeInTheDocument()
    unmount()

    fetchMock.mockResolvedValue(
      jsonResponse({ whatsapp_url: null, privacy_notice_version: '1.0' }),
    )
    renderWithProviders(<PublicContactPage />, { route: '/atendimento' })
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2))
    expect(screen.queryByRole('link', { name: /Falar pelo WhatsApp/ })).not.toBeInTheDocument()
  })

  it('envia a mensagem com consentimento e honeypot vazio', async () => {
    fetchMock.mockImplementation(async (url: string) => {
      if (url === '/api/public/contact/info') {
        return jsonResponse({ whatsapp_url: null, privacy_notice_version: '1.0' })
      }
      if (url === '/api/public/contact') {
        return jsonResponse(
          { success: true, message: 'Mensagem registrada. Em breve entraremos em contato.' },
          201,
        )
      }
      throw new Error(`URL inesperada: ${url}`)
    })
    renderWithProviders(<PublicContactPage />, { route: '/atendimento' })

    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1))
    fireEvent.change(screen.getByLabelText('Nome'), { target: { value: 'João' } })
    fireEvent.change(screen.getByLabelText('E-mail'), {
      target: { value: 'joao@example.com' },
    })
    fireEvent.change(screen.getByLabelText('Telefone (opcional)'), {
      target: { value: '(11) 98888-7777' },
    })
    fireEvent.change(screen.getByLabelText('Mensagem'), {
      target: { value: 'Gostaria de informações sobre entrega.' },
    })
    fireEvent.click(screen.getByRole('checkbox'))
    fireEvent.click(screen.getByRole('button', { name: /Enviar mensagem/ }))

    expect(await screen.findByText('Recebemos sua mensagem')).toBeInTheDocument()
    const call = postCalls('/public/contact')
    expect(call).toHaveLength(1)
    expect(JSON.parse(String((call[0]![1] as RequestInit).body))).toEqual({
      name: 'João',
      email: 'joao@example.com',
      phone: '(11) 98888-7777',
      message: 'Gostaria de informações sobre entrega.',
      lgpdConsent: true,
      website: '',
    })
  })

  it('bloqueia envio sem consentimento LGPD', async () => {
    fetchMock.mockResolvedValue(
      jsonResponse({ whatsapp_url: null, privacy_notice_version: '1.0' }),
    )
    renderWithProviders(<PublicContactPage />, { route: '/atendimento' })

    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1))
    fireEvent.change(screen.getByLabelText('Nome'), { target: { value: 'João' } })
    fireEvent.change(screen.getByLabelText('E-mail'), {
      target: { value: 'joao@example.com' },
    })
    fireEvent.change(screen.getByLabelText('Mensagem'), {
      target: { value: 'Gostaria de informações.' },
    })
    fireEvent.click(screen.getByRole('button', { name: /Enviar mensagem/ }))

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'É necessário declarar ciência do Aviso de Privacidade.',
    )
    expect(postCalls('/public/contact')).toHaveLength(0)
  })
})

describe('LegacyAppRedirect', () => {
  it('preserva path, query e hash ao mover rotas internas para /app', () => {
    function LocationProbe() {
      const location = useLocation()
      return (
        <div data-testid="probe">
          {location.pathname}
          {location.search}
          {location.hash}
        </div>
      )
    }
    renderWithProviders(
      <Routes>
        <Route path="/orders/*" element={<LegacyAppRedirect />} />
        <Route path="/app/*" element={<LocationProbe />} />
      </Routes>,
      { route: '/orders/ORD-1?status=PENDING#topo' },
    )
    expect(screen.getByTestId('probe')).toHaveTextContent('/app/orders/ORD-1?status=PENDING#topo')
  })
})
