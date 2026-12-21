import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { useLocation, Link } from 'react-router-dom'
import { AlertCircle, RefreshCw, Search } from 'lucide-react'
import { Button } from '@/components/ui/Button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/Card'
import { Input } from '@/components/ui/Input'
import { LoadingSpinner } from '@/components/ui/LoadingSpinner'
import { formatCurrency } from '@/lib/utils'
import {
  PublicApiError,
  trackPublicOrderByCredentials,
  trackPublicOrderByToken,
  type PublicOrderStatus,
  type PublicOrderTracked,
} from './publicApi'
import {
  formatDateTime,
  orderStatusLabel,
  paymentStatusLabel,
  publicErrorMessage,
} from './publicUi'
import { usePageTitle } from './usePageTitle'

interface TrackLocationState {
  token?: string
  orderCodigo?: string
}

function OrderStatusDetails({ status }: { status: PublicOrderStatus }) {
  return (
    <dl className="grid gap-3 text-sm sm:grid-cols-2" aria-live="polite">
      <div>
        <dt className="text-muted-foreground">Código do pedido</dt>
        <dd className="font-mono text-base font-semibold tracking-wider text-foreground">
          {status.order_codigo}
        </dd>
      </div>
      <div>
        <dt className="text-muted-foreground">Status</dt>
        <dd className="font-medium text-foreground">{orderStatusLabel(status.status)}</dd>
      </div>
      <div>
        <dt className="text-muted-foreground">Pagamento</dt>
        <dd className="font-medium text-foreground">{paymentStatusLabel(status.payment_status)}</dd>
      </div>
      <div>
        <dt className="text-muted-foreground">Valor total</dt>
        <dd className="font-medium text-foreground">{formatCurrency(status.total)}</dd>
      </div>
      <div className="sm:col-span-2">
        <dt className="text-muted-foreground">Última atualização</dt>
        <dd className="font-medium text-foreground">
          {formatDateTime(status.updated_at ?? status.created_at)}
        </dd>
      </div>
    </dl>
  )
}

export function PublicTrackPage() {
  usePageTitle('Acompanhar pedido')
  const location = useLocation()
  const initial = (location.state ?? null) as TrackLocationState | null
  const [token, setToken] = useState(() =>
    typeof initial?.token === 'string' ? initial.token : '',
  )
  const [tokenStatus, setTokenStatus] = useState<PublicOrderStatus | null>(null)
  const [tokenLoading, setTokenLoading] = useState(false)
  const [tokenError, setTokenError] = useState('')

  const [orderCodigo, setOrderCodigo] = useState(() =>
    typeof initial?.orderCodigo === 'string' ? initial.orderCodigo : '',
  )
  const [telefone, setTelefone] = useState('')
  const [credentialsLoading, setCredentialsLoading] = useState(false)
  const [credentialsError, setCredentialsError] = useState('')
  const [credentialsResult, setCredentialsResult] = useState<PublicOrderTracked | null>(null)

  const loadByToken = useCallback(async (trackingToken: string) => {
    setTokenLoading(true)
    setTokenError('')
    try {
      const status = await trackPublicOrderByToken(trackingToken)
      setTokenStatus(status)
    } catch (err) {
      setTokenStatus(null)
      if (err instanceof PublicApiError && err.status === 404) {
        setTokenError(
          'Não foi possível localizar o pedido. O link pode ter expirado; consulte com o código e o telefone.',
        )
      } else {
        setTokenError(publicErrorMessage(err, 'Não foi possível consultar o pedido agora.'))
      }
    } finally {
      setTokenLoading(false)
    }
  }, [])

  useEffect(() => {
    if (token) void loadByToken(token)
  }, [token, loadByToken])

  const handleTokenLookup = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    const trimmed = orderCodigo.trim()
    if (!/^\d{6}$/.test(trimmed)) {
      setCredentialsError('Informe o código de 6 dígitos do pedido.')
      return
    }
    const digits = telefone.replace(/\D/g, '')
    if (digits.length < 10 || digits.length > 13) {
      setCredentialsError('Informe o telefone com DDD usado no pedido.')
      return
    }
    setCredentialsError('')
    setCredentialsLoading(true)
    trackPublicOrderByCredentials(trimmed, telefone.trim())
      .then((status) => {
        setCredentialsResult(status)
      })
      .catch((err: unknown) => {
        setCredentialsResult(null)
        if (err instanceof PublicApiError && err.status === 404) {
          setCredentialsError('Pedido não encontrado. Confira o código e o telefone informados.')
        } else {
          setCredentialsError(
            publicErrorMessage(err, 'Não foi possível consultar o pedido agora.'),
          )
        }
      })
      .finally(() => {
        setCredentialsLoading(false)
      })
  }

  const switchToCredentials = () => {
    setToken('')
    setTokenStatus(null)
    setTokenError('')
  }

  return (
    <div className="mx-auto w-full max-w-2xl px-4 py-10 md:py-14">
      <div className="mb-8">
        <h1 className="font-display text-3xl font-bold text-foreground md:text-4xl">
          Acompanhar pedido
        </h1>
        <p className="mt-2 text-sm text-muted-foreground md:text-base">
          Consulte o andamento do pedido pelo código e telefone usados na solicitação. Por
          segurança, não exibimos endereço nem outros dados pessoais nesta tela.
        </p>
      </div>

      {token ? (
        <Card>
          <CardHeader>
            <CardTitle>Acompanhamento do pedido</CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">
            {tokenLoading && (
              <div
                role="status"
                aria-live="polite"
                className="flex items-center gap-2 text-sm text-muted-foreground"
              >
                <LoadingSpinner size="sm" />
                Consultando pedido...
              </div>
            )}

            {!tokenLoading && tokenError && (
              <div
                role="alert"
                className="flex items-start gap-2 rounded-md border border-destructive/40 bg-destructive/10 p-4 text-sm text-destructive"
              >
                <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
                <span>{tokenError}</span>
              </div>
            )}

            {!tokenLoading && tokenStatus && <OrderStatusDetails status={tokenStatus} />}

            <div className="flex flex-wrap gap-3 pt-2">
              <Button
                type="button"
                variant="outline"
                onClick={() => void loadByToken(token)}
                disabled={tokenLoading}
              >
                <RefreshCw className="h-4 w-4" />
                Atualizar status
              </Button>
              <Button type="button" variant="ghost" onClick={switchToCredentials}>
                Consultar por código e telefone
              </Button>
            </div>
          </CardContent>
        </Card>
      ) : (
        <div className="space-y-6">
          <Card>
            <CardHeader>
              <CardTitle>Consultar pelo código do pedido</CardTitle>
            </CardHeader>
            <CardContent>
              <form onSubmit={handleTokenLookup} noValidate className="space-y-4">
                {credentialsError && (
                  <div
                    role="alert"
                    className="flex items-start gap-2 rounded-md border border-destructive/40 bg-destructive/10 p-4 text-sm text-destructive"
                  >
                    <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
                    <span>{credentialsError}</span>
                  </div>
                )}

                <div className="space-y-1.5">
                  <label htmlFor="track-code" className="text-sm font-medium text-foreground">
                    Código do pedido
                  </label>
                  <Input
                    id="track-code"
                    value={orderCodigo}
                    onChange={(e) => setOrderCodigo(e.target.value.replace(/\D/g, '').slice(0, 6))}
                    inputMode="numeric"
                    autoComplete="off"
                    placeholder="000000"
                    maxLength={6}
                    required
                  />
                </div>

                <div className="space-y-1.5">
                  <label htmlFor="track-phone" className="text-sm font-medium text-foreground">
                    Telefone usado no pedido
                  </label>
                  <Input
                    id="track-phone"
                    type="tel"
                    value={telefone}
                    onChange={(e) => setTelefone(e.target.value)}
                    autoComplete="tel"
                    placeholder="(11) 99999-9999"
                    required
                  />
                </div>

                <Button type="submit" className="w-full sm:w-auto" disabled={credentialsLoading}>
                  <Search className="h-4 w-4" />
                  {credentialsLoading ? 'Consultando...' : 'Consultar status'}
                </Button>
              </form>
            </CardContent>
          </Card>

          {credentialsResult && (
            <Card>
              <CardHeader>
                <CardTitle>Status do pedido</CardTitle>
              </CardHeader>
              <CardContent>
                <OrderStatusDetails status={credentialsResult} />
              </CardContent>
            </Card>
          )}
        </div>
      )}

      <p className="mt-8 text-xs text-muted-foreground">
        Precisa de ajuda com o pedido?{' '}
        <Link to="/atendimento" className="font-medium text-primary hover:underline">
          Fale com o atendimento
        </Link>
        .
      </p>
    </div>
  )
}
