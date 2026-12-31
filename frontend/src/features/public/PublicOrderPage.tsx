import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { AlertCircle, CheckCircle2, Plus, ShoppingCart, Trash2 } from 'lucide-react'
import { Button, buttonVariants } from '@/components/ui/Button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/Card'
import { Input } from '@/components/ui/Input'
import { LoadingSpinner } from '@/components/ui/LoadingSpinner'
import { cn, formatCurrency } from '@/lib/utils'
import {
  createPublicOrder,
  fetchPublicCatalog,
  fetchPublicCatalogConfig,
  fetchPublicPaymentQuote,
  type PublicCommerceConfig,
  type PublicOrderCreatePayload,
  type PublicOrderCreated,
  type PublicPaymentAllocation,
  type PublicPaymentQuote,
  type PublicProduct,
} from './publicApi'
import { PublicPixPaymentPanel } from './PublicPixPaymentPanel'
import {
  orderStatusLabel,
  paymentStatusLabel,
  publicErrorMessage,
} from './publicUi'
import { usePageTitle } from './usePageTitle'

interface CustomerForm {
  nome: string
  telefone: string
  rua: string
  numero: string
  bairro: string
  complemento: string
  referencia: string
}

interface ItemForm {
  productCodigo: string
  quantity: string
}

const EMPTY_CUSTOMER: CustomerForm = {
  nome: '',
  telefone: '',
  rua: '',
  numero: '',
  bairro: '',
  complemento: '',
  referencia: '',
}

const MAX_ITEMS = 10

const PLAN_LABELS: Record<string, string> = {
  PIX: 'PIX',
  DINHEIRO: 'Dinheiro na entrega',
  CREDITO_1X: 'Cartão de crédito à vista',
  CREDITO_2X: 'Cartão de crédito em 2x',
  PIX_DINHEIRO: 'PIX + dinheiro na entrega',
  PIX_CREDITO_1X: 'PIX + cartão de crédito à vista',
  PIX_CREDITO_2X: 'PIX + cartão de crédito em 2x',
}

const ALLOCATION_LABELS: Record<string, string> = {
  PIX: 'PIX',
  CASH: 'Dinheiro',
  CARD: 'Cartão',
}

type QuoteState =
  | { status: 'idle' }
  | { status: 'loading' }
  | { status: 'error'; message: string }
  | { status: 'ok'; quote: PublicPaymentQuote }

function normalizeMethodCode(code: string): string {
  const raw = code.trim().toUpperCase().replace(/[\s-]+/g, '_')
  const aliases: Record<string, string> = {
    CASH: 'DINHEIRO',
    DEBIT: 'DEBITO',
    CARTAO_DEBITO: 'DEBITO',
    CREDIT: 'CREDITO',
    CARTAO_CREDITO: 'CREDITO',
    CARTAO: 'CREDITO',
  }
  return aliases[raw] ?? raw
}

function availablePlansFor(config: PublicCommerceConfig | null): string[] {
  if (!config) return []
  const methods = new Set(config.payment_methods.map((option) => normalizeMethodCode(option.code)))
  const hasPix = methods.has('PIX')
  const hasCash = methods.has('DINHEIRO')
  const hasCard = methods.has('CREDITO')
  const plans: string[] = []
  if (hasPix) plans.push('PIX')
  if (hasCash) plans.push('DINHEIRO')
  if (hasCard) plans.push('CREDITO_1X', 'CREDITO_2X')
  if (hasPix && hasCash) plans.push('PIX_DINHEIRO')
  if (hasPix && hasCard) plans.push('PIX_CREDITO_1X', 'PIX_CREDITO_2X')
  return plans
}

function allocationLabel(allocation: PublicPaymentAllocation): string {
  const label = ALLOCATION_LABELS[allocation.method] ?? allocation.method
  if (allocation.method === 'CARD' && allocation.installments > 1) {
    return `${label} em ${allocation.installments}x`
  }
  return label
}

function buildCustomerPayload(customer: CustomerForm): PublicOrderCreatePayload['customer'] {
  return {
    nome: customer.nome.trim(),
    telefone: customer.telefone.trim(),
    rua: customer.rua.trim(),
    numero: customer.numero.trim(),
    bairro: customer.bairro.trim(),
    ...(customer.complemento.trim() ? { complemento: customer.complemento.trim() } : {}),
    ...(customer.referencia.trim() ? { referencia: customer.referencia.trim() } : {}),
  }
}

type CatalogState =
  | { status: 'loading' }
  | { status: 'error'; message: string }
  | { status: 'ok'; products: PublicProduct[]; config: PublicCommerceConfig }

function normalizeNeighborhood(value: string): string {
  return value
    .normalize('NFKD')
    .replace(/[\u0300-\u036f]/g, '')
    .toUpperCase()
    .replace(/[^A-Z0-9]+/g, ' ')
    .trim()
}

function newIdempotencyKey(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return `web-${crypto.randomUUID()}`
  }
  return `web-${Date.now()}-${Math.random().toString(36).slice(2, 12)}`
}

function validateForm(
  customer: CustomerForm,
  items: ItemForm[],
  catalog: PublicProduct[],
  config: PublicCommerceConfig,
  consent: boolean,
): string | null {
  if (!config.ordering_enabled) {
    return config.message || 'A loja não está recebendo pedidos pelo site.'
  }
  if (customer.nome.trim().length < 2) return 'Informe seu nome completo.'
  const phone = customer.telefone.replace(/\D/g, '')
  if (phone.length < 10 || phone.length > 13) return 'Informe um telefone válido com DDD.'
  if (!customer.rua.trim() || !customer.numero.trim() || !customer.bairro.trim()) {
    return 'Informe o endereço completo de entrega.'
  }
  const neighborhood = normalizeNeighborhood(customer.bairro)
  const served = config.delivery_neighborhoods.some(
    (item) => normalizeNeighborhood(item) === neighborhood,
  )
  if (config.delivery_neighborhoods.length > 0 && !served) {
    return `Não realizamos entregas no bairro ${customer.bairro.trim()}.`
  }
  if (items.length === 0) return 'Adicione pelo menos um produto ao pedido.'
  for (const item of items) {
    if (!item.productCodigo) return 'Selecione um produto em cada item do pedido.'
    const product = catalog.find((p) => p.codigo === item.productCodigo)
    if (!product || !product.disponivel) return 'Selecione apenas produtos disponíveis.'
    const quantity = Number(item.quantity)
    if (!/^\d+$/.test(item.quantity.trim()) || quantity < 1 || quantity > 100) {
      return 'Informe uma quantidade entre 1 e 100.'
    }
  }
  if (!consent) return 'É necessário declarar ciência do Aviso de Privacidade.'
  return null
}

function buildPayload(
  customer: CustomerForm,
  items: ItemForm[],
  pricingPlan: string,
  pixAmount: number | undefined,
  paymentTiming: string,
  notes: string,
  consent: boolean,
  website: string,
): PublicOrderCreatePayload {
  return {
    customer: buildCustomerPayload(customer),
    items: items.map((item) => ({
      productCodigo: item.productCodigo,
      quantity: Number(item.quantity),
    })),
    pricingPlan,
    ...(pixAmount !== undefined ? { pixAmount } : {}),
    paymentTiming,
    ...(notes.trim() ? { notes: notes.trim() } : {}),
    lgpdConsent: consent,
    website,
  }
}

export function PublicOrderPage() {
  usePageTitle('Fazer pedido')
  const [searchParams] = useSearchParams()
  const [catalog, setCatalog] = useState<CatalogState>({ status: 'loading' })

  const [customer, setCustomer] = useState<CustomerForm>(EMPTY_CUSTOMER)
  const [items, setItems] = useState<ItemForm[]>([{ productCodigo: '', quantity: '1' }])
  const [pricingPlan, setPricingPlan] = useState('')
  const [pixAmount, setPixAmount] = useState('')
  const [paymentTiming, setPaymentTiming] = useState<'ON_DELIVERY' | 'PREPAID'>('ON_DELIVERY')
  const [notes, setNotes] = useState('')
  const [consent, setConsent] = useState(false)
  const [website, setWebsite] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState('')
  const [quoteState, setQuoteState] = useState<QuoteState>({ status: 'idle' })
  const [result, setResult] = useState<PublicOrderCreated | null>(null)
  const keyRef = useRef<{ fingerprint: string; key: string } | null>(null)
  const quoteSeqRef = useRef(0)

  const loadCatalog = useCallback(async () => {
    setCatalog({ status: 'loading' })
    try {
      const [products, config] = await Promise.all([
        fetchPublicCatalog(),
        fetchPublicCatalogConfig(),
      ])
      setCatalog({
        status: 'ok',
        products: Array.isArray(products) ? products : [],
        config,
      })
    } catch (err) {
      setCatalog({
        status: 'error',
        message: publicErrorMessage(err, 'Não foi possível carregar os produtos agora.'),
      })
    }
  }, [])

  useEffect(() => {
    let alive = true
    const run = async () => {
      try {
        const [products, config] = await Promise.all([
          fetchPublicCatalog(),
          fetchPublicCatalogConfig(),
        ])
        if (alive) {
          setCatalog({
            status: 'ok',
            products: Array.isArray(products) ? products : [],
            config,
          })
        }
      } catch (err) {
        if (alive) {
          setCatalog({
            status: 'error',
            message: publicErrorMessage(err, 'Não foi possível carregar os produtos agora.'),
          })
        }
      }
    }
    void run()
    return () => {
      alive = false
    }
  }, [])

  // Pré-seleciona o produto vindo de /produtos (se estiver disponível).
  const wantedProduct = searchParams.get('produto')
  useEffect(() => {
    if (catalog.status !== 'ok' || !wantedProduct) return
    const product = catalog.products.find(
      (p) => p.codigo === wantedProduct && p.disponivel,
    )
    if (!product) return
    setItems((prev) =>
      prev[0]?.productCodigo ? prev : [{ productCodigo: product.codigo, quantity: '1' }],
    )
  }, [catalog, wantedProduct])

  const products = catalog.status === 'ok' ? catalog.products : []
  const config = catalog.status === 'ok' ? catalog.config : null
  const availablePlans = useMemo(() => availablePlansFor(config), [config])
  const effectivePlan = availablePlans.includes(pricingPlan)
    ? pricingPlan
    : (availablePlans[0] ?? '')
  const isSplitPlan = effectivePlan.startsWith('PIX_')
  const effectiveTiming = effectivePlan === 'PIX' ? paymentTiming : 'ON_DELIVERY'
  const productsByCode = useMemo(() => {
    const map = new Map<string, PublicProduct>()
    for (const product of products) map.set(product.codigo, product)
    return map
  }, [products])

  useEffect(() => {
    if (availablePlans.length > 0 && !availablePlans.includes(pricingPlan)) {
      setPricingPlan(availablePlans[0]!)
    }
  }, [availablePlans, pricingPlan])

  const previewKey = useMemo(() => {
    if (catalog.status !== 'ok' || !effectivePlan) return ''
    if (customer.nome.trim().length < 2) return ''
    const phone = customer.telefone.replace(/\D/g, '')
    if (phone.length < 10 || phone.length > 13) return ''
    if (!customer.rua.trim() || !customer.numero.trim() || !customer.bairro.trim()) return ''
    if (items.length === 0) return ''
    for (const item of items) {
      const product = productsByCode.get(item.productCodigo)
      const quantity = Number(item.quantity)
      if (!product || !product.disponivel) return ''
      if (!/^\d+$/.test(item.quantity.trim()) || quantity < 1 || quantity > 100) return ''
    }
    let parsedPix: number | undefined
    if (isSplitPlan) {
      parsedPix = Number(pixAmount.replace(',', '.'))
      if (!Number.isFinite(parsedPix) || parsedPix <= 0) return ''
    }
    return JSON.stringify({
      customer: buildCustomerPayload(customer),
      items: items.map((item) => ({
        productCodigo: item.productCodigo,
        quantity: Number(item.quantity),
      })),
      pricingPlan: effectivePlan,
      ...(parsedPix !== undefined ? { pixAmount: parsedPix } : {}),
      paymentTiming: effectiveTiming,
      website,
    })
  }, [catalog.status, customer, effectivePlan, effectiveTiming, isSplitPlan, items, pixAmount, productsByCode, website])

  // Prévia oficial calculada pelo backend (nunca preço definitivo local).
  useEffect(() => {
    if (!previewKey) {
      quoteSeqRef.current += 1
      setQuoteState({ status: 'idle' })
      return
    }
    const seq = ++quoteSeqRef.current
    setQuoteState({ status: 'loading' })
    const timer = window.setTimeout(() => {
      void fetchPublicPaymentQuote(JSON.parse(previewKey))
        .then((quote) => {
          if (seq === quoteSeqRef.current) setQuoteState({ status: 'ok', quote })
        })
        .catch((err: unknown) => {
          if (seq === quoteSeqRef.current) {
            setQuoteState({
              status: 'error',
              message: publicErrorMessage(
                err,
                'Não foi possível calcular o valor do plano agora.',
              ),
            })
          }
        })
    }, 300)
    return () => window.clearTimeout(timer)
  }, [previewKey])

  const activeQuote = quoteState.status === 'ok' ? quoteState.quote : null
  const updateCustomer = (field: keyof CustomerForm, value: string) => {
    setCustomer((prev) => ({ ...prev, [field]: value }))
  }

  const updateItem = (index: number, patch: Partial<ItemForm>) => {
    setItems((prev) => prev.map((item, i) => (i === index ? { ...item, ...patch } : item)))
  }

  const addItem = () => {
    setItems((prev) => (prev.length >= MAX_ITEMS ? prev : [...prev, { productCodigo: '', quantity: '1' }]))
  }

  const removeItem = (index: number) => {
    setItems((prev) => (prev.length <= 1 ? prev : prev.filter((_, i) => i !== index)))
  }

  const resetForm = () => {
    setCustomer(EMPTY_CUSTOMER)
    setItems([{ productCodigo: '', quantity: '1' }])
    setPricingPlan('')
    setPixAmount('')
    setPaymentTiming('ON_DELIVERY')
    setNotes('')
    setConsent(false)
    setWebsite('')
    setError('')
    setQuoteState({ status: 'idle' })
    setResult(null)
    keyRef.current = null
  }

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (catalog.status !== 'ok') return

    const validation = validateForm(customer, items, catalog.products, catalog.config, consent)
    if (validation) {
      setError(validation)
      return
    }
    if (!effectivePlan) {
      setError('Nenhuma forma de pagamento disponível no momento.')
      return
    }
    let parsedPix: number | undefined
    if (isSplitPlan) {
      parsedPix = Number(pixAmount.replace(',', '.'))
      if (!Number.isFinite(parsedPix) || parsedPix <= 0) {
        setError('Informe o valor que deseja pagar via PIX.')
        return
      }
    }
    setError('')

    const payload = buildPayload(
      customer,
      items,
      effectivePlan,
      parsedPix,
      effectiveTiming,
      notes,
      consent,
      website,
    )
    const fingerprint = JSON.stringify(payload)
    // Mesma chave de idempotência para o mesmo payload (retry seguro);
    // qualquer edição gera uma chave nova.
    if (!keyRef.current || keyRef.current.fingerprint !== fingerprint) {
      keyRef.current = { fingerprint, key: newIdempotencyKey() }
    }

    setSubmitting(true)
    try {
      // O backend recalcula a cotação oficial e, em seguida, recalcula de novo
      // na criação do pedido. O frontend nunca fixa o preço definitivo.
      const quote = await fetchPublicPaymentQuote({
        customer: payload.customer,
        items: payload.items,
        pricingPlan: effectivePlan,
        ...(parsedPix !== undefined ? { pixAmount: parsedPix } : {}),
        paymentTiming: effectiveTiming,
        website,
      })
      setQuoteState({ status: 'ok', quote })
      const created = await createPublicOrder(payload, keyRef.current.key)
      setResult(created)
    } catch (err) {
      setError(publicErrorMessage(err, 'Não foi possível enviar o pedido. Tente novamente.'))
    } finally {
      setSubmitting(false)
    }
  }

  if (result) {
    return (
      <div className="mx-auto w-full max-w-2xl px-4 py-10 md:py-14">
        <Card>
          <CardHeader>
            <div className="mb-2 flex items-center gap-2 text-success">
              <CheckCircle2 className="h-6 w-6" aria-hidden="true" />
              <span className="text-sm font-medium">Pedido registrado</span>
            </div>
            <h1 className="font-display text-2xl font-bold text-foreground">Pedido recebido</h1>
          </CardHeader>
          <CardContent className="space-y-5">
            <p className="text-sm text-muted-foreground">
              Guarde o código do pedido para acompanhar o andamento:
            </p>
            <p
              data-testid="public-order-code"
              className="rounded-lg border border-primary/40 bg-primary/10 px-4 py-3 text-center font-mono text-3xl font-bold tracking-widest text-primary"
            >
              {result.order_codigo}
            </p>

            <dl className="grid gap-3 text-sm sm:grid-cols-2">
              <div>
                <dt className="text-muted-foreground">Status</dt>
                <dd className="font-medium text-foreground">{orderStatusLabel(result.status)}</dd>
              </div>
              <div>
                <dt className="text-muted-foreground">Pagamento</dt>
                <dd className="font-medium text-foreground">
                  {paymentStatusLabel(result.payment_status)}
                </dd>
              </div>
              <div>
                <dt className="text-muted-foreground">Subtotal</dt>
                <dd className="font-medium text-foreground">{formatCurrency(result.subtotal)}</dd>
              </div>
              {result.delivery_fee > 0 && (
                <div>
                  <dt className="text-muted-foreground">Taxa de entrega</dt>
                  <dd className="font-medium text-foreground">
                    {formatCurrency(result.delivery_fee)}
                  </dd>
                </div>
              )}
              {result.discount > 0 && (
                <div>
                  <dt className="text-muted-foreground">Desconto</dt>
                  <dd className="font-medium text-foreground">{formatCurrency(result.discount)}</dd>
                </div>
              )}
              <div>
                <dt className="text-muted-foreground">Total</dt>
                <dd className="font-display text-lg font-bold text-foreground">
                  {formatCurrency(result.total)}
                </dd>
              </div>
            </dl>

            {result.payment_plan && result.payment_plan.allocations.length > 0 && (
              <div className="space-y-1 rounded-lg border border-border bg-muted/30 p-4 text-sm">
                <p className="font-medium text-foreground">Plano de pagamento</p>
                {result.payment_plan.allocations.map((allocation, index) => (
                  <div key={index} className="flex items-center justify-between gap-2">
                    <span className="text-muted-foreground">{allocationLabel(allocation)}</span>
                    <span className="font-medium text-foreground">
                      {formatCurrency(allocation.amount)}
                      {allocation.method === 'CARD' && allocation.installments > 1 && allocation.installment_amount != null
                        ? ` (${allocation.installments}x de ${formatCurrency(allocation.installment_amount)})`
                        : ''}
                    </span>
                  </div>
                ))}
              </div>
            )}

            {result.pix && (
              <PublicPixPaymentPanel
                orderCodigo={result.order_codigo}
                trackingToken={result.tracking_token}
                pix={result.pix}
              />
            )}

            <p className="text-sm text-muted-foreground">
              Você pode acompanhar agora ou consultar depois em{' '}
              <Link to="/acompanhar" className="font-medium text-primary hover:underline">
                Acompanhar pedido
              </Link>{' '}
              usando o código e o telefone informados.
            </p>

            <div className="flex flex-wrap gap-3">
              <Link
                to="/acompanhar"
                state={{ token: result.tracking_token, orderCodigo: result.order_codigo }}
                className={cn(buttonVariants())}
              >
                Acompanhar pedido
              </Link>
              <Button type="button" variant="outline" onClick={resetForm}>
                Fazer outro pedido
              </Button>
            </div>
          </CardContent>
        </Card>
      </div>
    )
  }

  return (
    <div className="mx-auto w-full max-w-5xl px-4 py-10 md:py-14">
      <div className="mb-8 max-w-2xl">
        <h1 className="font-display text-3xl font-bold text-foreground md:text-4xl">
          Fazer pedido
        </h1>
        <p className="mt-2 text-sm text-muted-foreground md:text-base">
          Preencha seus dados e escolha os produtos. O preço e a disponibilidade são confirmados
          pela loja ao registrar o pedido.
        </p>
      </div>

      {catalog.status === 'loading' && (
        <div
          role="status"
          aria-live="polite"
          className="flex items-center gap-3 rounded-lg border border-border bg-card p-6 text-sm text-muted-foreground"
        >
          <LoadingSpinner size="sm" />
          Carregando produtos...
        </div>
      )}

      {catalog.status === 'error' && (
        <div
          role="alert"
          className="flex flex-col items-start gap-3 rounded-lg border border-destructive/40 bg-destructive/10 p-6 text-sm text-destructive sm:flex-row sm:items-center sm:justify-between"
        >
          <span className="flex items-center gap-2">
            <AlertCircle className="h-4 w-4 shrink-0" aria-hidden="true" />
            {catalog.message}
          </span>
          <Button type="button" variant="outline" size="sm" onClick={() => void loadCatalog()}>
            Tentar novamente
          </Button>
        </div>
      )}

      {catalog.status === 'ok' && !catalog.config.ordering_enabled && (
        <Card>
          <CardHeader>
            <CardTitle>Pedidos temporariamente pausados</CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">
            <p
              role="alert"
              className="flex items-start gap-2 rounded-lg border border-destructive/40 bg-destructive/10 p-4 text-sm text-destructive"
            >
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
              <span>
                {catalog.config.message || 'A loja ainda não está recebendo pedidos pelo site.'}
              </span>
            </p>
            <Link to="/atendimento" className={cn(buttonVariants({ variant: 'outline' }))}>
              Falar com a loja
            </Link>
          </CardContent>
        </Card>
      )}

      {catalog.status === 'ok' && catalog.config.ordering_enabled && (
        <form onSubmit={(e) => void handleSubmit(e)} noValidate className="grid gap-6 lg:grid-cols-3">
          <div className="space-y-6 lg:col-span-2">
            {error && (
              <div
                role="alert"
                className="flex items-start gap-2 rounded-lg border border-destructive/40 bg-destructive/10 p-4 text-sm text-destructive"
              >
                <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
                <span>{error}</span>
              </div>
            )}

            <Card>
              <CardHeader>
                <CardTitle>Seus dados e endereço</CardTitle>
              </CardHeader>
              <CardContent className="grid gap-4 sm:grid-cols-2">
                <div className="space-y-1.5 sm:col-span-2">
                  <label htmlFor="order-name" className="text-sm font-medium text-foreground">
                    Nome completo
                  </label>
                  <Input
                    id="order-name"
                    value={customer.nome}
                    onChange={(e) => updateCustomer('nome', e.target.value)}
                    autoComplete="name"
                    required
                  />
                </div>
                <div className="space-y-1.5 sm:col-span-2">
                  <label htmlFor="order-phone" className="text-sm font-medium text-foreground">
                    Telefone com DDD
                  </label>
                  <Input
                    id="order-phone"
                    type="tel"
                    value={customer.telefone}
                    onChange={(e) => updateCustomer('telefone', e.target.value)}
                    placeholder="(11) 99999-9999"
                    autoComplete="tel"
                    required
                  />
                </div>
                <div className="space-y-1.5 sm:col-span-2">
                  <label htmlFor="order-street" className="text-sm font-medium text-foreground">
                    Rua
                  </label>
                  <Input
                    id="order-street"
                    value={customer.rua}
                    onChange={(e) => updateCustomer('rua', e.target.value)}
                    autoComplete="street-address"
                    required
                  />
                </div>
                <div className="space-y-1.5">
                  <label htmlFor="order-number" className="text-sm font-medium text-foreground">
                    Número
                  </label>
                  <Input
                    id="order-number"
                    value={customer.numero}
                    onChange={(e) => updateCustomer('numero', e.target.value)}
                    required
                  />
                </div>
                <div className="space-y-1.5">
                  <label htmlFor="order-neighborhood" className="text-sm font-medium text-foreground">
                    Bairro
                  </label>
                  <Input
                    id="order-neighborhood"
                    value={customer.bairro}
                    onChange={(e) => updateCustomer('bairro', e.target.value)}
                    required
                  />
                </div>
                <div className="space-y-1.5">
                  <label htmlFor="order-complement" className="text-sm font-medium text-foreground">
                    Complemento (opcional)
                  </label>
                  <Input
                    id="order-complement"
                    value={customer.complemento}
                    onChange={(e) => updateCustomer('complemento', e.target.value)}
                    autoComplete="address-line2"
                  />
                </div>
                <div className="space-y-1.5">
                  <label htmlFor="order-reference" className="text-sm font-medium text-foreground">
                    Ponto de referência (opcional)
                  </label>
                  <Input
                    id="order-reference"
                    value={customer.referencia}
                    onChange={(e) => updateCustomer('referencia', e.target.value)}
                  />
                </div>
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <div className="flex items-center justify-between gap-2">
                  <CardTitle>Produtos</CardTitle>
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={addItem}
                    disabled={items.length >= MAX_ITEMS}
                  >
                    <Plus className="h-4 w-4" />
                    Adicionar item
                  </Button>
                </div>
              </CardHeader>
              <CardContent className="space-y-3">
                {products.length === 0 && (
                  <p className="text-sm text-muted-foreground">
                    Nenhum produto disponível para pedido no momento.
                  </p>
                )}
                {items.map((item, index) => (
                  <div key={index} className="flex flex-col gap-3 sm:flex-row">
                    <div className="flex-1 space-y-1.5">
                      <label
                        htmlFor={`order-item-product-${index}`}
                        className="text-xs font-medium text-muted-foreground"
                      >
                        Produto {index + 1}
                      </label>
                      <select
                        id={`order-item-product-${index}`}
                        value={item.productCodigo}
                        onChange={(e) => updateItem(index, { productCodigo: e.target.value })}
                        aria-label={`Produto do item ${index + 1}`}
                        className="flex h-10 w-full rounded-md border border-input bg-background px-3 py-2 text-sm text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                        required
                      >
                        <option value="">Selecione um produto</option>
                        {products.map((product) => (
                          <option
                            key={product.codigo}
                            value={product.codigo}
                            disabled={!product.disponivel}
                          >
                            {product.nome} — {formatCurrency(product.preco)}
                            {!product.disponivel ? ' (indisponível)' : ''}
                          </option>
                        ))}
                      </select>
                    </div>
                    <div className="w-full space-y-1.5 sm:w-28">
                      <label
                        htmlFor={`order-item-quantity-${index}`}
                        className="text-xs font-medium text-muted-foreground"
                      >
                        Quantidade
                      </label>
                      <Input
                        id={`order-item-quantity-${index}`}
                        type="number"
                        min={1}
                        max={100}
                        value={item.quantity}
                        onChange={(e) => updateItem(index, { quantity: e.target.value })}
                        aria-label={`Quantidade do item ${index + 1}`}
                        required
                      />
                    </div>
                    {items.length > 1 && (
                      <div className="flex items-end">
                        <Button
                          type="button"
                          variant="ghost"
                          size="icon"
                          onClick={() => removeItem(index)}
                          aria-label={`Remover item ${index + 1}`}
                        >
                          <Trash2 className="h-4 w-4 text-destructive" />
                        </Button>
                      </div>
                    )}
                  </div>
                ))}
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <CardTitle>Pagamento e observações</CardTitle>
              </CardHeader>
              <CardContent className="grid gap-4 sm:grid-cols-2">
                <div className="space-y-1.5 sm:col-span-2">
                  <label htmlFor="order-payment" className="text-sm font-medium text-foreground">
                    Forma de pagamento
                  </label>
                  {availablePlans.length > 0 ? (
                    <select
                      id="order-payment"
                      value={effectivePlan}
                      onChange={(e) => {
                        setPricingPlan(e.target.value)
                        setPixAmount('')
                        setPaymentTiming('ON_DELIVERY')
                      }}
                      className="flex h-10 w-full rounded-md border border-input bg-background px-3 py-2 text-sm text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                    >
                      {availablePlans.map((plan) => (
                        <option key={plan} value={plan}>
                          {PLAN_LABELS[plan] ?? plan}
                        </option>
                      ))}
                    </select>
                  ) : (
                    <p className="text-sm text-destructive">
                      Nenhuma forma de pagamento disponível no momento.
                    </p>
                  )}
                </div>

                {effectivePlan === 'PIX' && (
                  <div className="space-y-1.5">
                    <label htmlFor="order-pix-timing" className="text-sm font-medium text-foreground">
                      Momento do PIX
                    </label>
                    <select
                      id="order-pix-timing"
                      value={paymentTiming}
                      onChange={(e) =>
                        setPaymentTiming(e.target.value === 'PREPAID' ? 'PREPAID' : 'ON_DELIVERY')
                      }
                      className="flex h-10 w-full rounded-md border border-input bg-background px-3 py-2 text-sm text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                    >
                      <option value="ON_DELIVERY">Pagar na entrega</option>
                      <option value="PREPAID">Pagar agora (antecipado)</option>
                    </select>
                  </div>
                )}

                {isSplitPlan && (
                  <div className="space-y-1.5">
                    <label htmlFor="order-pix-amount" className="text-sm font-medium text-foreground">
                      Valor a pagar via PIX (R$)
                    </label>
                    <Input
                      id="order-pix-amount"
                      inputMode="decimal"
                      value={pixAmount}
                      onChange={(e) => setPixAmount(e.target.value)}
                      placeholder="Ex.: 50,00"
                    />
                    <p className="text-xs text-muted-foreground">
                      O restante será pago na entrega, conforme o plano escolhido.
                    </p>
                  </div>
                )}

                {quoteState.status === 'error' && (
                  <p
                    role="alert"
                    className="flex items-start gap-2 rounded-md border border-destructive/40 bg-destructive/10 p-3 text-sm text-destructive sm:col-span-2"
                  >
                    <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
                    <span>{quoteState.message}</span>
                  </p>
                )}

                <div className="space-y-1.5 sm:col-span-2">
                  <label htmlFor="order-notes" className="text-sm font-medium text-foreground">
                    Observações (opcional)
                  </label>
                  <textarea
                    id="order-notes"
                    value={notes}
                    onChange={(e) => setNotes(e.target.value)}
                    rows={3}
                    maxLength={1000}
                    placeholder="Ex.: entregar na portaria, horário preferido..."
                    className="flex min-h-[80px] w-full rounded-md border border-input bg-background px-3 py-2 text-sm text-foreground placeholder:text-muted-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                  />
                </div>
              </CardContent>
            </Card>

            <div className="hidden" aria-hidden="true">
              <label htmlFor="order-website">Não preencha este campo</label>
              <input
                id="order-website"
                name="website"
                type="text"
                tabIndex={-1}
                autoComplete="off"
                value={website}
                onChange={(e) => setWebsite(e.target.value)}
              />
            </div>
          </div>

          <div>
            <Card className="lg:sticky lg:top-24">
              <CardHeader>
                <CardTitle>Resumo do pedido</CardTitle>
              </CardHeader>
              <CardContent className="space-y-4">
                <ul className="space-y-1 text-sm">
                  {items.map((item, index) => {
                    const product = productsByCode.get(item.productCodigo)
                    const quantity = Number(item.quantity)
                    return (
                      <li key={index} className="flex justify-between gap-2 text-muted-foreground">
                        <span>
                          {product ? product.nome : 'Produto não selecionado'}
                          {product && quantity > 0 ? ` × ${quantity}` : ''}
                        </span>
                        <span>
                          {product && quantity > 0
                            ? formatCurrency(product.preco * quantity)
                            : '—'}
                        </span>
                      </li>
                    )
                  })}
                </ul>
                <div className="border-t border-border pt-3 text-sm">
                  {activeQuote ? (
                    <div className="space-y-1">
                      <div className="flex items-center justify-between">
                        <span className="text-muted-foreground">Subtotal</span>
                        <span className="font-medium text-foreground">
                          {formatCurrency(activeQuote.subtotal)}
                        </span>
                      </div>
                      {activeQuote.delivery_fee > 0 && (
                        <div className="flex items-center justify-between">
                          <span className="text-muted-foreground">Taxa de entrega</span>
                          <span className="font-medium text-foreground">
                            {formatCurrency(activeQuote.delivery_fee)}
                          </span>
                        </div>
                      )}
                      {activeQuote.discount > 0 && (
                        <div className="flex items-center justify-between">
                          <span className="text-muted-foreground">Desconto</span>
                          <span className="font-medium text-foreground">
                            − {formatCurrency(activeQuote.discount)}
                          </span>
                        </div>
                      )}
                      {activeQuote.allocations.map((allocation, index) => (
                        <div key={index} className="flex items-center justify-between text-xs">
                          <span className="text-muted-foreground">{allocationLabel(allocation)}</span>
                          <span className="text-muted-foreground">
                            {formatCurrency(allocation.amount)}
                            {allocation.method === 'CARD' &&
                            allocation.installments > 1 &&
                            allocation.installment_amount != null
                              ? ` (${allocation.installments}x de ${formatCurrency(allocation.installment_amount)})`
                              : ''}
                          </span>
                        </div>
                      ))}
                      <div className="flex items-center justify-between pt-1">
                        <span className="text-muted-foreground">Total</span>
                        <span className="font-display text-lg font-bold text-foreground">
                          {formatCurrency(activeQuote.total_due)}
                        </span>
                      </div>
                      <p className="text-xs text-muted-foreground">
                        Valor calculado pela loja. O total é confirmado novamente ao registrar o
                        pedido.
                      </p>
                    </div>
                  ) : (
                    <p className="text-xs text-muted-foreground">
                      {quoteState.status === 'loading'
                        ? 'Calculando o valor oficial...'
                        : quoteState.status === 'error'
                          ? 'Não foi possível calcular o valor oficial. Revise os dados e o pagamento.'
                          : 'Preencha os dados e os produtos para calcular o valor oficial.'}
                    </p>
                  )}
                  {config?.minimum_order != null && config.minimum_order > 0 && (
                    <p className="mt-2 text-xs text-muted-foreground">
                      Pedido mínimo: {formatCurrency(config.minimum_order)}.
                    </p>
                  )}
                  {config?.cancellation_policy && (
                    <p className="mt-2 text-xs text-muted-foreground">
                      {config.cancellation_policy}
                    </p>
                  )}
                  <p className="mt-2 text-xs text-muted-foreground">
                    O valor final e a disponibilidade são confirmados pela loja ao registrar o
                    pedido.
                  </p>
                </div>

                <div className="flex items-start gap-2 text-sm">
                  <input
                    id="order-consent"
                    type="checkbox"
                    checked={consent}
                    onChange={(e) => setConsent(e.target.checked)}
                    className="mt-1 h-4 w-4 shrink-0 rounded border-input accent-[var(--primary)]"
                    required
                  />
                  <label htmlFor="order-consent" className="text-muted-foreground">
                    Declaro que li e estou ciente do Aviso de Privacidade (versão 1.0) e autorizo o
                    uso dos meus dados para processar e entregar este pedido.
                  </label>
                </div>

                <Button
                  type="submit"
                  className="w-full"
                  disabled={submitting || availablePlans.length === 0}
                >
                  <ShoppingCart className="h-4 w-4" />
                  {submitting ? 'Enviando pedido...' : 'Enviar pedido'}
                </Button>
              </CardContent>
            </Card>
          </div>
        </form>
      )}
    </div>
  )
}
