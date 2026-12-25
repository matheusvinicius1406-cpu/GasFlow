import { useCallback, useEffect, useState } from 'react'
import { Brain, RefreshCw, Send, ChevronDown, ChevronUp } from 'lucide-react'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/Card'
import { Button } from '@/components/ui/Button'
import { Badge } from '@/components/ui/Badge'
import { LoadingSpinner } from '@/components/ui/LoadingSpinner'
import { ErrorState } from '@/components/ui/ErrorState'
import { api } from '@/lib/api/client'

/**
 * AISettings — Item 3 (3.3): tela admin da IA.
 *
 * Regras de UX obrigatórias: NUNCA expor "Ollama", "qwen3", "provider" ou
 * outro jargão técnico na UI principal. Estados: ready (verde) /
 * preparing (âmbar, com progresso) / unavailable ou disabled (cinza).
 * O fallback externo NÃO existe (cenário B da Fase 4.2) — não há toggle.
 */

interface AiStatus {
  state: 'ready' | 'preparing' | 'unavailable' | 'disabled'
  message: string
  progress: number | null
}

interface AiSettings {
  enabled: boolean
  model: string
  timeout_seconds: number
}

interface AiProviderDiagnostic {
  provider: string
  model: string | null
  models?: string[]
  billing_class?: string
  priority?: number
  eligible: boolean
  block_reason: string | null
  reason_message: string | null
  configured: boolean
  last_error: string | null
  last_error_message: string | null
  last_http_status: number | null
  last_latency_ms: number | null
  last_success_at: string | null
  cooldown_remaining_seconds: number
  circuit_open: boolean
  daily_limit?: number | null
  daily_used?: number | null
  daily_remaining?: number | null
}

interface AiProvidersResponse {
  zero_cost_only: boolean
  allow_paid_models: boolean
  active_provider_mode: string
  generated_at?: string
  summary?: {
    total: number
    configured: number
    eligible: number
    blocked: number
    circuit_open: number
  }
  providers: AiProviderDiagnostic[]
}

interface AiUsage {
  date?: string
  total_attempts: number
  succeeded: number
  failed: number
  input_tokens: number
  output_tokens: number
  daily_used?: number
  daily_limit?: number
  daily_remaining?: number
  global_used?: number
  global_remaining?: number
  circuit?: {
    open: boolean
    consecutive_failures: number
    cooldown_remaining_seconds: number
    last_error: string | null
  }
}

const STATUS_STYLES: Record<AiStatus['state'], { badge: 'success' | 'warning' | 'secondary'; label: string }> = {
  ready: { badge: 'success', label: 'IA pronta' },
  preparing: { badge: 'warning', label: 'Preparando IA…' },
  unavailable: { badge: 'secondary', label: 'IA indisponível' },
  disabled: { badge: 'secondary', label: 'IA desativada' },
}

export function AISettingsPage() {
  const [status, setStatus] = useState<AiStatus | null>(null)
  const [settings, setSettings] = useState<AiSettings | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<unknown>(null)
  const [saving, setSaving] = useState(false)
  const [showAdvanced, setShowAdvanced] = useState(false)
  const [testPrompt, setTestPrompt] = useState('')
  const [testResult, setTestResult] = useState<{
    response: string
    provider: string
    error: string | null
    error_code?: string | null
  } | null>(null)
  const [testing, setTesting] = useState(false)
  const [diagnostics, setDiagnostics] = useState<AiProvidersResponse | null>(null)
  const [usage, setUsage] = useState<AiUsage | null>(null)
  const [diagnosticsError, setDiagnosticsError] = useState<string | null>(null)

  const load = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const [statusRes, settingsRes] = await Promise.all([api.ai.status(), api.ai.settings()])
      setStatus(statusRes.data as AiStatus)
      setSettings(settingsRes.data as AiSettings)
    } catch (err) {
      setError(err)
    } finally {
      setLoading(false)
    }
  }, [])

  const loadDiagnostics = useCallback(async () => {
    try {
      const [providersRes, usageRes] = await Promise.allSettled([api.ai.providers(), api.ai.usage()])
      setDiagnostics(
        providersRes.status === 'fulfilled' ? (providersRes.value.data as AiProvidersResponse) : null,
      )
      setUsage(usageRes.status === 'fulfilled' ? (usageRes.value.data as AiUsage) : null)
      setDiagnosticsError(
        providersRes.status === 'rejected' || usageRes.status === 'rejected'
          ? 'Alguns dados do diagnóstico administrativo não estão disponíveis agora.'
          : null,
      )
    } catch {
      setDiagnosticsError('Diagnóstico administrativo indisponível no momento.')
    }
  }, [])

  useEffect(() => {
    load()
    loadDiagnostics()
  }, [load, loadDiagnostics])

  const toggleEnabled = async () => {
    if (!settings) return
    setSaving(true)
    try {
      const { data } = await api.ai.updateSettings({ enabled: !settings.enabled })
      setSettings(data as AiSettings)
      await load()
    } finally {
      setSaving(false)
    }
  }

  const runTest = async () => {
    if (!testPrompt.trim() || testing) return
    setTesting(true)
    setTestResult(null)
    try {
      const { data } = await api.ai.test(testPrompt)
      setTestResult(
        data as { response: string; provider: string; error: string | null; error_code?: string | null },
      )
      // O teste consome cota gratuita: atualiza o diagnóstico administrativo.
      loadDiagnostics()
    } catch {
      setTestResult({ response: '', provider: 'none', error: 'IA temporariamente indisponível.' })
    } finally {
      setTesting(false)
    }
  }

  if (loading) {
    return (
      <div className="flex items-center justify-center py-16">
        <LoadingSpinner size="lg" />
      </div>
    )
  }

  if (error || !status || !settings) {
    return <ErrorState message="Não foi possível carregar as configurações de IA." error={error} onRetry={load} />
  }

  const style = STATUS_STYLES[status.state] ?? STATUS_STYLES.unavailable

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-foreground">Inteligência</h1>
        <p className="text-sm text-muted-foreground">
          Assistente inteligente do GasFlow — usa a IA centralizada do servidor, com provedores
          gratuitos e dados sanitizados.
        </p>
      </div>

      {/* 1. Status */}
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <Brain className="h-5 w-5" aria-hidden />
            Status
          </CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          <div className="flex items-center gap-3">
            <Badge variant={style.badge}>{style.label}</Badge>
            {status.state === 'preparing' && status.progress != null && (
              <span className="text-sm text-muted-foreground">{status.progress}%</span>
            )}
          </div>
          <p className="text-sm text-muted-foreground">{status.message}</p>
          {(status.state === 'unavailable' || status.state === 'disabled') && (
            <Button variant="outline" size="sm" onClick={load}>
              <RefreshCw className="mr-2 h-4 w-4" aria-hidden />
              Tentar novamente
            </Button>
          )}
        </CardContent>
      </Card>

      {/* 2. Preferências */}
      <Card>
        <CardHeader>
          <CardTitle>Preferências</CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          <label className="flex items-center justify-between gap-4">
            <span>
              <span className="block text-sm font-medium text-foreground">Ativar Inteligência</span>
              <span className="block text-xs text-muted-foreground">
                Desativar aqui derruba toda a IA imediatamente, sem reiniciar o sistema.
              </span>
            </span>
            <input
              type="checkbox"
              role="switch"
              aria-label="Ativar Inteligência"
              checked={settings.enabled}
              disabled={saving}
              onChange={toggleEnabled}
              className="h-5 w-5"
            />
          </label>
          <p className="rounded-md bg-muted p-3 text-xs text-muted-foreground">
            A IA usa provedores gratuitos configurados no servidor, com dados pessoais
            sanitizados antes do envio. Nenhum modelo pago é utilizado.
          </p>
        </CardContent>
      </Card>

      {/* 3. Avançado (colapsável, escondido por default) */}
      <Card>
        <CardHeader>
          <button
            type="button"
            onClick={() => setShowAdvanced((v) => !v)}
            className="flex w-full items-center justify-between text-left"
            aria-expanded={showAdvanced}
          >
            <CardTitle>Avançado</CardTitle>
            {showAdvanced ? (
              <ChevronUp className="h-4 w-4" aria-hidden />
            ) : (
              <ChevronDown className="h-4 w-4" aria-hidden />
            )}
          </button>
        </CardHeader>
        {showAdvanced && (
          <CardContent className="space-y-2 text-sm text-muted-foreground">
            <div className="flex justify-between gap-4">
              <span>Modelo</span>
              <span className="font-mono text-foreground">{settings.model}</span>
            </div>
            <div className="flex justify-between gap-4">
              <span>Tempo limite de resposta</span>
              <span className="font-mono text-foreground">{settings.timeout_seconds}s</span>
            </div>
            <p className="text-xs">
              Serviço externo alternativo: não disponível nesta versão (decisão de privacidade).
            </p>

            <div className="space-y-3 border-t border-border pt-3" data-testid="ai-diagnostics">
              <p className="text-sm font-medium text-foreground">Diagnóstico administrativo</p>
              {diagnosticsError && <p className="text-xs text-muted-foreground">{diagnosticsError}</p>}
              {diagnostics && (
                <div className="space-y-2 text-xs">
                  <p>
                    Política de custo zero: {diagnostics.zero_cost_only ? 'ativa' : 'inativa'} · modelos
                    pagos: {diagnostics.allow_paid_models ? 'permitidos' : 'bloqueados'} · modo:{' '}
                    <span className="font-mono text-foreground">{diagnostics.active_provider_mode}</span>
                  </p>
                  {diagnostics.summary && (
                    <p data-testid="ai-diagnostics-summary">
                      {diagnostics.summary.total} integrações · {diagnostics.summary.configured}{' '}
                      configuradas · {diagnostics.summary.eligible} elegíveis ·{' '}
                      {diagnostics.summary.blocked} bloqueadas · {diagnostics.summary.circuit_open} em
                      cooldown
                    </p>
                  )}
                  <ul className="space-y-1">
                    {diagnostics.providers.map((item) => (
                      <li key={item.provider} className="rounded border border-border p-2 font-mono">
                        <span>{item.provider}</span>
                        {item.model ? <span> · {item.model}</span> : null}
                        <span> · {item.eligible ? 'elegível' : 'bloqueado'}</span>
                        {!item.eligible && item.reason_message ? <span> · {item.reason_message}</span> : null}
                        {item.last_http_status != null ? <span> · HTTP {item.last_http_status}</span> : null}
                        {item.last_latency_ms != null ? (
                          <span> · {Math.round(item.last_latency_ms)} ms</span>
                        ) : null}
                        {item.circuit_open ? (
                          <span> · cooldown {Math.ceil(item.cooldown_remaining_seconds)}s</span>
                        ) : null}
                        {item.daily_limit != null && item.daily_remaining != null ? (
                          <span>
                            {' '}
                            · cota {item.daily_used ?? 0}/{item.daily_limit} (restam {item.daily_remaining})
                          </span>
                        ) : null}
                        {item.last_error_message ? (
                          <span> · último erro: {item.last_error_message}</span>
                        ) : null}
                      </li>
                    ))}
                  </ul>
                </div>
              )}
              {usage && (
                <div className="space-y-1 border-t border-border pt-3 text-xs" data-testid="ai-usage-diagnostics">
                  <p className="font-medium text-foreground">Uso de hoje ({usage.date})</p>
                  <p>
                    {usage.total_attempts} tentativas · {usage.succeeded} concluídas · {usage.failed}{' '}
                    falhas · {usage.input_tokens + usage.output_tokens} tokens
                  </p>
                  {usage.daily_limit != null && usage.daily_remaining != null ? (
                    <p>
                      Cota diária: {usage.daily_used ?? usage.total_attempts}/{usage.daily_limit} (restam{' '}
                      {usage.daily_remaining})
                    </p>
                  ) : null}
                  {usage.global_used != null && usage.global_remaining != null ? (
                    <p>
                      Cota global: {usage.global_used} usadas · restam {usage.global_remaining}
                    </p>
                  ) : null}
                  {usage.circuit && (
                    <p>
                      Circuito: {usage.circuit.open ? 'aberto' : 'fechado'} · falhas consecutivas:{' '}
                      {usage.circuit.consecutive_failures}
                    </p>
                  )}
                </div>
              )}
            </div>
          </CardContent>
        )}
      </Card>

      {/* 4. Teste rápido */}
      <Card>
        <CardHeader>
          <CardTitle>Teste rápido</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          <div className="flex gap-2">
            <input
              type="text"
              value={testPrompt}
              onChange={(e) => setTestPrompt(e.target.value)}
              placeholder="Escreva uma pergunta para testar a IA…"
              aria-label="Pergunta de teste"
              className="flex-1 rounded-md border border-input bg-background px-3 py-2 text-sm"
              maxLength={500}
            />
            <Button size="sm" onClick={runTest} disabled={testing || !testPrompt.trim()}>
              <Send className="mr-2 h-4 w-4" aria-hidden />
              Testar
            </Button>
          </div>
          {testResult && (
            <div className="rounded-md bg-muted p-3 text-sm" data-testid="ai-test-result">
              {testResult.error ? (
                <p className="text-destructive">{testResult.error}</p>
              ) : (
                <p className="whitespace-pre-wrap">{testResult.response}</p>
              )}
              <p className="mt-2 text-xs text-muted-foreground">
                {testResult.error ? 'IA indisponível.' : 'Respondido pela IA.'}
                {testResult.error && testResult.error_code ? ` (${testResult.error_code})` : ''}
              </p>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  )
}
