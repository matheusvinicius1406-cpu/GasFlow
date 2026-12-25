import { useCallback, useEffect, useState } from 'react'
import { AlertTriangle, ExternalLink, Globe, PackageSearch, RefreshCw, ShoppingBag } from 'lucide-react'
import { Link } from 'react-router-dom'
import { Page, PageActions, PageContent, PageHeader, PageTitle } from '@/components/layout/Page'
import { Button } from '@/components/ui/Button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/Card'
import { EmptyState } from '@/components/ui/EmptyState'
import { ErrorState } from '@/components/ui/ErrorState'
import { LoadingSpinner } from '@/components/ui/LoadingSpinner'
import { Badge } from '@/components/ui/Badge'
import { apiClient } from '@/lib/api/client'

interface SiteOverview {
  schema_version: string
  generated_at: string
  catalog: {
    active_products: number
    public_products: number
    out_of_stock_public: number
    blocked_mention_products: number
    is_empty: boolean
    version: string
    ordering_enabled: boolean
    ordering_block_reason: string | null
    missing_config: string[]
  }
  orders: {
    total_web_orders: number
    by_status: Record<string, number>
    last_order_at: string | null
  }
  integration: {
    public_base_url: string | null
    configured: boolean
    enabled: boolean
    status: string
    last_test_at: string | null
    last_test_status: string | null
    last_test_message: string | null
    last_test_latency_ms: number | null
  }
  last_sync_at: string | null
  last_sync_version: string | null
}

const INTEGRATION_STATUS_LABEL: Record<string, string> = {
  not_configured: 'Não configurada',
  unverified: 'Configurada, não testada',
  ok: 'Conectada',
  error: 'Com erro',
}

function formatDateTime(value: string | null | undefined): string {
  if (!value) return '—'
  const parsed = new Date(value)
  if (Number.isNaN(parsed.getTime())) return value
  return parsed.toLocaleString('pt-BR')
}

export function SiteSalesPage() {
  const [overview, setOverview] = useState<SiteOverview | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<unknown>(null)
  const [busy, setBusy] = useState(false)
  const [feedback, setFeedback] = useState<string | null>(null)

  const load = useCallback(async () => {
    setError(null)
    try {
      const { data } = await apiClient.get('/site/operations/overview')
      setOverview(data as SiteOverview)
    } catch (err) {
      setError(err)
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void load()
  }, [load])

  const handleReprocess = async () => {
    if (busy) return
    setBusy(true)
    setFeedback(null)
    try {
      const { data } = await apiClient.post('/site/operations/reprocess')
      const result = data as { version: string; changed: boolean }
      setFeedback(
        result.changed
          ? `Catálogo reprocessado. Nova versão pública: ${result.version}.`
          : `Catálogo já estava sincronizado (versão ${result.version}).`,
      )
      await load()
    } catch {
      setFeedback('Não foi possível reprocessar o catálogo agora.')
    } finally {
      setBusy(false)
    }
  }

  if (loading) {
    return (
      <div className="flex items-center justify-center py-16">
        <LoadingSpinner size="lg" />
      </div>
    )
  }

  if (error || !overview) {
    return (
      <Page>
        <ErrorState
          title="Não foi possível carregar Site e Vendas Online"
          message="Os dados operacionais do site não estão disponíveis neste momento."
          onRetry={() => {
            setLoading(true)
            void load()
          }}
        />
      </Page>
    )
  }

  const { catalog, orders, integration } = overview

  return (
    <Page>
      <PageHeader>
        <PageTitle
          subtitle="Operação comercial do site público: catálogo real, pedidos online e prontidão da loja."
        >
          Site e Vendas Online
        </PageTitle>
        <PageActions>
          <a
            href="/"
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex h-10 items-center justify-center gap-2 rounded-md border border-input px-4 text-sm font-medium transition-colors hover:bg-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            <ExternalLink className="h-4 w-4" aria-hidden="true" />
            Abrir site público
          </a>
          <Button variant="outline" onClick={() => void load()} disabled={busy}>
            <RefreshCw className="h-4 w-4" aria-hidden="true" />
            Atualizar
          </Button>
        </PageActions>
      </PageHeader>

      <PageContent className="space-y-4">
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          <Card>
            <CardHeader className="pb-2">
              <CardDescription>Produtos publicados</CardDescription>
              <CardTitle className="text-2xl tabular-nums">{catalog.public_products}</CardTitle>
            </CardHeader>
            <CardContent className="text-xs text-muted-foreground">
              {catalog.active_products} ativo(s) no cadastro · {catalog.out_of_stock_public} sem
              estoque na vitrine
            </CardContent>
          </Card>
          <Card>
            <CardHeader className="pb-2">
              <CardDescription>Pedidos do site</CardDescription>
              <CardTitle className="text-2xl tabular-nums">{orders.total_web_orders}</CardTitle>
            </CardHeader>
            <CardContent className="text-xs text-muted-foreground">
              Último pedido: {formatDateTime(orders.last_order_at)}
            </CardContent>
          </Card>
          <Card>
            <CardHeader className="pb-2">
              <CardDescription>Venda online</CardDescription>
              <CardTitle className="text-base">
                {catalog.ordering_enabled ? 'Habilitada no backend' : 'Bloqueada no backend'}
              </CardTitle>
            </CardHeader>
            <CardContent className="text-xs text-muted-foreground">
              {catalog.ordering_enabled
                ? 'Sujeita às regras comerciais e à disponibilidade real.'
                : catalog.ordering_block_reason || 'Configuração comercial pendente.'}
            </CardContent>
          </Card>
          <Card>
            <CardHeader className="pb-2">
              <CardDescription>Integração técnica</CardDescription>
              <CardTitle className="text-base">
                {INTEGRATION_STATUS_LABEL[integration.status] ?? integration.status}
              </CardTitle>
            </CardHeader>
            <CardContent className="text-xs text-muted-foreground">
              {integration.public_base_url || 'URL pública não configurada'} ·{' '}
              <Link className="text-primary underline-offset-4 hover:underline" to="/app/settings/integrations/site">
                Configurar em Integrações
              </Link>
            </CardContent>
          </Card>
        </div>

        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base">
              <PackageSearch className="h-4 w-4 text-primary" aria-hidden="true" />
              Catálogo público
            </CardTitle>
            <CardDescription>
              O catálogo do site é a vitrine real do backend. Nenhum produto, preço ou estoque é
              preenchido automaticamente.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            {catalog.is_empty ? (
              <EmptyState
                icon={ShoppingBag}
                title="Nenhum produto publicado no site"
                description="O catálogo público está vazio porque não há produtos comerciais válidos e disponíveis. Cadastre os dados reais em Produtos, Estoque e Configurações comerciais antes de habilitar a venda online."
                action={
                  <Link
                    to="/app/products"
                    className="inline-flex h-10 items-center justify-center rounded-md bg-primary px-4 text-sm font-medium text-primary-foreground hover:bg-primary/90"
                  >
                    Ir para Produtos
                  </Link>
                }
              />
            ) : (
              <div className="flex flex-wrap items-center gap-2 text-sm">
                <Badge variant="success">{catalog.public_products} produto(s) na vitrine</Badge>
                {catalog.out_of_stock_public > 0 ? (
                  <Badge variant="warning">{catalog.out_of_stock_public} sem estoque</Badge>
                ) : null}
                {catalog.blocked_mention_products > 0 ? (
                  <Badge variant="secondary">
                    {catalog.blocked_mention_products} bloqueado(s) para novas vendas
                  </Badge>
                ) : null}
              </div>
            )}

            {!catalog.ordering_enabled && catalog.missing_config.length > 0 ? (
              <div className="flex items-start gap-2 rounded-md border border-border bg-background p-3 text-xs text-muted-foreground">
                <AlertTriangle className="mt-0.5 h-4 w-4 text-[#f5b52e]" aria-hidden="true" />
                <div>
                  <p className="font-medium text-foreground">Pendências para abrir a venda online</p>
                  <p>{catalog.missing_config.join(' · ')}</p>
                </div>
              </div>
            ) : null}

            <div className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-border bg-background p-3 text-xs text-muted-foreground">
              <div>
                <p>
                  Versão pública do catálogo: <span className="font-mono text-foreground">{catalog.version}</span>
                </p>
                <p>
                  Última sincronização: {formatDateTime(overview.last_sync_at)}
                  {overview.last_sync_version ? ` · versão ${overview.last_sync_version}` : ''}
                </p>
              </div>
              <Button variant="outline" size="sm" onClick={() => void handleReprocess()} disabled={busy}>
                <RefreshCw className="h-4 w-4" aria-hidden="true" />
                Reprocessar catálogo
              </Button>
            </div>
            {feedback ? (
              <p role="status" className="text-xs text-muted-foreground">
                {feedback}
              </p>
            ) : null}
          </CardContent>
        </Card>

        <div className="grid gap-4 lg:grid-cols-2">
          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2 text-base">
                <ShoppingBag className="h-4 w-4 text-primary" aria-hidden="true" />
                Pedidos online por status
              </CardTitle>
              <CardDescription>
                Pedidos com origem WEB criados pelo site público. Os dados vêm do sistema de pedidos.
              </CardDescription>
            </CardHeader>
            <CardContent>
              {Object.keys(orders.by_status).length === 0 ? (
                <p className="text-sm text-muted-foreground">Nenhum pedido online registrado.</p>
              ) : (
                <ul className="space-y-1.5 text-sm">
                  {Object.entries(orders.by_status)
                    .sort(([a], [b]) => a.localeCompare(b))
                    .map(([status, count]) => (
                      <li key={status} className="flex items-center justify-between gap-2">
                        <span className="text-muted-foreground">{status}</span>
                        <span className="tabular-nums text-foreground">{count}</span>
                      </li>
                    ))}
                </ul>
              )}
              <p className="mt-4 text-xs text-muted-foreground">
                <Link className="text-primary underline-offset-4 hover:underline" to="/app/orders">
                  Abrir Pedidos
                </Link>
              </p>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2 text-base">
                <Globe className="h-4 w-4 text-primary" aria-hidden="true" />
                Site público
              </CardTitle>
              <CardDescription>
                O storefront é separado de /app e das rotas administrativas. Rotas públicas não
                expõem dados de clientes, financeiro ou administração.
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-2 text-sm text-muted-foreground">
              <p>
                Rotas públicas: <span className="font-mono text-foreground">/</span>,{' '}
                <span className="font-mono text-foreground">/produtos</span>,{' '}
                <span className="font-mono text-foreground">/pedir</span>,{' '}
                <span className="font-mono text-foreground">/acompanhar</span>.
              </p>
              <p>
                A integração técnica (URL pública, teste de conexão e status) fica em{' '}
                <Link
                  className="text-primary underline-offset-4 hover:underline"
                  to="/app/settings/integrations/site"
                >
                  Configurações → Integrações → Site GasFlow
                </Link>
                .
              </p>
            </CardContent>
          </Card>
        </div>
      </PageContent>
    </Page>
  )
}
