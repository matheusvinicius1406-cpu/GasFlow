import { useCallback, useEffect, useState } from 'react'
import { ArrowLeft, Link2, PlugZap, Save, ShieldCheck, Trash2 } from 'lucide-react'
import { Link } from 'react-router-dom'
import { Page, PageActions, PageContent, PageHeader, PageTitle } from '@/components/layout/Page'
import { Button } from '@/components/ui/Button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/Card'
import { Input } from '@/components/ui/Input'
import { Badge } from '@/components/ui/Badge'
import { ErrorState } from '@/components/ui/ErrorState'
import { LoadingSpinner } from '@/components/ui/LoadingSpinner'
import { apiClient } from '@/lib/api/client'

interface SiteIntegration {
  public_base_url: string | null
  configured: boolean
  enabled: boolean
  status: string
  last_test_at: string | null
  last_test_status: string | null
  last_test_message: string | null
  last_test_latency_ms: number | null
}

interface ConnectionTestResult {
  ok: boolean
  status_code: number | null
  latency_ms: number
  message: string
  tested_url: string | null
  checked_at: string
}

const STATUS_META: Record<string, { label: string; variant: 'success' | 'destructive' | 'warning' | 'secondary' }> = {
  not_configured: { label: 'Não configurada', variant: 'secondary' },
  unverified: { label: 'Não testada', variant: 'warning' },
  ok: { label: 'Conectada', variant: 'success' },
  error: { label: 'Com erro', variant: 'destructive' },
}

function formatDateTime(value: string | null): string {
  if (!value) return '—'
  const parsed = new Date(value)
  if (Number.isNaN(parsed.getTime())) return value
  return parsed.toLocaleString('pt-BR')
}

export function SiteIntegrationPage() {
  const [integration, setIntegration] = useState<SiteIntegration | null>(null)
  const [baseUrl, setBaseUrl] = useState('')
  const [enabled, setEnabled] = useState(false)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<unknown>(null)
  const [saving, setSaving] = useState(false)
  const [testing, setTesting] = useState(false)
  const [message, setMessage] = useState<string | null>(null)
  const [testResult, setTestResult] = useState<ConnectionTestResult | null>(null)

  const apply = useCallback((data: SiteIntegration) => {
    setIntegration(data)
    setBaseUrl(data.public_base_url ?? '')
    setEnabled(data.enabled)
  }, [])

  const load = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const { data } = await apiClient.get('/site/operations/integration')
      apply(data as SiteIntegration)
    } catch (err) {
      setError(err)
    } finally {
      setLoading(false)
    }
  }, [apply])

  useEffect(() => {
    void load()
  }, [load])

  const handleSave = async () => {
    if (saving) return
    setSaving(true)
    setMessage(null)
    try {
      const trimmed = baseUrl.trim()
      const payload = trimmed
        ? { public_base_url: trimmed, enabled }
        : { clear_base_url: true, enabled }
      const { data } = await apiClient.put('/site/operations/integration', payload)
      apply(data as SiteIntegration)
      setMessage('Configuração salva. Execute o teste de conexão para validar a URL.')
    } catch (err: unknown) {
      const detail = (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail
      setMessage(detail || 'Não foi possível salvar a configuração.')
    } finally {
      setSaving(false)
    }
  }

  const handleTest = async () => {
    if (testing || !integration?.configured) return
    setTesting(true)
    setTestResult(null)
    setMessage(null)
    try {
      const { data } = await apiClient.post('/site/operations/test-connection')
      setTestResult(data as ConnectionTestResult)
      await load()
    } catch (err: unknown) {
      const detail = (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail
      setTestResult({
        ok: false,
        status_code: null,
        latency_ms: 0,
        message: detail || 'Não foi possível testar a conexão.',
        tested_url: null,
        checked_at: new Date().toISOString(),
      })
    } finally {
      setTesting(false)
    }
  }

  const handleClear = async () => {
    if (saving) return
    setSaving(true)
    setMessage(null)
    setTestResult(null)
    try {
      const { data } = await apiClient.put('/site/operations/integration', {
        clear_base_url: true,
        enabled: false,
      })
      apply(data as SiteIntegration)
      setMessage('URL pública removida. O site continua servido pelo backend, mas sem URL externa configurada.')
    } catch {
      setMessage('Não foi possível remover a URL configurada.')
    } finally {
      setSaving(false)
    }
  }

  if (loading) {
    return (
      <div className="flex items-center justify-center py-16">
        <LoadingSpinner size="lg" />
      </div>
    )
  }

  if (error || !integration) {
    return (
      <Page>
        <ErrorState
          title="Não foi possível carregar a integração do site"
          message="A configuração técnica do Site GasFlow não está disponível."
          onRetry={() => void load()}
        />
      </Page>
    )
  }

  const statusMeta = STATUS_META[integration.status] ?? {
    label: integration.status,
    variant: 'secondary' as const,
  }

  return (
    <Page>
      <PageHeader>
        <PageTitle
          subtitle="Configuração técnica da integração do Site GasFlow com o backend. Endereço e diagnóstico ficam somente no servidor."
        >
          Configurações → Integrações → Site GasFlow
        </PageTitle>
        <PageActions>
          <Link
            to="/app/settings/integrations"
            className="inline-flex h-10 items-center justify-center gap-2 rounded-md border border-input px-4 text-sm font-medium hover:bg-accent"
          >
            <ArrowLeft className="h-4 w-4" aria-hidden="true" />
            Integrações
          </Link>
        </PageActions>
      </PageHeader>

      <PageContent className="space-y-4">
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base">
              <PlugZap className="h-4 w-4 text-primary" aria-hidden="true" />
              Endereço público do site
            </CardTitle>
            <CardDescription>
              URL que os clientes usam para abrir o site (por exemplo, o endereço interno do Home
              Server ou o domínio público configurado). O teste consulta o contrato do catálogo
              público.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="flex flex-wrap items-center gap-2">
              <Badge variant={statusMeta.variant}>{statusMeta.label}</Badge>
              <span className="text-xs text-muted-foreground">
                Último teste: {formatDateTime(integration.last_test_at)}
                {integration.last_test_latency_ms !== null
                  ? ` · ${integration.last_test_latency_ms} ms`
                  : ''}
              </span>
            </div>

            <div className="space-y-2">
              <label htmlFor="site-public-url" className="block text-sm font-medium text-foreground">
                URL pública do site
              </label>
              <Input
                id="site-public-url"
                type="url"
                inputMode="url"
                placeholder="https://gasflow.home"
                value={baseUrl}
                onChange={(event) => setBaseUrl(event.target.value)}
                autoComplete="off"
              />
              <p className="text-xs text-muted-foreground">
                Somente http:// ou https://. Não inclua usuário/senha, query ou fragmento.
              </p>
            </div>

            <label className="flex items-center gap-2 text-sm text-foreground">
              <input
                type="checkbox"
                className="h-4 w-4 rounded border-input"
                checked={enabled}
                onChange={(event) => setEnabled(event.target.checked)}
              />
              Marcar integração como habilitada
            </label>

            <div className="flex flex-wrap gap-2">
              <Button onClick={() => void handleSave()} disabled={saving}>
                <Save className="h-4 w-4" aria-hidden="true" />
                {saving ? 'Salvando…' : 'Salvar'}
              </Button>
              <Button
                variant="outline"
                onClick={() => void handleTest()}
                disabled={testing || !integration.configured}
              >
                <Link2 className="h-4 w-4" aria-hidden="true" />
                {testing ? 'Testando…' : 'Testar conexão'}
              </Button>
              {integration.configured ? (
                <Button variant="ghost" onClick={() => void handleClear()} disabled={saving}>
                  <Trash2 className="h-4 w-4" aria-hidden="true" />
                  Remover URL
                </Button>
              ) : null}
            </div>

            {message ? (
              <p role="status" className="text-sm text-muted-foreground">
                {message}
              </p>
            ) : null}

            {testResult ? (
              <div
                role="status"
                className="rounded-md border border-border bg-background p-3 text-sm"
              >
                <p className={testResult.ok ? 'font-medium text-foreground' : 'font-medium text-destructive'}>
                  {testResult.ok ? 'Conexão validada' : 'Falha no teste de conexão'}
                </p>
                <p className="mt-1 text-xs text-muted-foreground">{testResult.message}</p>
                <p className="mt-1 text-xs text-muted-foreground">
                  HTTP {testResult.status_code ?? '—'} · {testResult.latency_ms} ms
                  {testResult.tested_url ? ` · ${testResult.tested_url}` : ''}
                </p>
              </div>
            ) : integration.last_test_message ? (
              <p className="text-xs text-muted-foreground">
                Último resultado registrado: {integration.last_test_message}
              </p>
            ) : null}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base">
              <ShieldCheck className="h-4 w-4 text-primary" aria-hidden="true" />
              Segredos e isolamento
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-2 text-sm text-muted-foreground">
            <p>
              O site público é servido pelo mesmo backend (same-origin); não há token de
              integração para distribuir ao navegador. Nenhuma credencial administrativa ou chave
              de IA é enviada ao site.
            </p>
            <p>
              A operação comercial (catálogo, pedidos online e reprocessamento) fica no módulo{' '}
              <Link className="text-primary underline-offset-4 hover:underline" to="/app/site">
                Site e Vendas Online
              </Link>
              .
            </p>
          </CardContent>
        </Card>
      </PageContent>
    </Page>
  )
}
