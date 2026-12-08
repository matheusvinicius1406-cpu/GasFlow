import { useCallback, useEffect, useState } from 'react'
import { DatabaseBackup, HardDrive, ShieldCheck, RefreshCw, AlertTriangle, Zap } from 'lucide-react'
import { Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/Card'
import { ErrorState } from '@/components/ui/ErrorState'
import { LoadingSpinner } from '@/components/ui/LoadingSpinner'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/Table'
import { apiClient } from '@/lib/api/client'

type BackupStatus = 'complete' | 'partial' | 'failed' | string

interface Destination {
  name: string
  status: string
  detail?: string
  fstype?: string
  kind?: string
  virtualized?: boolean
  identity_verified?: boolean
  free_mb?: number
  total_mb?: number
  limitations?: string
}

interface RunPayload {
  status: BackupStatus
  reason?: string | null
  started_at?: string
  finished_at?: string
  required_replicas?: string[]
  local?: {
    status: string
    detail?: string
    whatsapp?: string
    dump?: string | null
    dump_bytes?: number
    root?: string
  }
  destinations?: Destination[]
  storage?: {
    local_root?: { free_mb?: number; total_mb?: number; used_percent?: number }
    ssd?: { free_mb?: number; total_mb?: number; used_percent?: number }
    secondary?: { free_mb?: number; total_mb?: number; used_percent?: number }
  }
}

interface IntegrityReport {
  status: string
  problem_count: number
  checked_at?: string
  repair_mode?: { enabled: boolean; applied: boolean }
  issues?: { directory: string; artifact: string; state: string }[]
}

interface StatusResponse {
  available: boolean
  reason?: string
  status?: RunPayload
  integrity?: IntegrityReport | null
  storage_state?: { directory: string; exists: boolean; readable: boolean }
}

interface HistoryResponse {
  available: boolean
  count: number
  runs: RunPayload[]
}

interface RetentionPolicyResponse {
  whatsapp_conversations: { days: number; mode: string; requires_confirmation: boolean }
  local_backups: { daily_keep: number; weekly_keep: number; minimum_protected: number }
  external_bundles: { keep: number }
  replicas_required: string[]
}

interface RetentionPreview {
  policy: { days: number; cutoff: string; mode: string }
  counts: { protected: number; disposable: number; keep: number; total: number; messages_disposable: number }
  disposable: { conversation_id: number; phone_masked: string; status: string; messages: number }[]
}

const STATUS_VARIANT: Record<string, 'success' | 'warning' | 'destructive' | 'secondary'> = {
  complete: 'success',
  ok: 'success',
  partial: 'warning',
  degraded: 'warning',
  failed: 'destructive',
  unavailable: 'secondary',
  skipped: 'secondary',
  rejected: 'destructive',
}

function StatusBadge({ status }: { status: string }) {
  return <Badge variant={STATUS_VARIANT[status] ?? 'outline'}>{status}</Badge>
}

function formatBytes(bytes?: number): string {
  if (!bytes || bytes <= 0) return '—'
  const mb = bytes / 1024 / 1024
  return mb >= 1024 ? `${(mb / 1024).toFixed(1)} GB` : `${mb.toFixed(1)} MB`
}

function formatDate(value?: string | null): string {
  if (!value) return '—'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString('pt-BR')
}

export function BackupPage() {
  const [status, setStatus] = useState<StatusResponse | null>(null)
  const [history, setHistory] = useState<RunPayload[]>([])
  const [policy, setPolicy] = useState<RetentionPolicyResponse | null>(null)
  const [preview, setPreview] = useState<RetentionPreview | null>(null)
  const [automation, setAutomation] = useState<{ active: boolean } | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<unknown>(null)
  const [actionError, setActionError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [confirmingRetention, setConfirmingRetention] = useState(false)

  const load = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const [statusRes, historyRes, policyRes, previewRes, automationRes] = await Promise.all([
        apiClient.get<StatusResponse>('/ops/backup/status'),
        apiClient.get<HistoryResponse>('/ops/backup/history', { params: { limit: 10 } }),
        apiClient.get<RetentionPolicyResponse>('/ops/backup/retention-policy'),
        apiClient.get<RetentionPreview>('/ops/whatsapp/retention/preview'),
        // Estado da automação (kill-switch) é informativo: indisponibilidade
        // desse endpoint não pode derrubar a tela de backup.
        apiClient
          .get<{ active: boolean }>('/automation/kill-switch')
          .then((res) => res.data)
          .catch(() => null),
      ])
      setStatus(statusRes.data)
      setHistory(historyRes.data.runs ?? [])
      setPolicy(policyRes.data)
      setPreview(previewRes.data)
      setAutomation(automationRes)
    } catch (err) {
      setError(err)
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    load()
  }, [load])

  const verifyIntegrity = async () => {
    setBusy(true)
    setActionError(null)
    try {
      await apiClient.post('/ops/backup/verify')
      await load()
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Falha ao verificar integridade')
    } finally {
      setBusy(false)
    }
  }

  const runRetention = async () => {
    setBusy(true)
    setActionError(null)
    try {
      await apiClient.post('/ops/whatsapp/retention/run', {
        confirm: 'PRUNE',
        reason: 'retenção manual pelo administrador',
      })
      setConfirmingRetention(false)
      await load()
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Falha ao executar retenção')
    } finally {
      setBusy(false)
    }
  }

  if (loading && !status) return <LoadingSpinner />
  if (error)
    return (
      <ErrorState
        error={error}
        message="Não foi possível carregar o estado do backup."
        onRetry={load}
      />
    )

  const run = status?.status
  const destinations = run?.destinations ?? []

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold">Backup e proteção de dados</h1>
          <p className="text-sm text-muted-foreground">
            Estado real publicado pelo orquestrador, integridade e política de retenção.
          </p>
        </div>
        <Button variant="outline" onClick={load} disabled={loading || busy}>
          <RefreshCw className="h-4 w-4" /> Atualizar
        </Button>
      </div>

      {actionError && (
        <div className="flex items-center gap-2 rounded-md border border-destructive/40 bg-destructive/10 p-3 text-sm text-destructive">
          <AlertTriangle className="h-4 w-4" /> {actionError}
        </div>
      )}

      {!status?.available && (
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base">
              <AlertTriangle className="h-4 w-4" /> Estado indisponível
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-1 text-sm">
            <p>{status?.reason ?? 'Nenhum estado de backup publicado.'}</p>
            <p className="text-muted-foreground">
              Diretório consultado: <code>{status?.storage_state?.directory}</code>
            </p>
            <p className="text-muted-foreground">
              Nada é exibido como “ok” sem dado real: monte o diretório de estado do
              orquestrador no backend para ver os números.
            </p>
          </CardContent>
        </Card>
      )}

      {run && (
        <>
          <Card>
            <CardHeader className="flex flex-row items-center justify-between">
              <CardTitle className="flex items-center gap-2 text-base">
                <DatabaseBackup className="h-4 w-4" /> Última execução
              </CardTitle>
              <div className="flex items-center gap-2">
                <StatusBadge status={run.status} />
                <span className="text-xs text-muted-foreground">{formatDate(run.finished_at)}</span>
              </div>
            </CardHeader>
            <CardContent className="space-y-3 text-sm">
              {run.reason && <p className="text-muted-foreground">{run.reason}</p>}
              <div className="grid gap-3 sm:grid-cols-3">
                <div className="rounded-md border p-3">
                  <p className="text-xs uppercase text-muted-foreground">Backup local</p>
                  <div className="mt-1 flex items-center gap-2">
                    <StatusBadge status={run.local?.status ?? 'unknown'} />
                    <span className="text-xs text-muted-foreground">
                      WhatsApp: {run.local?.whatsapp ?? '—'}
                    </span>
                  </div>
                  <p className="mt-2 break-all text-xs text-muted-foreground">
                    {run.local?.dump ?? 'sem dump'} · {formatBytes(run.local?.dump_bytes)}
                  </p>
                </div>
                {destinations.map((dest) => (
                  <div key={dest.name} className="rounded-md border p-3">
                    <p className="text-xs uppercase text-muted-foreground">
                      {dest.name === 'ssd' ? 'SSD externo' : 'Segunda cópia'}
                    </p>
                    <div className="mt-1 flex items-center gap-2">
                      <StatusBadge status={dest.status} />
                      {dest.virtualized && <Badge variant="info">virtualizado</Badge>}
                    </div>
                    <p className="mt-2 text-xs text-muted-foreground">{dest.detail ?? '—'}</p>
                    {typeof dest.free_mb === 'number' && (
                      <p className="text-xs text-muted-foreground">
                        livre {dest.free_mb} MB · {dest.fstype ?? 'fs?'}
                      </p>
                    )}
                    {dest.limitations && (
                      <p className="mt-1 text-xs text-warning-foreground">{dest.limitations}</p>
                    )}
                  </div>
                ))}
              </div>
              <p className="text-xs text-muted-foreground">
                Réplicas obrigatórias: {(run.required_replicas ?? []).join(', ') || '—'}
              </p>
            </CardContent>
          </Card>

          <div className="grid gap-4 lg:grid-cols-3">
            <Card>
              <CardHeader className="flex flex-row items-center justify-between">
                <CardTitle className="flex items-center gap-2 text-base">
                  <ShieldCheck className="h-4 w-4" /> Integridade
                </CardTitle>
                {status?.integrity && <StatusBadge status={status.integrity.status} />}
              </CardHeader>
              <CardContent className="space-y-2 text-sm">
                {status?.integrity ? (
                  <>
                    <p>
                      {status.integrity.problem_count} problema(s) · verificado em{' '}
                      {formatDate(status.integrity.checked_at)}
                    </p>
                    {(status.integrity.issues ?? []).length > 0 && (
                      <ul className="list-disc space-y-1 pl-5 text-xs text-destructive">
                        {status.integrity.issues!.slice(0, 5).map((issue) => (
                          <li key={`${issue.directory}-${issue.artifact}`}>
                            {issue.artifact}: {issue.state}
                          </li>
                        ))}
                      </ul>
                    )}
                  </>
                ) : (
                  <p className="text-muted-foreground">Nenhuma verificação publicada.</p>
                )}
                <Button variant="outline" size="sm" onClick={verifyIntegrity} disabled={busy}>
                  Verificar agora
                </Button>
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <CardTitle className="flex items-center gap-2 text-base">
                  <HardDrive className="h-4 w-4" /> Política de retenção
                </CardTitle>
              </CardHeader>
              <CardContent className="space-y-1 text-sm">
                {policy ? (
                  <>
                    <p>
                      Conversas WhatsApp: <strong>{policy.whatsapp_conversations.days} dias</strong>{' '}
                      ({policy.whatsapp_conversations.mode})
                    </p>
                    <p>
                      Backups locais: diário {policy.local_backups.daily_keep} · semanal{' '}
                      {policy.local_backups.weekly_keep} · mínimo protegido{' '}
                      {policy.local_backups.minimum_protected}
                    </p>
                    <p>Bundles externos: manter {policy.external_bundles.keep}</p>
                  </>
                ) : (
                  <p className="text-muted-foreground">Política não carregada.</p>
                )}
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <CardTitle className="flex items-center gap-2 text-base">
                  <Zap className="h-4 w-4" /> Automação WhatsApp
                </CardTitle>
              </CardHeader>
              <CardContent className="space-y-1 text-sm">
                {typeof automation?.active === 'boolean' ? (
                  <p>
                    Estado:{' '}
                    <StatusBadge status={automation.active ? 'failed' : 'ok'} />{' '}
                    {automation.active
                      ? 'kill-switch ativo (automação pausada)'
                      : 'automação liberada'}
                  </p>
                ) : (
                  <p className="text-muted-foreground">Estado da automação indisponível.</p>
                )}
                <p className="text-xs text-muted-foreground">
                  Conversas com pedido pendente/reclamação permanecem protegidas pela
                  retenção mesmo com a automação pausada.
                </p>
              </CardContent>
            </Card>
          </div>

          <Card>
            <CardHeader>
              <CardTitle className="text-base">Histórico de execuções</CardTitle>
            </CardHeader>
            <CardContent>
              {history.length === 0 ? (
                <p className="text-sm text-muted-foreground">Sem execuções registradas.</p>
              ) : (
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>Concluído</TableHead>
                      <TableHead>Estado</TableHead>
                      <TableHead>Local</TableHead>
                      <TableHead>Destinos</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {history.map((item, index) => (
                      <TableRow key={`${item.finished_at ?? 'run'}-${index}`}>
                        <TableCell>{formatDate(item.finished_at)}</TableCell>
                        <TableCell>
                          <StatusBadge status={item.status} />
                        </TableCell>
                        <TableCell>{item.local?.status ?? '—'}</TableCell>
                        <TableCell className="text-xs">
                          {(item.destinations ?? [])
                            .map((dest) => `${dest.name}=${dest.status}`)
                            .join(' · ') || '—'}
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              )}
            </CardContent>
          </Card>
        </>
      )}

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Conversas do WhatsApp</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3 text-sm">
          {preview ? (
            <>
              <p>
                {preview.counts.disposable} conversa(s) descartável(is) ·{' '}
                {preview.counts.messages_disposable} mensagem(ns) ·{' '}
                {preview.counts.protected} protegida(s) · {preview.counts.keep} mantida(s)
              </p>
              <p className="text-xs text-muted-foreground">
                Política: {preview.policy.days} dias · {preview.policy.mode}. Toda remoção é
                arquivada em <code>whatsapp_message_archive</code> e pode ser restaurada.
              </p>
              {preview.disposable.length > 0 && (
                <ul className="max-h-40 space-y-1 overflow-auto text-xs">
                  {preview.disposable.slice(0, 10).map((conv) => (
                    <li key={conv.conversation_id}>
                      {conv.phone_masked} · {conv.status} · {conv.messages} msg
                    </li>
                  ))}
                </ul>
              )}
              {confirmingRetention ? (
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-xs text-destructive">
                    Confirma remover o conteúdo de {preview.counts.disposable} conversa(s)?
                  </span>
                  <Button variant="destructive" size="sm" onClick={runRetention} disabled={busy}>
                    Confirmar retenção
                  </Button>
                  <Button variant="ghost" size="sm" onClick={() => setConfirmingRetention(false)}>
                    Cancelar
                  </Button>
                </div>
              ) : (
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => setConfirmingRetention(true)}
                  disabled={busy || preview.counts.disposable === 0}
                >
                  Executar retenção
                </Button>
              )}
            </>
          ) : (
            <p className="text-muted-foreground">Prévia indisponível.</p>
          )}
        </CardContent>
      </Card>
    </div>
  )
}
