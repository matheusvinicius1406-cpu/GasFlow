import { AlertTriangle, Database, HardDrive, MessageSquare, Server } from 'lucide-react'
import {
  Banner,
  BooleanPill,
  Card,
  cx,
  EmptyState,
  ErrorState,
  KeyValue,
  KpiCard,
  PageHeader,
  ProgressBar,
  Skeleton,
  Sparkline,
  Stat,
  StatusBadge,
  UnavailableState,
} from '../components/ui'
import { ServiceStatusList, serviceRowsFromDiagnostics } from '../components/ServiceStatusList'
import { formatUptime, type DiagnosticsCheck, type DiagnosticsState } from '../lib/diagnostics'
import {
  backendKpi,
  kpiTone,
  latencyEmptyView,
  overallLabel,
  overallSentence,
  overallState,
  servicesEmptyView,
} from '../lib/dashboardState'
import { readyOf, reasonOf } from '../lib/overview'
import { backupsView, resourceRows } from '../lib/overviewResult'
import type { HealthState, OverviewState, ServerAlert, ServerOverview } from '../lib/types'
import type { ServerData } from '../lib/useServerData'

const ALERT_TONE: Record<ServerAlert['severity'], string> = {
  critical: 'badge--error',
  warning: 'badge--warning',
  info: 'badge--info',
}

const ALERT_LABEL: Record<ServerAlert['severity'], string> = {
  critical: 'Crítico',
  warning: 'Atenção',
  info: 'Info',
}


function findCheck(checks: DiagnosticsCheck[], id: string): DiagnosticsCheck | null {
  return checks.find((check) => check.id === id) ?? null
}

function latencyStats(samples: ReadonlyArray<{ ms: number }>): { min: number; avg: number; max: number } | null {
  if (samples.length === 0) return null
  const values = samples.map((sample) => sample.ms)
  const total = values.reduce((sum, value) => sum + value, 0)
  return {
    min: Math.min(...values),
    avg: Math.round(total / values.length),
    max: Math.max(...values),
  }
}

function DashboardHero({
  state,
  diagnostics,
}: {
  state: HealthState
  diagnostics: DiagnosticsState
}) {
  const view = diagnostics.kind === 'ready' ? diagnostics.data : null
  const uptime = formatUptime(view?.uptimeSeconds)
  const latency = view?.latencyMs
  const readiness =
    view?.readiness === 'ready' ? 'Pronto' : view?.readiness === 'degraded' ? 'Degradado' : 'Não reportado'

  return (
    <section className={cx('hero', `hero--${state}`)} aria-label="Estado do servidor">
      <div className="hero-main">
        <div className="hero-status">
          <span className="hero-dot" aria-hidden="true" />
          <div className="hero-copy">
            <span className="hero-eyebrow">Estado do servidor</span>
            <h2 className="hero-title">{overallLabel(state, diagnostics)}</h2>
            <p className="hero-text">{overallSentence(state, diagnostics)}</p>
          </div>
        </div>

        <div className="hero-metrics">
          <Stat
            label="Uptime do backend"
            value={<span className="mono">{uptime ?? '—'}</span>}
            hint={uptime ? 'desde o último start' : 'não reportado'}
          />
          <Stat
            label="Latência /ready"
            value={
              latency !== null && latency !== undefined ? (
                <span className="mono">{latency} ms</span>
              ) : (
                <span className="mono">—</span>
              )
            }
            hint={latency !== null && latency !== undefined ? 'ida e volta' : 'sem resposta'}
          />
          <Stat
            label="Readiness"
            value={readiness}
            tone={
              view?.readiness === 'ready' ? 'success' : view?.readiness === 'degraded' ? 'warning' : 'default'
            }
            hint={view ? 'status de /ready' : 'sem resposta'}
          />
        </div>
      </div>

      <footer className="hero-foot">
        <span className="mono">GET /health · GET /ready</span>
        <span>{view?.backend.service ? `serviço ${view.backend.service}` : 'serviço não reportado'}</span>
      </footer>
    </section>
  )
}

function ServicesCard({
  diagnostics,
  containers,
}: {
  diagnostics: DiagnosticsState
  containers?: ServerOverview['containers']
}) {
  const view = diagnostics.kind === 'ready' ? diagnostics.data : null
  const rows = serviceRowsFromDiagnostics(view)
  const empty = servicesEmptyView(diagnostics)

  return (
    <Card
      title="Serviços monitorados"
      subtitle="Cada linha vem de GET /health ou de um item de checks em GET /ready."
      actions={view ? <span className="muted">{rows.length}</span> : undefined}
      footer={
        containers && !containers.available ? (
          <span className="faint">Containers: {containers.reason}</span>
        ) : undefined
      }
    >
      {rows.length > 0 ? (
        <ServiceStatusList rows={rows} />
      ) : empty.variant === 'error' ? (
        <ErrorState title={empty.title} description={empty.detail} />
      ) : empty.variant === 'loading' ? (
        <CardGlassLoading title={empty.title} description={empty.detail} />
      ) : (
        <EmptyState title={empty.title} description={empty.detail} />
      )}
    </Card>
  )
}

/** Carregamento do card de serviços: aparência neutra, nunca de erro. */
function CardGlassLoading({ title, description }: { title: string; description: string }) {
  return (
    <div className="stack stack--tight" aria-live="polite">
      <Skeleton lines={2} />
      <p className="faint">{description}</p>
      <span className="faint">{title}</span>
    </div>
  )
}

function LatencyCard({ samples }: { samples: ServerData['samples'] }) {
  const stats = latencyStats(samples)
  const empty = latencyEmptyView(samples.length)

  return (
    <Card
      title="Latência da sondagem"
      subtitle="Medições reais desta sessão, uma por ciclo de atualização."
      actions={
        stats ? (
          <span className="muted mono">
            {samples.length} {samples.length === 1 ? 'leitura' : 'leituras'}
          </span>
        ) : undefined
      }
    >
      {samples.length < 2 || !stats ? (
        <EmptyState title={empty.title} description={empty.description} />
      ) : (
        <div className="stack stack--tight">
          <Sparkline
            values={samples.map((sample) => sample.ms)}
            label="Latência da readiness ao longo da sessão"
            summary={`Latência da readiness: ${samples.length} medições, mínima ${stats.min} ms, média ${stats.avg} ms, máxima ${stats.max} ms.`}
          />
          <div className="row row--between">
            <span className="faint mono">
              {new Date(samples[0].at).toLocaleTimeString('pt-BR')}
            </span>
            <span className="faint mono">
              {new Date(samples[samples.length - 1].at).toLocaleTimeString('pt-BR')}
            </span>
          </div>
          <div className="metrics-row">
            <Stat label="Mínima" value={<span className="mono">{stats.min} ms</span>} />
            <Stat label="Média" value={<span className="mono">{stats.avg} ms</span>} />
            <Stat label="Máxima" value={<span className="mono">{stats.max} ms</span>} />
          </div>
        </div>
      )}
    </Card>
  )
}

function ResourcesCard({ overview }: { overview: OverviewState }) {
  const ready = readyOf(overview)
  return (
    <Card
      title="Recursos do servidor (WSL2)"
      subtitle="CPU, memória e disco medidos pelo node-exporter no WSL2 do Home Server. Não representam o hardware Windows."
    >
      {ready ? (
        <div className="grid grid-3">
          {resourceRows(ready).map((row) => (
            <ProgressBar
              key={row.id}
              label={row.label}
              value={row.percent}
              valueLabel={row.value}
              hint={row.reason ?? row.origin}
            />
          ))}
        </div>
      ) : (
        <UnavailableState reason={reasonOf(overview)} />
      )}
    </Card>
  )
}

function EdgeValue({ status, reason }: { status: HealthState; reason?: string | null }) {
  return (
    <span className="stack stack--tight">
      <StatusBadge state={status} />
      {reason ? <span className="faint">{reason}</span> : null}
    </span>
  )
}

function ConsolidatedUnavailable({ overview }: { overview: OverviewState }) {
  if (overview.kind === 'loading') {
    return (
      <Card title="Visão consolidada" subtitle="Consultando o endpoint administrativo.">
        <Skeleton lines={3} />
      </Card>
    )
  }

  return (
    <Card
      title="Visão consolidada"
      subtitle="Alertas, destinos de backup e rede dependem deste endpoint."
    >
      <div className="stack">
        <Banner
          tone={overview.kind === 'error' ? 'danger' : 'warning'}
          title={overview.kind === 'error' ? 'Falha de comunicação' : 'Endpoint não implementado'}
        >
          {reasonOf(overview)}
        </Banner>
        <p className="faint">
          {overview.kind === 'forbidden'
            ? 'A rota exige uma sessão administrativa. Defina GASFLOW_SERVER_ADMIN_TOKEN no processo principal (nunca no renderer).'
            : overview.kind === 'unavailable'
              ? 'O backend em execução ainda não expõe GET /api/admin/server/overview. Nada é preenchido no lugar dele.'
              : 'A consulta à visão consolidada falhou; os cartões acima continuam usando apenas as sondagens reais.'}
        </p>
      </div>
    </Card>
  )
}

export function DashboardPage({ data }: { data: ServerData }) {
  const { overview, diagnostics, samples } = data
  const diag = diagnostics.kind === 'ready' ? diagnostics.data : null
  const ready = readyOf(overview)
  const state = overallState(diagnostics)
  const rows = serviceRowsFromDiagnostics(diag)
  const backend = backendKpi(diagnostics)

  const database = diag ? findCheck(diag.checks, 'database') : null
  const whatsapp = diag ? findCheck(diag.checks, 'whatsapp') : null
  const uptime = formatUptime(diag?.uptimeSeconds)

  const alerts = ready?.monitoring?.alerts ?? []
  const destinations = ready?.backups?.destinations ?? []
  const backupsSummary = ready ? backupsView(ready) : null

  return (
    <>
      <PageHeader
        eyebrow="Operação"
        title="Saúde do Home Server"
        description="Leitura contínua do backend e da visão consolidada. Esta aplicação não altera o ambiente do servidor."
        meta={
          <>
            <span>
              {data.updatedAt
                ? `Última leitura ${data.updatedAt.toLocaleTimeString('pt-BR')}`
                : 'Aguardando primeira leitura'}
            </span>
            <span aria-hidden="true">·</span>
            <span>Atualização automática a cada 30 s</span>
            {diag ? (
              <>
                <span aria-hidden="true">·</span>
                <span>
                  {rows.length} {rows.length === 1 ? 'serviço observado' : 'serviços observados'}
                </span>
              </>
            ) : null}
          </>
        }
      />

      <DashboardHero state={state} diagnostics={diagnostics} />

      <div className="grid grid-4">
        <KpiCard
          label="Backend"
          icon={<Server size={15} />}
          tone={kpiTone(backend.state)}
          value={<StatusBadge state={backend.state} label={backend.label ?? undefined} />}
          hint={backend.hint}
        />
        <KpiCard
          label="PostgreSQL"
          icon={<Database size={15} />}
          tone={database ? kpiTone(database.state) : 'unknown'}
          value={database ? <StatusBadge state={database.state} /> : <StatusBadge state="unknown" label="Sem leitura" />}
          hint={
            database
              ? `checks.database · ${database.detail ?? 'sem detalhe'}`
              : diag
                ? 'O /ready não reportou o banco'
                : 'Depende de GET /ready'
          }
        />
        <KpiCard
          label="WhatsApp"
          icon={<MessageSquare size={15} />}
          tone={whatsapp ? kpiTone(whatsapp.state) : 'unknown'}
          value={whatsapp ? <StatusBadge state={whatsapp.state} /> : <StatusBadge state="unknown" label="Sem leitura" />}
          hint={
            whatsapp
              ? `checks.whatsapp · ${whatsapp.detail ?? 'sem detalhe'}`
              : diag
                ? 'O /ready não reportou o serviço'
                : 'Depende de GET /ready'
          }
        />
        <KpiCard
          label="Uptime"
          icon={<HardDrive size={15} />}
          tone={uptime ? 'success' : 'unknown'}
          value={<span className="mono">{uptime ?? '—'}</span>}
          hint={uptime ? 'Processo do backend, medido pelo servidor' : 'O servidor não reportou uptime'}
        />
      </div>

      <div className="grid grid-2">
        <ServicesCard diagnostics={diagnostics} containers={ready?.containers} />
        <LatencyCard samples={samples} />
      </div>

      <ResourcesCard overview={overview} />

      {ready ? (
        <>
          <div className="grid grid-3">
            <Card title="Banco de dados">
              {ready.database ? (
                <KeyValue
                  items={[
                    { term: 'Disponibilidade', value: <StatusBadge state={ready.database.status} /> },
                    { term: 'Motor', value: ready.database.engine ?? '—', mono: true },
                    {
                      term: 'Latência',
                      value: ready.database.latency_ms != null ? `${ready.database.latency_ms} ms` : '—',
                      mono: true,
                    },
                    {
                      term: 'Último backup',
                      value: ready.database.last_backup_at
                        ? new Date(ready.database.last_backup_at).toLocaleString('pt-BR')
                        : '—',
                      mono: true,
                    },
                  ]}
                />
              ) : (
                <UnavailableState reason="O servidor não reportou o estado do banco na visão consolidada." />
              )}
            </Card>

            <Card
              title="Backups"
              subtitle={backupsSummary ? `${backupsSummary.label} · ${backupsSummary.detail}` : undefined}
              actions={destinations.length > 0 ? <span className="muted">{destinations.length}</span> : undefined}
            >
              {destinations.length > 0 ? (
                <ul className="stack stack--tight">
                  {destinations.map((destination) => (
                    <li className="row row--between" key={destination.id}>
                      <span className="truncate">{destination.label}</span>
                      <StatusBadge state={destination.status} />
                    </li>
                  ))}
                </ul>
              ) : (
                <EmptyState
                  title={backupsSummary?.label ?? 'Sem backup registrado'}
                  description={
                    backupsSummary?.detail ?? 'O servidor não reportou destinos de backup.'
                  }
                />
              )}
            </Card>

            <Card title="Rede e acesso remoto">
              {ready.network ? (
                <KeyValue
                  items={[
                    {
                      term: 'Rede local',
                      value:
                        typeof ready.network.local_ok === 'boolean' ? (
                          <BooleanPill ok={ready.network.local_ok} okLabel="OK" badLabel="Falha" />
                        ) : (
                          <StatusBadge state="unknown" label="Não verificado" />
                        ),
                    },
                    {
                      term: 'Caddy',
                      value: (
                        <EdgeValue
                          status={ready.network.caddy?.status ?? 'unknown'}
                          reason={ready.network.caddy?.reason}
                        />
                      ),
                    },
                    {
                      term: 'Túnel',
                      value: (
                        <EdgeValue
                          status={ready.network.tunnel?.status ?? 'unknown'}
                          reason={ready.network.tunnel?.reason}
                        />
                      ),
                    },
                    { term: 'Endereço público', value: ready.network.tunnel?.public_url ?? '—', mono: true },
                  ]}
                />
              ) : (
                <UnavailableState reason="O servidor não reportou dados de rede." />
              )}
            </Card>
          </div>

          <Card
            title="Alertas"
            subtitle="Reportados pelo servidor nesta consulta."
            actions={<span className="muted">{alerts.length}</span>}
          >
            {alerts.length === 0 ? (
              <EmptyState
                title="Nenhum alerta reportado"
                description="O servidor respondeu à visão consolidada sem alertas ativos."
              />
            ) : (
              <ul className="stack stack--tight">
                {alerts.map((alert) => (
                  <li className="row" key={alert.id}>
                    <span className={cx('badge', ALERT_TONE[alert.severity])}>{ALERT_LABEL[alert.severity]}</span>
                    <span className="wrap-anywhere">{alert.message}</span>
                    {alert.since ? (
                      <span className="muted mono">desde {new Date(alert.since).toLocaleString('pt-BR')}</span>
                    ) : null}
                  </li>
                ))}
              </ul>
            )}
          </Card>

        </>
      ) : (
        <ConsolidatedUnavailable overview={overview} />
      )}

      <Banner tone="neutral" title="Modo somente leitura" icon={<AlertTriangle size={15} />}>
        Nenhuma ação desta interface altera, reinicia ou reconfigura o servidor. Todas as telas exibem apenas o estado
        reportado pelas fontes disponíveis.
      </Banner>
    </>
  )
}
