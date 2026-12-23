import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { AlertCircle, RefreshCw, ShoppingCart } from 'lucide-react'
import { Button, buttonVariants } from '@/components/ui/Button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/Card'
import { LoadingSpinner } from '@/components/ui/LoadingSpinner'
import { cn, formatCurrency } from '@/lib/utils'
import { fetchPublicCatalog, type PublicProduct } from './publicApi'
import { publicErrorMessage } from './publicUi'
import { usePageTitle } from './usePageTitle'

type CatalogState =
  | { status: 'loading' }
  | { status: 'error'; message: string }
  | { status: 'ok'; products: PublicProduct[] }

export function PublicCatalogPage() {
  usePageTitle('Produtos')
  const [state, setState] = useState<CatalogState>({ status: 'loading' })

  const load = useCallback(async () => {
    setState({ status: 'loading' })
    try {
      const products = await fetchPublicCatalog()
      setState({ status: 'ok', products: Array.isArray(products) ? products : [] })
    } catch (err) {
      setState({
        status: 'error',
        message: publicErrorMessage(err, 'Não foi possível carregar os produtos agora.'),
      })
    }
  }, [])

  useEffect(() => {
    let alive = true
    const run = async () => {
      try {
        const products = await fetchPublicCatalog()
        if (alive) setState({ status: 'ok', products: Array.isArray(products) ? products : [] })
      } catch (err) {
        if (alive) {
          setState({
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

  return (
    <div className="mx-auto w-full max-w-5xl px-4 py-10 md:py-14">
      <div className="mb-8 flex flex-wrap items-end justify-between gap-4">
        <div className="max-w-2xl">
          <h1 className="font-display text-3xl font-bold text-foreground md:text-4xl">Produtos</h1>
          <p className="mt-2 text-sm text-muted-foreground md:text-base">
            Preços e disponibilidade são confirmados pela loja no momento do pedido.
          </p>
        </div>
        <Link to="/pedir" className={cn(buttonVariants())}>
          <ShoppingCart className="h-4 w-4" />
          Fazer pedido
        </Link>
      </div>

      {state.status === 'loading' && (
        <div
          role="status"
          aria-live="polite"
          className="flex items-center gap-3 rounded-lg border border-border bg-card p-6 text-sm text-muted-foreground"
        >
          <LoadingSpinner size="sm" />
          Carregando produtos...
        </div>
      )}

      {state.status === 'error' && (
        <div
          role="alert"
          className="flex flex-col items-start gap-3 rounded-lg border border-destructive/40 bg-destructive/10 p-6 text-sm text-destructive sm:flex-row sm:items-center sm:justify-between"
        >
          <span className="flex items-center gap-2">
            <AlertCircle className="h-4 w-4 shrink-0" aria-hidden="true" />
            {state.message}
          </span>
          <Button type="button" variant="outline" size="sm" onClick={() => void load()}>
            <RefreshCw className="h-4 w-4" />
            Tentar novamente
          </Button>
        </div>
      )}

      {state.status === 'ok' && state.products.length === 0 && (
        <div className="rounded-lg border border-border bg-card p-8 text-center text-sm text-muted-foreground">
          Nenhum produto disponível no momento. Tente novamente mais tarde ou fale com a loja.
        </div>
      )}

      {state.status === 'ok' && state.products.length > 0 && (
        <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {state.products.map((product) => (
            <li key={product.codigo}>
              <Card className="flex h-full flex-col overflow-hidden">
                {product.imagem_url && (
                  <img
                    src={product.imagem_url}
                    alt={product.nome}
                    loading="lazy"
                    className="h-40 w-full object-cover"
                  />
                )}
                <CardHeader>
                  <div className="flex items-start justify-between gap-2">
                    <CardTitle>{product.nome}</CardTitle>
                    <span
                      className={cn(
                        'shrink-0 rounded-full px-2 py-0.5 text-xs font-medium',
                        product.disponivel
                          ? 'bg-success/15 text-success'
                          : 'bg-destructive/15 text-destructive',
                      )}
                    >
                      {product.disponivel ? 'Disponível' : 'Indisponível'}
                    </span>
                  </div>
                  <p className="text-xs uppercase tracking-wider text-muted-foreground">
                    {product.tipo}
                    {product.unidade ? ` · ${product.unidade}` : ''}
                  </p>
                </CardHeader>
                <CardContent className="mt-auto space-y-3">
                  {product.descricao && (
                    <p className="text-sm text-muted-foreground">{product.descricao}</p>
                  )}
                  <p className="font-display text-2xl font-bold text-foreground">
                    {formatCurrency(product.preco)}
                  </p>
                  {product.cartao_habilitado &&
                    (product.preco_cartao_1x != null || product.preco_cartao_2x != null) && (
                      <p className="text-xs text-muted-foreground">
                        Cartão:
                        {product.preco_cartao_1x != null &&
                          ` 1x de ${formatCurrency(product.preco_cartao_1x)}`}
                        {product.preco_cartao_1x != null && product.preco_cartao_2x != null && ' •'}
                        {product.preco_cartao_2x != null &&
                          ` 2x de ${formatCurrency(product.preco_cartao_2x)}`}
                      </p>
                    )}
                  {product.disponivel ? (
                    <Link
                      to={`/pedir?produto=${encodeURIComponent(product.codigo)}`}
                      aria-label={`Pedir ${product.nome}`}
                      className={cn(buttonVariants({ variant: 'outline' }), 'w-full')}
                    >
                      Pedir este produto
                    </Link>
                  ) : (
                    <p className="rounded-md bg-muted px-3 py-2 text-center text-xs text-muted-foreground">
                      Sem estoque no momento
                    </p>
                  )}
                </CardContent>
              </Card>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
